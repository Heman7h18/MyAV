// test_v5_host.cpp -- offline tests of the v5 host logic (no USRP): command parser, coherent restart
// sequence against a fake device (late starts, LO lock, antenna switch, failures), antenna switch
// register trace. Local only (HemP / Avgarde Systems), 2026-10-14.
//   g++ -std=c++14 -O2 -Wall -Wextra -Werror test_v5_host.cpp -o test_v5_host && ./test_v5_host
#include "v5_cmd.hpp"
#include "coherent.hpp"
#include "antsw_switch.hpp"
#include "xpair.hpp"
#include <cmath>
#include <cstdio>
#include <string>
#include <vector>

static int g_pass = 0, g_fail = 0;
#define CHECK(cond, what) do { if (cond) ++g_pass; else { ++g_fail; std::printf("  FAIL  %s  (%s:%d)\n", what, __FILE__, __LINE__); } } while (0)

// ---------------------------------------------------------------- fake device for coherent::restart
struct Fake : v5::GroupIO {
    size_t N = 2; double host = 100.0, dev = 5000.0;   // device time runs with host time
    double cost_rd = 0.0002, cost_start = 0.0004, cost_reset = 0.0003, cost_halt = 0.004;
    std::vector<int> ep{7, 200};
    int late_first = 0;                 // first k start rounds take this long extra (s) per chain
    double extra_start = 0;
    bool fail_halt = false; int fail_reset_chain = -1;
    int lock_after = -1;                // lo_locked returns 1 after this many polls (-1: no sensor)
    int lock_polls = 0, pair_waits = 2, pair_polls = 0; bool pair_err = false;
    std::vector<std::string> trace; std::vector<double> starts, runsT; double t0_pair = -1; int halts = 0, resets = 0, round = 0;
    void adv(double s) { host += s; dev += s; }
    size_t n() const override { return N; }
    std::string halt_all() override { ++halts; adv(cost_halt); trace.push_back("halt"); return fail_halt ? "boom" : ""; }
    int soft_reset(size_t i) override { ++resets; adv(cost_reset); trace.push_back("reset" + std::to_string(i));
        if (int(i) == fail_reset_chain) { return -1; }
        ep[i] = (ep[i] + 1) & 255; return ep[i]; }
    double dev_now() override { adv(cost_rd); return dev; }
    double host_now() override { return host; }
    double tune(size_t i, double hz) override { adv(0.0003); trace.push_back("tune" + std::to_string(i)); return hz - 1244; }
    int lo_locked(size_t) override { adv(cost_rd); if (lock_after < 0) return -1; return ++lock_polls > lock_after ? 1 : 0; }
    double set_rate(size_t i, double s) override { adv(0.0005); trace.push_back("rate" + std::to_string(i)); return s; }
    std::string timed_pair(double t0, uint8_t) override { adv(cost_rd); t0_pair = t0; trace.push_back("pair"); return ""; }
    std::string pair_done() override { adv(cost_rd); if (pair_err) return "uart flag set"; return ++pair_polls > pair_waits ? "" : "WAIT"; }
    void start_at(size_t i, double T) override {
        adv(cost_start + (round < late_first ? extra_start : 0.0)); starts.push_back(T); trace.push_back("start" + std::to_string(i));
        if (i + 1 == N) ++round;
    }
    void run(size_t i, int, double T) override { runsT.push_back(T); trace.push_back("run" + std::to_string(i)); }
    void sleep_s(double s) override { adv(s); }
};

static bool on_tick(double T) { const double t = T * v5::TICK_HZ; return std::fabs(t - std::round(t)) < 1e-3; }

