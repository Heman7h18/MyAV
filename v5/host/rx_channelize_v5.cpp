// rx_channelize_v5 -- the v5 host: 4 x 1:16 gated channelizers + the antenna switch, ONE program,
// coherent start of every chain. Local only (HemP / Avgarde Systems), 2026-10-14. Needs the v5 image
// (v4.5 channelizers + fp_uart: bitstream_archive/usrp_x310_4x16_v5_fpuart_<date>.bin).
//
//   Radio(rx) -> DDC(rx) -> pfbchannelizer_<rx> -> host -> ZMQ PUB (base + k)   [as rx_channelize_multi --v4]
//   antenna switch: Radio_0 settings 248..251 -> DB-15 pin 3 -> SN74LV8153        [as fp_uart/host/antsw_host]
//
// New in v5 (coherent.hpp): start, bandwidth, LO and antenna changes all end in ONE coherent restart:
// every chain stops, every channelizer is soft-reset, and every radio starts on the same device-time
// tick T (timed stream command). An antenna change is a TIMED switch write at T0 (chip output changes
// at T0 + 2.0833 ms), confirmed by readback while every stream is stopped, then the start at T. An LO
// change starts after every tuned LO reports lock (and not before tune + --lo-min-ms). Every restart
// is logged with its measured steps (host and device time): "R" metadata lines + the SUMMARY.
// A UHD overflow or late-command error on any chain triggers an automatic coherent restart (UHD would
// otherwise restart that chain alone, untimed, and the chains would no longer share frame numbers).
//
// Ports: data PUB base+k (default 5555, 5556 ...), metadata PUB 5561, control REP 5560 (v5_cmd.hpp),
// antenna REP 5570 (antsw_host's protocol: ping | status | ant <list>, so the antenna GUI also works),
// A-B pair stream PUB 5559 (added 2026-10-15, only with 2+ chains): the channel chosen with `xch` from chains A
// and B (the first two --ant chains), paired by (restart number, gate frame within the restart) inside the host
// and sent as interleaved complex float pairs [A0,B0,A1,B1,...] in one message -- the only stream on which A and B
// are guaranteed to be the same frames (two separate ZMQ subscriptions in a GUI start at unrelated frames). A chain
// whose frame numbering may have slipped (UHD overflow, a reconstruction re-base) stops pairing at once and asks
// for a coherent restart (xpair.hpp).
// Modes (2026-10-28, HemP; command "mode", option --mode): COH = as before (default); MON = each chain its own LO and
// BW, a per-chain change restarts THAT chain only (the others keep streaming, no A-B pairs), look lists ("look <rx>
// lo:bw:ms,...", dwell >= 1 s) hopped by the host; DF = one LO and one BW for every chain, every start coherent.
// After every coherent start a "T" metadata line gives the start telemetry read from the device: the Radio_0 tick read
// just before the start commands left, each radio's timekeeper read back after its start command, the radios' late-
// command errors and the channelizer frame counters. T itself is the COMMANDED tick: no register latches the actual
// first-sample tick in this image (that is option C, a later FPGA build).
// Log: every run writes v5/runs/rx_v5_<date_time>.log (everything printed + the R / C / E metadata lines).
// Exit: 0 ok, 1 runtime failure / V5 VERDICT FAIL, 2 bad arguments (before any device open),
//       3 RX frontend absent / wrong image, 4 a ZMQ port is in use, 5 no fp_uart in the image.
//
// Build + offline tests (rfnoc3 / UHD 3.15, no USRP opened):  bash v5/host/run_v5_host_tests.sh
// --check-args: parse the options and bind every port, then exit 0 WITHOUT opening the device (tests).
// --addr: the X310's IPv4 address (default 192.168.10.2 = SFP+ port 0, 1 GbE; port 1, 10 GbE = 192.168.40.2).
// --link 1g|10g|auto: the rate budget summed over chains (11.9 / 118.7 MS/s); auto = 10g for 192.168.40.x.
// Rate per chain 100e3..66.67e6: the DDC divides 200 MHz by a whole number >= 3 (the channelizer core takes <= 71.43 MS/s).
// Not verified yet: two chains on the SAME radio (ports 0 and 1, the 4-chain 2945 setup) -- UHD's own
// overrun recovery and the per-port control paths must be checked against the 3.15 source first.
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/rfnoc/ddc_block_ctrl.hpp>
#include <uhd/rfnoc/graph.hpp>
#include <uhd/stream.hpp>
#include <uhd/types/sensors.hpp>
#include <zmq.h>
#include <arpa/inet.h>
#include "../../v4_reconstruct.hpp"
#include "v5_cmd.hpp"
#include "coherent.hpp"
#include "antsw_switch.hpp"
#include "xpair.hpp"
#include "v5_emit.hpp"
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <complex>
#include <condition_variable>
#include <csignal>
#include <cstdarg>
#include <sys/stat.h>
#include <unistd.h>
#include <ctime>
#include <cstdio>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

static const double MASTER_CLOCK = 200e6;
static const uint32_t RB_NUM_TAPS = 128, RB_FFT_MAX = 137, RB_OVERFLOW = 141;
static const uint32_t RB_AVG_LEN = 130, RB_STATUS = 131, RB_FRAME_COUNT = 134, RB_INST_ID = 136;
static const uint32_t SR_THRESH_T = 137, SR_FCAP = 138, SR_SOFT_RESET = 139, SR_WIN_HALF = 140;
// sum of DDC rates a link carries: ~80 % of it with every channel active (8 B on the wire per input sample)
static const double LINK_1G_SPS = 11.9e6, LINK_10G_SPS = 118.7e6;
static double g_link_sps = LINK_1G_SPS;        // set from --link (auto: 10 GbE when --addr is 192.168.40.x)
static bool g_lag_auto = true;                 // --lag-ms not given: the lag follows the DDC rate (v5::auto_lag_s)
static double g_lag_ms = 100, g_max_gap_s = 2.0; // copies of --lag-ms / --max-gap-s for set_rate
// the DDC divides MASTER_CLOCK by a whole number; 200 MHz / 2 = 100 MS/s would overrun the v5 channelizer core
// (71.43 MS/s input: ce_clk 214.286 MHz / 3), so the divider never goes below 3 (= 66.67 MS/s)
static const double DDC_MIN_DECIM = 3.0, CORE_MAX_SPS = 71.43e6;

struct AntMap { const char* radio; size_t rport; const char* ddc; const char* dboard; const char* frontend; };
static const AntMap ANT[4] = {
    { "0/Radio_0", 0, "0/DDC_0", "A", "0" }, { "0/Radio_0", 1, "0/DDC_1", "A", "1" },
    { "0/Radio_1", 0, "0/DDC_2", "B", "0" }, { "0/Radio_1", 1, "0/DDC_3", "B", "1" },
};

struct Opt {
    std::vector<int> rx{0, 2};
    double freq = 446.10625e6, rate = 200e3, gain = 30.0, secs = 0, thr_db = 9.0;
    int fcap = 22, win_half = 818, zbase = 5555, meta_port = 5561, ctl_port = 5560, sw_port = 5570, x_port = 5559;
    std::string log;                           // "" = $HOME/MyAV/v5/runs/rx_v5_<date_time>.log
    double lag_ms = 100, max_gap_s = 2.0, drain_ms = 200;   // lag_ms is used only when --lag-ms is given (lag_given)
    bool lag_given = false;                                  // otherwise automatic: v5::auto_lag_s (100 ms <= 1 MS/s, 20 ms above)
    double margin_ms = 5, lo_min_ms = 7, sw_settle_ms = 1;
    int auto_max = 10;                         // automatic restarts allowed per minute before giving up
    std::string addr = "192.168.10.2";         // X310 SFP+ port 0 (1 GbE); port 1 (10 GbE) is 192.168.40.2
    std::string link = "auto";                 // 1g | 10g | auto (10g when addr is 192.168.40.x)
    std::string devargs, sargs;
    bool check_args = false;
    int mode = v5::COH;                        // --mode coh|mon|df (also live: command "mode")
};

static std::mutex g_ctl;                       // every control-plane call THIS program makes (UHD's own overrun handling inside recv() runs outside it)
static std::atomic<bool> g_stop{false};
static std::atomic<int> g_xch{0};              // channel of the A-B pair stream (command xch)
static FILE* g_log = nullptr;                  // run log (opened after the options are valid)
static std::mutex g_log_mu;
static void say(const char* fmt, ...)          // print to the terminal AND the run log
{
    va_list ap; va_start(ap, fmt);
    char buf[2048]; std::vsnprintf(buf, sizeof buf, fmt, ap); va_end(ap);
    std::fputs(buf, stdout);
    if (g_log) { std::lock_guard<std::mutex> l(g_log_mu); std::fputs(buf, g_log); std::fflush(g_log); }
}
static void on_signal(int s) { g_stop = true; std::signal(s, SIG_DFL); }   // a 2nd Ctrl-C ends it at once
static double host_s() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
static long long unix_ms() { return std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count(); }

struct MetaQ {
    std::mutex mu; std::condition_variable cv; std::deque<std::string> q; uint64_t dropped = 0;
    void push(const std::string& s) {
        if (g_log && !s.empty() && (s[0] == 'R' || s[0] == 'C' || s[0] == 'E' || s[0] == 'T' || s[0] == 'L')) {
            std::lock_guard<std::mutex> l(g_log_mu); std::fprintf(g_log, "META %s\n", s.c_str()); std::fflush(g_log);
        }
        { std::lock_guard<std::mutex> l(mu); if (q.size() >= 20000) { ++dropped; return; } q.push_back(s); }
        cv.notify_one();
    }
};

// ------------------------------------------------------------------------------------------ one chain
struct Chain {
    int rx = 0, port = 0;
    uhd::rx_streamer::sptr st;
    uhd::rfnoc::block_ctrl_base::sptr chan;
    uhd::rfnoc::ddc_block_ctrl::sptr ddc;
    uhd::rfnoc::radio_ctrl::sptr radio;
    size_t rport = 0;
    std::string lock_path;                     // property-tree path of the LO lock sensor ("" = none)
    void* zs = nullptr;
    std::mutex mu; std::unique_ptr<v4::Recon> rc;          // mu guards rc
    std::atomic<bool> running{false}, armed{false}, fault{false}, need_resync{false};
    std::atomic<double> rate{0}, thr_db{9.0}, gain{0}, lo{0}, lo_req{0};   // lo = achieved, lo_req = asked for
    std::atomic<int> epoch{-1};
    std::atomic<double> T{0};
    std::atomic<long long> frame0{0};          // output frame index of gate frame 0 of this epoch (equal on every chain)
    std::atomic<long long> pad_pending{0}, pad_total{0};   // zero frames that re-align this chain's output at a restart
    std::atomic<uint64_t> drain_cut{0}, stalls{0};
    uint64_t rb141_start = 0;
    int mapping = 0;
    std::atomic<uint64_t> uhd_ovf{0}, uhd_late{0}, uhd_err{0}, ambiguous{0}, out_frames{0}, zsent{0}, zdrop{0}, p_skip{0};
    std::atomic<uint64_t> tick_skip{0}, tick_delay_us_max{0};   // pacing ticks skipped (late FRAME_COUNT read), max read delay
    std::mutex rq_mu; std::condition_variable rq_cv; bool rq_halt = false; uint64_t rq_seq = 0, done_seq = 0; std::string rq_res;
    // A-B pair stream tap (chains 0 and 1 only): one entry per OUTPUT frame = {output frame index, channel, sample}
    using XS = v5::XS;
    bool xtap = false; long long out_idx = 0;  // out_idx: index of the next output frame (only the chain thread)
    std::mutex xq_mu; std::deque<XS> xq; uint64_t x_trim = 0;
    std::mutex ep_mu; long long ep_rid = -1, ep_frame0 = 0;    // pair key of this epoch (set by Io::run); -1 = no pairs
    uint64_t rebase_seen = 0;                  // Recon re-base counters already acted on (chain thread, under mu)
    std::atomic<uint64_t> invalidations{0};
    std::vector<v5::Look> looks; int look_idx = -1; double look_next = 0;   // MON look list (guarded by Group::mu)
    std::atomic<int> look_n{0}, look_at{-1};   // copies of looks.size() / look_idx for the status lines
};

