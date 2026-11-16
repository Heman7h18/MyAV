// bench_v6_stream.cpp -- offline throughput bench of the v6 host receive pipeline (DESIGN 9 step 4): synthetic gate
// packets -> PktRing -> work thread (parse, statistics, per-channel output) with
//   case A: nobody subscribed (the line-rate path),
//   case B: every channel of every lane subscribed, fc32, published over ZMQ XPUB on loopback to a SUB reader,
//   case C: case A + recording every packet to a file in --dir (NVMe),
// for `lanes` lanes at once, each with its own producer + work thread, as the host runs them. The producer stands in
// for the rx thread (it only fills slots; the UHD recv cost is NOT in this bench -- that is measured on hardware).
// Bar per case (cases A and C; B is information): sustained IQ words/s >= 1.2 x what the lanes can ever need:
// min(lanes x 200 M words/s (one lane at 100 MS/s with all 4 channels open, DESIGN 1), one 10 GbE link 294.4 M).
// The producer offers packets as fast as the ring takes them (it is faster than any link), so the work rate measured
// IS the pipeline's capacity.
// Usage: bench_v6_stream <dir for case C, on the disk a recording would use -- NOT /tmp, which is RAM here>
//        [seconds per case]. Case C writes up to ~1.2 GB/s x seconds x lanes and deletes it; the page cache absorbs
//        part of that, so case C shows the host side only, not the disk's sustained rate. Local only, 2026-11-16.
#include "v6_stream.hpp"
#include "v6_plan.hpp"
#include <zmq.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <thread>
#include <unistd.h>
#include <vector>

using clk = std::chrono::steady_clock;
static double secs_since(clk::time_point t) { return std::chrono::duration<double>(clk::now() - t).count(); }

struct Result { double words_s = 0; uint64_t refused = 0, rejected = 0, zmsgs = 0, zbytes_rx = 0; bool rec_ok = true; };

// One lane: producer offers full 4-channel packets (87 frames = 348 IQ words, the k = 4 maximum) for `dur` seconds.
static Result run_case(int lanes, char mode, const std::string& dir, double dur) {
    void* ctx = zmq_ctx_new();
    std::vector<std::unique_ptr<v6::PktRing>> rings;
    std::vector<std::unique_ptr<v6::LaneStats>> st;
    for (int l = 0; l < lanes; ++l) { rings.emplace_back(new v6::PktRing(16)); st.emplace_back(new v6::LaneStats); }
    std::atomic<bool> go{true};
    std::atomic<uint64_t> refused{0}, zmsgs{0}, zrx{0};
    std::vector<void*> pubs;                    // case B: lane l channel c -> port 5800 + 4 l + c
    std::atomic<bool> rec_ok{true};
    if (mode == 'B') for (int i = 0; i < 4 * lanes; ++i) {
        void* s = zmq_socket(ctx, ZMQ_XPUB); int hwm = 64, lin = 0;
        zmq_setsockopt(s, ZMQ_SNDHWM, &hwm, sizeof hwm); zmq_setsockopt(s, ZMQ_LINGER, &lin, sizeof lin);
        zmq_bind(s, ("tcp://127.0.0.1:" + std::to_string(5800 + i)).c_str()); pubs.push_back(s);
    }
    std::thread reader;
    if (mode == 'B') reader = std::thread([&] {      // one SUB per channel, all read by this thread
        std::vector<void*> subs;
        for (int i = 0; i < 4 * lanes; ++i) {
            void* s = zmq_socket(ctx, ZMQ_SUB); int lin = 0, rcv = 1 << 24;
            zmq_setsockopt(s, ZMQ_LINGER, &lin, sizeof lin); zmq_setsockopt(s, ZMQ_RCVBUF, &rcv, sizeof rcv);
            zmq_connect(s, ("tcp://127.0.0.1:" + std::to_string(5800 + i)).c_str()); zmq_setsockopt(s, ZMQ_SUBSCRIBE, "", 0);
            subs.push_back(s);
        }
        std::vector<char> buf(1 << 20);
        while (go) {
            bool any = false;
            for (void* s : subs) { const int n = zmq_recv(s, buf.data(), buf.size(), ZMQ_DONTWAIT); if (n > 0) { zrx += uint64_t(n); any = true; } }
            if (!any) std::this_thread::sleep_for(std::chrono::microseconds(50));
        }
        for (void* s : subs) zmq_close(s);
    });
    if (mode == 'B') std::this_thread::sleep_for(std::chrono::milliseconds(300));   // let the subscriptions arrive
    std::vector<std::thread> th;
    const clk::time_point t0 = clk::now();
    for (int l = 0; l < lanes; ++l) {
        th.emplace_back([&, l] {                 // producer (rx thread stand-in)
            uint32_t seed = 1;
            while (go) {
                v6::Slot* s = rings[size_t(l)]->producer_slot();
                if (!s) { ++refused; std::this_thread::yield(); continue; }
                s->n = 3 + 348; s->flags = 0; s->t_ns = 0;
                s->w[0] = (0xA5u << 24) | (uint32_t(l) << 16); s->w[1] = 0x0D4B82D7u; s->w[2] = 0x00010203u;
                for (uint32_t i = 3; i < s->n; ++i) s->w[i] = (seed += 0x9E3779B1u);
                rings[size_t(l)]->produce();
            }
        });
        th.emplace_back([&, l] {                 // work thread
            v6::LaneOut out(l, 349, v6::Z_FC32, v6::msg_samples_for(80e6), [&](int c, const void* p, size_t len) {
                if (zmq_send(pubs[size_t(4 * l + c)], p, len, ZMQ_DONTWAIT) >= 0) ++zmsgs; });
            out.set_lo_half(0x0D4B82D7u);
            if (mode == 'B') for (int c = 0; c < 4; ++c) out.set_subscribed(c, true);
            v6::RecFile rf;
            if (mode == 'C') {
                v6::RecHeader h{}; std::memcpy(h.magic, "V6PK0001", 8); h.lane = uint32_t(l);
                const std::string p = dir + "/bench_lane" + std::to_string(l) + "_" + std::to_string(::getpid()) + ".v6pk";
                if (!rf.open(p, h)) { rec_ok = false; std::perror(p.c_str()); }
            }
            while (go) {
                const v6::Slot* s = rings[size_t(l)]->consumer_slot();
                if (!s) { std::this_thread::yield(); continue; }
                out.packet(s->w, s->n, s->flags, *st[size_t(l)]);
                if (mode == 'C' && !rf.write(*s)) rec_ok = false;
                rings[size_t(l)]->consume();
            }
            rf.close();
            if (mode == 'C') std::remove((dir + "/bench_lane" + std::to_string(l) + "_" + std::to_string(::getpid()) + ".v6pk").c_str());
        });
    }
    std::this_thread::sleep_for(std::chrono::duration<double>(dur));
    // measure over the run: words actually processed by the work threads
    uint64_t words = 0, rej = 0;
    for (auto& s : st) { words += s->iq_words; for (auto& r : s->rejected) rej += r; }
    const double el = secs_since(t0);
    go = false;
    for (auto& t : th) t.join();
    if (reader.joinable()) reader.join();
    for (void* s : pubs) zmq_close(s);
    zmq_ctx_destroy(ctx);
    Result r; r.words_s = double(words) / el; r.refused = refused; r.rejected = rej; r.zmsgs = zmsgs; r.zbytes_rx = zrx; r.rec_ok = rec_ok;
    return r;
}