static void test_restart() {
    {   // plain coherent start
        Fake f; v5::Timing tm; v5::Change c; const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.tries == 1, "start: ok in one try");
        const std::vector<std::string> want{"halt", "reset0", "reset1", "start0", "start1", "run0", "run1"};
        CHECK(f.trace == want, "start: halt -> resets -> starts -> runs, nothing else");
        CHECK(f.starts.size() == 2 && f.starts[0] == r.T && f.starts[1] == r.T, "start: every chain gets the SAME T");
        CHECK(on_tick(r.T), "start: T is on a 5 ns tick");
        CHECK(r.slack_ms > 0 && r.slack_ms < tm.margin_s * 1e3, "start: slack positive and below the margin");
        CHECK(r.epochs.size() == 2 && r.epochs[0] == 8 && r.epochs[1] == 201, "start: epochs read back after the resets");
        CHECK(r.cmd_to_T_ms > 0 && r.cmd_to_T_ms < 20, "start: command -> T measured");
    }
    {   // late once -> retried with twice the margin
        Fake f; f.late_first = 1; f.extra_start = 0.006; v5::Timing tm; v5::Change c;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.tries == 2, "late: second try succeeds");
        CHECK(std::fabs(tm.margin_s - 0.010) < 1e-12, "late: margin doubled 5 -> 10 ms (kept for later restarts)");
        CHECK(f.halts == 2 && f.resets == 4, "late: everything stopped and reset again before the retry");
        CHECK(f.runsT.size() == 2 && f.runsT[0] == r.T, "late: runs only after the successful round");
        CHECK(r.epochs[0] == 9, "late: the epoch of the second reset is used");
    }
    {   // always late -> error, nothing runs
        Fake f; f.late_first = 99; f.extra_start = 0.5; v5::Timing tm; v5::Change c;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(!r.ok && r.tries == 3 && f.runsT.empty(), "always late: fails after 3 tries, no chain runs");
        CHECK(r.err.find("late") != std::string::npos, "always late: error says so");
    }
    {   // antenna switch: timed pair, confirmed, T after T0 + pair + settle
        Fake f; v5::Timing tm; v5::Change c; c.why = "ant"; c.sw = true; c.sw_byte = 0x06;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && f.t0_pair > 0 && r.T0 == f.t0_pair, "switch: timed pair at T0");
        CHECK(r.T >= r.T0 + tm.pair_s + tm.sw_settle_s - 5e-9, "switch: T >= T0 + 2.0833 ms + settle");
        CHECK(std::fabs(tm.pair_s - 416663.0 / 200e6) < 1e-15, "switch: pair time = 3 + 20 x 20833 clocks");
        CHECK(f.pair_polls == 3, "switch: waited for both frames (2 x WAIT then done)");
        size_t ip = 0, is = 0; for (size_t k = 0; k < f.trace.size(); ++k) { if (f.trace[k] == "pair") ip = k; if (f.trace[k] == "start0") is = k; }
        CHECK(ip > 0 && ip < is, "switch: switched (streams stopped) before any start");
    }
    {   // switch once even when the start must be retried
        Fake f; f.late_first = 1; f.extra_start = 0.02; v5::Timing tm; v5::Change c; c.sw = true; c.sw_byte = 1;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        int pairs = 0; for (auto& t : f.trace) pairs += t == "pair";
        CHECK(r.ok && pairs == 1, "switch + late: the pair is sent once");
    }
    {   // switch error -> no start
        Fake f; f.pair_err = true; v5::Timing tm; v5::Change c; c.sw = true;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(!r.ok && f.starts.empty() && r.err.find("antenna switch") == 0, "switch error: no stream starts");
    }
    {   // LO tune with lock sensor
        Fake f; f.lock_after = 5; v5::Timing tm; v5::Change c; c.why = "freq"; c.tune = true; c.lo_hz = 446e6;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.lock_state == 1 && r.lock_ms > 0, "tune: lock seen and measured");
        CHECK(r.T >= r.dev_tune + tm.lo_min_s - 5e-9 && r.T >= r.dev_lock + tm.lock_guard_s - 5e-9, "tune: T >= tune + lo_min and >= lock + guard");
        CHECK(std::isfinite(r.lo[0]) && std::isfinite(r.lo[1]), "tune: every chain tuned");
    }
    {   // LO never locks -> error, nothing starts
        Fake f; f.lock_after = 1000000; v5::Timing tm; v5::Change c; c.tune = true; c.lo_hz = 1e9;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(!r.ok && f.starts.empty() && r.lock_state == 0, "tune: lock timeout -> no start");
    }
    {   // no lock sensor -> timed wait only
        Fake f; f.lock_after = -1; v5::Timing tm; v5::Change c; c.tune = true; c.lo_hz = 1e9; c.tune_rx = 1;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.lock_state == -1 && r.T >= r.dev_tune + tm.lo_min_s - 5e-9, "tune without sensor: T >= tune + lo_min");
        CHECK(!std::isfinite(r.lo[0]) && std::isfinite(r.lo[1]), "tune one chain: only that chain tuned");
    }
    {   // group stopped: settings only
        Fake f; v5::Timing tm; v5::Change c; c.why = "ant"; c.sw = true; c.start = false;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && f.starts.empty() && f.runsT.empty() && f.resets == 0, "stopped group: switch only, no reset, no start");
    }
    {   // bandwidth change
        Fake f; v5::Timing tm; v5::Change c; c.rate = true; c.rate_sps = 1e6;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.rate[0] == 1e6 && r.rate[1] == 1e6 && f.trace[1] == "rate0", "bw: every chain re-rated after the halt");
    }
    {   // failures
        Fake f; f.fail_halt = true; v5::Timing tm; v5::Change c;
        CHECK(!v5::restart(f, c, tm, f.host).ok && f.starts.empty(), "halt failure: no start");
        Fake g; g.fail_reset_chain = 1; v5::Timing tm2;
        const v5::Record r = v5::restart(g, c, tm2, g.host);
        CHECK(!r.ok && g.starts.empty() && r.err.find("soft reset") == 0, "soft reset failure: no start");
    }
    {   // review fixes: the late check reads EVERY radio (a later radio decides), halt time summed over tries
        struct Fake2 : Fake { int k = 0; double dev_now_all() override { adv(cost_rd); return dev + (k++ == 0 ? 0.02 : 0.0); } };
        Fake2 f; v5::Timing tm; v5::Change c;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.tries == 2, "late on another radio (dev_now_all) -> retried");
        CHECK(r.halt_ms > 7.9, "halt time summed over both halts");
    }
    {   // switch confirmed later than T0 + pair (a late timed write ran at once): T >= confirmation + settle
        Fake f; f.pair_waits = 40; v5::Timing tm; v5::Change c; c.sw = true; c.sw_byte = 2;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.sw_seen > r.T0 + tm.pair_s && r.T >= r.sw_seen + tm.sw_settle_s - 5e-9, "T >= switch confirmation + settle");
    }
    {   // one chain without a lock sensor does not cancel the others' lock wait
        struct Fake3 : Fake { int lo_locked(size_t i) override { adv(cost_rd); if (i == 0) return -1; return ++lock_polls > 4 ? 1 : 0; } };
        Fake3 f; v5::Timing tm; v5::Change c; c.tune = true; c.lo_hz = 1e9;
        const v5::Record r = v5::restart(f, c, tm, f.host);
        CHECK(r.ok && r.lock_state == 1 && f.lock_polls >= 5, "mixed sensors: waited for the chain that has one");
    }
    CHECK(std::fabs(v5::frame_time(10.0, 200e3, 0) - (10.0 + 7.0 / 200e3)) < 1e-12, "frame_time: frame 0 newest sample = 7th");
    CHECK(std::fabs(v5::frame_time(10.0, 200e3, 25000) - (10.0 + 200007.0 / 200e3)) < 1e-9, "frame_time: 25000 frames = 1 s");
    v5::Series s; for (int i = 1; i <= 100; ++i) s.add(i);
    CHECK(s.text("ms").find("min 1.000 median 51.000 p99 99.000 max 100.000") != std::string::npos, "series statistics");
}