static uint64_t reg_rd(Chain& C, uint32_t a) { std::lock_guard<std::mutex> l(g_ctl); return C.chan->user_reg_read64(a); }
static void     reg_wr(Chain& C, uint32_t a, uint32_t v) { std::lock_guard<std::mutex> l(g_ctl); C.chan->sr_write(a, v); }

static void chain_body(Chain& C, MetaQ& meta, std::atomic<bool>& run, const Opt& o)
{
    using clk = std::chrono::steady_clock;
    std::vector<std::complex<int16_t>> buf(std::max<size_t>(C.st->get_max_num_samps(), 1024));
    std::vector<uint32_t> w, fr; w.reserve(buf.size()); fr.reserve(16 * 4096);
    v5::Emitter em;                            // word -> fc32 -> whole-frame ZMQ messages (v5_emit.hpp, tested offline)
    v5::PLimit plim;                           // P lines: at most v5::P_LINES_PER_S per chain per second (review S7)
    clk::time_point last_tick = clk::now(), last_ok = clk::now();   // silence pacing: last tick, last accepted packet
    uhd::rx_metadata_t md;
    char line[256];
    // this chain's frame numbering may have slipped: no more A-B pairs from it until the next coherent restart
    auto invalidate = [&](const char* why) {
        bool was; { std::lock_guard<std::mutex> l(C.ep_mu); was = C.ep_rid >= 0; C.ep_rid = -1; }
        if (C.running) C.need_resync = true;
        if (was) { ++C.invalidations; std::snprintf(line, sizeof line, "E %d pairs stopped: %s (coherent restart requested)", C.rx, why); meta.push(line); }
    };
    // a Recon re-base (gap skip, epoch / frame-number jump) moves every later output frame of this chain only
    auto rebase_check = [&]() {                 // call under C.mu
        const v4::Stats& s = C.rc->st;
        const uint64_t r = s.gap_resync + s.epoch_change + s.w1_err + s.fc_backwards;
        if (r != C.rebase_seen) { C.rebase_seen = r; return true; }
        return false;
    };
    auto zsend = [&](const float* p, size_t nfl) {
        if (zmq_send(C.zs, p, nfl * sizeof(float), ZMQ_DONTWAIT) < 0) ++C.zdrop; else ++C.zsent;
    };
    // convert, tap and publish in steps of EMIT_CHUNK_FRAMES frames (v5::Emitter): every message leaves from an offset
    // (linear, not one front erase per message); message size follows the chain's frame rate (v5::msg_floats_for)
    auto emit = [&](bool force) {
        const int mp = (C.mapping == 1 || C.mapping == 2) ? C.mapping : 1;
        em.emit(fr, mp, v5::msg_floats_for(C.rate.load() / 8.0), force, clk::now(), zsend, [&](const float* sf, size_t nf) {
            if (C.xtap) {                            // the chosen channel of every output frame, keyed (restart, gate frame)
                const int ch = g_xch.load();
                long long rid, f0; { std::lock_guard<std::mutex> l(C.ep_mu); rid = C.ep_rid; f0 = C.ep_frame0; }
                std::lock_guard<std::mutex> l(C.xq_mu);
                for (size_t f = 0; f < nf; ++f) {
                    long long g;
                    if (!v5::xs_key(rid, f0, C.out_idx + (long long)f, g)) continue;
                    const size_t k = 2 * (f * 16 + size_t(ch));
                    C.xq.push_back({ rid, g, ch, std::complex<float>(sf[k], sf[k + 1]) });
                }
                while (C.xq.size() > (1u << 20)) { C.xq.pop_front(); ++C.x_trim; }
            }
            C.out_idx += (long long)nf;
            C.out_frames += nf;
        });
    };
    auto packet = [&](size_t n) {
        if (C.mapping == 0 || C.mapping == 3) {
            const int m = n >= 3 ? v4::detect_mapping(uint16_t(buf[0].real()), uint16_t(buf[0].imag()),
                                                      uint16_t(buf[2].real()), uint16_t(buf[2].imag()), C.rx) : 0;
            if (m == 1 || m == 2) { C.mapping = m; std::snprintf(line, sizeof line, "E %d mapping %d", C.rx, m); meta.push(line); }
            else if (m == 3) { C.mapping = 3; ++C.ambiguous; return; }
        }
        const int mp = (C.mapping == 1 || C.mapping == 2) ? C.mapping : 1;
        w.resize(n);
        for (size_t i = 0; i < n; ++i) w[i] = v4::word(uint16_t(buf[i].real()), uint16_t(buf[i].imag()), mp);
        bool ok, rb;
        { std::lock_guard<std::mutex> l(C.mu); ok = C.rc->packet(w.data(), n, fr); rb = rebase_check(); }
        if (rb) invalidate("frame numbering re-based (gap / epoch / frame-number jump)");
        const clk::time_point pn = clk::now();
        if (ok) last_ok = pn;
        if (n >= 3 && C.rate.load() > 1e6 && !plim.allow(pn)) ++C.p_skip;   // > 1 MS/s only; counted (S line p_skip=)
        else if (n >= 3) {
            const int k = v4::popc16(w[0] & 0xFFFFu);
            std::snprintf(line, sizeof line, "P %d %u %u %02x %u %zu %04x %s", C.rx, w[2] >> 24, (w[2] >> 16) & 255u,
                          (w[2] >> 8) & 255u, w[1], k ? (n - 3) / size_t(k) : size_t(0), w[0] & 0xFFFFu, ok ? "ok" : "REJECTED");
            meta.push(line);
        }
        emit(false);
    };
    auto halt_wanted = [&]() { std::lock_guard<std::mutex> l(C.rq_mu); return C.rq_halt; };
    // silence pacing in steps of EMIT_CHUNK_FRAMES zero frames (v5::pace_steps; at 40 MS/s one unbounded call could
    // append 2 s = 10 M frames = 640 MB). A pacing tick stops early for a halt request or shutdown: the rest is owed and
    // goes out at the next tick (Recon recomputes it from the frame counter). A flush (inside halt) always completes.
    // t_empty = when the socket was last seen empty. The lag protects packets in flight only if FRAME_COUNT is read
    // soon after that; the read waits on g_ctl (other chain, GUI commands) and the CPU, so a pacing tick whose read
    // came more than half the lag later is skipped (counted: S line tick_skip=; review 2026-10-28 cycle 3 #2).
    auto tick = [&](bool flush, clk::time_point t_empty) {
        const uint32_t fc = uint32_t(reg_rd(C, RB_FRAME_COUNT));
        last_tick = clk::now();
        if (!flush) {
            const double d = std::chrono::duration<double>(last_tick - t_empty).count(), lag = C.rc->lag_frames() / C.rc->frame_rate();
            const uint64_t us = uint64_t(d * 1e6); if (us > C.tick_delay_us_max) C.tick_delay_us_max = us;
            if (d > lag / 2) { ++C.tick_skip; return; }
        }
        v5::pace_steps(flush, [&]() {
            bool rb; uint64_t left;
            { std::lock_guard<std::mutex> l(C.mu);
              left = flush ? C.rc->flush_to(fc, fr, v5::EMIT_CHUNK_FRAMES) : C.rc->tick(fc, fr, v5::EMIT_CHUNK_FRAMES);
              rb = rebase_check(); }
            if (rb && !flush) invalidate("frame numbering re-based in silence pacing");
            return left;
        }, emit, [&]() { return !run || halt_wanted(); });
    };
    auto take = [&](size_t n) -> bool {
        using E = uhd::rx_metadata_t;
        if (md.error_code == E::ERROR_CODE_TIMEOUT) return false;
        if (md.error_code == E::ERROR_CODE_OVERFLOW) { ++C.uhd_ovf; if (C.running) invalidate("UHD overflow"); }
        else if (md.error_code == E::ERROR_CODE_LATE_COMMAND) { ++C.uhd_late; if (C.running) invalidate("late command"); C.need_resync = true; return true; }
        else if (md.error_code != E::ERROR_CODE_NONE) { ++C.uhd_err; return true; }
        if (n) packet(n);
        return true;
    };
    auto halt = [&]() -> std::string {           // stop, short drain, flush to FRAME_COUNT
        const double t0 = host_s();
        { uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); c.stream_now = true;
          std::lock_guard<std::mutex> l(g_ctl); C.st->issue_stream_cmd(c); }
        // packets of this epoch still in flight are taken; anything later is dropped by its epoch
        int idle = 0;
        while (idle < 2 && (host_s() - t0) * 1e3 < o.drain_ms) {
            const size_t n = C.st->recv(&buf.front(), buf.size(), md, 0.005, true);
            if (take(n)) idle = 0; else ++idle;
        }
        const bool cut = idle < 2;
        if (cut) ++C.drain_cut;
        if (C.running) tick(true, clk::now());
        C.running = false; C.armed = false; C.pad_pending = 0;   // a pad not yet taken belongs to the old epoch
        char b[120]; std::snprintf(b, sizeof b, "halted in %.1f ms%s", (host_s() - t0) * 1e3,
                                   cut ? " (drain cut at --drain-ms, packets still arriving)" : "");
        return b;
    };

    while (run) {
        bool h = false; uint64_t taken = 0;
        { std::lock_guard<std::mutex> l(C.rq_mu); h = C.rq_halt; C.rq_halt = false; taken = C.rq_seq; }
        if (h) {
            const std::string r = halt();
            { std::lock_guard<std::mutex> l(C.rq_mu); C.rq_res = r; C.done_seq = taken; }
            C.rq_cv.notify_all();
        }
        if (C.armed.exchange(false)) {
            const long long p = C.pad_pending.exchange(0);
            if (p > 0) {                             // in steps: a 40 MS/s pad can be ~10^5..10^6 frames
                C.pad_total += p;
                for (long long left = p; left > 0; ) {
                    const long long k = std::min<long long>(left, (long long)v5::EMIT_CHUNK_FRAMES);
                    fr.resize(fr.size() + size_t(k) * 16u, 0u); left -= k; emit(false);
                }
            }
            C.running = true;
        }
        if (!C.running) {
            emit(true);
            std::unique_lock<std::mutex> l(C.rq_mu);
            C.rq_cv.wait_for(l, std::chrono::milliseconds(5), [&] { return C.rq_halt || C.armed || !run; });
            continue;
        }
        const size_t n = C.st->recv(&buf.front(), buf.size(), md, 0.01, true);
        // pace on a recv timeout (the socket is empty). Above 1 MS/s also when packets keep coming but none was ACCEPTED
        // for 10 ms (rejected, stale, ambiguous, UHD errors): otherwise the first accepted packet would fill the whole gap
        // in one call (review 2026-10-28 cycle 2 #5) -- but only after a non-blocking recv shows the socket empty, so
        // accepted packets queued behind such a burst are never zero-filled (cycle 3 #3).
        const clk::time_point tn = clk::now();
        if (!take(n)) tick(false, tn);
        else if (C.rate.load() > 1e6 && tn - last_ok >= std::chrono::milliseconds(10) && tn - last_tick >= std::chrono::milliseconds(10)) {
            const size_t n2 = C.st->recv(&buf.front(), buf.size(), md, 0.0, true);
            const clk::time_point t2 = clk::now();
            if (!take(n2)) tick(false, t2);
        }
    }
    if (C.running) halt();
    emit(true);
}

