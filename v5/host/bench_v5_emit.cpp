// bench_v5_emit.cpp -- offline benchmark of the v5 host's data path at 40 MS/s per chain (no USRP). Local only, 2026-10-28.
// Uses the host's own pieces: v4::Recon (v4_reconstruct.hpp), v5::Emitter (v5_emit.hpp), the A-B tap + pair thread
// (xpair.hpp), ZMQ PUB on tcp loopback with draining subscribers. Not covered: UHD recv() itself (hardware only).
//  B  2 chains in real time (runs FIRST, so the memory figure is its own): a simulated RB_FRAME_COUNT runs at
//     2 x rate / 16 frames/s per chain; the loop is the host's (10 ms recv timeout in silence, tick in
//     EMIT_CHUNK_FRAMES steps, halt checked between steps). Every 0.5 s a halt is requested and served like the host's
//     halt(): ~10 ms silent drain, chunked flush to the frame counter, then the core's frame counter restarts at 0
//     (soft reset) and Recon::restart(); the latency is request -> flush done (what Io::halt_set waits for, 3 s).
//     Behind = how far the output is behind real time: (frame counter NOW - lag) - frames emitted, sampled after the
//     work of every loop pass. PASS: no re-base, mean < 20 ms, max < 500 ms, halts < 3 s, resident memory (sampled
//     during B) < 1 GB. With --old the old emit + unbounded tick run instead (negative control: must FAIL keeping up).
//  C  all 16 channels open, 2 chains at once: gate packets (3 header words + 21 frames x 16 words) through the
//     host's sc16 -> word unpacking, Recon::packet, Emitter, the locked A-B tap, the P-line limit (v5::PLimit) and a
//     metadata queue + publisher, subscribers on every port. PASS if each chain thread runs > 2x the packets/s one
//     chain needs. NOT included: UHD recv() (~238 k calls/s per chain) and the pair thread's lock contention -- the
//     all-open case is proven only on hardware.
//  D  the onset burst (the mechanism seen on hardware): Recon paced in silence up to FRAME_COUNT - lag, then the
//     first all-open packet arrives 10 ms of frames later; time for packet() (zero-fills the gap) + Emitter, i.e. how
//     long the receive loop does not call recv(). At 40 / 50 / 66.67 MS/s with the automatic lag, a subscriber draining.
//  A  drain one silence backlog, OLD host path (convert all, 23 kB messages, front erase per message) vs NEW host path
//     (Emitter): the whole path, not only the erase; no subscriber, so transport cost is excluded. The old time must
//     grow > 3x per 2x backlog (quadratic), the new < 2.6x (linear).
//  g++ -std=c++14 -O2 -Wall -Wextra bench_v5_emit.cpp -o bench_v5_emit -I$R/include -L$R/lib -lzmq -lpthread -Wl,-rpath,$R/lib
//  ./bench_v5_emit [--rate 40e6] [--secs 10] [--io 2] [--port 47555] [--old]
#include "v5_emit.hpp"
#include "xpair.hpp"
#include <zmq.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <complex>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
#include <time.h>
#include <unistd.h>

