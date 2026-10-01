// rx_channelize_multi -- stream through SEVERAL 1:16 channelizer instances at once.
//
//   Radio(ant) -> DDC(ant) -> pfbchannelizer_<inst_k> -> host -> ZMQ (base+k)
//
// The 1:16 gated core is SELF-CONFIGURING: taps self-load from ROM at reset,
// the channel mask defaults to 0xFFFF, M=16 and packet size are hardwired.
// So there is NO tap load and NO mask load here -- and passing the old
// 65536-word tap file would CORRUPT the 512-word ROM.  Do not add it back.
//
// Two images, two modes:
//   v3 image   (default)  every channel, every frame: published as received.
//   v4.5 image (--v4)     activity-gated packets (FROZEN_DESIGN_v4.md C/E). Each packet is
//              checked and rebuilt into the SAME v3 stream (16 channels interleaved, silent
//              channels = 0, frames the gate did not send = zero frames) on the same ZMQ ports, so
//              the on-disk GRC flowgraphs run unchanged. inst = ant always (pfbchannelizer_<ant>,
//              verified with RB 136 INST_ID). Start = stop, drain, soft reset (SR 139), start (H5).
//              Metadata (packets, per-second stats, events) as text lines on ZMQ PUB :5561;
//              control (H2) on ZMQ REP :5560: thr <ant> <dB> | bw <ant> <Hz> | start|stop|reset
//              <ant|all> | status | ping (reset is refused while streaming). The rebuild logic is
//              v4_reconstruct.hpp, tested offline by host_v4/ (unit tests + bit-exact replay).
//   Each mode refuses the other image (RB 136: v3 reads 0BADC0DE, v4.5 reads its INST_ID).
//
// Build (rfnoc3 / UHD 3.15), one line; the binary runs both modes. rx_channelize_multi_v3 is the
// older build of this file (v3 mode only) and is left as it was:
//   g++ -std=c++14 -O2 rx_channelize_multi.cpp -o rx_channelize_multi_v4
//       -I$CONDA_PREFIX/include -L$CONDA_PREFIX/lib -luhd -lboost_system -lzmq -lpthread
//       -Wl,-rpath,$CONDA_PREFIX/lib
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/rfnoc/ddc_block_ctrl.hpp>
#include <uhd/rfnoc/graph.hpp>
#include <uhd/stream.hpp>
#include <zmq.h>
#include "v4_reconstruct.hpp"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <chrono>
#include <complex>
#include <condition_variable>
#include <csignal>
#include <cstdio>
#include <deque>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

static const double MASTER_CLOCK = 200e6;
static const uint32_t RB_NUM_TAPS = 128, RB_FFT_MAX = 137, RB_OVERFLOW = 141;
// v4.5 wrapper (noc_block_channelizer.v): readbacks and setting registers
static const uint32_t RB_AVG_LEN = 130, RB_STATUS = 131, RB_FRAME_COUNT = 134, RB_INST_ID = 136;
static const uint32_t SR_THRESH_T = 137, SR_FCAP = 138, SR_SOFT_RESET = 139, SR_WIN_HALF = 140;

struct Stat { size_t samps=0, ovf=0, tmo=0, zsent=0, zdrop=0; };

// v3 image: FOUR dedicated DDC blocks, one per antenna, each stock 2-chain
// but only chain 0 used.  A noc_shell presents ONE crossbar port regardless
// of NUM_CHAINS (noc_shell.v:33-35), so sharing a block between antennas
// puts 2 x 800 MB/s into a 1,500 MB/s port.  One block per antenna fixes it.
struct AntMap { const char* radio; size_t rport; const char* ddc;
                const char* dboard; const char* frontend; };
static const AntMap ANT[4] = {
    { "0/Radio_0", 0, "0/DDC_0", "A", "0" },   // antenna 0
    { "0/Radio_0", 1, "0/DDC_1", "A", "1" },   // antenna 1 -- needs a 2-channel dboard
    { "0/Radio_1", 0, "0/DDC_2", "B", "0" },   // antenna 2
    { "0/Radio_1", 1, "0/DDC_3", "B", "1" },   // antenna 3 -- needs a 2-channel dboard
};
static const int NANT = 4, NINST = 4;

// Reject a bad command line BEFORE opening the device, and say why.
// Three real crashes motivated this:
//   --ant 1,3          -> LookupError deep inside set_rx_antenna
//   --inst 1,2,3,4 with 2 ants -> "Radio_1 output port 0 is already connected"
//                                 (a silent fallback reused an antenna)
//   --inst 3,4         -> LookupError after a ZMQ socket was already bound
static bool check_list(const std::vector<int>& v, int lo, int hi,
                       const char* plural, const char* singular, const char* flag)
{
    if (v.empty()) { std::printf("  %s: no %s given\n", flag, plural); return false; }
    for (size_t i = 0; i < v.size(); ++i) {
        if (v[i] < lo || v[i] > hi) {
            std::printf("  %s %d is out of range -- valid %s are %d..%d\n",
                        flag, v[i], plural, lo, hi);
            return false;
        }
        for (size_t j = i+1; j < v.size(); ++j)
            if (v[i] == v[j]) {
                std::printf("  %s lists %d twice -- each %s may be used once\n",
                            flag, v[i], singular);
                return false;
            }
    }
    return true;
}

// ======================================================================= v4.5 (--v4) host
// Threads: one per antenna (owns its rx streamer, its Recon, its data PUB socket and the
// silence pacing), one metadata publisher (owns PUB :5561, fed through MetaQ), one control
// server (owns REP :5560), plus main (per-second report). libzmq sockets are never shared.
// Every control-plane call (registers, DDC, stream commands) holds g_ctl.
struct V4Opt { double lag_ms = 100, max_gap_s = 2.0, thr_db = 9.0; int fcap = 22, win_half = 818,
               meta_port = 5561, ctl_port = 5560; };
static std::mutex g_ctl;
static std::atomic<bool> g_stop{false};
static void on_signal(int s) { g_stop = true; std::signal(s, SIG_DFL); }   // a 2nd Ctrl-C ends it at once
static const double LINK_MAX_SPS = 11.9e6;   // sum of DDC rates over antennas: ~80% of 1 GbE if
                                             // every channel streams (HANDOFF 1 GbE section)

struct MetaQ {
    std::mutex mu; std::condition_variable cv; std::deque<std::string> q; uint64_t dropped = 0;
    void push(const std::string& s) {
        { std::lock_guard<std::mutex> l(mu); if (q.size() >= 20000) { ++dropped; return; } q.push_back(s); }
        cv.notify_one();
    }
};

