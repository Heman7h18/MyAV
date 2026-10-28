// coherent.hpp -- the v5 coherent restart: every channelizer chain stops, every core is soft-reset,
// and every radio starts streaming on ONE device-time tick T. Pure C++14 (no UHD, no ZMQ); the
// device is reached through GroupIO, so the sequence is tested offline with a fake device
// (test_v5_host.cpp). Local only (HemP / Avgarde Systems), 2026-10-14.
//
// Why it is coherent (read from source, 2026-10-14):
//  * both radios' 64-bit timekeepers are synchronised by UHD at device open; this host never calls
//    set_time_now (that is per radio and would break it);
//  * a timed stream command starts rx_control_gen3 when vita_time == T (5 ns ticks at 200 MHz);
//  * after the stop, each radio's end-of-burst clears its DDC (axi_rate_change clear_user, enabled at
//    reset: noc_block_ddc.v:267, axi_rate_change.v:100, ddc.v:205), so every DDC restarts from the
//    same state;
//  * SR 139 resets each channelizer core, detector and gate assembly (frame counter 0, epoch + 1)
//    BEFORE T; so gate frame f of every chain is built from the DDC samples 8f .. 8f+7 after T.
// What it does NOT give: the same ce_clk edge (samples reach each channelizer on different cycles;
// the sample index is what is equal), the same RF phase (two SBX LOs are independent), or a detector
// decision before its 256-frame warm-up. The first 64 frames after T still hold the previous look's
// samples in the PFB RAM (a soft reset does not clear it); the warm-up hides them today.
//
// Late start: a stream command that reaches the radio after T is refused by the radio. After the
// last start command the device time is read back through every radio involved (a readback waits for the
// earlier commands on that radio's control path): if it is still before T, every command was queued in
// time. (Two chains on ONE radio's ports 0 and 1 -- the 2945 -- use two control paths: verify on hardware.) Otherwise everything is stopped and the restart is repeated with twice the margin.
// Antenna switch: the PAIR write is a TIMED radio setting at T0, so the SN74LV8153 output changes at
// T0 + pair time (3 + 20 x clks_per_bit radio clocks = 2.0833 ms at 9600 baud, exactly); the host
// confirms both frames left (readback 24) while every stream is still stopped, then starts at
// T >= T0 + pair time + RF switch settle.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