using clk = std::chrono::steady_clock;
static double now_s() { return std::chrono::duration<double>(clk::now().time_since_epoch()).count(); }
static double thread_cpu_s() { timespec t; clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static long rss_now_mb() {
    long pages = 0, res = 0; FILE* f = std::fopen("/proc/self/statm", "r");
    if (f) { if (std::fscanf(f, "%ld %ld", &pages, &res) != 2) res = 0; std::fclose(f); }
    return res * (sysconf(_SC_PAGESIZE) / 1024) / 1024;
}
static int g_bad = 0;
static void verdict(bool ok, const char* what) { std::printf("  %s  %s\n", ok ? "PASS" : "FAIL", what); if (!ok) g_bad = 1; }

static void* pub(void* ctx, int port) {
    void* s = zmq_socket(ctx, ZMQ_PUB); int hwm = 32, lin = 0;
    zmq_setsockopt(s, ZMQ_SNDHWM, &hwm, sizeof hwm); zmq_setsockopt(s, ZMQ_LINGER, &lin, sizeof lin);
    char a[64]; std::snprintf(a, sizeof a, "tcp://127.0.0.1:%d", port);
    if (zmq_bind(s, a) != 0) { std::printf("bind %s failed: %s\n", a, zmq_strerror(zmq_errno())); std::exit(3); }
    return s;
}
struct Sub {                                      // a draining subscriber (a GUI that keeps up), counts bytes
    std::atomic<bool> run{true}; std::atomic<uint64_t> bytes{0}; std::thread th;
    Sub(void* ctx, int port) {
        th = std::thread([this, ctx, port] {
            void* s = zmq_socket(ctx, ZMQ_SUB); char ad[64]; std::snprintf(ad, sizeof ad, "tcp://127.0.0.1:%d", port);
            int to = 100, hwm = 64; zmq_setsockopt(s, ZMQ_RCVTIMEO, &to, sizeof to); zmq_setsockopt(s, ZMQ_RCVHWM, &hwm, sizeof hwm);
            zmq_setsockopt(s, ZMQ_SUBSCRIBE, "", 0); zmq_connect(s, ad);
            std::vector<char> m(1 << 20);
            while (run) { const int r = zmq_recv(s, m.data(), m.size(), 0); if (r > 0) bytes += uint64_t(r); }
            zmq_close(s);
        });
    }
    void stop() { run = false; th.join(); }
};

// the pre-2026-10-28 host emit()/send() (negative control; = OldEmit in test_v5_host.cpp): convert everything, then
// front-erase per 23 kB message; a partial message waits for force or 10 ms
static void old_emit(std::vector<uint32_t>& fr, std::vector<float>& fb, void* zs, bool force, clk::time_point& t_old) {
    const size_t M = 182 * 32;
    if (!fr.empty()) {
        if (fb.empty()) t_old = clk::now();
        const size_t b = fb.size(); fb.resize(b + fr.size() * 2);
        for (size_t i = 0; i < fr.size(); ++i) { int16_t re, im; v4::sample(fr[i], 1, re, im); fb[b + 2 * i] = re / 32768.f; fb[b + 2 * i + 1] = im / 32768.f; }
        fr.clear();
    }
    while (fb.size() >= M) { zmq_send(zs, fb.data(), M * sizeof(float), ZMQ_DONTWAIT); fb.erase(fb.begin(), fb.begin() + long(M)); t_old = clk::now(); }
    if (!fb.empty() && (force || clk::now() - t_old >= std::chrono::milliseconds(10))) {
        zmq_send(zs, fb.data(), fb.size() * sizeof(float), ZMQ_DONTWAIT); fb.clear(); t_old = clk::now();
    }
}

// ------------------------------------------------------------------------------------------------ B
struct Ch {
    int id = 0; void* zs = nullptr; std::unique_ptr<v4::Recon> rc; double t0 = 0;   // t0: the core's frame counter = 0
    std::mutex xq_mu, rq_mu; std::deque<v5::XS> xq; uint64_t x_trim = 0;
    bool rq_halt = false; double rq_t = 0, halt_max = 0; int halts = 0;
    uint64_t out_frames = 0, n_bl = 0; double sum_bl = 0, max_bl = 0, cpu = 0; long long out_idx = 0;
    std::mutex st_mu;                                // guards n_bl / sum_bl / max_bl (read at the deadline in --old mode)
};

static void chain_loop(Ch& C, double fps, std::atomic<bool>& run, bool old) {
    std::vector<uint32_t> fr; v5::Emitter em; std::vector<float> ofb; clk::time_point ot = clk::now();
    const size_t msg = v5::msg_floats_for(fps);
    auto zsend = [&](const float* p, size_t n) { zmq_send(C.zs, p, n * sizeof(float), ZMQ_DONTWAIT); };
    auto step = [&](const float* sf, size_t nf) {   // = the host's tap + counters
        { std::lock_guard<std::mutex> l(C.xq_mu);
          for (size_t f = 0; f < nf; ++f) { long long g; if (!v5::xs_key(1, 0, C.out_idx + (long long)f, g)) continue;
              const size_t k = 2 * (f * 16 + 3); C.xq.push_back({ 1, g, 3, std::complex<float>(sf[k], sf[k + 1]) }); }
          while (C.xq.size() > (1u << 20)) { C.xq.pop_front(); ++C.x_trim; } }
        C.out_idx += (long long)nf; C.out_frames += nf;
    };
    auto emit = [&](bool force) {
        if (old) { C.out_frames += fr.size() / 16; old_emit(fr, ofb, C.zs, force, ot); }
        else em.emit(fr, 1, msg, force, clk::now(), zsend, step);
    };
    auto fc_now = [&]() { return uint32_t(uint64_t((now_s() - C.t0) * fps)); };
    auto halt_wanted = [&]() { std::lock_guard<std::mutex> l(C.rq_mu); return C.rq_halt; };
    const double c0 = thread_cpu_s();
    while (run) {
        bool h; double tr; { std::lock_guard<std::mutex> l(C.rq_mu); h = C.rq_halt; tr = C.rq_t; }
        if (h) {                                    // = halt(): drain (silent: ~2 empty 5 ms waits), flush, done
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
            const uint32_t fc = fc_now();
            if (old) { C.rc->flush_to(fc, fr); emit(true); }
            else v5::pace_steps(true, [&]() { return C.rc->flush_to(fc, fr, v5::EMIT_CHUNK_FRAMES); }, emit, []() { return false; });
            { std::lock_guard<std::mutex> l(C.rq_mu); C.rq_halt = false; C.halt_max = std::max(C.halt_max, now_s() - tr); ++C.halts; }
            C.t0 = now_s(); C.rc->restart();        // soft reset: the core's frame counter starts again at 0
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(10));      // recv(..., 0.01) timeout in silence
        const uint32_t fc = fc_now();
        if (old) { C.rc->tick(fc, fr); emit(false); }
        else v5::pace_steps(false, [&]() { return C.rc->tick(fc, fr, v5::EMIT_CHUNK_FRAMES); }, emit, [&]() { return !run || halt_wanted(); });
        const double tgt = (now_s() - C.t0) * fps - double(C.rc->lag_frames());     // where the output should be NOW
        const double bl = std::max(0.0, tgt - double(C.rc->gate_pos())) / fps;
        { std::lock_guard<std::mutex> l(C.st_mu); C.max_bl = std::max(C.max_bl, bl); C.sum_bl += bl; ++C.n_bl; }
    }
    C.cpu = thread_cpu_s() - c0;
}

// keeping up = output close to real time AND the loop actually cycling (the host's loop passes ~80 times/s in silence:
// 10 ms recv timeout + work) AND the halt requests served. A loop stuck in one long emit can look "close to real time"
// right after each simulated restart (the frame counter restarts at 0), so the pass rate and halts are required too.
static bool keeps_up(double mean_s, double max_s, double passes_per_s, int halts, double T) {
    return mean_s < 0.020 && max_s < 0.5 && passes_per_s >= 30.0 && halts >= int(T / 0.5) - 2;
}

static void part_b(void* ctx, int port, double fps, double secs, bool old) {
    std::printf("\nB  2 chains in real time for %.0f s%s, subscribers draining, pair thread, halt + flush + restart every 0.5 s\n",
                secs, old ? " -- OLD emit + unbounded tick (negative control: must FAIL)" : "");
    Ch a, b; Ch* cs[2] = { &a, &b };
    std::atomic<bool> run{true}; std::atomic<uint64_t> pairs{0}; long rss_max = 0;
    std::vector<std::unique_ptr<Sub>> subs;
    const double lag_s = v5::auto_lag_s(fps * 8.0);              // the host's automatic lag at this rate (20 ms above 1 MS/s)
    for (int i = 0; i < 2; ++i) { cs[i]->id = i; cs[i]->zs = pub(ctx, port + i);
                                  cs[i]->rc.reset(new v4::Recon(0, fps, lag_s, v5::max_gap_for(2.0, fps, lag_s), 22));
                                  subs.emplace_back(new Sub(ctx, port + i)); }
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
    const double t0 = now_s(); a.t0 = b.t0 = t0;
    std::thread ta([&] { chain_loop(a, fps, run, old); }), tb([&] { chain_loop(b, fps, run, old); });
    std::thread tp([&] {                                       // = the host's pair thread
        std::vector<float> out; void* zx = pub(ctx, port + 5);
        while (run) { std::this_thread::sleep_for(std::chrono::milliseconds(5));
            for (;;) { size_t n; { std::lock_guard<std::mutex> la(a.xq_mu); std::lock_guard<std::mutex> lb(b.xq_mu); uint64_t um = 0;
                    n = v5::pair_queues(a.xq, b.xq, 3, out, 4096, um); pairs += n; }
                if (!out.empty()) { zmq_send(zx, out.data(), out.size() * sizeof(float), ZMQ_DONTWAIT); out.clear(); }
                if (n < 4096) break; } }
        zmq_close(zx);
    });
    int k = 0;
    while (now_s() - t0 < secs) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100)); rss_max = std::max(rss_max, rss_now_mb());
        if (++k % 5 == 0) for (Ch* c : cs) { std::lock_guard<std::mutex> l(c->rq_mu); if (!c->rq_halt) { c->rq_halt = true; c->rq_t = now_s(); } }
    }
    const double T = now_s() - t0;
    if (old) {   // the old path's chain threads can sit for minutes in one quadratic emit: judge at the deadline, do not join
        double mean[2], mx[2]; uint64_t rb[2]; int hs[2];
        for (int i = 0; i < 2; ++i) {
            { std::lock_guard<std::mutex> l(cs[i]->st_mu); mean[i] = cs[i]->sum_bl / double(std::max<uint64_t>(1, cs[i]->n_bl)); mx[i] = cs[i]->max_bl; rb[i] = cs[i]->n_bl; }
            { std::lock_guard<std::mutex> l(cs[i]->rq_mu); hs[i] = cs[i]->halts; }
        }
        bool fails = false;
        for (int i = 0; i < 2; ++i) {
            std::printf("     chain %d (old): behind real time mean %.1f ms max %.1f ms, %.0f loop passes/s, halts served %d of ~%d\n",
                        i, mean[i] * 1e3, mx[i] * 1e3, rb[i] / T, hs[i], int(T / 0.5));
            fails = fails || !keeps_up(mean[i], mx[i], rb[i] / T, hs[i], T);
        }
        std::printf("  %s  negative control: the old path %s the keeps-up check\n", fails ? "PASS" : "FAIL", fails ? "fails" : "PASSES");
        std::printf("\nbench_v5_emit --old: %s\n", fails ? "PASS" : "FAIL"); std::fflush(stdout);
        std::_Exit(fails ? 0 : 1);
    }
    run = false; ta.join(); tb.join(); tp.join();
    uint64_t got = 0; for (auto& s : subs) { s->stop(); got += s->bytes; }
    uint64_t sent_frames = 0;
    for (Ch* c : cs) {
        sent_frames += c->out_frames;
        const double mean = c->sum_bl / double(std::max<uint64_t>(1, c->n_bl));
        std::printf("     chain %d: %.3f M frames/s out, behind real time mean %.1f ms max %.1f ms, CPU %.0f %% of one core,"
                    " halt (drain + flush) max %.1f ms over %d, tap trimmed %llu, re-base %llu\n",
                    c->id, c->out_frames / T / 1e6, mean * 1e3, c->max_bl * 1e3, 100.0 * c->cpu / T, c->halt_max * 1e3, c->halts,
                    (unsigned long long)c->x_trim, (unsigned long long)c->rc->st.gap_resync);
        verdict(c->rc->st.gap_resync == 0, "no re-base (never 2 s behind)");
        verdict(c->x_trim == 0, "A-B tap never trimmed (the pair thread kept up)");
        std::printf("     chain %d: %.0f loop passes/s, halts served %d of ~%d\n", c->id, c->n_bl / T, c->halts, int(T / 0.5));
        verdict(keeps_up(mean, c->max_bl, c->n_bl / T, c->halts, T),
                "keeps up: mean < 20 ms and max < 500 ms behind real time, >= 30 loop passes/s, every 0.5 s halt served");
        verdict(c->halt_max < 3.0, "every halt (drain + flush) done within the host's 3 s wait");
    }
    std::printf("     subscribers received %.2f GB/s = %.0f %% of what was published (record only: PUB drops at its high-water mark are"
                " silent), pairs %.2f M/s, resident memory max %ld MB\n", got / T / 1e9, 100.0 * double(got) / std::max(1.0, double(sent_frames) * 128.0),
                pairs / T / 1e6, rss_max);
    verdict(rss_max < 1024, "memory bounded: resident < 1 GB during B");
    for (Ch* c : cs) zmq_close(c->zs);
}

