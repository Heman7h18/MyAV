// v5_emit.hpp -- the v5 host's word -> fc32 conversion and ZMQ message cutting (Emitter), pulled out of chain_body so
// the SAME code is used by rx_channelize_v5.cpp, tested (test_v5_host.cpp test_emit, against a copy of the old
// algorithm) and benchmarked (bench_v5_emit.cpp). Pure C++14. Local only, 2026-10-28.
// Why (hardware run 2026-10-28 16:57, 2 chains x 40 MS/s): the old send() erased every message from the FRONT of the
// float buffer, so draining a backlog of B floats cost about B^2 / (2 x message) float moves. A 2 s silence backlog
// (10 M frames, ~1.3 GB of floats) took many minutes, the chain thread never got back to its halt request, and every
// restart timed out. Here: conversion in steps of EMIT_CHUNK_FRAMES frames; whole messages go out from an offset, then
// ONE erase of the remainder (fewer than one message), so the cost is linear in the data.
#pragma once
#include "../../v4_reconstruct.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace v5 {

static const uint64_t EMIT_CHUNK_FRAMES = 32768;   // zero frames per Recon call / frames per conversion step (2 MB words)

// Floats per ZMQ message: whole 16-channel frames (32 floats each).
//  - DDC <= 1 MS/s (<= 125 k frames/s): 182 frames (23 kB), the fixed size until 2026-10-28, unchanged.
//  - above: round(2 ms of frames), clamped to 182..1456 frames; 1456 frames (182 kB, 0.29 ms) from 5.8 MS/s up.
// Why: at 40 MS/s (2 x 640 MB/s) a loopback subscriber got 66 % with 23 kB messages (ZMQ per-message cost) and
// ~100 % with 182 kB in isolation (v5/host/zmq_msgsize_test.cpp, 2026-10-28); with both chains busy ~84-95 %
// (bench_v5_emit part B). PUB drops at its high-water mark are silent: the host cannot count them.
inline size_t msg_floats_for(double frames_per_s) {
    if (frames_per_s <= 125000.0) return 182u * 32u;
    const double f = std::round(frames_per_s * 0.002);
    const size_t fr = f <= 182.0 ? 182u : (f >= 1456.0 ? 1456u : size_t(f));
    return fr * 32u;
}

// Silence-pacing lag when --lag-ms is not given (hardware, 2026-10-28, 50 MS/s x 2 chains, 8-12 forced channel
// openings each, v5/tools/onset_test.py): at a silence -> open transition the first packet makes the host emit the
// whole lag of zero frames before it reads the socket again. Lag 100 ms: 0/8 openings clean (UHD overflows + UDP
// drops); 20 ms: 6/8; 20 ms + recv_frame_size 1472: 12/12. Up to 1 MS/s the lag stays 100 ms (tested on hardware
// since 10-15); above it is 20 ms (a gate packet holds at most 22 frames = 176 us at 1 MS/s, the network < 1 ms).
inline double auto_lag_s(double ddc_rate) { return ddc_rate > 1e6 ? 0.020 : 0.100; }

// Recon's max_gap (a larger gap is skipped and re-based instead of zero-filled) bounded in frames: one packet's gap fill
// appends the whole gap at once, so at 50 MS/s the default 2 s would be 12.5 M frames = 800 MB (review cycle 3 #4).
// 2^21 frames (128 MB of words) = 84 s at 200 kS/s (the 2 s default is unchanged at low rates), 0.34 s at 50 MS/s,
// 0.25 s at 66.67 MS/s; never below 2.5 x the lag (else every first packet after silence would re-base).
static const double MAX_GAP_FRAMES = 2097152.0;
inline double max_gap_for(double max_gap_s, double fps, double lag_s) {
    return std::min(max_gap_s, std::max(MAX_GAP_FRAMES / fps, 2.5 * lag_s));
}

// UHD's receive frame size on 10 GbE when --devargs does not set one (on 1 GbE 1472 is UHD's default already).
// MEASURED (hardware 2026-10-28, 50 MS/s x 2, forced openings): with lag 100 ms, 8000 B -> 0/8 openings loss-free,
// 1472 B -> 10/12; with lag 20 ms, 8000 -> 6/8, 1472 -> 12/12. NOT measured, only the likely reason: UHD 3.15 sizes
// the RX flow-control window from recv_buff_size / recv_frame_size, so a smaller frame size gives a window of more
// (small) packets. The largest packet the gate sends is 352 words x 4 + 8 B CHDR = 1416 B, so 1472 always fits; a
// user value below 1416 is refused.
static const int RECV_FRAME_SIZE = 1472;