struct V4Ant {
    int ant = 0;
    uhd::rx_streamer::sptr rx;
    uhd::rfnoc::block_ctrl_base::sptr chan;
    uhd::rfnoc::ddc_block_ctrl::sptr ddc;
    void* zs = nullptr;                        // data PUB, used only by this antenna's thread
    std::mutex mu;                             // guards rc (the reporter copies its stats)
    std::unique_ptr<v4::Recon> rc;
    std::atomic<bool> running{false}, rate_changed{false}, fault{false};
    std::atomic<double> rate{0}, thr_db{9.0};
    uint64_t rb141_start = 0;                  // RB 141 is sticky until ce_rst: judge the change
    double lo = 0;                             // achieved RX LO (published: the GUI's frequency axis)
    int port = 0;                              // its data PUB port (published: the GUI checks the mapping)
    int mapping = 0;                           // 0 unknown, 1/2 decided, 3 ambiguous (retry)
    std::atomic<uint64_t> uhd_ovf{0}, uhd_err{0}, ambiguous{0}, out_frames{0}, zsent{0}, zdrop{0};
    std::mutex rq_mu; std::condition_variable rq_cv;   // control request: 1 start, 2 stop, 3 reset
    int rq = 0; uint64_t rq_seq = 0, done_seq = 0; std::string rq_res;
};

static uint64_t reg_rd(V4Ant& A, uint32_t a) { std::lock_guard<std::mutex> l(g_ctl); return A.chan->user_reg_read64(a); }
static void     reg_wr(V4Ant& A, uint32_t a, uint32_t v) { std::lock_guard<std::mutex> l(g_ctl); A.chan->sr_write(a, v); }

static void v4_ant_body(V4Ant& A, MetaQ& meta, std::atomic<bool>& run);
static void v4_ant_thread(V4Ant& A, MetaQ& meta, std::atomic<bool>& run)
{
    // a UHD exception (e.g. a control-path timeout on a link flap) must not leave the radio
    // streaming and the process without a SUMMARY: stop this antenna, report, let the rest run
    try { v4_ant_body(A, meta, run); }
    catch (const std::exception& e) {
        A.fault = true;
        std::printf("  [ant%d] *** FAULT, antenna stopped: %s\n", A.ant, e.what());
        meta.push("E " + std::to_string(A.ant) + " FAULT " + e.what());
        try { uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); c.stream_now = true;
              std::lock_guard<std::mutex> l(g_ctl); A.rx->issue_stream_cmd(c); } catch (...) {}
        A.running = false;
        std::lock_guard<std::mutex> l(A.rq_mu); A.rq_res = "ERR antenna thread stopped after a fault";
        A.done_seq = A.rq_seq; A.rq_cv.notify_all();
    }
}