// ------------------------------------------------------------------------------------------------ C
struct Meta {                                     // = MetaQ + the meta publisher thread
    std::mutex mu; std::condition_variable cv; std::deque<std::string> q; uint64_t dropped = 0;
    void push(const std::string& s) { { std::lock_guard<std::mutex> l(mu); if (q.size() >= 20000) { ++dropped; return; } q.push_back(s); } cv.notify_one(); }
};

static double packet_chain(int ant, void* zs, Meta& meta, double secs, uint64_t& p_skip) {
    v4::Recon rc(ant, 5e6, 0.1, 2.0, 22); v5::Emitter em;
    const int k = 16, F = int(v4::fmax_frames(k, 22));
    std::vector<std::complex<int16_t>> buf(3 + size_t(F) * k);
    std::vector<uint32_t> w, fr; std::deque<v5::XS> xq; std::mutex xq_mu; long long out_idx = 0;
    uint32_t s = 7u + uint32_t(ant); uint64_t n = 0;
    for (size_t i = 3; i < buf.size(); ++i) { s = s * 1664525u + 1013904223u; buf[i] = { int16_t(s >> 16), int16_t(s | 1u) }; }
    auto put = [&](size_t i, uint32_t v) { buf[i] = { int16_t(uint16_t(v >> 16)), int16_t(uint16_t(v & 0xFFFFu)) }; };   // mapping 1
    auto zsend = [&](const float* p, size_t m) { zmq_send(zs, p, m * sizeof(float), ZMQ_DONTWAIT); };
    v5::PLimit plim; char line[256];
    const double t0 = now_s();
    while (now_s() - t0 < secs) {
        for (int r = 0; r < 256; ++r, ++n) {
            put(0, (0xA5u << 24) | (uint32_t(ant) << 20) | (1u << 16) | 0xFFFFu);
            put(1, uint32_t(n * uint64_t(F)));
            put(2, (uint32_t(n & 255u) << 24));
            w.resize(buf.size());                            // = the host's packet(): sc16 pairs -> words
            for (size_t i = 0; i < buf.size(); ++i) w[i] = v4::word(uint16_t(buf[i].real()), uint16_t(buf[i].imag()), 1);
            const bool ok = rc.packet(w.data(), w.size(), fr);
            const clk::time_point pn = clk::now();           // the host's P-line limit (v5::PLimit)
            if (!plim.allow(pn)) ++p_skip;
            else { std::snprintf(line, sizeof line, "P %d %u %u %02x %u %zu %04x %s", ant, w[2] >> 24, (w[2] >> 16) & 255u,
                       (w[2] >> 8) & 255u, w[1], size_t(F), w[0] & 0xFFFFu, ok ? "ok" : "REJECTED"); meta.push(line); }
            em.emit(fr, 1, v5::msg_floats_for(5e6), false, pn, zsend, [&](const float* sf, size_t nf) {
                std::lock_guard<std::mutex> l(xq_mu);      // the host takes ep_mu + xq_mu per step
                for (size_t f = 0; f < nf; ++f) { const size_t kk = 2 * (f * 16 + 3); xq.push_back({ 1, out_idx + (long long)f, 3, std::complex<float>(sf[kk], sf[kk + 1]) }); }
                while (xq.size() > (1u << 20)) xq.pop_front();
                out_idx += (long long)nf; });
        }
    }
    const double dt = now_s() - t0;
    if (rc.st.hard_errors() || rc.st.rejected) { std::printf("  packet path: Recon reported errors (rejected %llu)\n", (unsigned long long)rc.st.rejected); g_bad = 1; }
    return double(n) / dt;
}