static void chain_thread(Chain& C, MetaQ& meta, std::atomic<bool>& run, const Opt& o)
{
    try { chain_body(C, meta, run, o); }
    catch (const std::exception& e) {
        C.fault = true; C.running = false;
        say("  [rx%d] *** FAULT, chain stopped: %s\n", C.rx, e.what());
        meta.push("E " + std::to_string(C.rx) + " FAULT " + e.what());
        try { uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); c.stream_now = true;
              std::lock_guard<std::mutex> l(g_ctl); C.st->issue_stream_cmd(c); } catch (...) {}
        std::lock_guard<std::mutex> l(C.rq_mu); C.rq_res = "ERR chain thread stopped after a fault"; C.done_seq = C.rq_seq; C.rq_cv.notify_all();
    }
}

// ------------------------------------------------------------------------------------------ device glue
struct UhdSw : v5::SwBackend {                  // radio 0 port 0 settings bus (fp_uart_x300)
    uhd::rfnoc::radio_ctrl::sptr radio;
    void write(uint32_t a, uint32_t d) override { std::lock_guard<std::mutex> l(g_ctl); radio->sr_write(a, d, 0); }
    void write_at(uint32_t a, uint32_t d, double t0) override {
        std::lock_guard<std::mutex> l(g_ctl);
        radio->set_command_time(uhd::time_spec_t::from_ticks(v5::ticks(t0), v5::TICK_HZ), 0);
        try { radio->sr_write(a, d, 0); } catch (...) { radio->clear_command_time(0); throw; }
        radio->clear_command_time(0);
    }
    uint64_t read(uint32_t a) override { std::lock_guard<std::mutex> l(g_ctl); return radio->user_reg_read64(a, 0); }
    double rate() override { return MASTER_CLOCK; }
};

struct Io : v5::GroupIO {
    std::vector<std::unique_ptr<Chain>>& C; uhd::rfnoc::radio_ctrl::sptr r0; uhd::property_tree::sptr tree;
    v5::Switch& sw; MetaQ& meta;
    long long rid = 0;                           // restart id of the A-B pair key (+1 per successful restart)
    Io(std::vector<std::unique_ptr<Chain>>& c, uhd::rfnoc::radio_ctrl::sptr r, uhd::property_tree::sptr t, v5::Switch& s, MetaQ& m)
        : C(c), r0(r), tree(t), sw(s), meta(m) {}
    size_t n() const override { return C.size(); }
    std::string halt_all() override {
        std::vector<size_t> all(C.size()); for (size_t i = 0; i < C.size(); ++i) all[i] = i;
        return halt_set(all);
    }
    // MON: halt one chain; the others keep streaming. Its frames no longer pair with anyone's (pairs off for all).
    std::string halt_one(size_t k) { return halt_set({ k }); }
    std::string halt_set(const std::vector<size_t>& set) {
        // no pair key while stopping: frames of an aborted (late) start or of the old epoch's tail must never pair
        for (auto& c : C) { std::lock_guard<std::mutex> l(c->ep_mu); c->ep_rid = -1; }
        std::vector<uint64_t> my(C.size());
        std::string err;
        for (size_t i : set) {                            // every live chain is halted, even if another is in FAULT
            if (C[i]->fault) { err += "rx" + std::to_string(C[i]->rx) + " is in FAULT; "; continue; }
            std::lock_guard<std::mutex> l(C[i]->rq_mu); C[i]->rq_halt = true; my[i] = ++C[i]->rq_seq; C[i]->rq_cv.notify_all();
        }
        for (size_t i : set) {
            if (C[i]->fault) continue;
            std::unique_lock<std::mutex> l(C[i]->rq_mu);
            if (!C[i]->rq_cv.wait_for(l, std::chrono::seconds(3), [&] { return C[i]->done_seq >= my[i]; }))
                err += "rx" + std::to_string(C[i]->rx) + " halt timeout; ";
            else if (C[i]->rq_res.compare(0, 3, "ERR") == 0) err += C[i]->rq_res + "; ";
        }
        return err;
    }
    int soft_reset(size_t i) override {
        Chain& c = *C[i];
        const unsigned e0 = unsigned(reg_rd(c, RB_STATUS) >> 56);
        reg_wr(c, SR_SOFT_RESET, 1);
        for (int k = 0; k < 20; ++k) {
            const uint64_t s1 = reg_rd(c, RB_STATUS), fc = reg_rd(c, RB_FRAME_COUNT);
            const unsigned e1 = unsigned(s1 >> 56);
            if (e1 == ((e0 + 1u) & 255u) && fc == 0) {
                std::lock_guard<std::mutex> l(c.mu); c.rc->restart(int(e1)); c.frame0 = c.rc->emitted() + c.pad_total.load();
                return int(e1);
            }
            std::this_thread::sleep_for(std::chrono::microseconds(250));
        }
        return -1;
    }
    double dev_now() override { std::lock_guard<std::mutex> l(g_ctl); return r0->get_time_now().get_real_secs(); }
    // device time read back through every radio of `set` (all chains if empty), latest returned; each radio's own
    // reading is kept in `reads` (its 64-bit timekeeper, in ticks) for the T telemetry line
    std::vector<std::pair<std::string, long long>> reads;
    double dev_now_set(const std::vector<size_t>& set) {
        double t = -1; std::vector<uhd::rfnoc::radio_ctrl*> seen; reads.clear();
        for (size_t i = 0; i < C.size(); ++i) {
            if (!set.empty() && std::find(set.begin(), set.end(), i) == set.end()) continue;
            Chain& c = *C[i];
            if (std::find(seen.begin(), seen.end(), c.radio.get()) != seen.end()) continue;
            seen.push_back(c.radio.get());
            uhd::time_spec_t ts; { std::lock_guard<std::mutex> l(g_ctl); ts = c.radio->get_time_now(); }
            reads.emplace_back(c.radio->get_block_id().get_local(), ts.to_ticks(v5::TICK_HZ));
            t = std::max(t, ts.get_real_secs());
        }
        return t;
    }
    double dev_now_all() override { return dev_now_set({}); }
    double host_now() override { return host_s(); }
    double tune(size_t i, double hz) override {
        Chain& c = *C[i]; std::lock_guard<std::mutex> l(g_ctl);
        const double f = c.radio->set_rx_frequency(hz, c.rport); c.lo = f; c.lo_req = hz; return f;
    }
    int lo_locked(size_t i) override {
        Chain& c = *C[i]; if (c.lock_path.empty()) return -1;
        std::lock_guard<std::mutex> l(g_ctl);
        return tree->access<uhd::sensor_value_t>(c.lock_path).get().to_bool() ? 1 : 0;
    }
    double set_rate(size_t i, double sps) override {
        Chain& c = *C[i]; double got;
        const double d = std::max(DDC_MIN_DECIM, std::round(MASTER_CLOCK / sps));
        { std::lock_guard<std::mutex> l(g_ctl);
          c.ddc->set_arg<double>("output_rate", MASTER_CLOCK / d, 0); got = c.ddc->get_arg<double>("output_rate", 0); }
        if (got > CORE_MAX_SPS)                // never expected (divider >= 3): refuse rather than overrun the core
            throw std::runtime_error("DDC chose " + std::to_string(got / 1e6) + " MS/s > channelizer core limit 71.43 MS/s");
        c.rate = got;
        { std::lock_guard<std::mutex> l(c.mu);
          const double lag_s = g_lag_auto ? v5::auto_lag_s(got) : g_lag_ms / 1000.0;
          c.rc->set_lag_s(lag_s); c.rc->set_max_gap_s(v5::max_gap_for(g_max_gap_s, got / 8.0, lag_s)); c.rc->set_frame_rate(got / 8.0); }
        return got;
    }
    std::string timed_pair(double t0, uint8_t byte) override { return sw.begin_pair(byte, t0); }
    std::string pair_done() override { return sw.pair_done(); }
    void start_at(size_t i, double T) override {
        uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS);
        c.stream_now = false; c.time_spec = uhd::time_spec_t::from_ticks(v5::ticks(T), v5::TICK_HZ);
        std::lock_guard<std::mutex> l(g_ctl); C[i]->st->issue_stream_cmd(c);
    }
    void run(size_t i, int epoch, double T) override {
        // every chain's gate frame 0 must land on the same OUTPUT frame index: the chains stopped at slightly
        // different times (untimed stops), so the ones behind get zero frames first (capped: see pad_ok)
        long long mx = 0; for (auto& o : C) mx = std::max(mx, o->frame0.load());
        Chain& c = *C[i];
        const long long pad = mx - c.frame0.load();
        // at most max(16384 frames, 50 ms at this rate). 16384 alone (the cap until 2026-10-28) is 3.3 ms at 40 MS/s.
        // Measured on hardware 2026-10-28 at 40-50 MS/s: pads up to 290,674 frames (46.5 ms at 50 MS/s) after automatic
        // restarts -- the chains stop untimed and the main loop notices need_resync only every 100 ms. The pad is emitted
        // in EMIT_CHUNK_FRAMES steps right after the timed start while recv() waits: ~3 ms per 250 k frames with no
        // subscriber, up to ~35 ms with a busy CPU (bench part A / B). Up to 2.6 MS/s the cap is the old 16384. Larger
        // offsets are refused with the WARN below, as before (review 2026-10-28 cycle 2 #4, cycle 3 #5: accepted
        // trade-off; at 66.67 MS/s a pad near the cap can outlast UHD's receive window).
        const double fps = c.rate.load() / 8.0;
        const bool pad_ok = pad > 0 && double(pad) <= std::max(16384.0, fps * 0.05);
        c.pad_pending = pad_ok ? pad : 0;
        if (pad_ok) c.frame0 = mx;
        else if (pad > 0) meta.push("E " + std::to_string(c.rx) + " WARN output streams not re-aligned (pad of " + std::to_string(pad) +
                                    " frames refused): use the C lines' out_frame0 to align; the A-B pairs are unaffected");
        if (i == 0) ++rid;                       // one restart id for every chain of this restart
        { std::lock_guard<std::mutex> l(c.ep_mu); c.ep_rid = rid; c.ep_frame0 = c.frame0.load(); }
        c.epoch = epoch; c.T = T; c.need_resync = false; c.armed = true;
        { std::lock_guard<std::mutex> l(c.rq_mu); } c.rq_cv.notify_all();
    }
    // MON: chain k restarted on its own -- no re-alignment pad against the others, no A-B pairs
    void run_alone(size_t k, int epoch, double T) {
        Chain& c = *C[k];
        c.pad_pending = 0;
        { std::lock_guard<std::mutex> l(c.ep_mu); c.ep_rid = -1; }
        c.epoch = epoch; c.T = T; c.need_resync = false; c.armed = true;
        { std::lock_guard<std::mutex> l(c.rq_mu); } c.rq_cv.notify_all();
    }
    void sleep_s(double s) override { std::this_thread::sleep_for(std::chrono::duration<double>(s)); }
};

// MON: the restart sequence of coherent.hpp applied to ONE chain (index k); the other chains are not touched
struct OneIo : v5::GroupIO {
    Io& io; size_t k;
    OneIo(Io& i, size_t kk) : io(i), k(kk) {}
    size_t n() const override { return 1; }
    std::string halt_all() override { return io.halt_one(k); }
    int soft_reset(size_t) override { return io.soft_reset(k); }
    double dev_now() override { return io.dev_now_set({ k }); }      // this chain's own radio
    double dev_now_all() override { return io.dev_now_set({ k }); }
    double host_now() override { return host_s(); }
    double tune(size_t, double hz) override { return io.tune(k, hz); }
    int lo_locked(size_t) override { return io.lo_locked(k); }
    double set_rate(size_t, double sps) override { return io.set_rate(k, sps); }
    std::string timed_pair(double, uint8_t) override { return "the antenna switch is common to all chains (group restart only)"; }
    std::string pair_done() override { return ""; }
    void start_at(size_t, double T) override { io.start_at(k, T); }
    void run(size_t, int epoch, double T) override { io.run_alone(k, epoch, T); }
    void sleep_s(double s) override { io.sleep_s(s); }
};