static void test_cmd() {
    using v5::Cmd;
    struct G { const char* in; Cmd::Type t; int rx; double val; } good[] = {
        {"ping", Cmd::PING, -1, 0}, {"status", Cmd::STATUS, -1, 0}, {"start", Cmd::START, -1, 0}, {"start all", Cmd::START, -1, 0},
        {"stop", Cmd::STOP, -1, 0}, {"resync", Cmd::RESYNC, -1, 0}, {"thr 2 9.5", Cmd::THR, 2, 9.5}, {"thr all 12", Cmd::THR, -1, 12},
        {"gain 0 31.5", Cmd::GAIN, 0, 31.5}, {"gain all 0", Cmd::GAIN, -1, 0}, {"bw 1e6", Cmd::BW, -1, 1e6}, {"bw all 200000", Cmd::BW, -1, 2e5},
        {"bw 2 1e6", Cmd::BW, 2, 1e6}, {"bw 6e6", Cmd::BW, -1, 6e6}, {"bw 2 66.67e6", Cmd::BW, 2, 66.67e6},
        {"freq 446.10625e6", Cmd::FREQ, -1, 446.10625e6}, {"freq 2 2.4e9", Cmd::FREQ, 2, 2.4e9}, {"freq all 915e6", Cmd::FREQ, -1, 915e6},
        {"start until=1999999999999", Cmd::START, -1, 0},
    };
    for (auto& g : good) {
        const Cmd c = v5::parse_cmd(g.in);
        CHECK(c.t == g.t && c.rx == g.rx && c.val == g.val, (std::string("parse ok: ") + g.in).c_str());
    }
    const char* badc[] = {"", "foo", "start 1", "stop now", "thr 4 9", "thr 0 5", "thr 0 25", "thr 0", "thr 0 x", "gain 0 32",
        "gain 1 -1", "bw 5 1e6", "bw 50e3", "bw 66.68e6", "bw 100e6", "bw", "bw 1e6 2e6", "freq 1e6", "freq 7e9", "freq 5 1e9", "freq",
        "ant", "ant 9", "ant 1,", "ant all 2", "start until=", "start until=abc", "start until=5 x", "thr until=5 0 9",
        "bw nan", "bw inf", "freq 1e400", "xch", "xch 16", "xch -1", "xch 1.5", "xch 3 4", "xch all"};
    for (const char* b : badc) CHECK(v5::parse_cmd(b).t == Cmd::BAD, (std::string("parse refused: '") + b + "'").c_str());
    CHECK(v5::parse_cmd("xch 0").t == Cmd::XCH && v5::parse_cmd("xch 15").val == 15 && v5::parse_cmd("xch 7 until=9").until_ms == 9, "xch 0..15");
    const Cmd a = v5::parse_cmd("ant 2,3 until=123");
    CHECK(a.t == Cmd::ANT && a.mask == 0x06 && a.until_ms == 123, "parse ant 2,3 -> byte 06 with deadline");
    CHECK(v5::parse_cmd("ant none").mask == 0 && v5::parse_cmd("ant all").mask == 0xFF && v5::parse_cmd("ant 8 1").mask == 0x81, "ant none / all / 8 1");
    CHECK(v5::expired(0, 5).empty() && v5::expired(10, 10).empty() && !v5::expired(10, 11).empty(), "deadline check");
}