static void part_c(void* ctx, int port, double fps) {
    std::printf("\nC  all 16 channels open, 2 chains at once: unpack + Recon::packet + Emitter + tap + P-line limit + metadata, 3 s\n");
    void* z0 = pub(ctx, port + 6); void* z1 = pub(ctx, port + 7); void* zm = pub(ctx, port + 8);
    { int hwm = 10000; zmq_setsockopt(zm, ZMQ_SNDHWM, &hwm, sizeof hwm); }
    Sub s0(ctx, port + 6), s1(ctx, port + 7), sm(ctx, port + 8);
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
    Meta meta; std::atomic<bool> mrun{true}; uint64_t msent = 0;
    std::thread tm([&] {
        while (mrun) {
            std::string l;
            {
                std::unique_lock<std::mutex> lk(meta.mu);
                meta.cv.wait_for(lk, std::chrono::milliseconds(50), [&] { return !meta.q.empty() || !mrun; });
                if (meta.q.empty()) continue;
                l = meta.q.front(); meta.q.pop_front();
            }
            zmq_send(zm, l.data(), l.size(), ZMQ_DONTWAIT); ++msent;
        }
    });
    double pps[2] = { 0, 0 }; uint64_t skip[2] = { 0, 0 };
    std::thread a([&] { pps[0] = packet_chain(0, z0, meta, 3.0, skip[0]); }), b([&] { pps[1] = packet_chain(2, z1, meta, 3.0, skip[1]); });
    a.join(); b.join(); mrun = false; meta.cv.notify_all(); tm.join();
    const double need = fps / v4::fmax_frames(16, 22);
    for (int i = 0; i < 2; ++i) {
        std::printf("     chain %d: %.0f packets/s (%.1f M records/s), P lines skipped %llu; one chain at %.3f MS/s needs %.0f packets/s\n",
                    i, pps[i], pps[i] * 21 * 16 / 1e6, (unsigned long long)skip[i], fps * 8 / 1e6, need);
        verdict(pps[i] > 2.0 * need, "packet path > 2x what one chain needs (UHD recv + pair-thread contention NOT included: hardware only)");
    }
    std::printf("     metadata lines published %llu in 3 s (queue drops %llu)\n", (unsigned long long)msent, (unsigned long long)meta.dropped);
    verdict(meta.dropped == 0 && msent <= 2 * (v5::P_LINES_PER_S * 4), "P lines limited (v5::PLimit): metadata stays small, no MetaQ drop");
    s0.stop(); s1.stop(); sm.stop(); zmq_close(z0); zmq_close(z1); zmq_close(zm);
}