// Per-packet "P" metadata lines: at most P_LINES_PER_S per chain per second, the rest counted (S line p_skip=). Any
// open channel at 40 MS/s gives >= 227 k packets/s per chain; no GUI or tool uses P lines (checked 2026-10-28), but
// the _indiv / MON-DF GUIs subscribe to every metadata line and the host's MetaQ (20000) would drop R/C/T/E lines.
static const int P_LINES_PER_S = 50;
class PLimit {
public:
    explicit PLimit(int per_s = P_LINES_PER_S) : per_s_(per_s), left_(per_s) {}
    bool allow(std::chrono::steady_clock::time_point now) {     // the first call opens a full window
        if (!started_ || now - win_ >= std::chrono::seconds(1)) { started_ = true; win_ = now; left_ = per_s_; }
        if (left_ <= 0) return false;
        --left_; return true;
    }
private:
    int per_s_, left_; bool started_ = false; std::chrono::steady_clock::time_point win_{};
};

// Silence pacing / flush in Recon steps of at most EMIT_CHUNK_FRAMES frames. step() does one capped Recon call and
// returns the frames still owed; emit(force) publishes. A pacing pass (flush = false) leaves early when stop() says so
// (a halt request or shutdown): the rest is owed and Recon recomputes it at the next tick. A flush always completes.
template <class Step, class Emit, class Stop>
inline void pace_steps(bool flush, Step&& step, Emit&& emit, Stop&& stop) {
    for (;;) {
        const uint64_t left = step();
        emit(flush && left == 0);
        if (left == 0) return;
        if (!flush && stop()) return;
    }
}

// Appends 2 floats (re, im, scaled by 1/32768) per word. A silent word (0) is skipped: resize() already wrote +0.0f,
// which is exactly what the conversion gives for 0 (0 / 32768.f = +0.0f), so the result is bit-identical.
inline void to_floats(const uint32_t* w, size_t n, int mapping, std::vector<float>& fb) {
    const size_t b = fb.size();
    fb.resize(b + 2 * n);
    float* o = fb.data() + b;
    for (size_t i = 0; i < n; ++i) {
        if (!w[i]) continue;
        int16_t re, im; v4::sample(w[i], mapping, re, im);
        o[2 * i] = re / 32768.f; o[2 * i + 1] = im / 32768.f;
    }
}

// Sends every whole message of msg floats from the front of fb (send(const float*, size_t floats)), then erases them
// in one move. Returns the number of messages sent. What is left (< msg floats) stays in fb.
template <class Send>
inline size_t send_whole(std::vector<float>& fb, size_t msg, Send&& send) {
    size_t off = 0, k = 0;
    while (fb.size() - off >= msg) { send(fb.data() + off, msg); off += msg; ++k; }
    if (off) fb.erase(fb.begin(), fb.begin() + static_cast<std::ptrdiff_t>(off));
    return k;
}

// One chain's output: rebuilt words (16 per frame, whole frames) -> fc32 -> ZMQ messages of whole frames.
class Emitter {
public:
    using clk = std::chrono::steady_clock;
    std::vector<float> fb;                            // converted, not yet sent (whole frames, < one message between calls)

    // fr is consumed (cleared). step(const float* floats, size_t nframes) runs once per conversion step with that
    // step's floats, before any of them is sent (the A-B tap and the frame counters). force: send what is left now;
    // otherwise a partial message goes out once the oldest unsent data is >= 10 ms old (checked at each call).
    template <class Send, class Step>
    void emit(std::vector<uint32_t>& fr, int mapping, size_t msg, bool force, clk::time_point now, Send&& send, Step&& step) {
        const size_t st = size_t(EMIT_CHUNK_FRAMES) * 16u;
        auto snd = [&](const float* p, size_t n) { send(p, n); t_old_ = now; };
        for (size_t at = 0; at < fr.size(); at += st) {
            const size_t nw = std::min(st, fr.size() - at);
            if (fb.empty()) t_old_ = now;
            const size_t b = fb.size();
            to_floats(fr.data() + at, nw, mapping, fb);
            step(static_cast<const float*>(fb.data() + b), nw / 16u);
            send_whole(fb, msg, snd);
        }
        fr.clear();
        if (fr.capacity() > 4 * st) std::vector<uint32_t>().swap(fr);   // a long gap fill must not pin its memory (review S3)
        send_whole(fb, msg, snd);                                        // msg may have shrunk (rate change)
        if (!fb.empty() && (force || now - t_old_ >= std::chrono::milliseconds(10))) { snd(fb.data(), fb.size()); fb.clear(); }
    }

private:
    clk::time_point t_old_{};
};

} // namespace v5