// ---------------------------------------------------------------- fake radio 0 for the switch
struct FakeSw : v5::SwBackend {
    std::vector<std::string> tr; uint32_t frames = 10, ctrl = 0; int phase = 0; bool marker = true, flag = false, busy_at_start = false;
    void write(uint32_t a, uint32_t d) override { char b[40]; std::snprintf(b, sizeof b, "W %02x %08x", a, d); tr.push_back(b);
        if (a == antsw::SR_CTRL) { ctrl = d; }
        if (a == antsw::SR_PAIR) { phase = 1; } }
    void write_at(uint32_t a, uint32_t d, double t0) override { char b[60]; std::snprintf(b, sizeof b, "T %02x %08x @%.6f", a, d, t0); tr.push_back(b);
        if (a == antsw::SR_PAIR) phase = 1; }
    uint64_t read(uint32_t a) override {
        if (a != antsw::RB_STATUS) return 0x0BADC0DE0BADC0DEull;
        uint32_t st = (ctrl >> 31) ? antsw::ST_ENABLE : 0;
        if (flag) st |= antsw::ST_REJ;
        if (busy_at_start) st |= antsw::ST_BUSY;
        else if (phase == 1) { phase = 2; st |= antsw::ST_BUSY; } else if (phase == 2) { phase = 0; frames += 2; }
        return (uint64_t(marker ? antsw::MARKER : 0x0BADC0DEu) << 32) | st | (frames & 0xFFFF);
    }
    double rate() override { return 200e6; }
};