// ------------------------------------------------------------------------------------------------ D
static void part_d(void* ctx, int port) {
    std::printf("\nD  onset burst: first all-open packet after silence (gap = lag + 10 ms of frames), packet() + Emitter, subscriber draining\n");
    void* zs = pub(ctx, port + 4); Sub sub(ctx, port + 4);
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
    const double rates[] = { 40e6, 50e6, 200e6 / 3.0 };
    for (double rate : rates) {
        const double fps = rate / 8.0, lag_s = v5::auto_lag_s(rate);
        const int F = int(v4::fmax_frames(16, 22));
        std::vector<double> ms;
        double warm = 0;
        for (int rep = 0; rep < 16; ++rep) {            // rep 0 = warm-up (first-touch of fresh buffers; the host pays it once)
            v4::Recon rc(0, fps, lag_s, v5::max_gap_for(2.0, fps, lag_s), 22); v5::Emitter em; std::vector<uint32_t> fr, w(3 + size_t(F) * 16, 1u);
            const uint32_t fc = 3000000u;
            while (rc.tick(fc, fr, v5::EMIT_CHUNK_FRAMES)) fr.clear();
            fr.clear();                                              // silence already published before the onset
            const uint32_t g1 = fc + uint32_t(0.010 * fps);          // the onset packet's first frame, one tick later
            w[0] = (0xA5u << 24) | (1u << 16) | 0xFFFFu; w[1] = g1; w[2] = 0;
            const double t0 = now_s();
            rc.packet(w.data(), w.size(), fr);
            em.emit(fr, 1, v5::msg_floats_for(fps), false, clk::now(),
                    [&](const float* p, size_t n) { zmq_send(zs, p, n * sizeof(float), ZMQ_DONTWAIT); }, [](const float*, size_t) {});
            if (rep == 0) warm = (now_s() - t0) * 1e3; else ms.push_back((now_s() - t0) * 1e3);
        }
        std::sort(ms.begin(), ms.end());
        std::printf("     %6.2f MS/s: gap %.0f k frames (lag %.0f ms + 10 ms), recv() not called for median %.1f ms, max %.1f ms"
                    " of 15 (warm-up %.1f ms; record only: a busy PC stretches the max)\n",
                    rate / 1e6, (lag_s + 0.010) * fps / 1e3, lag_s * 1e3, ms[ms.size() / 2], ms.back(), warm);
        char what[160]; std::snprintf(what, sizeof what, "onset burst at %.2f MS/s: median < 15 ms", rate / 1e6);
        verdict(ms[ms.size() / 2] < 15.0, what);
    }
    sub.stop(); zmq_close(zs);
}