static void v4_ant_body(V4Ant& A, MetaQ& meta, std::atomic<bool>& run)
{
    using clk = std::chrono::steady_clock;
    const size_t MSG_FLOATS = 182 * 32;          // ~2,912 records per ZMQ message, like v3
    std::vector<std::complex<int16_t>> buf(std::max<size_t>(A.rx->get_max_num_samps(), 1024));
    std::vector<uint32_t> w, fr; w.reserve(buf.size()); fr.reserve(16 * 4096);
    std::vector<float> fb; fb.reserve(MSG_FLOATS * 4);
    clk::time_point t_old = clk::now(), t_tick = clk::now();
    uhd::rx_metadata_t md;
    char line[256];

    auto send = [&](size_t nfl) {
        if (zmq_send(A.zs, fb.data(), nfl * sizeof(float), ZMQ_DONTWAIT) < 0) ++A.zdrop; else ++A.zsent;
        fb.erase(fb.begin(), fb.begin() + long(nfl));
        t_old = clk::now();
    };
    auto emit = [&](bool force) {                // rebuilt frames -> fc32 -> ZMQ, whole frames only
        if (!fr.empty()) {
            if (fb.empty()) t_old = clk::now();
            const size_t b = fb.size(); fb.resize(b + fr.size() * 2);
            const int mp = (A.mapping == 1 || A.mapping == 2) ? A.mapping : 1;
            for (size_t i = 0; i < fr.size(); ++i) {
                int16_t re, im; v4::sample(fr[i], mp, re, im);
                fb[b + 2 * i] = re / 32768.f; fb[b + 2 * i + 1] = im / 32768.f;
            }
            A.out_frames += fr.size() / 16; fr.clear();
        }
        while (fb.size() >= MSG_FLOATS) send(MSG_FLOATS);
        if (!fb.empty() && (force || clk::now() - t_old >= std::chrono::milliseconds(10))) send(fb.size());
    };
    auto stream_cmd = [&](bool start) {
        uhd::stream_cmd_t c(start ? uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS
                                  : uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS);
        c.stream_now = true;
        std::lock_guard<std::mutex> l(g_ctl); A.rx->issue_stream_cmd(c);
    };
    auto packet = [&](size_t n) {
        if (A.mapping == 0 || A.mapping == 3) {  // which half of each sc16 pair is bits [31:16]
            const int m = n >= 3 ? v4::detect_mapping(uint16_t(buf[0].real()), uint16_t(buf[0].imag()),
                                                      uint16_t(buf[2].real()), uint16_t(buf[2].imag()), A.ant) : 0;
            if (m == 1 || m == 2) {
                A.mapping = m;
                std::snprintf(line, sizeof line, "E %d mapping %d", A.ant, m); meta.push(line);
                std::printf("  [ant%d] word mapping: real() = bits %s (A5 marker, ant, mode/ver checked)\n",
                            A.ant, m == 1 ? "[31:16]" : "[15:0]");
            } else if (m == 3) { A.mapping = 3; ++A.ambiguous; return; }   // decide on a later packet
        }
        const int mp = (A.mapping == 1 || A.mapping == 2) ? A.mapping : 1;
        w.resize(n);
        for (size_t i = 0; i < n; ++i) w[i] = v4::word(uint16_t(buf[i].real()), uint16_t(buf[i].imag()), mp);
        bool ok;
        { std::lock_guard<std::mutex> l(A.mu); ok = A.rc->packet(w.data(), n, fr); }
        if (n >= 3) {
            const int k = v4::popc16(w[0] & 0xFFFFu);
            std::snprintf(line, sizeof line, "P %d %u %u %02x %u %zu %04x %s", A.ant, w[2] >> 24,
                          (w[2] >> 16) & 255u, (w[2] >> 8) & 255u, w[1], k ? (n - 3) / size_t(k) : size_t(0),
                          w[0] & 0xFFFFu, ok ? "ok" : "REJECTED");
            meta.push(line);
        }
        emit(false);
    };
    auto tick = [&](bool flush) {                // silence pacing from RB 134 FRAME_COUNT
        const uint32_t fc = uint32_t(reg_rd(A, RB_FRAME_COUNT));
        { std::lock_guard<std::mutex> l(A.mu); if (flush) A.rc->flush_to(fc, fr); else A.rc->tick(fc, fr); }
        t_tick = clk::now(); emit(flush);
    };
    // UHD may hand data back together with an OVERFLOW (sequence error): keep it, count the event
    auto take = [&](size_t n) -> bool {           // false = a timeout (nothing waiting)
        if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_TIMEOUT) return false;
        if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_OVERFLOW) ++A.uhd_ovf;
        else if (md.error_code != uhd::rx_metadata_t::ERROR_CODE_NONE) { ++A.uhd_err; return true; }
        if (n) packet(n);
        return true;
    };
    auto drain = [&]() {                          // take every packet still in flight, bounded
        const auto dl = clk::now() + std::chrono::seconds(2);
        int idle = 0;
        while (idle < 3 && clk::now() < dl) {
            const size_t n = A.rx->recv(&buf.front(), buf.size(), md, 0.1, true);
            if (take(n)) idle = 0; else ++idle;
        }
        if (idle < 3) std::printf("  [ant%d] drain stopped after 2 s with packets still arriving\n", A.ant);
    };
    auto do_stop = [&]() -> std::string {
        if (!A.running) return "OK already stopped";
        stream_cmd(false); drain();
        tick(true);                                // nothing in flight: fill to FRAME_COUNT itself
        A.running = false;
        std::snprintf(line, sizeof line, "E %d stop frames_out %llu", A.ant, (unsigned long long)A.out_frames.load());
        meta.push(line);
        return "OK stopped";
    };
    auto do_reset = [&]() -> std::string {
        if (A.running) return "ERR streaming: stop first (start = stop, drain, reset, start)";
        const uint64_t s0 = reg_rd(A, RB_STATUS);
        reg_wr(A, SR_SOFT_RESET, 1);
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
        const uint64_t s1 = reg_rd(A, RB_STATUS), fc = reg_rd(A, RB_FRAME_COUNT);
        // only the read-back epoch is accepted: leftovers of the previous session are dropped
        { std::lock_guard<std::mutex> l(A.mu); A.rc->restart(int(s1 >> 56)); }
        const unsigned e0 = unsigned(s0 >> 56), e1 = unsigned(s1 >> 56);
        const bool ok = e1 == ((e0 + 1u) & 255u) && fc == 0;
        std::snprintf(line, sizeof line, "reset: epoch %u -> %u, FRAME_COUNT %llu%s", e0, e1,
                      (unsigned long long)fc, ok ? "" : " (UNEXPECTED: want epoch+1 and 0)");
        std::string ev = std::string("E ") + std::to_string(A.ant) + " " + line; meta.push(ev);
        std::printf("  [ant%d] %s\n", A.ant, line);
        return std::string(ok ? "OK " : "WARN ") + line;
    };
    auto do_start = [&]() -> std::string {
        if (A.running) do_stop();
        else { stream_cmd(false); drain(); }       // an aborted earlier run may still be streaming
        const std::string r = do_reset();
        if (r.compare(0, 3, "ERR") == 0) return r;
        stream_cmd(true); A.running = true; t_tick = clk::now();
        std::snprintf(line, sizeof line, "E %d start rate %.0f", A.ant, A.rate.load()); meta.push(line);
        return "OK started (" + r + ")";
    };

    std::printf("  [ant%d] %s\n", A.ant, do_start().c_str());
    while (run) {
        int r = 0; uint64_t taken = 0;
        { std::lock_guard<std::mutex> l(A.rq_mu); r = A.rq; A.rq = 0; taken = A.rq_seq; }
        if (r) {
            const std::string res = (r == 1) ? do_start() : (r == 2) ? do_stop() : do_reset();
            // the sequence of THIS request: a newer one posted meanwhile keeps waiting for its own
            { std::lock_guard<std::mutex> l(A.rq_mu); A.rq_res = res; A.done_seq = taken; }
            A.rq_cv.notify_all();
        }
        if (A.rate_changed.exchange(false)) {      // live bandwidth change (H2): lag stays in ms
            std::lock_guard<std::mutex> l(A.mu); A.rc->set_frame_rate(A.rate.load() / 8.0);
        }
        if (!A.running) { emit(true); std::this_thread::sleep_for(std::chrono::milliseconds(20)); continue; }
        const size_t n = A.rx->recv(&buf.front(), buf.size(), md, 0.02, true);   // ONE packet
        // Pace ONLY when recv timed out = nothing is waiting in UHD/kernel buffers. Ticking while
        // packets flow would let a backlog (thread stalled > lag) be overtaken by zero-fill.
        if (!take(n)) tick(false);
    }
    if (A.running) do_stop();
    emit(true);
}

static std::string v4_exec(std::vector<std::unique_ptr<V4Ant>>& A, const v4::Cmd& c, MetaQ& meta)
{
    using v4::Cmd;
    if (c.t == Cmd::BAD)  return "ERR " + c.err;
    if (c.until_ms) {                            // the sender's deadline (host stalled meanwhile?)
        const long long now = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        if (now > c.until_ms) {
            char e[160]; std::snprintf(e, sizeof e, "ERR expired: read %.1f s after the sender's deadline "
                                       "(host was stalled); ignored", double(now - c.until_ms) / 1000.0);
            return e;
        }
    }
    if (c.t == Cmd::PING) return "OK pong";
    if (c.t == Cmd::STATUS) {
        std::ostringstream os; os << "OK";
        for (auto& a : A) os << " ant" << a->ant << " running=" << a->running.load() << " rate="
                             << a->rate.load() << " thr_db=" << a->thr_db.load() << " frames_out=" << a->out_frames.load() << ";";
        return os.str();
    }
    std::vector<V4Ant*> tg;
    for (auto& a : A) if (c.ant < 0 || a->ant == c.ant) tg.push_back(a.get());
    if (tg.empty()) return "ERR antenna " + std::to_string(c.ant) + " is not streamed by this host (--ant)";
    char b[200];
    if (c.t == Cmd::THR) {
        const uint32_t raw = v4::thr_raw(c.val);
        reg_wr(*tg[0], SR_THRESH_T, raw); tg[0]->thr_db = c.val;
        std::snprintf(b, sizeof b, "thr %d %.2f raw %u", tg[0]->ant, c.val, raw);
        meta.push(std::string("E ") + std::to_string(tg[0]->ant) + " " + b);
        return std::string("OK ") + b;
    }
    if (c.t == Cmd::BW) {
        V4Ant& a = *tg[0]; const double old = a.rate.load(); double got, sum = c.val;
        for (auto& o : A) if (o.get() != &a) sum += o->rate.load();
        if (sum > LINK_MAX_SPS) {
            std::snprintf(b, sizeof b, "ERR bw: all antennas together would be %.2f MS/s > %.1f MS/s "
                          "(1 GbE with every channel active)", sum / 1e6, LINK_MAX_SPS / 1e6);
            return b;
        }
        { std::lock_guard<std::mutex> l(g_ctl);
          a.ddc->set_arg<double>("output_rate", c.val, 0); got = a.ddc->get_arg<double>("output_rate", 0); }
        a.rate = got; a.rate_changed = true;
        std::snprintf(b, sizeof b, "rate %d %.0f %.0f", a.ant, old, got);   // GRC follows: ch_rate = 2*got/16
        meta.push(std::string("E ") + std::to_string(a.ant) + " " + b);
        return std::string("OK ") + b;
    }
    std::string out = "OK"; bool err = false;
    for (V4Ant* a : tg) {                        // start / stop / reset run on the antenna's thread
        if (a->fault) { out += " ant" + std::to_string(a->ant) + ": thread stopped after a fault;"; err = true; continue; }
        std::unique_lock<std::mutex> l(a->rq_mu);
        a->rq = (c.t == Cmd::START) ? 1 : (c.t == Cmd::STOP) ? 2 : 3;
        const uint64_t my = ++a->rq_seq;
        if (!a->rq_cv.wait_for(l, std::chrono::seconds(5), [&] { return a->done_seq >= my; })) {
            // not taken yet -> cancel it, so it cannot run later behind the caller's back
            const bool pending = a->rq != 0; if (pending) a->rq = 0;
            out += " ant" + std::to_string(a->ant) + (pending ? ": timeout, cancelled;" : ": timeout, still running;");
            err = true; continue;
        }
        out += " ant" + std::to_string(a->ant) + ": " + a->rq_res + ";";
        if (a->rq_res.compare(0, 3, "ERR") == 0) err = true;
    }
    if (err) out.replace(0, 2, "ERR");
    return out;
}