// ------------------------------------------------------------------------------------------ the group
struct Group {
    std::vector<std::unique_ptr<Chain>>& C; Io& io; v5::Switch& sw; MetaQ& meta; const Opt& o;
    v5::Timing tm, tm_hop;                        // tm_hop: MON single-chain restarts (their late retries do not touch tm)
    std::mutex mu;                               // one group operation at a time (both control ports, auto-resync)
    std::atomic<bool> running{false}, want{false};   // want: the operator asked for streaming (auto recovery)
    std::atomic<int> restarts{0}, failures{0}, autos{0};
    std::atomic<int> mode{v5::COH};              // COH / MON / DF (v5_cmd.hpp); changed only under mu
    std::deque<double> auto_times;
    v5::Series s_cmd_T, s_slack, s_halt, s_lock, s_sw, s_off;
    std::string last_R = "no restart yet";
    Group(std::vector<std::unique_ptr<Chain>>& c, Io& i, v5::Switch& s, MetaQ& m, const Opt& op)
        : C(c), io(i), sw(s), meta(m), o(op) {
        tm.margin_s = o.margin_ms / 1e3; tm.lo_min_s = o.lo_min_ms / 1e3; tm.sw_settle_s = o.sw_settle_ms / 1e3;
        tm_hop = tm;
    }

    // after T: frame counters running? and the frame-counter offset of every chain against chain 0
    std::string observe(const v5::Record& r) {
        const double wait = r.T - io.dev_now() + 0.001;
        if (wait > 0 && wait < 1.0) io.sleep_s(wait);
        std::ostringstream os; bool all = true;
        for (size_t i = 0; i < C.size(); ++i) {
            const double t0 = host_s(); uint64_t fc = 0;
            while ((fc = reg_rd(*C[i], RB_FRAME_COUNT)) == 0 && host_s() - t0 < 0.05) io.sleep_s(0.0002);
            os << " fc" << C[i]->rx << "=" << fc;
            if (fc == 0) { all = false; C[i]->need_resync = true; os << " START_NOT_SEEN_rx" << C[i]->rx; }
        }
        if (!all) { observe_ok = false; return os.str(); }
        if (C.size() > 1) {
            os << " fc_offset_frames=";
            for (size_t i = 1; i < C.size(); ++i) {
                std::vector<double> d;
                for (int k = 0; k < 5; ++k) {
                    const double a = double(reg_rd(*C[0], RB_FRAME_COUNT)), b = double(reg_rd(*C[i], RB_FRAME_COUNT)),
                                 a2 = double(reg_rd(*C[0], RB_FRAME_COUNT));
                    d.push_back(b - 0.5 * (a + a2));
                }
                std::sort(d.begin(), d.end());
                const double off = d[d.size() / 2];
                s_off.add(off);
                char b[40]; std::snprintf(b, sizeof b, "%s%.1f", i > 1 ? "," : "", off); os << b;
            }
        }
        return os.str();
    }

    std::string cline(Chain& cp, const v5::Record& r) {
        char b[220]; std::snprintf(b, sizeof b, "C %d epoch=%d T=%.9f T_ticks=%lld rate=%.0f lo=%.0f out_frame0=%lld",
            cp.rx, cp.epoch.load(), r.T, v5::ticks(r.T), cp.rate.load(), cp.lo.load(), cp.frame0.load());
        return b;
    }
    std::string rline(const v5::Record& r, bool start, bool ok, const std::string& obs, const std::string& extra) {
        char b[800];
        std::snprintf(b, sizeof b, "R why=%s ok=%d tries=%d start=%d halt_ms=%.2f rate_ms=%.2f tune_ms=%.2f lock_ms=%.2f lock=%d "
            "reset_ms=%.2f sw_ms=%.2f sched_ms=%.2f cmd_to_T_ms=%.2f slack_ms=%.3f margin_ms=%.1f T=%.9f T0=%.9f mode=%s%s%s%s%s",
            r.why.c_str(), int(ok), r.tries, int(start), r.halt_ms, r.rate_ms, r.tune_ms, r.lock_ms, r.lock_state, r.reset_ms,
            r.sw_ms, r.sched_ms, r.cmd_to_T_ms, r.slack_ms, r.margin_s * 1e3, r.T, r.T0, v5::mode_name(mode), extra.c_str(), obs.c_str(),
            r.err.empty() ? "" : " err=", r.err.c_str());
        return b;
    }
    uint64_t late_sum() { uint64_t n = 0; for (auto& c : C) n += c->uhd_late.load(); return n; }

    // MON, chain k alone after its start: its frame counter must run (the others are not touched)
    std::string observe_one(size_t k, const v5::Record& r, bool& ok) {
        const double wait = r.T - io.dev_now() + 0.001;
        if (wait > 0 && wait < 1.0) io.sleep_s(wait);
        const double t0 = host_s(); uint64_t fc = 0;
        while ((fc = reg_rd(*C[k], RB_FRAME_COUNT)) == 0 && host_s() - t0 < 0.05) io.sleep_s(0.0002);
        std::ostringstream os; os << " fc" << C[k]->rx << "=" << fc;
        if (fc == 0) { ok = false; C[k]->need_resync = true; os << " START_NOT_SEEN_rx" << C[k]->rx; }
        return os.str();
    }
    // MON: restart chain k alone (same sequence as the group restart, coherent.hpp, on one chain); mu held
    std::string hop_locked(size_t k, v5::Change c, double t_cmd) {
        Chain& ck = *C[k];
        if (mode != v5::MON) {                         // the mode changed meanwhile (e.g. to DF): never restart one chain alone
            if (running && c.start) ck.need_resync = true;   // -> the main loop does a coherent restart of all
            return "ERR the mode is " + std::string(v5::mode_name(mode)) + " now: single-chain restarts are MON only";
        }
        c.sw = false; c.rate_rx = -1; c.tune_rx = -1;   // OneIo holds one chain
        c.start = c.start && (running || want);
        OneIo one(io, k);
        v5::Record r; std::string obs; bool ok = true;
        try {
            r = v5::restart(one, c, tm_hop, t_cmd);
            if (r.ok && c.start) obs = observe_one(k, r, ok);
        } catch (const std::exception& e) {
            r.ok = false; r.why = c.why; r.err = std::string("exception: ") + e.what();
            try { io.halt_one(k); } catch (...) {}
        }
        ++restarts; if (!r.ok || !ok) ++failures;
        if ((!r.ok || !ok) && running && c.start) ck.need_resync = true;   // retried by the main loop (automatic-restart budget)
        if (r.ok && c.start) {
            s_cmd_T.add(r.cmd_to_T_ms); s_slack.add(r.slack_ms); s_halt.add(r.halt_ms);
            if (r.lock_ms >= 0) s_lock.add(r.lock_ms);
            meta.push(cline(ck, r));
        }
        const std::string b = rline(r, c.start, r.ok && ok, obs, " chain=rx" + std::to_string(ck.rx));
        last_R = b; meta.push(b); say("  %s\n", b.c_str());
        if (!r.ok) return "ERR " + r.err;
        char s[260];
        if (!c.start) std::snprintf(s, sizeof s, "OK %s rx%d applied (group stopped: no stream started)", c.why.c_str(), ck.rx);
        else std::snprintf(s, sizeof s, "OK %s rx%d: restarted alone at T=%.6f s (others untouched), command->T %.2f ms, slack %.2f ms%s",
                           c.why.c_str(), ck.rx, r.T, r.cmd_to_T_ms, r.slack_ms, obs.c_str());
        return s;
    }
    std::string hop(size_t k, const v5::Change& c, double t_cmd, long long until_ms = 0) {
        std::lock_guard<std::mutex> l(mu);
        const std::string ex = v5::expired(until_ms, unix_ms());
        if (!ex.empty()) return ex;
        return hop_locked(k, c, t_cmd);
    }
    // MON look lists: hop every chain whose dwell is over to its next look (called every 20 ms)
    void scan_tick() {
        std::lock_guard<std::mutex> l(mu);
        if (mode != v5::MON || !running) return;
        for (size_t k = 0; k < C.size(); ++k) {
            Chain& c = *C[k];
            if (c.looks.empty() || c.fault || host_s() < c.look_next) continue;
            const size_t idx = size_t(c.look_idx + 1) % c.looks.size();
            const v5::Look L = c.looks[idx];
            if (c.looks.size() == 1 && c.look_idx == 0) { c.look_next = host_s() + L.dwell_s; continue; }   // one look: stay
            v5::Change ch; ch.why = "look"; ch.tune = true; ch.lo_hz = L.lo;
            const double d = std::max(DDC_MIN_DECIM, std::round(MASTER_CLOCK / L.bw));
            if (std::fabs(MASTER_CLOCK / d - c.rate.load()) > 0.5) { ch.rate = true; ch.rate_sps = L.bw; }
            const std::string rp = hop_locked(k, ch, host_s());
            const bool ok = rp.compare(0, 2, "OK") == 0 && rp.find("START_NOT_SEEN") == std::string::npos;
            if (ok) { c.look_idx = int(idx); c.look_at = int(idx); c.look_next = host_s() + L.dwell_s; }
            else c.look_next = host_s() + 1.0;          // failed: the SAME look again in 1 s (index not advanced)
            char b[300]; std::snprintf(b, sizeof b, "L %d idx=%zu n=%zu lo=%.0f rate=%.0f dwell_ms=%.0f T=%.9f ok=%d",
                c.rx, idx, c.looks.size(), c.lo.load(), c.rate.load(), L.dwell_s * 1e3, c.T.load(), int(ok));
            meta.push(b);
        }
    }

    bool observe_ok = true;
    std::string go(v5::Change c, double t_cmd, long long until_ms = 0) {
        std::lock_guard<std::mutex> l(mu);
        const std::string ex = v5::expired(until_ms, unix_ms());     // re-checked after waiting for the group
        if (!ex.empty()) return ex;
        if (c.why == "start") want = true;
        c.start = c.start && (running || want);
        v5::Record r; std::string obs;
        const uint64_t late0 = late_sum();
        std::vector<std::pair<std::string, long long>> reads;
        try {
            r = v5::restart(io, c, tm, t_cmd);
            reads = io.reads;                          // each radio's timekeeper, read back after the last start command
            observe_ok = true;
            if (r.ok && c.start) obs = observe(r);
        } catch (const std::exception& e) {            // a UHD error mid-restart: never leave a partial group
            r.ok = false; r.why = c.why; r.err = std::string("exception: ") + e.what();
            try { io.halt_all(); } catch (...) {}
        }
        ++restarts; if (!r.ok || !observe_ok) ++failures;
        if (!r.ok) running = false;
        if (r.ok && c.start) running = true;
        if (r.ok && c.start) {
            s_cmd_T.add(r.cmd_to_T_ms); s_slack.add(r.slack_ms); s_halt.add(r.halt_ms);
            if (r.lock_ms >= 0) s_lock.add(r.lock_ms);
            if (r.T0 >= 0) s_sw.add(r.sw_ms);
            for (auto& cp : C) meta.push(cline(*cp, r));
        }
        if (r.ok && c.start) {
            // start telemetry, every value read from the device except T (commanded): the tick read through Radio_0
            // just before the start commands left the host, each radio's timekeeper read back AFTER its start command
            // (same control path, so the command was queued by then), late-command errors the radios sent back, and
            // the channelizer frame counters (RB 134) once every chain runs
            std::ostringstream t;
            t << "T rid=" << io.rid << " ok=" << int(observe_ok) << " mode=" << v5::mode_name(mode) << " why=" << r.why << " tries=" << r.tries
              << " T_ticks=" << v5::ticks(r.T) << " sent_after_tick=" << v5::ticks(r.dev_before) << " in_radio_by=";
            for (size_t k = 0; k < reads.size(); ++k) t << (k ? "," : "") << reads[k].first << ":" << reads[k].second;
            t << " late_err=" << (late_sum() - late0) << " lo=";
            for (size_t k = 0; k < C.size(); ++k) t << (k ? "," : "") << "rx" << C[k]->rx << ":" << (long long)std::llround(C[k]->lo.load());
            t << " rate=";
            for (size_t k = 0; k < C.size(); ++k) t << (k ? "," : "") << "rx" << C[k]->rx << ":" << (long long)std::llround(C[k]->rate.load());
            t << obs;
            meta.push(t.str()); say("  %s\n", t.str().c_str());
        }
        const std::string b = rline(r, c.start, r.ok && observe_ok, obs, "");
        last_R = b; meta.push(b);
        say("  %s\n", b.c_str());
        if (!r.ok) return "ERR " + r.err;
        char s[220];
        if (!c.start) std::snprintf(s, sizeof s, "OK %s applied (group stopped: no stream started)", c.why.c_str());
        else std::snprintf(s, sizeof s, "OK %s: coherent start at T=%.6f s, command->T %.2f ms, slack %.2f ms%s",
                           c.why.c_str(), r.T, r.cmd_to_T_ms, r.slack_ms, obs.c_str());
        return s;
    }
    std::string stop() {
        std::lock_guard<std::mutex> l(mu);
        want = false;
        std::string e;
        try { e = io.halt_all(); } catch (const std::exception& x) { e = std::string("exception: ") + x.what(); }
        running = false;
        meta.push("E all stop " + (e.empty() ? std::string("ok") : e));
        return e.empty() ? "OK stopped" : "ERR " + e;
    }
    std::string g_line(int t) {                         // the per-second group line, read under the group lock
        std::lock_guard<std::mutex> l(mu);
        char g[700];
        std::snprintf(g, sizeof g, "G t=%d mode=%s running=%d want=%d sw=%s sw_byte=%s restarts=%d failures=%d autos=%d margin_ms=%.1f cmd_to_T=[%s] off=[%s]",
            t, v5::mode_name(mode), int(running.load()), int(want.load()), sw.known ? antsw::mask_name(sw.cur_byte).c_str() : "unknown",
            sw.known ? antsw::hex32(sw.cur_byte).substr(6).c_str() : "--", restarts.load(), failures.load(), autos.load(),
            tm.margin_s * 1e3, s_cmd_T.text("ms").c_str(), s_off.text("frames").c_str());
        return g;
    }
};