static void test_switch() {
    {
        FakeSw b; v5::Switch s(b); s.bring_up();
        CHECK(b.tr.size() == 3 && b.tr[0] == "W f8 00000000" && b.tr[1] == "W f8 80005161" && b.tr[2] == "W fb 00000000",
              "bring-up: CTRL 0, CTRL enable + cpb 20833 (0x5161), CLEAR -- nothing else (RAW 249 never)");
        CHECK(std::fabs(s.pair_seconds() - 416663.0 / 200e6) < 1e-15, "pair time 2.083315 ms");
        CHECK(s.begin_pair(0x06, 12.5).empty() && b.tr.back() == "T fa 00000006 @12.500000", "timed PAIR write: byte 06, chip 0, at t0");
        CHECK(s.pair_done() == "WAIT", "pair: busy -> WAIT");
        CHECK(s.pair_done().empty() && s.known && s.cur_byte == 0x06, "pair: both frames out -> done, byte recorded");
        CHECK(s.describe().find("ant=2,3 byte=06") == 0, "describe: ant=2,3 byte=06");
        CHECK(s.begin_pair(0x81, -1).empty() && b.tr.back() == "W fa 00000081", "untimed PAIR write");
        int w249 = 0; for (auto& t : b.tr) w249 += t.find(" f9 ") != std::string::npos;
        CHECK(w249 == 0, "RAW register 249 never written");
    }
    { FakeSw b; b.marker = false; v5::Switch s(b); bool threw = false; try { s.bring_up(); } catch (const std::exception&) { threw = true; }
      CHECK(threw && b.tr.empty(), "no FPUA marker: refused before any write"); }
    { FakeSw b; v5::Switch s(b); s.bring_up(); b.busy_at_start = true;
      CHECK(!s.begin_pair(1, 1.0).empty() && b.tr.size() == 3, "UART busy: refused, nothing written"); }
    { FakeSw b; v5::Switch s(b); s.bring_up(); s.begin_pair(1, 1.0); b.flag = true;
      const std::string e = s.pair_done(); CHECK(!e.empty() && e != "WAIT" && !s.known, "flag during the pair: error, byte not recorded"); }
}