static int run_v4(uhd::device3::sptr dev, const std::vector<int>& ants, int zbase,
                  std::vector<uhd::rx_streamer::sptr>& rxs, std::vector<void*>& zsock, void* zctx,
                  const std::vector<double>& rate_rb, const std::vector<double>& lo_rb,
                  const V4Opt& o, double secs)
{
    const size_t N = ants.size();
    std::vector<std::unique_ptr<V4Ant>> A;
    for (size_t k = 0; k < N; ++k) {
        A.emplace_back(new V4Ant);
        V4Ant& a = *A.back();
        a.ant = ants[k]; a.rx = rxs[k]; a.zs = zsock[k]; a.rate = rate_rb[k]; a.thr_db = o.thr_db; a.lo = lo_rb[k];
        a.port = zbase + int(k);
        a.chan = dev->get_block_ctrl(uhd::rfnoc::block_id_t("0/pfbchannelizer_" + std::to_string(ants[k])));
        a.ddc  = dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(uhd::rfnoc::block_id_t(ANT[ants[k]].ddc));
        a.rc.reset(new v4::Recon(a.ant, rate_rb[k] / 8.0, o.lag_ms / 1000.0, o.max_gap_s, o.fcap));
        a.rb141_start = a.chan->user_reg_read64(RB_OVERFLOW);
        int z = 0; zmq_setsockopt(a.zs, ZMQ_LINGER, &z, sizeof z);   // a stalled subscriber must not hang the exit
    }
    int lin = 0;
    void* zm = zmq_socket(zctx, ZMQ_PUB);
    int mhwm = 10000; zmq_setsockopt(zm, ZMQ_SNDHWM, &mhwm, sizeof mhwm); zmq_setsockopt(zm, ZMQ_LINGER, &lin, sizeof lin);
    void* zc = zmq_socket(zctx, ZMQ_REP); zmq_setsockopt(zc, ZMQ_LINGER, &lin, sizeof lin);
    const std::string me = "tcp://127.0.0.1:" + std::to_string(o.meta_port), ce = "tcp://127.0.0.1:" + std::to_string(o.ctl_port);
    if (zmq_bind(zm, me.c_str()) != 0) { std::printf("  zmq_bind FAILED %s (metadata)\n", me.c_str()); return 1; }
    if (zmq_bind(zc, ce.c_str()) != 0) { std::printf("  zmq_bind FAILED %s (control)\n",  ce.c_str()); return 1; }
    std::printf("  metadata PUB %s   control REP %s\n", me.c_str(), ce.c_str());

    std::signal(SIGINT, on_signal); std::signal(SIGTERM, on_signal);
    MetaQ meta; std::atomic<bool> run{true}, run_aux{true};
    std::thread tm([&] {                        // metadata publisher, owns zm
        for (;;) {
            std::deque<std::string> batch;
            { std::unique_lock<std::mutex> l(meta.mu);
              meta.cv.wait_for(l, std::chrono::milliseconds(200), [&] { return !meta.q.empty() || !run_aux; });
              if (meta.q.empty() && !run_aux) break;
              batch.swap(meta.q); }
            for (auto& s : batch) zmq_send(zm, s.data(), s.size(), ZMQ_DONTWAIT);
        }
        zmq_close(zm);
    });
    std::thread tc([&] {                        // control server, owns zc
        char b[512];
        while (run_aux) {
            zmq_pollitem_t it{ zc, 0, ZMQ_POLLIN, 0 };
            if (zmq_poll(&it, 1, 200) <= 0) continue;
            const int n = zmq_recv(zc, b, sizeof b - 1, 0);
            if (n < 0) continue;
            b[std::min(n, int(sizeof b - 1))] = 0;
            std::string rep;                    // REP must always answer, even after an exception
            try { rep = v4_exec(A, v4::parse_cmd(b), meta); }
            catch (const std::exception& e) { rep = std::string("ERR exception: ") + e.what(); }
            zmq_send(zc, rep.data(), rep.size(), 0);
        }
        zmq_close(zc);
    });
    std::vector<std::thread> th;
    for (auto& a : A) th.emplace_back([&, p = a.get()] { v4_ant_thread(*p, meta, run); });

    // ---- per-second report (main thread)
    struct Prev { uint64_t frames = 0, fc = 0, pkts = 0; bool have = false; };
    std::vector<Prev> pv(N);
    const auto t0 = std::chrono::steady_clock::now();
    std::printf("\n  live -- expect 16 x rate/8 rec/s per antenna (%.0f at %.0f S/s), zero-filled in silence\n",
                2.0 * rate_rb[0], rate_rb[0]);
    int tick = 0;
    while (!g_stop && (secs <= 0 || std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count() < secs)) {
        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        if (++tick % 5) continue;
        std::printf("  t=%3ds", tick / 5);
        for (size_t k = 0; k < N; ++k) {
            V4Ant& a = *A[k]; v4::Stats s; { std::lock_guard<std::mutex> l(a.mu); s = a.rc->st; }
            uint64_t fc = pv[k].fc, stv = 0, ovf = 0; bool rd_ok = true;
            try { fc = reg_rd(a, RB_FRAME_COUNT); stv = reg_rd(a, RB_STATUS); ovf = reg_rd(a, RB_OVERFLOW); }
            catch (const std::exception& e) {          // still publish the S line, flagged rd_err=1
                rd_ok = false;
                std::printf(" | ant%d register read FAILED: %s", a.ant, e.what());
                meta.push("E " + std::to_string(a.ant) + " ERR register read failed: " + e.what());
            }
            const uint64_t fr = a.out_frames.load();
            const long long dfr = pv[k].have ? (long long)(fr - pv[k].frames) : 0;
            const long long dfc = (rd_ok && pv[k].have && fc >= pv[k].fc) ? (long long)(fc - pv[k].fc) : -1;  // -1: n/a
            const long long dpk = pv[k].have ? (long long)(s.pkts - pv[k].pkts) : 0;
            pv[k] = { fr, fc, s.pkts, true };
            if (rd_ok)
                std::printf(" | ant%d %s %7lld rec/s fc %6lld/s pkt %5lld mask %04llx late %llu err %s ovf %llu/%llu zerr %llu",
                            a.ant, a.fault ? "FAULT" : (a.running ? "run" : "STOP"), 16 * dfr, dfc, dpk,
                            (unsigned long long)(stv & 0xFFFF), (unsigned long long)s.late_frames, s.hard_errors() ? "YES" : "0",
                            (unsigned long long)a.uhd_ovf.load(), (unsigned long long)ovf, (unsigned long long)a.zdrop.load());
            const int ovf_new = rd_ok && ovf && !a.rb141_start;
            char ln[520];
            std::snprintf(ln, sizeof ln, "S %d t=%d running=%d fault=%d rd_err=%d rec_s=%lld fc_s=%lld pkts_s=%lld mask=%04llx "
                          "status=%016llx rb_ovf=%d rb_ovf_at_start=%d late=%llu resync=%llu hard_err=%d uhd_ovf=%llu uhd_err=%llu "
                          "ambiguous=%llu rejected=%llu stale=%llu zsend_err=%llu port=%d rate=%.0f lo=%.0f thr_db=%.2f",
                          a.ant, tick / 5, int(a.running.load()), int(a.fault.load()), int(!rd_ok), 16 * dfr, dfc, dpk,
                          (unsigned long long)(stv & 0xFFFF), (unsigned long long)stv, ovf_new, int(a.rb141_start != 0),
                          (unsigned long long)s.late_frames, (unsigned long long)s.gap_resync, int(s.hard_errors()),
                          (unsigned long long)a.uhd_ovf.load(), (unsigned long long)a.uhd_err.load(),
                          (unsigned long long)a.ambiguous.load(), (unsigned long long)s.rejected, (unsigned long long)s.stale,
                          (unsigned long long)a.zdrop.load(), a.port, a.rate.load(), a.lo, a.thr_db.load());
            meta.push(ln);
        }
        std::printf("\n"); std::fflush(stdout);
    }
    run = false;
    for (auto& t : th) t.join();
    run_aux = false; tc.join(); tm.join();

    std::printf("\n=== SUMMARY (v4) ===\n");
    bool all_ok = true;
    for (auto& ap : A) {
        V4Ant& a = *ap; const v4::Stats& s = a.rc->st;
        uint64_t ovf = 0; bool rd = true; try { ovf = reg_rd(a, RB_OVERFLOW); } catch (...) { rd = false; }
        const bool ovf_new = rd && ovf && !a.rb141_start;          // sticky: only a 0 -> 1 change is this run's
        if (a.rb141_start)
            std::printf("  ant %d: RB_OVERFLOW was already 1 at start (sticky until ce_rst / power cycle):\n"
                        "         this run cannot see new FIFO / gate faults through it\n", a.ant);
        const bool ok = !s.hard_errors() && !a.uhd_ovf && !a.uhd_err && !ovf_new && rd && !a.ambiguous && !a.fault;
        all_ok = all_ok && ok;
        std::printf("  ant %d: packets %llu (rejected %llu), frames out %llu (data %llu, zero %llu), zmq %llu sent / %llu send errors"
                    " (a slow subscriber loses messages silently at the PUB HWM: not counted)\n"
                    "         hdr %llu len %llu seq %llu w1 %llu gap %llu short %llu/%llu late %llu resync %llu epoch %llu fcback %llu"
                    "  flags cap %llu order %llu drop %llu DISCARD %llu  uhd ovf %llu err %llu  RB_OVERFLOW %llu%s  -> %s\n",
            a.ant, (unsigned long long)s.pkts, (unsigned long long)s.rejected, (unsigned long long)a.out_frames.load(),
            (unsigned long long)s.data_frames, (unsigned long long)s.zero_frames, (unsigned long long)a.zsent.load(),
            (unsigned long long)a.zdrop.load(), (unsigned long long)s.hdr_err, (unsigned long long)s.len_err,
            (unsigned long long)s.seq_err, (unsigned long long)s.w1_err, (unsigned long long)s.unflagged_gap,
            (unsigned long long)s.short_pkts, (unsigned long long)s.unflagged_short, (unsigned long long)s.late_frames,
            (unsigned long long)s.gap_resync, (unsigned long long)s.epoch_change, (unsigned long long)s.fc_backwards,
            (unsigned long long)s.flag_cap, (unsigned long long)s.flag_order, (unsigned long long)s.flag_drop,
            (unsigned long long)s.flag_disc, (unsigned long long)a.uhd_ovf.load(), (unsigned long long)a.uhd_err.load(),
            (unsigned long long)ovf, a.fault ? "  THREAD FAULT" : (rd ? "" : "  (read failed)"), ok ? "PASS" : "FAIL");
        if (s.stale) std::printf("         stale packets of an earlier session dropped after Start: %llu\n",
                                 (unsigned long long)s.stale);
    }
    if (meta.dropped) std::printf("  metadata lines dropped (queue full): %llu\n", (unsigned long long)meta.dropped);
    std::printf("  V4 VERDICT: %s\n", all_ok ? "PASS" : "FAIL");
    for (size_t k = 0; k < N; ++k) if (zsock[k]) zmq_close(zsock[k]);
    zmq_ctx_destroy(zctx);
    return all_ok ? 0 : 1;
}