static std::string sw_reply(v5::Switch& sw, const std::string& base) {
    if (base.compare(0, 2, "OK") != 0) return base;
    char b[120]; std::snprintf(b, sizeof b, "OK ant=%s byte=%02x frames=%u ", antsw::mask_name(sw.cur_byte).c_str(),
                               sw.cur_byte, sw.last_status & 0xFFFF);
    return b + base.substr(3);
}

static std::string exec5(Group& G, const v5::Cmd& c, double t_cmd)
{
    using v5::Cmd;
    if (c.t == Cmd::BAD) return "ERR " + c.err;
    const std::string ex = v5::expired(c.until_ms, unix_ms());
    if (!ex.empty()) return ex;
    auto& C = G.C;
    if (c.t == Cmd::PING) return "OK pong";
    if (c.t == Cmd::STATUS) {
        std::lock_guard<std::mutex> gl(G.mu);
        std::ostringstream os; os << "OK mode=" << v5::mode_name(G.mode) << " running=" << G.running.load() << " sw=" << G.sw.describe() << ";";
        for (auto& a : C) os << " rx" << a->rx << " running=" << a->running.load() << " rate=" << a->rate.load()
                             << " lo=" << a->lo.load() << " gain=" << a->gain.load() << " thr_db=" << a->thr_db.load()
                             << " epoch=" << a->epoch.load() << " frames_out=" << a->out_frames.load()
                             << " look=" << a->look_at.load() << "/" << a->look_n.load() << ";";
        return os.str();
    }
    { const std::string no = v5::mode_refuses(G.mode, c); if (!no.empty()) return no; }
    auto link_err = [&](double tot) -> std::string {
        if (tot <= g_link_sps) return "";
        char e[160]; std::snprintf(e, sizeof e, "total %.2f MS/s > %.1f MS/s (%s with every channel active)",
                                   tot / 1e6, g_link_sps / 1e6, g_link_sps > LINK_1G_SPS ? "10 GbE" : "1 GbE");
        return e;
    };
    auto idx_of = [&](int rx) -> int { for (size_t i = 0; i < C.size(); ++i) if (C[i]->rx == rx) return int(i); return -1; };
    auto any_scan = [&]() { for (auto& a : C) if (a->look_n.load() > 0) return true; return false; };
    if (c.t == Cmd::MODE) {
        if (c.mode == v5::DF) {
            v5::Change ch; ch.why = "mode_df";
            ch.tune = true; ch.tune_rx = -1; ch.lo_hz = c.lo > 0 ? c.lo : C[0]->lo_req.load();
            ch.rate = true; ch.rate_rx = -1; ch.rate_sps = c.val > 0 ? c.val : C[0]->rate.load();
            const std::string le = link_err(v5::ddc_rate(ch.rate_sps) * double(C.size()));
            if (!le.empty()) return "ERR mode df: " + le;
            int old_mode; std::vector<std::vector<v5::Look>> old_looks;
            { std::lock_guard<std::mutex> l(G.mu);
              old_mode = G.mode;
              for (auto& a : C) { old_looks.push_back(a->looks); a->looks.clear(); a->look_idx = -1; a->look_n = 0; a->look_at = -1; }
              G.mode = v5::DF; }
            const std::string r = G.go(ch, t_cmd, c.until_ms);
            if (r.compare(0, 2, "OK") != 0) {          // not applied: back to the previous mode and look lists
                std::lock_guard<std::mutex> l(G.mu);
                G.mode = old_mode;
                // the failed restart may already have set the DF rate on every chain: the old look lists come back only
                // if they still fit the link next to the chains' CURRENT rates (review 2, 2026-10-28)
                double tot = 0;
                for (size_t i = 0; i < C.size(); ++i) tot += v5::peak_rate(old_looks[i], C[i]->rate.load());
                const bool fit = tot <= g_link_sps;
                for (size_t i = 0; i < C.size(); ++i) { if (fit) C[i]->looks = old_looks[i]; C[i]->look_idx = -1; C[i]->look_next = 0;
                    C[i]->look_n = int(C[i]->looks.size()); C[i]->look_at = -1; }
                const std::string why = fit ? "" : "; look lists dropped (they no longer fit the link at the chains' current rates)";
                G.meta.push(std::string("E all ERR mode DF not applied, back to ") + v5::mode_name(old_mode) + why + ": " + r);
                return r + " (mode stays " + v5::mode_name(old_mode) + why + "; LO/BW may already be DF's: check status)";
            }
            G.meta.push("E all mode DF: every chain on one LO and one BW, every start coherent (look lists cleared)");
            return r;
        }
        { std::lock_guard<std::mutex> l(G.mu);
          G.mode = c.mode;
          if (c.mode == v5::COH) for (auto& a : C) { a->looks.clear(); a->look_idx = -1; a->look_n = 0; a->look_at = -1; } }
        const std::string m = c.mode == v5::MON ? "mode MON: each chain its own LO and BW; a per-chain change restarts that chain only; look lists allowed"
                                                : "mode COH: every change is a coherent restart of all chains (look lists cleared)";
        G.meta.push("E all " + m); return "OK " + m;
    }
    if (c.t == Cmd::LOOK) {
        const int k = idx_of(c.rx);
        if (k < 0) return "ERR look: rx" + std::to_string(c.rx) + " is not streamed by this host (--ant)";
        std::lock_guard<std::mutex> l(G.mu);
        if (c.looks.empty()) {
            C[k]->looks.clear(); C[k]->look_idx = -1; C[k]->look_n = 0; C[k]->look_at = -1;
            G.meta.push("E " + std::to_string(c.rx) + " look off"); return "OK look rx" + std::to_string(c.rx) + " off (stays on its last look)";
        }
        if (G.mode != v5::MON) return "ERR look: MON mode only ('mode mon' first)";
        double tot = v5::peak_rate(c.looks, 0);
        for (size_t i = 0; i < C.size(); ++i) if (int(i) != k) tot += v5::peak_rate(C[i]->looks, C[i]->rate.load());
        const std::string le = link_err(tot);
        if (!le.empty()) return "ERR look: the widest looks together need " + le;
        double cyc = 0; for (const auto& L : c.looks) cyc += L.dwell_s;
        C[k]->looks = c.looks; C[k]->look_idx = -1; C[k]->look_next = 0; C[k]->look_n = int(c.looks.size()); C[k]->look_at = -1;
        char b[200]; std::snprintf(b, sizeof b, "look rx%d: %zu looks, cycle %.1f s (first hop now)", c.rx, c.looks.size(), cyc);
        G.meta.push(std::string("E ") + std::to_string(c.rx) + " " + b); return std::string("OK ") + b;
    }
    std::vector<Chain*> tg;
    for (auto& a : C) if (c.rx < 0 || a->rx == c.rx) tg.push_back(a.get());
    if (tg.empty()) return "ERR rx " + std::to_string(c.rx) + " is not streamed by this host (--ant)";
    char b[200];
    if (c.t == Cmd::THR) {
        const uint32_t raw = v4::thr_raw(c.val);
        for (Chain* a : tg) { reg_wr(*a, SR_THRESH_T, raw); a->thr_db = c.val; }
        std::snprintf(b, sizeof b, "thr %s %.2f raw %u", c.rx < 0 ? "all" : std::to_string(c.rx).c_str(), c.val, raw);
        G.meta.push(std::string("E all ") + b); return std::string("OK ") + b;
    }
    if (c.t == Cmd::GAIN) {
        double got = 0;
        for (Chain* a : tg) { std::lock_guard<std::mutex> l(g_ctl); got = a->radio->set_rx_gain(c.val, a->rport); a->gain = got; }
        std::snprintf(b, sizeof b, "gain %s %.1f", c.rx < 0 ? "all" : std::to_string(c.rx).c_str(), got);
        G.meta.push(std::string("E all ") + b); return std::string("OK ") + b;
    }
    if (c.t == Cmd::STOP) return G.stop();
    if (c.t == Cmd::XCH) {
        g_xch = int(c.val);
        std::snprintf(b, sizeof b, "xch %d (A-B pair stream: channel %d of rx%d and rx%d, frame-aligned)", int(c.val), int(c.val),
                      C[0]->rx, C.size() > 1 ? C[1]->rx : -1);
        G.meta.push(std::string("E all ") + b); return std::string("OK ") + b;
    }
    v5::Change ch;
    if (c.t == Cmd::START)  { ch.why = "start"; }
    if (c.t == Cmd::RESYNC) { ch.why = "resync"; }
    if (c.t == Cmd::BW) {
        int r_rx = -1;
        if (c.rx >= 0) {
            for (size_t i = 0; i < C.size(); ++i) if (C[i]->rx == c.rx) r_rx = int(i);
            if (r_rx < 0) return "ERR bw: chain rx" + std::to_string(c.rx) + " not in active group";
        }
        if (G.mode == v5::MON && r_rx < 0 && any_scan()) return "ERR bw all: a chain is scanning a look list ('look <rx> off' first)";
        double tot = 0;
        { std::lock_guard<std::mutex> l(G.mu);        // look lists are guarded by the group lock
          for (size_t i = 0; i < C.size(); ++i)
              tot += (r_rx < 0 || int(i) == r_rx) ? v5::ddc_rate(c.val)
                   : (G.mode == v5::MON ? v5::peak_rate(C[i]->looks, C[i]->rate.load()) : C[i]->rate.load()); }
        if (tot > g_link_sps) {
            char b_err[120];
            std::snprintf(b_err, sizeof b_err, "ERR bw: total %.2f MS/s > %.1f MS/s (%s with every channel active)",
                          tot / 1e6, g_link_sps / 1e6, g_link_sps > LINK_1G_SPS ? "10 GbE" : "1 GbE");
            return b_err;
        }
        ch.why = "bw"; ch.rate = true; ch.rate_sps = c.val; ch.rate_rx = r_rx;
    }
    if (c.t == Cmd::FREQ) { ch.why = "freq"; ch.tune = true; ch.lo_hz = c.val;
        ch.tune_rx = -1; if (c.rx >= 0) for (size_t i = 0; i < C.size(); ++i) if (C[i]->rx == c.rx) ch.tune_rx = int(i); }
    if (c.t == Cmd::ANT) { ch.why = "ant"; ch.sw = true; ch.sw_byte = c.mask; }
    if (G.mode == v5::MON && (c.t == Cmd::FREQ || c.t == Cmd::BW)) {
        if (c.rx < 0 && c.t == Cmd::FREQ && any_scan()) return "ERR freq all: a chain is scanning a look list ('look <rx> off' first)";
        if (c.rx >= 0) {                              // MON: this chain alone; the others keep streaming
            const int k = idx_of(c.rx);
            if (C[k]->look_n.load() > 0) return "ERR rx" + std::to_string(c.rx) + " is scanning a look list ('look " + std::to_string(c.rx) + " off' first)";
            ch.why = c.t == Cmd::FREQ ? "freq_rx" + std::to_string(c.rx) : "bw_rx" + std::to_string(c.rx);
            return G.hop(size_t(k), ch, t_cmd, c.until_ms);
        }
    }
    const std::string r = G.go(ch, t_cmd, c.until_ms);
    if (c.t != Cmd::ANT) return r;
    std::lock_guard<std::mutex> gl(G.mu);
    return sw_reply(G.sw, r);
}