static void test_xpair() {
    using v5::XS;
    std::deque<XS> a, b; std::vector<float> out; uint64_t um = 0;
    for (int i = 0; i < 10; ++i) a.push_back({ 1, i, 3, { float(i), 0.f } });
    for (int i = 0; i < 10; ++i) b.push_back({ 1, 3 + i, 3, { 0.f, float(3 + i) } });   // B's first tagged frame is g=3
    size_t n = v5::pair_queues(a, b, 3, out, 1000, um);
    CHECK(n == 7 && um == 3, "pairs only matching (restart, gate frame): A g0..9, B g3..12 -> g3..9");
    CHECK(out.size() == 28 && out[0] == 3.f && out[3] == 3.f && out[4] == 4.f && out[7] == 4.f, "pair = A then B of the SAME gate frame");
    CHECK(a.empty() && b.size() == 3, "B's unpaired tail kept for the next round");
    for (int i = 10; i < 13; ++i) a.push_back({ 1, i, 3, { 9.f, 9.f } });
    out.clear(); n = v5::pair_queues(a, b, 3, out, 1000, um);
    CHECK(n == 3 && a.empty() && b.empty(), "tail paired once A catches up");
    // a new restart: B still has old-restart frames, A only new ones -> the old ones are dropped, never paired across restarts
    for (int i = 0; i < 4; ++i) b.push_back({ 1, 50 + i, 3, {} });
    for (int i = 0; i < 4; ++i) { a.push_back({ 2, i, 3, { 1.f, 0.f } }); b.push_back({ 2, i, 3, { 2.f, 0.f } }); }
    out.clear(); n = v5::pair_queues(a, b, 3, out, 1000, um);
    CHECK(n == 4 && out[0] == 1.f && out[2] == 2.f, "frames of an older restart never pair with a newer one");
    a.push_back({ 3, 0, 2, {} }); a.push_back({ 3, 1, 5, { 1.f, 1.f } }); b.push_back({ 3, 1, 5, { 2.f, 2.f } });
    out.clear(); n = v5::pair_queues(a, b, 5, out, 1000, um);
    CHECK(n == 1 && out[0] == 1.f && out[2] == 2.f, "entries of the old channel dropped after xch");
    for (int i = 0; i < 50; ++i) { a.push_back({ 4, i, 5, {} }); b.push_back({ 4, i, 5, {} }); }
    out.clear(); n = v5::pair_queues(a, b, 5, out, 20, um);
    CHECK(n == 20 && a.size() == 30, "at most max_pairs per message");
    long long g = -1;
    CHECK(!v5::xs_key(-1, 100, 150, g), "invalid epoch (overflow / re-base / halting): no key");
    CHECK(!v5::xs_key(7, 100, 99, g), "frame before gate frame 0 of the epoch (old tail, pad): no key");
    CHECK(v5::xs_key(7, 100, 130, g) && g == 30, "key = output index - gate frame 0's output index");
}