// ------------------------------------------------------------------------------------------------ A
static double drain(bool old_way, uint64_t frames, void* zs) {
    std::vector<uint32_t> fr(frames * 16, 0u); std::vector<float> fb; v5::Emitter em;
    const double t0 = now_s();
    clk::time_point ot = clk::now();
    if (old_way) old_emit(fr, fb, zs, true, ot);
    else em.emit(fr, 1, v5::msg_floats_for(5e6), true, clk::now(),
                 [&](const float* p, size_t n) { zmq_send(zs, p, n * sizeof(float), ZMQ_DONTWAIT); }, [](const float*, size_t) {});
    return now_s() - t0;
}

static void part_a(void* ctx, int port) {
    std::printf("\nA  drain one silence backlog, whole host path, no subscriber: seconds\n");
    void* zs = pub(ctx, port + 9);
    const uint64_t sz[] = { 100000, 200000, 400000 };   // large enough to leave the CPU caches
    double o[3], n3[3];
    for (int i = 0; i < 3; ++i) { o[i] = drain(true, sz[i], zs); n3[i] = drain(false, sz[i], zs);
        std::printf("     %7llu frames: old %8.3f s   new %7.4f s   (%.0fx)\n", (unsigned long long)sz[i], o[i], n3[i], o[i] / n3[i]); }
    const double big = drain(false, 10000000, zs);
    std::printf("     10000000 frames (2 s at 40 MS/s, the 16:57 backlog): new %.3f s (old, extrapolated x(50)^2 from 200k: %.0f s)\n", big, o[1] * 2500);
    verdict(o[2] / o[1] > 3.0, "old path is quadratic (time x>3 per backlog x2, 200k -> 400k)");
    verdict(n3[2] / n3[1] < 2.6, "new path is linear (time x<2.6 per backlog x2)");
    verdict(big < 2.0, "new: a 2 s backlog drains in < 2 s");
    zmq_close(zs);
}