// the antenna port (5570) speaks antsw_host's protocol
static std::string exec_sw(Group& G, const antsw::Cmd& c, double t_cmd)
{
    using antsw::Cmd;
    if (c.t == Cmd::BAD) return "ERR " + c.err;
    const std::string ex = v5::expired(c.until_ms, unix_ms());
    if (!ex.empty()) return ex;
    if (c.t == Cmd::PING) return "OK pong";
    if (c.t == Cmd::STATUS) {
        std::lock_guard<std::mutex> l(G.mu);
        if (!G.running) G.sw.status();                 // streams stopped: safe to read back
        return "OK " + G.sw.describe();
    }
    v5::Cmd v; v.t = v5::Cmd::ANT; v.mask = c.mask; v.until_ms = c.until_ms;
    return exec5(G, v, t_cmd);
}

static void serve(void* zc, std::atomic<bool>& run, const std::function<std::string(const std::string&, double)>& fn)
{
    char b[8192];                                  // a 64-item look list is ~1.7 kB
    while (run) {
        zmq_pollitem_t it{ zc, 0, ZMQ_POLLIN, 0 };
        if (zmq_poll(&it, 1, 200) <= 0) continue;
        const int n = zmq_recv(zc, b, sizeof b - 1, 0);
        if (n < 0) continue;
        const double t_cmd = host_s();
        b[std::min(n, int(sizeof b - 1))] = 0;
        int more = 0; size_t ml = sizeof more; zmq_getsockopt(zc, ZMQ_RCVMORE, &more, &ml);
        std::string rep;
        if (n > int(sizeof b - 1)) {               // zmq_recv truncated it: never act on a cut command
            rep = "ERR command longer than " + std::to_string(sizeof b - 1) + " bytes: ignored";
            if (more) { char junk[512]; do { zmq_recv(zc, junk, sizeof junk, 0); zmq_getsockopt(zc, ZMQ_RCVMORE, &more, &ml); } while (more); }
        } else if (more) {
            char junk[512];
            do { zmq_recv(zc, junk, sizeof junk, 0); zmq_getsockopt(zc, ZMQ_RCVMORE, &more, &ml); } while (more);
            rep = "ERR multipart requests are not supported";
        } else {
            try { rep = fn(b, t_cmd); } catch (const std::exception& e) { rep = std::string("ERR exception: ") + e.what(); }
        }
        zmq_send(zc, rep.data(), rep.size(), 0);
        say("  [%s] -> %s\n", b, rep.c_str());
    }
    zmq_close(zc);
}

// ------------------------------------------------------------------------------------------ options
static bool parse_list(const std::string& s, std::vector<int>& v) {
    v.clear(); std::string c;
    for (char ch : s + ",") {
        if (ch == ',') { if (c.empty()) return false; size_t p = 0; int x;
            try { x = std::stoi(c, &p); } catch (...) { return false; } if (p != c.size()) return false; v.push_back(x); c.clear(); }
        else c += ch;
    }
    return true;
}

static int parse_opts(int argc, char** argv, Opt& o)
{
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto nx = [&]() -> std::string { if (i + 1 >= argc) throw std::runtime_error(a + " needs a value"); return argv[++i]; };
        auto num = [&]() -> double { const std::string s = nx(); double v; if (!v5::parse_num(s, v)) throw std::runtime_error(a + ": not a number: " + s); return v; };
        auto inum = [&]() -> int { const double v = num(); if (v != std::floor(v) || std::fabs(v) > 1e6) throw std::runtime_error(a + " needs an integer (|n| <= 1e6)"); return int(v); };
        try {
            if (a == "--ant") { if (!parse_list(nx(), o.rx)) throw std::runtime_error("--ant: a list like 0,2"); }
            else if (a == "--freq") o.freq = num();
            else if (a == "--rate") o.rate = num();
            else if (a == "--gain") o.gain = num();
            else if (a == "--secs") o.secs = num();
            else if (a == "--thresh-db") o.thr_db = num();
            else if (a == "--fcap") o.fcap = inum();
            else if (a == "--win-half") o.win_half = inum();
            else if (a == "--lag-ms") { o.lag_ms = num(); o.lag_given = true; }
            else if (a == "--max-gap-s") o.max_gap_s = num();
            else if (a == "--drain-ms") o.drain_ms = num();
            else if (a == "--margin-ms") o.margin_ms = num();
            else if (a == "--lo-min-ms") o.lo_min_ms = num();
            else if (a == "--sw-settle-ms") o.sw_settle_ms = num();
            else if (a == "--auto-max") o.auto_max = inum();
            else if (a == "--zmq-base") o.zbase = inum();
            else if (a == "--meta-port") o.meta_port = inum();
            else if (a == "--ctl-port") o.ctl_port = inum();
            else if (a == "--sw-port") o.sw_port = inum();
            else if (a == "--x-port") o.x_port = inum();
            else if (a == "--log") o.log = nx();
            else if (a == "--addr") o.addr = nx();
            else if (a == "--link") o.link = nx();
            else if (a == "--devargs") o.devargs = nx();
            else if (a == "--sargs") o.sargs = nx();
            else if (a == "--check-args") o.check_args = true;
            else if (a == "--mode") { const std::string m = nx();
                if (m == "coh") o.mode = v5::COH; else if (m == "mon") o.mode = v5::MON; else if (m == "df") o.mode = v5::DF;
                else throw std::runtime_error("--mode must be coh, mon or df"); }
            else { say("  unknown option %s\n", a.c_str()); return 2; }
        } catch (const std::exception& e) { say("  %s\n", e.what()); return 2; }
    }
    auto bad = [](const std::string& w) { say("  %s\n", w.c_str()); return 2; };
    if (o.rx.empty() || o.rx.size() > 4) return bad("--ant: 1..4 RX chains");
    for (size_t i = 0; i < o.rx.size(); ++i) {
        if (o.rx[i] < 0 || o.rx[i] > 3) return bad("--ant: RX chains are 0..3");
        for (size_t j = i + 1; j < o.rx.size(); ++j) if (o.rx[i] == o.rx[j]) return bad("--ant lists " + std::to_string(o.rx[i]) + " twice");
    }
    if (o.freq < v5::FREQ_MIN || o.freq > v5::FREQ_MAX) return bad("--freq must be 10e6..6e9 Hz");
    if (o.rate < v5::BW_MIN || o.rate > v5::BW_MAX) return bad("--rate must be 100e3..66.67e6 S/s");
    if (o.link == "auto") o.link = o.addr.rfind("192.168.40.", 0) == 0 ? "10g" : "1g";
    if (o.link != "1g" && o.link != "10g") return bad("--link must be 1g, 10g or auto");
    g_link_sps = o.link == "10g" ? LINK_10G_SPS : LINK_1G_SPS;
    g_lag_auto = !o.lag_given; g_lag_ms = o.lag_ms; g_max_gap_s = o.max_gap_s;
    if (v5::ddc_rate(o.rate) * double(o.rx.size()) > g_link_sps) {
        char b[120]; std::snprintf(b, sizeof b, "--rate x chains exceeds %.1f MS/s (%s with every channel active)",
                                   g_link_sps / 1e6, o.link == "10g" ? "10 GbE" : "1 GbE");
        return bad(b);
    }
    if (o.gain < v5::GAIN_MIN || o.gain > v5::GAIN_MAX) return bad("--gain must be 0..31.5 dB");
    if (o.thr_db < v5::THR_MIN || o.thr_db > v5::THR_MAX) return bad("--thresh-db must be 6..24 dB");
    if (o.fcap < 1 || o.fcap > 22) return bad("--fcap must be 1..22");
    if (o.win_half < 1 || o.win_half > 4095) return bad("--win-half must be 1..4095 ticks");
    if (o.lag_given && !(o.lag_ms >= 20 && o.lag_ms <= 2000)) return bad("--lag-ms must be 20..2000");
    if (o.max_gap_s < 0.5 || o.max_gap_s > 60) return bad("--max-gap-s must be 0.5..60");
    if ((o.lag_given ? o.lag_ms : 100.0) > o.max_gap_s * 1000.0 / 2.0) return bad("--lag-ms must be at most half of --max-gap-s (else every first packet after silence re-bases the frame numbering)");
    if (o.drain_ms < 5 || o.drain_ms > 2000) return bad("--drain-ms must be 5..2000");
    if (o.margin_ms < 0.5 || o.margin_ms > 200) return bad("--margin-ms must be 0.5..200");
    if (o.lo_min_ms < 0 || o.lo_min_ms > 100) return bad("--lo-min-ms must be 0..100");
    if (o.sw_settle_ms < 0 || o.sw_settle_ms > 100) return bad("--sw-settle-ms must be 0..100");
    if (o.auto_max < 0 || o.auto_max > 600) return bad("--auto-max must be 0..600");
    if (o.secs < 0) return bad("--secs must be >= 0 (0 = until Ctrl-C)");
    { in_addr ia; if (::inet_pton(AF_INET, o.addr.c_str(), &ia) != 1) return bad("--addr must be an IPv4 address like 192.168.40.2"); }
    // the clock rate and the stream's block are fixed (the tick, UART and graph depend on them); the address comes from --addr
    {   // a user recv_frame_size must hold the largest gate packet (352 words + 8 B CHDR = 1416 B; review cycle 3 #13)
        const uhd::device_addr_t da(o.devargs);
        if (da.has_key("recv_frame_size") && std::atol(da["recv_frame_size"].c_str()) < 1416)
            return bad("--devargs recv_frame_size must be >= 1416 (the largest v5 gate packet)");
    }
    for (const char* k : { "master_clock_rate", "addr", "type", "serial", "resource" })
        if (("," + o.devargs).find(std::string(",") + k + "=") != std::string::npos) return bad(std::string("--devargs may not set ") + k);
    for (const char* k : { "block_id", "block_port" })
        if (("," + o.sargs).find(std::string(",") + k + "=") != std::string::npos) return bad(std::string("--sargs may not set ") + k);
    std::vector<int> ports{ o.meta_port, o.ctl_port, o.sw_port };
    if (o.rx.size() >= 2) ports.push_back(o.x_port);       // the A-B pair stream exists only with two chains
    for (size_t k = 0; k < o.rx.size(); ++k) ports.push_back(o.zbase + int(k));
    for (size_t i = 0; i < ports.size(); ++i) {
        if (ports[i] < 1024 || ports[i] > 65535) return bad("ports must be 1024..65535");
        for (size_t j = i + 1; j < ports.size(); ++j) if (ports[i] == ports[j]) return bad("every port must differ (data base+k, meta, ctl, sw, x)");
    }
    return 0;
}