static int run_main(int argc, char** argv)
{
    std::vector<int> insts{0,1};
    std::vector<int> ants {0,2};   // 2942 has RF only on Radio_0:0 and Radio_1:0
    double freq=446.10625e6, rate=200e3, gain=30.0, secs=30.0;
    int zbase=5555;
    std::string devargs;          // e.g. num_recv_frames=1024
    std::string sargs;            // STREAM args -- where the FC window is sized
    bool bypass=false;            // stream DDC_0 chain k straight to the host
    bool v4=false, inst_given=false;   // --v4: the v4.5 activity-gated image
    std::string v4opt;                 // a v4-only option seen (refused without --v4)
    V4Opt vo;
    for (int i=1;i<argc;++i){ std::string a=argv[i];
        auto nx=[&]{ if (i+1>=argc) { std::printf("  %s needs a value\n", a.c_str()); std::exit(2); } return std::string(argv[++i]); };
        if      (a=="--inst"){ inst_given=true; insts.clear(); std::string s=nx(),c; for(char ch:s){ if(ch==','){insts.push_back(std::stoi(c));c.clear();} else c+=ch;} if(!c.empty())insts.push_back(std::stoi(c)); }
        else if (a=="--v4")        v4=true;
        else if (a=="--thresh-db") { v4opt=a; vo.thr_db=std::stod(nx()); }
        else if (a=="--fcap")      { v4opt=a; vo.fcap=std::stoi(nx()); }
        else if (a=="--win-half")  { v4opt=a; vo.win_half=std::stoi(nx()); }
        else if (a=="--lag-ms")    { v4opt=a; vo.lag_ms=std::stod(nx()); }
        else if (a=="--max-gap-s") { v4opt=a; vo.max_gap_s=std::stod(nx()); }
        else if (a=="--meta-port") { v4opt=a; vo.meta_port=std::stoi(nx()); }
        else if (a=="--ctl-port")  { v4opt=a; vo.ctl_port=std::stoi(nx()); }
        else if (a=="--ant"){ ants.clear(); std::string t=nx(),c; for(char ch:t){ if(ch==','){ants.push_back(std::stoi(c));c.clear();} else c+=ch;} if(!c.empty())ants.push_back(std::stoi(c)); }
        else if (a=="--freq") freq=std::stod(nx());
        else if (a=="--rate") rate=std::stod(nx());
        else if (a=="--gain") gain=std::stod(nx());
        else if (a=="--secs") secs=std::stod(nx());
        else if (a=="--zmq-base") zbase=std::stoi(nx());
        else if (a=="--devargs") devargs=nx();
        else if (a=="--sargs")   sargs=nx();
        else if (a=="--bypass")  bypass=true;
    }
    // ---------------- ARGUMENT VALIDATION (no hardware touched yet) -------
    if (!v4 && !v4opt.empty()) {
        std::printf("  %s applies only to the v4.5 gated image: add --v4\n", v4opt.c_str());
        return 2;
    }
    if (v4) {
        // inst = ant always: the gate stamps INST_ID into every packet as the antenna id
        if (!inst_given) insts = ants;
        else if (insts != ants) {
            std::printf("  --v4: channelizer instance must equal the antenna (inst = ant always);\n"
                        "  drop --inst, or give the same list as --ant.\n");
            return 2;
        }
        auto bad = [](const char* what) { std::printf("  --v4: %s\n", what); return 2; };
        if (bypass) return bad("--bypass streams the DDC, not the gated channelizer; use one or the other");
        if (vo.thr_db < v4::THR_DB_MIN || vo.thr_db > v4::THR_DB_MAX) return bad("--thresh-db must be 6..24 dB");
        if (vo.fcap < 1 || vo.fcap > 22) return bad("--fcap must be 1..22 (SR 138 is 5 bits: 32 would read as 0)");
        if (vo.win_half < 1 || vo.win_half > 4095) return bad("--win-half must be 1..4095 ticks (818 = 1.0 s)");
        if (vo.lag_ms < 20 || vo.lag_ms > 2000) return bad("--lag-ms must be 20..2000");
        if (vo.max_gap_s < 0.5 || vo.max_gap_s > 60) return bad("--max-gap-s must be 0.5..60");
        if (rate < v4::BW_MIN || rate > v4::BW_MAX) return bad("--rate must be 100e3..5e6 S/s");
        if (rate * double(ants.size()) > LINK_MAX_SPS)
            return bad("--rate x antennas exceeds 11.9 MS/s (1 GbE with every channel active)");
        const int ports[3] = { vo.meta_port, vo.ctl_port, zbase };
        for (int p : ports) if (p < 1024 || p > 65535) return bad("ports must be 1024..65535");
        if (vo.meta_port == vo.ctl_port ||
            (vo.meta_port >= zbase && vo.meta_port < zbase + int(ants.size())) ||
            (vo.ctl_port  >= zbase && vo.ctl_port  < zbase + int(ants.size())))
            return bad("--meta-port, --ctl-port and the data ports (--zmq-base + k) must all differ");
        if (!check_list(ants, 0, NANT-1, "antennas", "antenna", "--ant")) return 2;  // before the copy in --inst
    }
    if (!check_list(insts, 0, NINST-1, "channelizer instances", "channelizer instance", "--inst")) return 2;
    if (!check_list(ants,  0, NANT-1,  "antennas", "antenna", "--ant"))  return 2;
    if (ants.size() != insts.size()) {
        std::printf("  --ant lists %zu antenna(s) but --inst lists %zu instance(s).\n",
                    ants.size(), insts.size());
        std::printf("  They must match one-to-one: every stream needs its OWN antenna,\n"
                    "  its OWN DDC block and its OWN channelizer. Re-using an antenna\n"
                    "  fails at graph->connect with \"output port 0 is already connected\".\n");
        return 2;
    }

    const size_t N = insts.size();
    std::printf("\n=== rx_channelize_multi: %zu instance(s)%s ===\n", N, v4 ? ", v4.5 gated image (--v4)" : "");
    std::vector<double> rate_rb(N, rate), lo_rb(N, freq);

    std::string addr = "type=x300,addr=192.168.10.2";
    if (!devargs.empty()) addr += "," + devargs;
    std::printf("  device args: %s\n", addr.c_str());
    auto dev = uhd::device3::make(uhd::device_addr_t(addr));
    // one DDC block controller per stream -- fetched inside the loop below

    // ---------------- HARDWARE VALIDATION --------------------------------
    // Ask the property tree which RX frontends are actually fitted. An SBX is
    // one RX per daughterboard, so antennas 1 and 3 do not exist on a 2942;
    // a 2-channel daughterboard (TwinRX class) makes all four real. Checking
    // the tree means this works on either board with no code change.
    {
        auto tree = dev->get_tree();
        bool bad = false;
        for (size_t k = 0; k < N; ++k) {
            const AntMap& m = ANT[ants[k]];
            const std::string fe = std::string("/mboards/0/dboards/") + m.dboard
                                 + "/rx_frontends/" + m.frontend;
            if (!tree->exists(fe)) {
                std::printf("  antenna %d does not exist on this board.\n", ants[k]);
                std::printf("    it would be %s:%zu = daughterboard %s, RX frontend %s,\n",
                            m.radio, m.rport, m.dboard, m.frontend);
                std::printf("    but %s is not in the property tree.\n", fe.c_str());
                bad = true;
            }
        }
        if (bad) {
            std::printf("\n  RX frontends this board actually has:\n");
            for (int i = 0; i < NANT; ++i) {
                const AntMap& m = ANT[i];
                const std::string fe = std::string("/mboards/0/dboards/") + m.dboard
                                     + "/rx_frontends/" + m.frontend;
                std::printf("    --ant %d  %s:%zu  dboard %s fe %s   %s\n",
                            i, m.radio, m.rport, m.dboard, m.frontend,
                            tree->exists(fe) ? "PRESENT" : "absent");
            }
            std::printf("\n  An SBX v5 is ONE RX per daughterboard, so a 2942 fitted with\n"
                        "  two of them has antennas 0 and 2 only. Four antennas needs a\n"
                        "  2-channel daughterboard on each slot.\n\n");
            return 3;
        }
    }
    auto graph = dev->create_graph("rx_multi");

    std::vector<uhd::rx_streamer::sptr> rxs(N);
    std::vector<void*> zsock(N,nullptr);
    void* zctx = zmq_ctx_new();

    // ---- PASS 1: configure every chain and wire the ENTIRE graph. --------
    for (size_t k=0;k<N;++k) {
        const int a = ants[k];   // sizes were checked to match above
        const uhd::rfnoc::block_id_t RADIO(ANT[a].radio);
        const uhd::rfnoc::block_id_t DDCB (ANT[a].ddc);
        const size_t RPORT = ANT[a].rport;
        const uhd::rfnoc::block_id_t CHAN ("0/pfbchannelizer_"+std::to_string(insts[k]));
        auto ddc = dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(DDCB);

        if (bypass) {
            std::printf("  [%zu] BYPASS -- %s:%zu -> %s ch0 -> host (no channelizer)\n",
                        k, RADIO.to_string().c_str(), RPORT, DDCB.to_string().c_str());
        } else {
        auto chan = dev->get_block_ctrl(CHAN);
        uint64_t taps=chan->user_reg_read64(RB_NUM_TAPS), fmax=chan->user_reg_read64(RB_FFT_MAX);
        std::printf("  [%zu] %s  NUM_TAPS=%llu FFT_MAX=%llu %s\n", k, CHAN.to_string().c_str(),
            (unsigned long long)taps,(unsigned long long)fmax,
            (taps==512&&fmax==16)?"OK (1:16 gated core)":"*** NOT the 1:16 core ***");
        // RB 136: unmapped on the v3 image (0BADC0DE...), INST_ID 0..3 on the v4.5 image
        const uint64_t iid = chan->user_reg_read64(RB_INST_ID);
        if (!v4 && iid <= 3) {
            std::printf("  *** %s reports INST_ID %llu: this is the v4.5 GATED image. The v3 path would\n"
                        "      publish packet headers as samples. Run with --v4.\n",
                        CHAN.to_string().c_str(), (unsigned long long)iid);
            return 2;
        }
        if (v4) {
            const uint64_t avg = chan->user_reg_read64(RB_AVG_LEN), ovf = chan->user_reg_read64(RB_OVERFLOW);
            if (iid != uint64_t(a) || taps != 512 || fmax != 16) {
                std::printf("  *** --v4 needs the v4.5 image with INST_ID == antenna: %s INST_ID %llx, want %d%s\n",
                            CHAN.to_string().c_str(), (unsigned long long)iid, a,
                            iid > 3 ? " (0BADC0DE = v3 image: run without --v4)" : "");
                return 2;
            }
            chan->sr_write(SR_THRESH_T, v4::thr_raw(vo.thr_db));    // explicit every run: setting
            chan->sr_write(SR_FCAP, uint32_t(vo.fcap));              // registers survive a soft reset
            chan->sr_write(SR_WIN_HALF, uint32_t(vo.win_half));      // and earlier sessions
            const uint64_t s = chan->user_reg_read64(RB_STATUS);
            std::printf("       INST_ID %llu OK, avg_len %llu, RB_OVERFLOW %llu%s\n"
                        "       SR 137 THRESH_T <- %u (%.2f dB), SR 138 FCAP <- %d, SR 140 WIN_HALF <- %d ticks\n"
                        "       STATUS epoch %llu seq %llu flags %02llx det_mask %04llx\n",
                        (unsigned long long)iid, (unsigned long long)avg, (unsigned long long)ovf,
                        ovf ? "  (sticky since the last ce_rst: earlier fault; deltas are what count)" : "",
                        v4::thr_raw(vo.thr_db), vo.thr_db, vo.fcap, vo.win_half,
                        (unsigned long long)(s >> 56), (unsigned long long)((s >> 48) & 255),
                        (unsigned long long)((s >> 40) & 255), (unsigned long long)(s & 0xFFFF));
        }
        }

        auto radio = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(RADIO);
        radio->set_rate(MASTER_CLOCK);
        radio->set_rx_antenna("RX2", RPORT);
        double af=radio->set_rx_frequency(freq,RPORT), ag=radio->set_rx_gain(gain,RPORT);
        ddc->set_arg<double>("input_rate", MASTER_CLOCK, 0);   // chain 0 of ITS OWN block
        ddc->set_arg<double>("output_rate", rate, 0);
        ddc->set_arg<double>("freq", 0.0, 0);
        // Read the rate BACK.  Setting output_rate on chain k and never
        // verifying it is why "chain 1 silently stayed at 200 MS/s" could
        // never be ruled out.  decim must read 1000 for --rate 200e3.
        const double rb_in  = ddc->get_arg<double>("input_rate",  0);
        const double rb_out = ddc->get_arg<double>("output_rate", 0);
        rate_rb[k] = rb_out; lo_rb[k] = af;
        std::printf("       ant%d  %s:%zu  LO %.6f MHz gain %.1f -> %s ch0 (DEDICATED port)\n"
                    "            ddc: in %.3f MS/s -> out %.6f MS/s  decim %.0f%s\n"
                    "            -> %s\n",
                    a, RADIO.to_string().c_str(), RPORT, af/1e6, ag, DDCB.to_string().c_str(),
                    rb_in/1e6, rb_out/1e6,
                    (rb_out>0.0) ? rb_in/rb_out : 0.0,
                    (std::fabs(rb_out-rate)>1.0) ? "   *** RATE DID NOT TAKE ***" : "",
                    CHAN.to_string().c_str());

        graph->connect(RADIO, RPORT, DDCB, 0);
        if (!bypass) graph->connect(DDCB, 0, CHAN, 0);

        std::string ep = "tcp://127.0.0.1:"+std::to_string(zbase+int(k));
        zsock[k]=zmq_socket(zctx, ZMQ_PUB);
        int hwm=32; zmq_setsockopt(zsock[k], ZMQ_SNDHWM, &hwm, sizeof(hwm));
        if (zmq_bind(zsock[k], ep.c_str())!=0) { std::printf("  zmq_bind FAILED %s\n", ep.c_str()); return 1; }
        std::printf("       zmq PUB %s\n", ep.c_str());
    }

    // ---- PASS 2: streamers LAST, only once the graph is complete. --------
    // get_rx_stream() calls set_rx_streamer(true) on the tail block, and
    // node_ctrl_base::set_rx_streamer() walks every upstream node
    // recursively.  Creating streamers inside the build loop means k=1's
    // walk re-enters an upstream radio that
    // k=0's already-live streamer depends on.  rx_channelize.cpp (proven,
    // 0 overflows over 45.5 M records) wires the whole graph first.
    for (size_t k=0;k<N;++k) {
        uhd::stream_args_t sa("sc16","sc16");
        const int a2 = ants[k];
        sa.args["block_id"]  = bypass ? std::string(ANT[a2].ddc)
                                      : "0/pfbchannelizer_"+std::to_string(insts[k]);
        sa.args["block_port"] = std::string("0");
        // TRANSPORT HINTS BELONG HERE, NOT IN THE DEVICE ADDRESS.  UHD 3.15
        // sizes the RX flow-control window from the transport's receive
        // buffer, and the hints that size it come from stream_args.args --
        // a different dictionary from the device_addr.  Passing them as
        // device args (as --devargs does) is invisible to that calculation.
        if (!sargs.empty()) {
            std::string kv, s = sargs + ",";
            for (char c : s) {
                if (c != ',') { kv += c; continue; }
                size_t e = kv.find('=');
                if (e != std::string::npos)
                    sa.args[kv.substr(0,e)] = kv.substr(e+1);
                kv.clear();
            }
        }
        if (k==0 && !sargs.empty()) {
            std::printf("  stream args:");
            for (const auto& key : sa.args.keys())
                if (key!="block_id" && key!="block_port")
                    std::printf(" %s=%s", key.c_str(), sa.args[key].c_str());
            std::printf("\n");
        }
        rxs[k]=dev->get_rx_stream(sa);
    }

    if (v4) return run_v4(dev, ants, zbase, rxs, zsock, zctx, rate_rb, lo_rb, vo, secs);

    std::vector<Stat> st(N);
    std::atomic<bool> run{true};
    std::vector<std::thread> th;
    for (size_t k=0;k<N;++k) th.emplace_back([&,k]{
        uhd::stream_cmd_t cmd(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS);
        cmd.stream_now=true;
        try { rxs[k]->issue_stream_cmd(cmd); } catch(...){}
        std::vector<std::complex<int16_t>> buf(rxs[k]->get_max_num_samps()*8);
        std::vector<float> fbuf;
        uhd::rx_metadata_t md;
        while (run) {
            size_t n = rxs[k]->recv(&buf.front(), buf.size(), md, 1.0);
            if (md.error_code==uhd::rx_metadata_t::ERROR_CODE_OVERFLOW){ st[k].ovf++; st[k].samps+=n; continue; }
            if (md.error_code==uhd::rx_metadata_t::ERROR_CODE_TIMEOUT){ st[k].tmo++; continue; }
            if (!n) continue;
            st[k].samps+=n;
            size_t whole = (n/16)*16;                 // keep whole 16-ch frames
            if (whole && zsock[k]) {
                fbuf.resize(whole*2);
                for (size_t i=0;i<whole;++i){ fbuf[2*i]=buf[i].real()/32768.f; fbuf[2*i+1]=buf[i].imag()/32768.f; }
                if (zmq_send(zsock[k], fbuf.data(), fbuf.size()*sizeof(float), ZMQ_DONTWAIT)<0) st[k].zdrop++;
                else st[k].zsent++;
            }
        }
        uhd::stream_cmd_t stop(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS);
        try { rxs[k]->issue_stream_cmd(stop); } catch(...){}
    });

    const auto t0=std::chrono::steady_clock::now();
    std::vector<size_t> prev(N,0), prev_ovf(N,0);
    int tick=0;
    std::printf("\n  live rate -- expect %.0f rec/s per instance (%s)\n",
                bypass ? rate : 2.0*rate,
                bypass ? "DDC output rate, no channelizer"
                       : "2 x input rate, M/2 oversampled");
    while (secs<=0 || std::chrono::duration<double>(std::chrono::steady_clock::now()-t0).count()<secs) {
        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        if (++tick % 5) continue;                       // report once per second
        std::printf("  t=%3ds ", tick/5);
        for (size_t k=0;k<N;++k) {
            std::printf("| inst%d %8zu rec/s  ovf %6zu ", insts[k],
                        st[k].samps-prev[k], st[k].ovf-prev_ovf[k]);
            prev[k]=st[k].samps; prev_ovf[k]=st[k].ovf;
        }
        std::printf("\n"); std::fflush(stdout);
    }
    run=false;
    for (auto& t:th) t.join();

    std::printf("\n=== SUMMARY ===\n");
    for (size_t k=0;k<N;++k) {
        auto chan=dev->get_block_ctrl(uhd::rfnoc::block_id_t("0/pfbchannelizer_"+std::to_string(insts[k])));
        uint64_t ovf_sticky=0;
        if (!bypass) try{ ovf_sticky=chan->user_reg_read64(RB_OVERFLOW);}catch(...){}
        std::printf("  inst %d: %zu records, %zu overflow, %zu timeout, zmq %zu sent / %zu dropped,"
                    " RB_OVERFLOW=%llu %s\n",
            insts[k], st[k].samps, st[k].ovf, st[k].tmo, st[k].zsent, st[k].zdrop,
            (unsigned long long)ovf_sticky, ovf_sticky?"*** FIFO OVERFLOWED ***":"");
    }
    for (size_t k=0;k<N;++k) if (zsock[k]) zmq_close(zsock[k]);
    zmq_ctx_destroy(zctx);
    return 0;
}

// An exception anywhere in setup (device not found, compat mismatch, a control-path timeout)
// used to abort with exit 134 and no message; print it. Line-buffered stdout keeps the log
// complete even when it is piped to tee or a file.
int main(int argc, char** argv)
{
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    try { return run_main(argc, argv); }
    catch (const std::exception& e) {
        std::fflush(stdout);
        std::fprintf(stderr, "\n*** ERROR: %s\n", e.what());
        return 1;
    }
}