int main(int argc, char** argv) {
    double rate = 40e6, secs = 10; int port = 47555, io = 2; bool old = false;
    for (int i = 1; i < argc; ++i) {
        if (!std::strcmp(argv[i], "--old")) { old = true; continue; }
        if (i + 1 >= argc) break;
        if (!std::strcmp(argv[i], "--rate")) rate = std::atof(argv[++i]);
        else if (!std::strcmp(argv[i], "--secs")) secs = std::atof(argv[++i]);
        else if (!std::strcmp(argv[i], "--port")) port = std::atoi(argv[++i]);
        else if (!std::strcmp(argv[i], "--io")) io = std::atoi(argv[++i]);
    }
    const double fps = 2.0 * rate / 16.0;
    void* ctx = zmq_ctx_new(); zmq_ctx_set(ctx, ZMQ_IO_THREADS, io);   // the host uses 2
    std::printf("bench_v5_emit: rate %.3f MS/s per chain -> %.3f M frames/s = %.1f M records/s per chain, ZMQ I/O threads %d, message %zu frames\n",
                rate / 1e6, fps / 1e6, fps * 16 / 1e6, io, v5::msg_floats_for(fps) / 32);
    part_b(ctx, port, fps, secs, old);
    if (!old) { part_c(ctx, port, fps); part_d(ctx, port); part_a(ctx, port); }
    zmq_ctx_term(ctx);
    std::printf("\nbench_v5_emit%s: %s\n", old ? " --old" : "", g_bad ? "FAIL" : "PASS");
    return g_bad;
}