// ------------------------------------------------------------------------------------------ main
static int run_main(int argc, char** argv)
{
    Opt o;
    if (const int rc = parse_opts(argc, argv, o)) return rc;
    const size_t N = o.rx.size();

    // every ZMQ socket is bound BEFORE the device is opened: a clash never leaves the USRP half set up
    void* zctx = zmq_ctx_new();
    zmq_ctx_set(zctx, ZMQ_IO_THREADS, 2);      // 40 MS/s, 2 chains: subscribers got 1.13 GB/s with 2 vs 1.03 with 1 (bench by hand, 2026-10-28)
    int lin = 0;
    std::vector<void*> zs(N, nullptr); void* zm = nullptr; void* zc = nullptr; void* zw = nullptr; void* zx = nullptr;
    auto close_all = [&]() {
        for (void* s : zs) { if (s) zmq_close(s); }
        for (void* s : { zm, zc, zw, zx }) { if (s) zmq_close(s); }
        zmq_ctx_destroy(zctx);
    };
    auto bind = [&](int type, int port, const char* what) -> void* {
        void* s = zmq_socket(zctx, type); zmq_setsockopt(s, ZMQ_LINGER, &lin, sizeof lin);
        if (type == ZMQ_PUB) { int hwm = (port == o.meta_port) ? 10000 : (port == o.x_port ? 64 : 32); zmq_setsockopt(s, ZMQ_SNDHWM, &hwm, sizeof hwm); }
        const std::string ep = "tcp://127.0.0.1:" + std::to_string(port);
        if (zmq_bind(s, ep.c_str()) != 0) { say("  zmq_bind FAILED %s (%s): port in use?\n", ep.c_str(), what); zmq_close(s); return nullptr; }
        return s;
    };
    for (size_t k = 0; k < N; ++k) if (!(zs[k] = bind(ZMQ_PUB, o.zbase + int(k), "data"))) { close_all(); return 4; }
    if (!(zm = bind(ZMQ_PUB, o.meta_port, "metadata")) || !(zc = bind(ZMQ_REP, o.ctl_port, "control")) ||
        !(zw = bind(ZMQ_REP, o.sw_port, "antenna switch")) || (N >= 2 && !(zx = bind(ZMQ_PUB, o.x_port, "A-B pairs")))) { close_all(); return 4; }
    if (o.check_args) { say("  --check-args: options valid, every port bound; no device opened\n"); close_all(); return 0; }
    {   // run log: everything printed + the R / C / E metadata lines
        std::string lp = o.log;
        if (lp.empty()) {
            char ts[32]; const std::time_t t = std::time(nullptr); std::strftime(ts, sizeof ts, "%Y%m%d_%H%M%S", std::localtime(&t));
            const char* hm = std::getenv("HOME");
            const std::string rd = std::string(hm && *hm ? hm : ".") + "/MyAV/v5/runs";
            lp = rd + "/rx_v5_" + ts + "_" + std::to_string(::getpid()) + ".log";
            ::mkdir(rd.c_str(), 0775);                 // exists already: harmless
        }
        g_log = std::fopen(lp.c_str(), "a");          // never truncate an existing file
        say("  run log: %s%s\n", lp.c_str(), g_log ? "" : "  (could NOT be opened: terminal only)");
        std::string cl; for (int i = 0; i < argc; ++i) { cl += argv[i]; cl += ' '; }
        say("  command line: %s\n", cl.c_str());
    }

    say("\n=== rx_channelize_v5: %zu chain(s), coherent start, antenna switch on DB-15 pin 3 ===\n", N);
    std::string addr = "type=x300,addr=" + o.addr; if (!o.devargs.empty()) addr += "," + o.devargs;
    if (o.link == "10g" && !uhd::device_addr_t(o.devargs).has_key("recv_frame_size"))   // v5::RECV_FRAME_SIZE (why: v5_emit.hpp);
        addr += ",recv_frame_size=" + std::to_string(v5::RECV_FRAME_SIZE);                 // on 1 GbE it is UHD's default already
    say("  device: %s  (link %s: rates may sum to %.1f MS/s)\n", addr.c_str(), o.link.c_str(), g_link_sps / 1e6);
    if (g_lag_auto) say("  silence-pacing lag: automatic (100 ms up to 1 MS/s, 20 ms above; --lag-ms sets it)\n");
    else say("  silence-pacing lag: %.0f ms (--lag-ms)\n", o.lag_ms);
    auto dev = uhd::device3::make(uhd::device_addr_t(addr));
    auto tree = dev->get_tree();
    for (size_t k = 0; k < N; ++k) {
        const AntMap& m = ANT[o.rx[k]];
        const std::string fe = std::string("/mboards/0/dboards/") + m.dboard + "/rx_frontends/" + m.frontend;
        if (!tree->exists(fe)) { say("  RX chain %d does not exist on this board (%s absent)\n", o.rx[k], fe.c_str()); close_all(); return 3; }
    }
    auto r0 = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(uhd::rfnoc::block_id_t("0/Radio_0"));
    UhdSw swb; swb.radio = r0;
    v5::Switch sw(swb, 0, 9600);
    try { sw.bring_up(); }
    catch (const std::exception& e) { say("  antenna switch: %s\n", e.what()); close_all(); return 5; }
    say("  antenna switch: fp_uart OK (readback 24 = FPUA), 9600 baud, cpb %u, pair %.4f ms, DB-15 pin 3\n",
                sw.cpb, sw.pair_seconds() * 1e3);
    {   // the radios' timekeepers were synchronised at device open: check it (never set them here)
        auto r1 = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(uhd::rfnoc::block_id_t("0/Radio_1"));
        const double a = r0->get_time_now().get_real_secs(), b = r1->get_time_now().get_real_secs(), c = r0->get_time_now().get_real_secs();
        const double off = b - 0.5 * (a + c);
        say("  device time %.6f s; Radio_1 - Radio_0 = %.1f us (read spread %.1f us)%s\n", a, off * 1e6, (c - a) * 1e6,
                    std::fabs(off) > 0.005 ? "  *** RADIO TIMES DIFFER: coherent start impossible ***" : "");
        if (std::fabs(off) > 0.005) { close_all(); return 3; }
    }

    auto graph = dev->create_graph("rx_v5");
    std::vector<std::unique_ptr<Chain>> C;
    for (size_t k = 0; k < N; ++k) {
        const int a = o.rx[k];
        C.emplace_back(new Chain); Chain& c = *C.back();
        c.rx = a; c.port = o.zbase + int(k); c.zs = zs[k]; c.rport = ANT[a].rport; c.xtap = N >= 2 && k < 2;
        try {
            c.chan = dev->get_block_ctrl(uhd::rfnoc::block_id_t("0/pfbchannelizer_" + std::to_string(a)));
            c.ddc = dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(uhd::rfnoc::block_id_t(ANT[a].ddc));
            c.radio = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(uhd::rfnoc::block_id_t(ANT[a].radio));
        } catch (const std::exception& e) {
            say("  *** chain %d: %s -- this is not the v5 image (needs DDC_%d + pfbchannelizer_%d)\n", a, e.what(), a, a);
            close_all(); return 3;
        }
        if (!c.chan || !c.ddc || !c.radio) { say("  *** chain %d: block missing -- not the v5 image\n", a); close_all(); return 3; }
        const uint64_t taps = c.chan->user_reg_read64(RB_NUM_TAPS), fmax = c.chan->user_reg_read64(RB_FFT_MAX),
                       iid = c.chan->user_reg_read64(RB_INST_ID);
        if (iid != uint64_t(a) || taps != 512 || fmax != 16) {
            say("  *** pfbchannelizer_%d: INST_ID %llx taps %llu fft %llu -- not the v4.5/v5 gated image\n",
                        a, (unsigned long long)iid, (unsigned long long)taps, (unsigned long long)fmax);
            close_all(); return 3;
        }
        c.chan->sr_write(SR_THRESH_T, v4::thr_raw(o.thr_db)); c.chan->sr_write(SR_FCAP, uint32_t(o.fcap));
        c.chan->sr_write(SR_WIN_HALF, uint32_t(o.win_half));
        c.thr_db = o.thr_db; c.rb141_start = c.chan->user_reg_read64(RB_OVERFLOW);
        c.radio->set_rate(MASTER_CLOCK);
        c.radio->set_rx_antenna("RX2", c.rport);
        c.lo = c.radio->set_rx_frequency(o.freq, c.rport); c.gain = c.radio->set_rx_gain(o.gain, c.rport);
        c.ddc->set_arg<double>("input_rate", MASTER_CLOCK, 0); c.ddc->set_arg<double>("output_rate", o.rate, 0);
        c.ddc->set_arg<double>("freq", 0.0, 0);
        c.rate = c.ddc->get_arg<double>("output_rate", 0);
        const std::string lp = std::string("/mboards/0/dboards/") + ANT[a].dboard + "/rx_frontends/" + ANT[a].frontend + "/sensors/lo_locked";
        if (tree->exists(lp)) c.lock_path = lp;
        {   const double lag_s = g_lag_auto ? v5::auto_lag_s(c.rate.load()) : o.lag_ms / 1000.0;
            c.rc.reset(new v4::Recon(a, c.rate.load() / 8.0, lag_s, v5::max_gap_for(o.max_gap_s, c.rate.load() / 8.0, lag_s), o.fcap)); }
        say("  rx%d %s:%zu -> %s -> pfbchannelizer_%d  LO %.6f MHz gain %.1f rate %.0f S/s  lock sensor %s  data :%d\n",
                    a, ANT[a].radio, c.rport, ANT[a].ddc, a, c.lo.load() / 1e6, c.gain.load(), c.rate.load(),
                    c.lock_path.empty() ? "absent (timed wait only)" : "yes", c.port);
        graph->connect(uhd::rfnoc::block_id_t(ANT[a].radio), c.rport, uhd::rfnoc::block_id_t(ANT[a].ddc), 0);
        graph->connect(uhd::rfnoc::block_id_t(ANT[a].ddc), 0, uhd::rfnoc::block_id_t("0/pfbchannelizer_" + std::to_string(a)), 0);
    }
    for (size_t k = 0; k < N; ++k) {               // streamers LAST, once the whole graph is wired
        uhd::stream_args_t sa("sc16", "sc16");
        sa.args["block_id"] = "0/pfbchannelizer_" + std::to_string(o.rx[k]); sa.args["block_port"] = "0";
        if (!o.sargs.empty()) { std::string kv; for (char ch : o.sargs + ",") { if (ch != ',') { kv += ch; continue; }
            const size_t e = kv.find('='); if (e != std::string::npos) sa.args[kv.substr(0, e)] = kv.substr(e + 1); kv.clear(); } }
        C[k]->st = dev->get_rx_stream(sa);
    }

    std::signal(SIGINT, on_signal); std::signal(SIGTERM, on_signal);
    MetaQ meta; std::atomic<bool> run{true}, run_aux{true}, run_srv{true};
    Io io(C, r0, tree, sw, meta);
    Group G(C, io, sw, meta, o);
    G.mode = o.mode;                               // DF from the command line: every chain already has --freq and --rate
    for (auto& c : C) c->lo_req = o.freq;
    std::thread tm([&] {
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
    std::vector<std::thread> th;
    for (auto& c : C) th.emplace_back([&, p = c.get()] { chain_thread(*p, meta, run, o); });
    // A-B pair stream: match chains A and B by output frame index (both start at index 0 and every restart re-aligns
    // gate frame 0 to the same index), drop entries of another channel, publish [A,B] pairs in ONE message
    std::atomic<uint64_t> x_pairs{0}, x_unmatched{0}, x_msgs{0};
    std::thread tx([&] {
        std::vector<float> out; out.reserve(4 * 4096);
        while (run_aux) {
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
            if (C.size() < 2 || !zx) continue;
            const int ch = g_xch.load();
            for (;;) {                                 // drain everything that can be paired, 4096 pairs per message
                size_t n;
                {
                    std::lock_guard<std::mutex> la(C[0]->xq_mu); std::lock_guard<std::mutex> lb(C[1]->xq_mu);
                    uint64_t um = 0;
                    n = v5::pair_queues(C[0]->xq, C[1]->xq, ch, out, 4096, um);
                    x_pairs += n; x_unmatched += um;
                }
                if (!out.empty()) { zmq_send(zx, out.data(), out.size() * sizeof(float), ZMQ_DONTWAIT); ++x_msgs; out.clear(); }
                if (n < 4096) break;
            }
        }
        if (zx) zmq_close(zx);
    });
    std::thread tsch([&] { while (run_aux) { std::this_thread::sleep_for(std::chrono::milliseconds(20)); G.scan_tick(); } });
    std::thread tc([&] { serve(zc, run_srv, [&](const std::string& s, double t) { return exec5(G, v5::parse_cmd(s), t); }); });
    std::thread tw([&] { serve(zw, run_srv, [&](const std::string& s, double t) { return exec_sw(G, antsw::parse_cmd(s), t); }); });
    say("  control REP :%d (v5 commands)   antenna REP :%d (antsw protocol)   metadata PUB :%d   A-B pairs PUB :%d (xch %d)\n",
                o.ctl_port, o.sw_port, o.meta_port, o.x_port, g_xch.load());

    { v5::Change c; c.why = "start"; say("  first start: %s\n", G.go(c, host_s()).c_str()); }

    // ---- per-second report + automatic coherent restart after an overflow / late command
    struct Prev { uint64_t frames = 0, fc = 0, pkts = 0; bool have = false; };
    std::vector<Prev> pv(N);
    const double t0 = host_s(); int tick = 0;
    while (!g_stop && (o.secs <= 0 || host_s() - t0 < o.secs)) {
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        std::string why; std::vector<size_t> mon_k;     // MON: only the chains that asked are restarted (alone)
        bool fault = false;
        for (size_t k = 0; k < C.size(); ++k) {
            auto& c = C[k];
            if (c->need_resync && G.running) { why = "auto_rx" + std::to_string(c->rx); mon_k.push_back(k); }
            fault = fault || c->fault;
        }
        if (fault && G.want) {                     // a dead chain thread cannot be restarted: stop the whole group
            say("  *** a chain thread is in FAULT: the whole group is stopped (restart the program)\n");
            meta.push("E all FAULT a chain thread failed: group stopped, restart rx_channelize_v5");
            G.stop(); for (auto& c : C) c->need_resync = false; why.clear();
        }
        if (why.empty() && G.want && !G.running && !fault) why = "recover";   // a failed restart is retried (same budget)
        if (!why.empty()) {
            const double now = host_s();
            while (!G.auto_times.empty() && now - G.auto_times.front() > 60.0) G.auto_times.pop_front();
            if (int(G.auto_times.size()) >= o.auto_max) {
                say("  *** %d automatic restarts within 60 s: stopping (link or host too slow?)\n", o.auto_max);
                meta.push("E all FAULT too many automatic restarts: stopped");
                G.stop(); for (auto& c : C) c->need_resync = false;
            } else {
                if (G.mode == v5::MON && !mon_k.empty()) {
                    for (size_t k : mon_k) {               // one budget entry per single-chain restart (review 2)
                        if (int(G.auto_times.size()) >= o.auto_max) break;   // the rest is caught on the next pass
                        C[k]->need_resync = false; v5::Change ch; ch.why = "auto_rx" + std::to_string(C[k]->rx);
                        G.auto_times.push_back(now); ++G.autos;
                        const std::string rp = G.hop(k, ch, now);
                        if (rp.compare(0, 12, "ERR the mode") == 0) { G.auto_times.pop_back(); --G.autos; }   // refused: not a restart
                    }
                } else {
                    G.auto_times.push_back(now); ++G.autos;
                    for (auto& c : C) c->need_resync = false;
                    v5::Change ch; ch.why = why; G.go(ch, now);
                }
            }
        }
        if (++tick % 10) continue;
        say("  t=%3ds", tick / 10);
        for (size_t k = 0; k < N; ++k) {
            Chain& a = *C[k]; v4::Stats s; { std::lock_guard<std::mutex> l(a.mu); s = a.rc->st; }
            uint64_t fc = pv[k].fc, stv = 0, ovf = 0; bool rd_ok = true;
            try { fc = reg_rd(a, RB_FRAME_COUNT); stv = reg_rd(a, RB_STATUS); ovf = reg_rd(a, RB_OVERFLOW); }
            catch (const std::exception& e) { rd_ok = false; meta.push("E " + std::to_string(a.rx) + " ERR register read failed: " + e.what()); }
            const uint64_t fr = a.out_frames.load();
            const long long dfr = pv[k].have ? (long long)(fr - pv[k].frames) : 0;
            const long long dfc = (rd_ok && pv[k].have && fc >= pv[k].fc) ? (long long)(fc - pv[k].fc) : -1;
            if (rd_ok && pv[k].have && dfc == 0 && a.running && G.running) {    // stall watchdog: the frame counter stopped
                ++a.stalls; a.need_resync = true;
                meta.push("E " + std::to_string(a.rx) + " ERR frame counter stopped for 1 s: coherent restart");
            }
            const long long dpk = pv[k].have ? (long long)(s.pkts - pv[k].pkts) : 0;
            pv[k] = { fr, fc, s.pkts, true };
            say(" | rx%d %s %7lld rec/s fc %6lld/s pkt %5lld mask %04llx ovf %llu", a.rx,
                        a.fault ? "FAULT" : (a.running ? "run" : "STOP"), 16 * dfr, dfc, dpk,
                        (unsigned long long)(stv & 0xFFFF), (unsigned long long)a.uhd_ovf.load());
            char ln[768];
            std::snprintf(ln, sizeof ln, "S %d t=%d running=%d fault=%d rd_err=%d rec_s=%lld fc_s=%lld pkts_s=%lld mask=%04llx "
                "status=%016llx rb_ovf=%d late=%llu resync=%llu hard_err=%d uhd_ovf=%llu uhd_late=%llu uhd_err=%llu ambiguous=%llu "
                "rejected=%llu stale=%llu zsend_err=%llu port=%d rate=%.0f lo=%.0f gain=%.1f thr_db=%.2f epoch=%d T=%.9f look=%d/%d p_skip=%llu tick_skip=%llu tick_ms_max=%.2f",
                a.rx, tick / 10, int(a.running.load()), int(a.fault.load()), int(!rd_ok), 16 * dfr, dfc, dpk,
                (unsigned long long)(stv & 0xFFFF), (unsigned long long)stv, int(rd_ok && ovf && !a.rb141_start),
                (unsigned long long)s.late_frames, (unsigned long long)s.gap_resync, int(s.hard_errors()),
                (unsigned long long)a.uhd_ovf.load(), (unsigned long long)a.uhd_late.load(), (unsigned long long)a.uhd_err.load(),
                (unsigned long long)a.ambiguous.load(), (unsigned long long)s.rejected, (unsigned long long)s.stale,
                (unsigned long long)a.zdrop.load(), a.port, a.rate.load(), a.lo.load(), a.gain.load(), a.thr_db.load(),
                a.epoch.load(), a.T.load(), a.look_at.load(), a.look_n.load(), (unsigned long long)a.p_skip.load(),
                (unsigned long long)a.tick_skip.load(), a.tick_delay_us_max.load() / 1000.0);
            meta.push(ln);
        }
        meta.push(G.g_line(tick / 10) + " xch=" + std::to_string(g_xch.load()) + " x_pairs=" + std::to_string(x_pairs.load()) +
                  " x_unmatched=" + std::to_string(x_unmatched.load()) +
                  " x_stops=" + std::to_string(N >= 2 ? C[0]->invalidations.load() + C[1]->invalidations.load() : 0));
        say("\n"); std::fflush(stdout);
    }
    run_srv = false; tc.join(); tw.join();         // no new command can arrive during the shutdown
    G.stop();
    run = false; for (auto& t : th) t.join();
    run_aux = false; tm.join(); tx.join(); tsch.join();

    say("\n=== SUMMARY (v5) ===\n");
    bool all_ok = G.failures == 0;
    for (auto& cp : C) {
        Chain& a = *cp; const v4::Stats& s = a.rc->st;
        uint64_t ovf = 0; bool rd = true; try { ovf = reg_rd(a, RB_OVERFLOW); } catch (...) { rd = false; }
        const bool ovf_new = rd && ovf && !a.rb141_start;
        // uhd_late is not an error by itself: a start judged possibly late is retried by design (counted, shown)
        const bool ok = !s.hard_errors() && !a.uhd_ovf && !a.uhd_err && !ovf_new && rd && !a.ambiguous && !a.fault && !a.stalls;
        all_ok = all_ok && ok;
        say("  rx %d: packets %llu (rejected %llu, stale %llu), frames out %llu (data %llu, zero %llu), zmq %llu / %llu send errors,"
                    " uhd ovf %llu late %llu err %llu, RB_OVERFLOW %llu, hard errors %d, stalls %llu, drain cut %llu, pad frames %lld -> %s\n",
            a.rx, (unsigned long long)s.pkts, (unsigned long long)s.rejected, (unsigned long long)s.stale, (unsigned long long)a.out_frames.load(),
            (unsigned long long)s.data_frames, (unsigned long long)s.zero_frames, (unsigned long long)a.zsent.load(), (unsigned long long)a.zdrop.load(),
            (unsigned long long)a.uhd_ovf.load(), (unsigned long long)a.uhd_late.load(), (unsigned long long)a.uhd_err.load(),
            (unsigned long long)ovf, int(s.hard_errors()), (unsigned long long)a.stalls.load(), (unsigned long long)a.drain_cut.load(),
            a.pad_total.load(), ok ? "PASS" : "FAIL");
    }
    say("  restarts %d (failed or start not seen %d, automatic %d), final margin %.1f ms\n", G.restarts.load(), G.failures.load(), G.autos.load(), G.tm.margin_s * 1e3);
    say("  command -> T     %s\n  slack at T      %s\n  halt            %s\n  LO lock seen    %s\n  antenna switch  %s\n"
                "  frame-counter offset vs chain 0 (read-interpolated) %s\n",
                G.s_cmd_T.text("ms").c_str(), G.s_slack.text("ms").c_str(), G.s_halt.text("ms").c_str(), G.s_lock.text("ms").c_str(),
                G.s_sw.text("ms").c_str(), G.s_off.text("frames").c_str());
    if (meta.dropped) say("  metadata lines dropped (queue full): %llu\n", (unsigned long long)meta.dropped);
    if (N >= 2)
        say("  A-B pair stream :%d: %llu pairs in %llu messages, %llu frames without a partner (start-up, channel change, restarts),"
            " %llu + %llu trimmed (pairing fell behind), pairs stopped %llu + %llu times (overflow / re-base)."
            " A PUB socket drops silently when a subscriber is slow: the GUI's own rate check covers that.\n",
            o.x_port, (unsigned long long)x_pairs.load(), (unsigned long long)x_msgs.load(), (unsigned long long)x_unmatched.load(),
            (unsigned long long)C[0]->x_trim, (unsigned long long)C[1]->x_trim,
            (unsigned long long)C[0]->invalidations.load(), (unsigned long long)C[1]->invalidations.load());
    say("  V5 VERDICT: %s\n", all_ok ? "PASS" : "FAIL");
    for (void* s : zs) if (s) zmq_close(s);
    zmq_ctx_destroy(zctx);
    if (g_log) { std::fclose(g_log); g_log = nullptr; }
    return all_ok ? 0 : 1;
}

int main(int argc, char** argv)
{
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    try { return run_main(argc, argv); }
    catch (const std::exception& e) {
        std::fflush(stdout); std::fprintf(stderr, "\n*** ERROR: %s\n", e.what());
        if (g_log) { std::fprintf(g_log, "\n*** ERROR: %s\n", e.what()); std::fclose(g_log); }
        return 1;
    }
}