// ---------------------------------------------------------------- MON / DF commands (2026-10-28)
static void test_mondf() {
    using v5::Cmd; using v5::parse_cmd;
    Cmd c = parse_cmd("mode mon");
    CHECK(c.t == Cmd::MODE && c.mode == v5::MON, "mode mon");
    c = parse_cmd("mode coh"); CHECK(c.t == Cmd::MODE && c.mode == v5::COH, "mode coh");
    c = parse_cmd("mode df"); CHECK(c.t == Cmd::MODE && c.mode == v5::DF && c.lo == 0 && c.val == 0, "mode df keeps chain A's LO/BW");
    c = parse_cmd("mode df 446.10625e6 200e3 until=99");
    CHECK(c.t == Cmd::MODE && c.mode == v5::DF && c.lo == 446.10625e6 && c.val == 200e3 && c.until_ms == 99, "mode df <lo> <bw> until=");
    CHECK(parse_cmd("mode mon 446e6 200e3").t == Cmd::BAD, "mode mon refuses LO/BW");
    CHECK(parse_cmd("mode df 446e6").t == Cmd::BAD, "mode df needs both LO and BW");
    CHECK(parse_cmd("mode df 5e6 200e3").t == Cmd::BAD, "mode df LO out of range");
    CHECK(parse_cmd("mode df 446e6 80e6").t == Cmd::BAD, "mode df BW above 66.67 MHz");
    CHECK(parse_cmd("mode xx").t == Cmd::BAD && parse_cmd("mode").t == Cmd::BAD, "mode: bad / missing name");
    c = parse_cmd("look 2 446.10625e6:200e3:1000,433.92e6:1e6:2500");
    CHECK(c.t == Cmd::LOOK && c.rx == 2 && c.looks.size() == 2 && c.looks[1].lo == 433.92e6 && c.looks[1].bw == 1e6 &&
          c.looks[1].dwell_s == 2.5, "look: two looks parsed");
    c = parse_cmd("look 0 446e6:200e3:1000, 450e6:200e3:1000 until=5");
    CHECK(c.t == Cmd::LOOK && c.looks.size() == 2 && c.until_ms == 5, "look: comma + space separated, until=");
    c = parse_cmd("look 0 off"); CHECK(c.t == Cmd::LOOK && c.rx == 0 && c.looks.empty(), "look off");
    CHECK(parse_cmd("look all off").t == Cmd::BAD, "look: one chain at a time");
    CHECK(parse_cmd("look 0 446e6:200e3:999").t == Cmd::BAD, "look: dwell below 1000 ms refused");
    CHECK(parse_cmd("look 0 446e6:200e3:600001").t == Cmd::BAD, "look: dwell above 600 s refused");
    CHECK(parse_cmd("look 0 446e6:200e3").t == Cmd::BAD && parse_cmd("look 0 446e6:200e3:1000:5").t == Cmd::BAD, "look: needs exactly lo:bw:ms");
    CHECK(parse_cmd("look 0 446e6:90e6:1000").t == Cmd::BAD && parse_cmd("look 0 1e6:200e3:1000").t == Cmd::BAD, "look: BW / LO range");
    CHECK(parse_cmd("look 0 446e6:x:1000").t == Cmd::BAD, "look: not a number");
    std::string many; for (int i = 0; i < 65; ++i) many += "446e6:200e3:1000,";
    CHECK(parse_cmd("look 0 " + many).t == Cmd::BAD, "look: at most 64 looks");
    // what each mode refuses
    CHECK(!v5::mode_refuses(v5::DF, parse_cmd("freq 2 450e6")).empty(), "DF refuses a per-chain LO");
    CHECK(!v5::mode_refuses(v5::DF, parse_cmd("bw 0 1e6")).empty(), "DF refuses a per-chain BW");
    CHECK(v5::mode_refuses(v5::DF, parse_cmd("freq all 450e6")).empty() && v5::mode_refuses(v5::DF, parse_cmd("bw 1e6")).empty(),
          "DF allows a common LO / BW");
    CHECK(v5::mode_refuses(v5::MON, parse_cmd("freq 2 450e6")).empty(), "MON allows a per-chain LO");
    CHECK(v5::mode_refuses(v5::COH, parse_cmd("freq 2 450e6")).empty(), "COH allows a per-chain LO (as before)");
    CHECK(!v5::mode_refuses(v5::COH, parse_cmd("look 0 446e6:200e3:1000")).empty() &&
          !v5::mode_refuses(v5::DF, parse_cmd("look 0 446e6:200e3:1000")).empty(), "look lists: MON only");
    CHECK(v5::mode_refuses(v5::DF, parse_cmd("look 0 off")).empty(), "look off: any mode");
    std::vector<v5::Look> L(2); L[0].bw = 1e6; L[1].bw = 5e6;
    CHECK(v5::peak_rate(L, 200e3) == 5e6 && v5::peak_rate({}, 200e3) == 200e3, "peak rate: widest look, else current");
    CHECK(std::fabs(v5::ddc_rate(57.2e6) - 200e6 / 3) < 1 && v5::ddc_rate(200e3) == 200e3 && std::fabs(v5::ddc_rate(66.67e6) - 200e6 / 3) < 1,
          "ddc_rate: the rate the DDC really runs at (57.2 MS/s asked -> 66.67, divider 3)");
    L[1].bw = 57.2e6; CHECK(std::fabs(v5::peak_rate(L, 0) - 200e6 / 3) < 1, "peak rate uses the real DDC rate (review B2)");
    // the restart sequence on ONE chain (MON hop = OneIo, n() = 1): one start, one run, nothing for other chains
    Fake f; f.N = 1; v5::Timing tm; v5::Change ch; ch.why = "look"; ch.tune = true; ch.lo_hz = 433.92e6;
    v5::Record r = v5::restart(f, ch, tm);
    CHECK(r.ok && f.starts.size() == 1 && f.runsT.size() == 1 && f.resets == 1, "one-chain restart: one reset, one start, one run");
    CHECK(r.dev_before > 0 && r.T > r.dev_before, "dev_before (tick read before the start command) recorded and < T");
}

int main() {
    test_cmd(); test_restart(); test_switch(); test_xpair(); test_mondf();
    std::printf("test_v5_host: %d checks, %d failed -> %s\n", g_pass + g_fail, g_fail, g_fail ? "FAIL" : "PASS");
    return g_fail ? 1 : 0;
}