int main(int argc, char** argv) {
    const std::string dir = argc > 1 ? argv[1] : ".";
    const double dur = argc > 2 ? std::atof(argv[2]) : 5.0;
    const double link_words = v6::LINK_10G_BPS / 1482.0 * 349.0;        // 294.4 M IQ words/s on one 10 GbE link
    int fails = 0;
    std::printf("bench_v6_stream: one 10 GbE link carries at most %.1f M IQ words/s; one lane at most 200 M/s\n", link_words / 1e6);
    for (int lanes : { 1, 2, 4 }) for (char m : { 'A', 'B', 'C' }) {
        const Result r = run_case(lanes, m, dir, dur);
        const double need = std::min(lanes * 200e6, link_words), bar = 1.2 * need;
        // A ring that refused packets means the work side was SLOWER than the producer: that is the measurement here
        // (the producer is faster than any link), so "refused" is reported, and the bar is on the work rate.
        const bool ok = r.words_s >= bar && r.rejected == 0 && r.rec_ok;
        if (!ok) ++fails;
        std::printf("  %s  lanes %d case %c (%s): %.1f M IQ words/s = %.2f x the need %.1f M/s (bar 1.2 x)%s, rejected %llu%s\n",
                    ok ? "PASS" : (m == 'B' ? "INFO" : "FAIL"), lanes, m,
                    m == 'A' ? "parse + stats, no subscriber" : (m == 'B' ? "every channel fc32 to ZMQ loopback" : "parse + record to disk"),
                    r.words_s / 1e6, r.words_s / need, need / 1e6,
                    m == 'B' ? (", ZMQ msgs " + std::to_string(r.zmsgs) + ", " + std::to_string(r.zbytes_rx >> 20) + " MiB received").c_str() : "",
                    (unsigned long long)r.rejected, r.rec_ok ? "" : ", RECORD WRITE FAILED");
        if (!ok && m == 'B') --fails;            // case B is information: ZMQ fc32 of everything doubles the bytes
    }
    std::printf("BENCH RESULT: %s\n", fails == 0 ? "PASS" : "FAIL");
    return fails == 0 ? 0 : 1;
}