namespace v5 {

static const double TICK_HZ = 200e6;                  // radio_clk = vita time tick (X310)
inline long long ticks(double s) { return (long long)std::llround(s * TICK_HZ); }

struct GroupIO {
    virtual ~GroupIO() {}
    virtual size_t n() const = 0;
    virtual std::string halt_all() = 0;                 // stop + drain + flush every chain; "" = ok
    virtual int soft_reset(size_t i) = 0;               // SR 139; returns the new epoch (RB 131), < 0 = failed
    virtual double dev_now() = 0;                       // device time, seconds
    // device time read through EVERY radio that got a command (a readback waits for the earlier
    // commands on that radio's control path): the late check needs the latest of them
    virtual double dev_now_all() { return dev_now(); }
    virtual double host_now() = 0;                      // host monotonic seconds
    virtual double tune(size_t i, double hz) = 0;       // returns the achieved LO
    virtual int lo_locked(size_t i) = 0;                // 1 locked, 0 not yet, -1 no sensor
    virtual double set_rate(size_t i, double sps) = 0;  // returns the achieved DDC output rate
    virtual std::string timed_pair(double t0, uint8_t byte) = 0;  // switch write executing at t0; "" = ok
    virtual std::string pair_done() = 0;                // "" once both frames left; "WAIT"; else an error
    virtual void start_at(size_t i, double T) = 0;      // timed stream start
    virtual void run(size_t i, int epoch, double T) = 0;    // the chain streams from T in this epoch
    virtual void sleep_s(double s) = 0;
};

struct Change {
    std::string why = "start";
    bool rate = false; int rate_rx = -1; double rate_sps = 0;   // -1 = every chain
    bool tune = false; int tune_rx = -1; double lo_hz = 0;   // -1 = every chain
    bool sw = false; uint8_t sw_byte = 0;
    bool start = true;                                  // false: the group is stopped -> settings only
};

struct Timing {
    double margin_s = 0.005, margin_max_s = 0.2;        // device time from "now" to T
    double lo_min_s = 0.007;                            // T >= tune + this (HemP: SBX needs 5-7 ms)
    double lock_guard_s = 0.0005, lock_timeout_s = 0.2; // T >= lock seen + guard
    double pair_s = 416663.0 / TICK_HZ;                 // 3 + 20 x 20833 clocks at 9600 baud
    double sw_settle_s = 0.001, pair_timeout_s = 0.3;   // RF switch settle (not wired yet: a guess)
    double late_guard_s = 50e-6;                        // "in time" = read back at least this before T
    int max_tries = 3;
};

struct Record {                                         // one restart, for the log, metadata and statistics
    std::string why, err;
    bool ok = false; int tries = 0;
    double t_cmd = 0;                                   // host seconds when the restart began
    double halt_ms = 0, rate_ms = 0, tune_ms = 0, lock_ms = -1, reset_ms = 0, sw_ms = 0, sched_ms = 0;  // halt/reset: summed over tries; sched: last try
    double cmd_to_T_ms = 0;                             // host time of the command -> device time T (via one device-time read)
    double slack_ms = 0;                                // T - device time read after the last start ack
    double T = 0, T0 = -1, sw_seen = -1, dev_tune = -1, dev_lock = -1, margin_s = 0;
    double dev_before = -1;                             // device time read just before the start commands (last try)
    std::vector<int> epochs;
    std::vector<double> lo, rate;
    int lock_state = -1;                                // 1 all locked, 0 timeout, -1 no sensor / no tune
};

inline Record restart(GroupIO& io, const Change& c, Timing& tm, double t_cmd = -1) {
    // t_cmd: host time the command was received (default: now)
    Record r; r.why = c.why; r.t_cmd = t_cmd >= 0 ? t_cmd : io.host_now();
    const size_t N = io.n();
    r.lo.assign(N, NAN); r.rate.assign(N, NAN);
    auto ms = [&](double t0) { return (io.host_now() - t0) * 1e3; };
    double t = io.host_now();
    std::string e = io.halt_all();
    r.halt_ms = ms(t);
    if (!e.empty()) { r.err = "halt: " + e; return r; }
    if (c.rate) {
        t = io.host_now();
        for (size_t i = 0; i < N; ++i) if (c.rate_rx < 0 || int(i) == c.rate_rx) r.rate[i] = io.set_rate(i, c.rate_sps);
        r.rate_ms = ms(t);
    }
    if (c.tune) {
        t = io.host_now();
        for (size_t i = 0; i < N; ++i) if (c.tune_rx < 0 || int(i) == c.tune_rx) r.lo[i] = io.tune(i, c.lo_hz);
        r.dev_tune = io.dev_now();
        r.tune_ms = ms(t);
        const double tl = io.host_now();
        int st = 1;
        for (;;) {
            st = -1;                                    // -1: no tuned chain has a lock sensor
            for (size_t i = 0; i < N; ++i) {
                if (!(c.tune_rx < 0 || int(i) == c.tune_rx)) continue;
                const int k = io.lo_locked(i);
                if (k < 0) continue;                    // this chain: timed wait (lo_min) only
                if (k == 0) { st = 0; break; }
                st = 1;
            }
            if (st != 0 || io.host_now() - tl > tm.lock_timeout_s) break;
            io.sleep_s(0.0002);
        }
        r.lock_state = st;
        if (st == 0) { r.err = "LO did not lock within " + std::to_string(int(tm.lock_timeout_s * 1e3)) + " ms"; return r; }
        if (st == 1) { r.dev_lock = io.dev_now(); r.lock_ms = ms(tl); }
    }
    if (c.sw) {                                         // the switch goes once, before any start attempt
        t = io.host_now();
        r.T0 = io.dev_now() + tm.margin_s;
        e = io.timed_pair(r.T0, c.sw_byte);
        if (!e.empty()) { r.err = "antenna switch: " + e; return r; }
        const double tp = io.host_now();
        for (;;) {
            e = io.pair_done();
            if (e.empty()) break;
            if (e != "WAIT") { r.err = "antenna switch: " + e; return r; }
            if (io.host_now() - tp > tm.pair_timeout_s + tm.margin_s) { r.err = "antenna switch: pair not sent in time"; return r; }
            io.sleep_s(0.0005);
        }
        r.sw_seen = io.dev_now();                       // both frames confirmed out: the chip has switched by now
        r.sw_ms = ms(t);
    }
    if (!c.start) { r.ok = true; return r; }           // group stopped: settings only, no stream
    double floor_T = -1;
    // a late timed write executes at once, so the confirmed time also bounds the switch moment
    if (r.T0 >= 0) floor_T = std::max(floor_T, std::max(r.T0 + tm.pair_s, r.sw_seen) + tm.sw_settle_s);
    if (r.dev_tune >= 0) floor_T = std::max(floor_T, r.dev_tune + tm.lo_min_s);
    if (r.dev_lock >= 0) floor_T = std::max(floor_T, r.dev_lock + tm.lock_guard_s);
    for (int tries = 1; tries <= tm.max_tries; ++tries) {
        r.tries = tries;
        t = io.host_now();
        r.epochs.assign(N, -1);
        for (size_t i = 0; i < N; ++i) {
            r.epochs[i] = io.soft_reset(i);
            if (r.epochs[i] < 0) { r.err = "soft reset of chain " + std::to_string(i) + " failed"; return r; }
        }
        r.reset_ms += ms(t);
        t = io.host_now();
        const double now = io.dev_now();
        r.dev_before = now;
        r.T = double(ticks(std::max(now + tm.margin_s, floor_T))) / TICK_HZ;   // on a 5 ns tick
        r.margin_s = tm.margin_s;
        for (size_t i = 0; i < N; ++i) io.start_at(i, r.T);
        const double after = io.dev_now_all();
        r.sched_ms = ms(t);
        r.slack_ms = (r.T - after) * 1e3;
        // host time of the command -> T: the device time "now" was read at host time t (+ half a read)
        r.cmd_to_T_ms = (t - r.t_cmd) * 1e3 + (r.T - now) * 1e3;
        if (after < r.T - tm.late_guard_s) {
            for (size_t i = 0; i < N; ++i) io.run(i, r.epochs[i], r.T);
            r.ok = true; return r;
        }
        // possibly late: stop everything and try again with twice the margin
        tm.margin_s = std::min(tm.margin_s * 2.0, tm.margin_max_s);
        t = io.host_now();
        e = io.halt_all();
        r.halt_ms += ms(t);
        if (!e.empty()) { r.err = "halt after a late start: " + e; return r; }
    }
    r.err = "start was late " + std::to_string(tm.max_tries) + " times (margin now " +
            std::to_string(int(tm.margin_s * 1e3)) + " ms)";
    return r;
}

// gate frame f of a chain that started at T (device seconds) with DDC output rate fs: its newest
// input sample is DDC sample 8f+7, i.e. device time T + (8f+7)/fs + the DDC's fixed delay (the same
// on every chain at the same rate).
inline double frame_time(double T, double fs, uint64_t f) { return T + (8.0 * double(f) + 7.0) / fs; }

struct Series {                                         // min / median / p99 / max of a measured value
    std::vector<double> v;
    void add(double x) { v.push_back(x); }
    std::string text(const char* unit) const {
        if (v.empty()) return "n=0";
        std::vector<double> s = v; std::sort(s.begin(), s.end());
        auto q = [&](double p) { return s[std::min(s.size() - 1, size_t(std::floor(p * double(s.size() - 1) + 0.5)))]; };
        char b[200]; std::snprintf(b, sizeof b, "n=%zu min %.3f median %.3f p99 %.3f max %.3f %s",
                                   s.size(), s.front(), q(0.5), q(0.99), s.back(), unit);
        return b;
    }
};

} // namespace v5
