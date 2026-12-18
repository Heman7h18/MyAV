// rx_channelize_v6 -- the v6 host: 4 lanes of DDC -> resampler -> sync gate -> 1:4 channelizer -> activity gate.
// One program owns the USRP (UHD 3.15, rfnoc3). Design: v6/host/DESIGN.md (sections cited as D<n>). Needs the v6 image
// (bitstream_archive/usrp_x310_4x4_v6_xg_<date>.bin) and the block XML v6/rtl/noc/uhd/pfb_quad_v6.xml installed in
// the rfnoc3 environment (share/uhd/rfnoc/blocks, H14). Local only (HemP / Avgarde Systems), 2026-11-16.
//
//   lane l: 0/Radio_<l/2> port l%2 -> 0/DDC_<l> -> 0/pfbquad_<l> -> host        (2942: lanes 0 and 2)
//   per lane: rx thread (UHD recv only) -> packet ring -> work thread (parse, statistics, per-channel ZMQ, record)
//   ZMQ: per (lane, channel) XPUB tcp://127.0.0.1:<zbase + 4 lane + ch> (only subscribed channels are converted),
//        v6.1 image: + the indexed stream XPUB <zbase + 16 + 4 lane + ch> (v6_stream.hpp IxHdr: W3 index per message),
//        metadata PUB <meta-port> (S / T / E / G lines), control REP <ctl-port>.
// Exit: 0 VERDICT PASS, 1 runtime failure or VERDICT FAIL, 2 bad arguments (nothing opened), 3 wrong image / missing
//       block or frontend, 4 a ZMQ port is in use, 5 --queue-check exit: two lanes share one NIC RSS queue,
//       6 CONTROL PATH LOST: a UHD control channel went out of step (ANALYSIS.md I1); only a new UHD session clears it.
//       7 RAW LANE WEDGED (2026-12-08): a raw lane that had delivered samples gave none for --raw-wedge-s over >= 3 starts
//         (its stop + start never revived it; a new host start always did): the supervisor restarts the host.
// Receive-path defaults (2026-11-24, v6/runs/cores_20261123/PERMFIX_PROPOSAL.md rev 2; hardware: 72 + 72 MS/s at
// >= 9.7 Gb/s for 10 min with 0 drops): UHD device args num_recv_frames=256 + recv_buff_size=100e6 (--uhd-defaults off),
// thread pinning (--pin auto|on|off), NIC queue check (--queue-check warn|exit|off), runtime link-budget check on `bw`,
// automatic restart with a short backoff (at most --restart-max-s between restarts, no 60 s hold) unless --auto-max N,
// a failed start is retried the same way, halt drains a lane's socket until empty (--drain-ms cap, default 1000).
// --check-args: parse, plan, bind every port, exit 0 without opening the device (offline tests).
// v6.1 image (2026-12-14, v6/rtl/v61/DESIGN.md): accepted beside v6.0, told apart by RB_VERSION (register map 1 = v6.0
// packets A5, map 2 = v6.1). v6.1: packets A6 (channelizer, W3 frame index, W4 dBFS codes) / A7 (raw: the lane's whole
// band after the resampler, published on channel 0), payload cap 347; SR_MODE 160 = 0 on every lane at start (it survives
// a host restart); control "mode <lane> chan|raw" switches one lane live (MON only: raw is refused in DF by the host AND
// the FPGA); "mode df" first puts every lane back on the channelizer. The --raw-lanes bypass (DDC -> host) still works.
// 2026-12-15 (HemP: "MON = every lane bypass, DF = every lane channelizer, switching fast"): --mon-raw-lanes L,.. starts those
// lanes raw in MON (v6.1 live path, SR_MODE 1); "mode df" keeps each lane's MON path and saves its MON LO / BW / gain, "mode mon"
// restores all of them in the same restart (reply "OK mode mon restored <lane>:<bw> ... ms=.."), so the client needs no per-lane
// bw / freq afterwards; "mode df" answers "OK mode df lo_share=1 ms=.." when the LO sharing is in place.
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/rfnoc/ddc_block_ctrl.hpp>
#include <uhd/rfnoc/graph.hpp>
#include <uhd/stream.hpp>
#include <uhd/types/sensors.hpp>
#include <zmq.h>
#include "v6_plan.hpp"
#include "v6_taps.hpp"
#include "v6_sys.hpp"
#include "v6_packet.hpp"
#include "v6_stream.hpp"
#include "../../fp_uart/host/antsw.hpp"   // --mainapp: front-panel UART -> SN74LV8153 antenna switch (registers + parser)
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cctype>
#include <cmath>
#include <complex>
#include <csignal>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <deque>
#include <functional>
#include <memory>
#include <mutex>
#include <sstream>
#include <string>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>
#include <vector>

// ---- register map (v6/rtl/noc/DESIGN.md 3-4; pfb_quad_v6.xml)
static const uint32_t SR_THRESH_T = 137, SR_FCAP = 138, SR_WIN_HALF = 140, SR_LO_HALF = 144, SR_ANT = 145,
    SR_RS_STEP = 146, SR_T_START_LO = 147, SR_T_START_HI = 148, SR_N_TICK = 149, SR_GMASK = 150, SR_ARM = 151,
    SR_HALT = 152, SR_TAPS_DONE = 153, SR_TW_ADDR = 154, SR_TW_DATA = 155, SR_TW_BCAST = 156, SR_K = 157, SR_TMO = 158,
    SR_CLR_FLAGS = 159, SR_MODE = 160;
static const uint32_t RB_STATUS = 131, RB_FRAME_COUNT = 134, RB_INST_ID = 136, RB_FFT_MAX = 137, RB_FAULT = 141,
    RB_VERSION = 142, RB_SYNC = 144, RB_T_FIRST = 145, RB_T_REL = 146, RB_VITA_FIRST = 148, RB_RS = 150,
    RB_TW_SUM = 151, RB_T_USED = 154, RB_SYNC2 = 156, RB_USED = 157, RB_USED2 = 158, RB_MODE = 160;
static const uint64_t V6_VERSION = 0x5636000400000001ull;   // "V6", M 4, register map 1 (H8)
static const uint64_t V61_VERSION = 0x5636000400000002ull;  // "V6", M 4, register map 2 = v6.1 (noc_block_channelizer_v6.v:170)
static int g_pfmt = v6::FMT_V60;                            // packet format of the image found at open (v6.1: FMT_V61)
// RB_MODE (v6.1, noc_block_channelizer_v6.v:401): [0] requested [1] active [2] refused [3] raw_discard_seen [31:16] switches
// [47:32] raw discards [63:48] gate packets drained while raw was active
static double TICK_HZ = 200e6;   // radio vita_time tick = the radio's sample rate, READ FROM THE DEVICE after open (UHD
                                 // x300_radio_ctrl_impl.cpp:951-956 sets tick_rate = output sample rate): 200 MHz UBX / SBX,
                                 // 100 MHz TwinRX (NI 2945). With a wrong value T is written in the wrong unit and no lane
                                 // ever opens (2026-11-25: vita_first 0, vita_not_ok on the 2945)
static unsigned TICK_M = 1;      // UHD's DDC writes its timestamp step N = m x decimation with m = size_t(tick_rate / input_rate)
                                 // (ddc_block_ctrl_impl.cpp:230-251) and takes tick_rate from /mboards/0/tick_rate, which on
                                 // the 2945 stays 200 MHz (the radio's 100 MHz set is refused: "Cannot update master clock
                                 // rate") -> m 2: the DDC's packet times advance 2N per output sample while the radio's
                                 // timekeeper and the data run at 100 MHz (probe 2026-11-25: radio 1 tick/sample, DDC N 100
                                 // 200 ticks/sample, N 2 4). The gate's per-sample step SR_N_TICK must follow: m x N.
static bool g_qretry = false;       // --queue-check retry (default since 2026-11-26): main() starts the host again on exit 5
static std::atomic<int> g_mode{0};  // the mode IN FORCE (DF 0 / MON 1): --mode at start, then the control command
                                    // "mode df|mon" (2026-11-26, HemP: a GUI switch); read by the start, the restart loop and
                                    // the control thread, so it is atomic (Opt::mode is only the start value)
static int FIRST_OFS = 1;        // first radio sample time - T: +1 at a 200 MHz tick (rx_control_gen3, sim + 2026-11-16 HW),
                                 // +0 on the 2945 at 100 MHz (measured 2026-11-25, plain Radio -> DDC -> host and 4 lanes)
static const long long TSKEW = 64;                            // DF proof bound on t_first (ce_clk), provisional (sync DESIGN 4)

struct LaneMap { const char* radio; size_t rport; const char* dboard; const char* fe; };
static const LaneMap LANE[4] = { { "0/Radio_0", 0, "A", "0" }, { "0/Radio_0", 1, "A", "1" },
                                 { "0/Radio_1", 0, "B", "0" }, { "0/Radio_1", 1, "B", "1" } };

enum Mode { DF = 0, MON = 1 };

struct Opt {
    std::vector<int> lanes{0, 2};
    std::vector<double> freq{446.10625e6}, bw{1e6}, gain{30.0};   // one value = every lane, else one per lane
    int mode = DF;
    double thr_db = 9.0, secs = 0, link_pct = 90, margin_ms = 30, lo_min_ms = 7, drain_ms = 1000, restart_max_s = 2.0;
    double raw_wedge_s = 6.0;                             // 2026-12-08: raw lane dead this long over >= 3 starts -> exit 7 (0 = off)
    int fcap = 349, win_half = 818, k = 8, tmo = 65536;
    std::string addr = "192.168.40.2", addr2, devargs, sargs, record, log, zfmt = "fc32";
    std::string net_cpus = "avoid";                       // avoid | off (2026-11-26: host threads off the NICs' CPUs)
    int zbase = 5600, meta_port = 5591, ctl_port = 5590, auto_max = -1;   // -1 = backoff restart (default), N = at most N per 60 s, 0 = off
    bool uhd_defaults = true; std::string pin = "auto", queue_check = "retry", antenna = "auto";   // retry: 2026-11-26
    bool oversub = false, check_args = false, tuning = false;
    // --mainapp (2026-12-02, MAIN_APP_V6): antenna switch command, DF LO sharing on 4 TwinRX lanes, extra S fields.
    // Off (default) = every command, line and code path exactly as before.
    bool mainapp = false; double uart_clk = 0; int baud = 9600;   // uart_clk 0 = /mboards/0/tick_rate (the radio_clk)
    bool uart_opt = false;                                         // --uart-* given (refused without --mainapp)
    // --raw-lanes (2026-12-05, HemP: "lane 3 bypass the whole channelizer, 20 MHz from the DDC, for LTE"): Radio -> DDC_l -> host,
    // the pfbquad is not connected; every DDC sample is published on the lane's channel 0 port (continuous, no gate); channels
    // 1..3 send nothing. The lane's rate = its DDC rate (radio rate / N, N from --bw). Not in the DF group (own LO and rate).
    std::vector<int> raw_lanes;
    std::vector<int> mon_raw_lanes;                      // 2026-12-15: v6.1 live raw path in MON (channelizer in DF)
};

// ------------------------------------------------------------------------------------------------ logging
static FILE* g_log = nullptr;
static std::mutex g_log_mu;
static void say(const char* fmt, ...) {
    va_list ap; va_start(ap, fmt); char b[4096]; std::vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
    std::fputs(b, stdout);
    if (g_log) { std::lock_guard<std::mutex> l(g_log_mu); std::fputs(b, g_log); std::fflush(g_log); }
}
static std::atomic<bool> g_stop{false};
static void on_signal(int s) { g_stop = true; std::signal(s, SIG_DFL); }

// Control path out of step (2026-11-25 s30_dual100, ANALYSIS.md I1): a lost control reply makes UHD's ctrl_iface read
// reply n+1 while it waits for n (ctrl_iface.cpp:142-195) and it never recovers: every later command to that block
// throws "packet parse error - ... Expected packet index: n Received index: n+1". Only a new UHD session clears it, so
// the host stops and exits 6 (a supervisor restarts it). A "no response packet" timeout pops nothing: not out of step.
static std::atomic<bool> g_ctl_lost{false};
// Raw lane wedged (2026-12-08, lane 1 at 0.2 MS/s twice in one day): after a retune it sends nothing, and the per-lane
// stop + start (start_group_once raw path: no DDC clear) never revives it; a new host start did both times. Exit 7.
static std::atomic<bool> g_raw_wedged{false};
static void note_exc(const char* where, const std::string& what) {   // every catch site calls this
    if (v6sys::ctl_out_of_step(what) && !g_ctl_lost.exchange(true))
        say("  *** CONTROL PATH LOST (%s): %s -- this UHD session cannot recover; stopping, exit code 6\n", where, what.c_str());
}
static uint64_t now_ns() { return uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now().time_since_epoch()).count()); }
static double host_s() { return double(now_ns()) * 1e-9; }
static void sleep_s(double s) { std::this_thread::sleep_for(std::chrono::duration<double>(s)); }

struct MetaQ {                                  // metadata lines -> one sender thread (PUB is not thread safe)
    std::mutex mu; std::deque<std::string> q; uint64_t dropped = 0;
    void push(const std::string& s) {
        if (g_log && !s.empty() && s[0] != 'S') { std::lock_guard<std::mutex> l(g_log_mu); std::fprintf(g_log, "META %s\n", s.c_str()); std::fflush(g_log); }
        std::lock_guard<std::mutex> l(mu); if (q.size() >= 20000) { ++dropped; return; } q.push_back(s);
    }
};

// ------------------------------------------------------------------------------------------------ one lane
static std::mutex g_ctl;                        // every control-plane call of this program

struct Lane {
    int l = 0;
    uhd::rfnoc::block_ctrl_base::sptr q;        // pfbquad_<l>
    uhd::rfnoc::ddc_block_ctrl::sptr ddc;
    uhd::rfnoc::radio_ctrl::sptr radio;
    size_t rport = 0;
    uhd::rx_streamer::sptr st;
    std::string lock_path;
    // configuration (written while IDLE only)
    double freq_req = 0, lo = 0, gain = 0; v6::Plan plan; uint32_t lo_half = 0;
    std::set<double> noted_bw;                    // bandwidths whose low-r filter note was printed (2026-11-26)
    double loaded_r = -1;                       // taps loaded in this program run (-1 = unknown: load on the first arm)
    // pipeline
    std::unique_ptr<v6::PktRing> ring;
    v6::LaneStats stats;
    std::atomic<uint64_t> host_drop{0}, uhd_ovf{0}, uhd_late{0}, uhd_timeout{0}, uhd_other{0}, frag{0}, rec_fail{0};
    std::atomic<uint64_t> rx_pkts{0}, last_rx_ns{0}, ring_max{0};
    std::atomic<bool> running{false}, need_restart{false};
    std::atomic<bool> recover{false};           // next start first clears the DDC -> pfbquad edge (dead-lane recovery)
    std::atomic<uint32_t> run_id{0};            // start number, carried in the record flags [31:8]
    std::mutex tb_mu; v6::TimeBase tb;          // 2026-12-17: radio time base of run tb.run (indexed stream v2), set at the timed start
    std::string dead_why; uint64_t fc_prev = 0; int fc_still = 0; int dead = 0;
    std::atomic<uint32_t> lo_half_now{0};       // for the work thread's W1 check
    void* zs[4] = { nullptr, nullptr, nullptr, nullptr };
    void* zx[4] = { nullptr, nullptr, nullptr, nullptr };   // v6.1 indexed stream (zbase + 16 + 4 l + c)
    std::atomic<int> subs[4], subx[4];
    v6::RecFile rec; bool rec_on = false;
    uint64_t fault0 = 0;                        // RB_FAULT baseline (H10)
    int restarts = 0, proof_fail = 0;
    int data_fd = -1, uhd_tid = -1;            // this lane's UDP data socket and UHD receive thread (found at get_rx_stream)
    int link = 0; std::string ifn;              // link this lane's data really uses (0 = --addr, 1 = --addr2) and its NIC
    bool twinrx = false; std::string antenna;   // front end type and RX input used
    uint64_t ctl_err = 0;                       // control reads of the watchdog that threw (main thread only)
    std::atomic<uint64_t> rx_exc{0}, wk_exc{0}; // exceptions caught in this lane's rx / work thread (UHD's overflow
                                                // handler writes to the radio from inside recv(): rx_stream_terminator.cpp:89-97)
    std::atomic<uint64_t> zdrop{0};             // IQ messages refused by ZMQ (high-water mark): S line zdrop= with --mainapp
    // --mainapp look info (2026-12-03, HemP: per look the dBFS of the open channels + CF / BW settle times): timings of the
    // last configure_lane (measured only, the sequence is unchanged) and the per-channel counters at the last look start
    double tm_lo = 0, tm_gain = 0, tm_bw = 0, tm_lock = 0;         // ms: set_rx_frequency, set_rx_gain, DDC rate + readback, LO lock wait
    uint64_t look_pow0[4] = { 0, 0, 0, 0 }, look_fr0[4] = { 0, 0, 0, 0 }; double look_t0 = 0;
    bool raw = false;                           // --raw-lanes: DDC -> host, no channelizer (ch_frames[0] counts samples)
    double raw_t0 = 0;                          // host time of the raw lane's last start (stall watchdog)
    // raw-lane wedge check (2026-12-08, main thread only): last_rx_ns seen, run_id + host time when it last moved
    uint64_t raw_seen_ns = 0; uint32_t raw_mark_run = 0; double raw_mark_t = 0; bool raw_ok = false;
    // v6.1 live switch (control "mode <lane> chan|raw"): what the host asks for (written as SR_MODE at every start in MON,
    // 0 in DF) and RB_MODE read once per second (main thread)
    std::atomic<bool> want_raw{false}; std::atomic<uint64_t> rb_mode{0};
    // 2026-12-15: the lane's MON settings, saved by "mode df" (from MON) and restored by "mode mon" in the same restart
    double mon_freq = 0, mon_bw = 0, mon_gain = 0; bool mon_saved = false;
    Lane() { for (auto& s : subs) s = 0; for (auto& s : subx) s = 0; }
};

static uint64_t rd(Lane& L, uint32_t a) { std::lock_guard<std::mutex> g(g_ctl); return L.q->user_reg_read64(a); }
static void wr(Lane& L, uint32_t a, uint32_t v) { std::lock_guard<std::mutex> g(g_ctl); L.q->sr_write(a, v); }

// rx thread: nothing but recv into the ring (D5)
static void rx_thread(Lane& L, std::atomic<bool>& run) {
    uhd::rx_metadata_t md;
    std::vector<std::complex<int16_t>> spare(v6::PKT_MAX_WORDS + 4);
    while (run) {
        v6::Slot* s = L.ring->producer_slot();
        std::complex<int16_t>* dst = s ? reinterpret_cast<std::complex<int16_t>*>(s->w) : spare.data();
        size_t n = 0;
        try { n = L.st->recv(dst, v6::PKT_MAX_WORDS + 4, md, 0.1, true); }
        catch (const std::exception& e) {                        // never let an exception end the program from here
            if (L.rx_exc++ < 5) say("  *** lane %d rx: %s\n", L.l, e.what());
            note_exc("lane rx", e.what());
            if (L.running) { L.running = false; L.recover = true; L.need_restart = true; }   // the main loop restarts the lane
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            continue;
        }
        catch (...) { if (L.rx_exc++ < 5) say("  *** lane %d rx: unknown exception\n", L.l);
            if (L.running) { L.running = false; L.recover = true; L.need_restart = true; }
            std::this_thread::sleep_for(std::chrono::milliseconds(20)); continue; }
        using E = uhd::rx_metadata_t;
        if (md.error_code == E::ERROR_CODE_TIMEOUT) { ++L.uhd_timeout; continue; }
        uint32_t fl = 0;
        if (md.error_code == E::ERROR_CODE_OVERFLOW) {
            if (md.out_of_sequence) fl |= v6::F_SEQ_GAP;      // UHD reports a CHDR sequence gap this way
            else { ++L.uhd_ovf; if (L.running) L.need_restart = true; }
        } else if (md.error_code == E::ERROR_CODE_LATE_COMMAND) { ++L.uhd_late; if (L.running) L.need_restart = true; }
        else if (md.error_code != E::ERROR_CODE_NONE) ++L.uhd_other;
        if (md.more_fragments) ++L.frag;                       // longer than any gate packet: rejected as too long below
        if (n == 0) { if (fl & v6::F_SEQ_GAP) ++L.stats.seq_gaps; continue; }
        L.last_rx_ns = now_ns(); ++L.rx_pkts;
        if (!s) { ++L.host_drop; continue; }                   // ring full: counted, never blocks recv
        s->n = uint32_t(n); s->flags = fl | (L.run_id.load() << 8); s->t_ns = L.last_rx_ns;
        L.ring->produce();
        const uint64_t lv = L.ring->level(); if (lv > L.ring_max) L.ring_max = lv;
    }
}

// raw lane (--raw-lanes): one thread does recv + publish. UHD converts sc16 -> fc32 / sc16 itself; messages of ~2 ms of
// samples go to channel 0's XPUB (it drops them when nobody subscribed); the statistics count every sample as one "frame" of
// channel 0, so open% = 100 and look_stats / pwr give channel 0's level in dBFS like a channelized lane.
static void raw_rx_thread(Lane& L, std::atomic<bool>& run, v6::ZFmt fmt) {
    uhd::rx_metadata_t md;
    const bool f32 = fmt == v6::Z_FC32;
    const size_t esz = f32 ? 2 * sizeof(float) : 2 * sizeof(int16_t);
    const size_t chunk = 8192;                                 // samples per recv
    std::vector<char> buf;
    size_t have = 0;                                           // samples waiting in buf
    uint64_t t_sub = 0; char sb[256];
    uint32_t run_seen = L.run_id;
    while (run) {
        const uint64_t t = now_ns();
        if (t - t_sub > 10000000ull) {                         // XPUB subscription messages, every 10 ms
            t_sub = t;
            for (int c = 0; c < 4; ++c) for (;;) {
                const int n = zmq_recv(L.zs[c], sb, sizeof sb, ZMQ_DONTWAIT);
                if (n <= 0) break;
                if (sb[0] == 1) ++L.subs[c]; else if (sb[0] == 0 && L.subs[c] > 0) --L.subs[c];
            }
            if (have && L.subs[0] > 0) { if (zmq_send(L.zs[0], buf.data(), have * esz, ZMQ_DONTWAIT) < 0) ++L.zdrop; have = 0; }
        }
        const size_t msg = std::max<size_t>(4096, size_t(L.plan.bw_actual * 0.002));
        if (buf.size() < (msg + chunk) * esz) buf.resize((msg + chunk) * esz);
        if (L.run_id != run_seen) { run_seen = L.run_id; have = 0; }   // a new start: never join samples across a restart
        size_t n = 0;
        try { n = L.st->recv(buf.data() + have * esz, chunk, md, 0.1, true); }
        catch (const std::exception& e) {
            if (L.rx_exc++ < 5) say("  *** lane %d rx: %s\n", L.l, e.what());
            note_exc("lane rx", e.what());
            if (L.running) { L.running = false; L.need_restart = true; }
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            continue;
        }
        catch (...) { if (L.rx_exc++ < 5) say("  *** lane %d rx: unknown exception\n", L.l);
            if (L.running) { L.running = false; L.need_restart = true; }
            std::this_thread::sleep_for(std::chrono::milliseconds(20)); continue; }
        using E = uhd::rx_metadata_t;
        if (md.error_code == E::ERROR_CODE_TIMEOUT) { ++L.uhd_timeout; continue; }
        if (md.error_code == E::ERROR_CODE_OVERFLOW) {
            if (md.out_of_sequence) ++L.stats.seq_gaps;
            else ++L.uhd_ovf;                                  // UHD's overflow handler restarts the radio stream by itself
        } else if (md.error_code == E::ERROR_CODE_LATE_COMMAND) { ++L.uhd_late; if (L.running) L.need_restart = true; }
        else if (md.error_code != E::ERROR_CODE_NONE) ++L.uhd_other;
        if (n == 0) continue;
        L.last_rx_ns = now_ns(); ++L.rx_pkts;
        if (!L.running) continue;                              // halted: drained, not published
        uint64_t pw = 0;
        if (f32) { const float* x = reinterpret_cast<const float*>(buf.data() + have * esz);
            double a = 0; for (size_t i = 0; i < 2 * n; ++i) a += double(x[i]) * double(x[i]);
            pw = uint64_t(a * 1073741824.0); }
        else { const int16_t* x = reinterpret_cast<const int16_t*>(buf.data() + have * esz);
            for (size_t i = 0; i < 2 * n; ++i) pw += uint64_t(int32_t(x[i]) * int32_t(x[i])); }
        ++L.stats.pkts; L.stats.iq_words += n; L.stats.wire_bytes += uint64_t(4 * n) + 86u * ((n + 363) / 364);
        L.stats.frames += n; L.stats.ch_frames[0] += n; L.stats.ch_pow[0] += pw; L.stats.last_mask = 1;
        have += n;
        if (have >= msg) {
            if (L.subs[0] > 0 && zmq_send(L.zs[0], buf.data(), have * esz, ZMQ_DONTWAIT) < 0) ++L.zdrop;
            have = 0;
        }
    }
}

// work thread: words, parse, statistics, ZMQ for subscribed channels, record (D5-D7)
static void work_loop(Lane& L, std::atomic<bool>& run, v6::ZFmt fmt, int fcap) {
    v6::LaneOut out(L.l, fcap, fmt, v6::msg_samples_for(L.plan.bw), [&](int c, const void* p, size_t len) {
        if (zmq_send(L.zs[c], p, len, ZMQ_DONTWAIT) < 0) ++L.zdrop; }, g_pfmt);
    out.set_ix_publish([&](int c, const void* p, size_t len) { if (zmq_send(L.zx[c], p, len, ZMQ_DONTWAIT) < 0) ++L.zdrop; });
    out.set_time_base([&](uint32_t run, v6::TimeBase& tb) { std::lock_guard<std::mutex> g(L.tb_mu); tb = L.tb; return tb.run == run; });
    int mapping = 0;                             // 1: word = (I << 16) | Q from complex<int16>{I, Q}; 2: swapped (v5 detect)
    uint64_t t_sub = 0;
    std::vector<uint32_t> w(v6::PKT_MAX_WORDS + 4);
    char sb[256];
    while (run) {
        const uint64_t t = now_ns();
        if (t - t_sub > 10000000ull) {           // XPUB subscription messages, every 10 ms
            t_sub = t;
            for (int c = 0; c < 4; ++c) {
                for (;;) {
                    const int n = zmq_recv(L.zs[c], sb, sizeof sb, ZMQ_DONTWAIT);
                    if (n <= 0) break;
                    if (sb[0] == 1) ++L.subs[c]; else if (sb[0] == 0 && L.subs[c] > 0) --L.subs[c];
                }
                const bool on = L.subs[c] > 0;
                if (on != out.subscribed(c)) { if (!on) out.flush_all(); out.set_subscribed(c, on); }
                if (L.zx[c]) for (;;) {                   // v6.1 indexed stream subscriptions
                    const int n = zmq_recv(L.zx[c], sb, sizeof sb, ZMQ_DONTWAIT);
                    if (n <= 0) break;
                    if (sb[0] == 1) ++L.subx[c]; else if (sb[0] == 0 && L.subx[c] > 0) --L.subx[c];
                }
                const bool onx = L.subx[c] > 0 && g_pfmt == v6::FMT_V61;
                if (onx != out.subscribed_ix(c)) { if (!onx) out.flush_all(); out.set_subscribed_ix(c, onx); }
            }
            out.set_lo_half(L.lo_half_now);
            out.set_index_rate(L.plan.bw_actual / 2.0);
            out.flush_all();                      // a slow channel's partial message leaves within ~10 ms
            L.stats.lo_mismatch += 0;
        }
        const v6::Slot* s = L.ring->consumer_slot();
        if (!s) { std::this_thread::sleep_for(std::chrono::microseconds(200)); continue; }
        const uint32_t n = s->n;
        const uint32_t* raw = s->w;
        // complex<int16_t> {I, Q} in memory = little-endian u32 (Q << 16) | I; mapping 1 wants (I << 16) | Q
        if (mapping == 0 && n >= 1) {
            const uint32_t r0 = raw[0], m1 = (r0 << 16) | (r0 >> 16);
            auto mk = [](uint32_t x) { const uint32_t b = x >> 24; return b == 0xA5u || b == 0xA6u || b == 0xA7u; };   // v6.0 / v6.1 markers
            mapping = mk(m1) ? 1 : (mk(r0) ? 2 : 0);
        }
        if (mapping == 1) for (uint32_t i = 0; i < n; ++i) w[i] = (raw[i] << 16) | (raw[i] >> 16);
        else std::memcpy(w.data(), raw, n * 4u);
        out.packet(w.data(), n, s->flags, L.stats, s->t_ns);
        if (L.rec_on) {
            v6::Slot c; c.n = n; c.flags = s->flags; c.t_ns = s->t_ns; std::memcpy(c.w, w.data(), n * 4u);
            if (!L.rec.write(c)) ++L.rec_fail;
        }
        L.ring->consume();
    }
    out.flush_all();
    L.stats.lo_mismatch += 0;
}

// the work thread never ends the program: an exception is counted, printed and the loop starts again
static void work_thread(Lane& L, std::atomic<bool>& run, v6::ZFmt fmt, int fcap) {
    while (run) {
        try { work_loop(L, run, fmt, fcap); return; }
        catch (const std::exception& e) { if (L.wk_exc++ < 5) say("  *** lane %d work: %s\n", L.l, e.what()); note_exc("lane work", e.what()); }
        catch (...) { if (L.wk_exc++ < 5) say("  *** lane %d work: unknown exception\n", L.l); }
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
    }
}

// ------------------------------------------------------------------------------------------------ control plane
struct Ctx {
    Opt o;
    uhd::device3::sptr dev;
    uhd::property_tree::sptr tree;
    uhd::rfnoc::radio_ctrl::sptr r0, r1;
    std::vector<std::unique_ptr<Lane>> L;        // the lanes this run uses
    std::vector<uhd::rfnoc::block_ctrl_base::sptr> all_q;   // pfbquad_0..3 (all in the image)
    MetaQ meta;
    std::mutex grp;                              // one start / stop at a time
    std::atomic<int> starts{0}, start_fail{0}, autos{0};
    struct Hist { std::deque<double> t; double last = -1e9; bool said = false, held = false; };
    std::map<int, Hist> hist;                    // automatic-restart history PER GROUP (key = first lane), 2026-11-25 I8:
                                                 // one shared history let lane 2's restarts delay lane 0's
    std::atomic<bool> clear_auto{false};         // set by an operator start / freq / bw: forget the automatic-restart history
    double write_s = 10e-6;                      // measured time per settings write
    int connect_clr_bad = 0;
    double accepted_need = 0;                    // worst-case wire load of the fuller link accepted at start (B/s)
    // --mainapp
    bool share_ok = false;                       // lanes 0..3 all TwinRX: DF uses one shared LO (lane 2 exports)
    bool lo_shared = false;                      // the shared-LO routing is in force now (DF)
    std::string lo_proof = "-";                  // DF LO-share read-back after the last DF tune: PASS / FAIL / - (2026-12-11)
    bool sw_ok = false; uint32_t sw_cpb = 0; double sw_clk = 0;   // antenna switch UART brought up
    bool sw_known = false; uint8_t sw_byte = 0;  // the byte last sent (unknown until the first ant command)
};

static long long dev_ticks(Ctx& C) { std::lock_guard<std::mutex> g(g_ctl); return C.r0->get_time_now().to_ticks(TICK_HZ); }

// device time read back through every radio of the given lanes (each read waits for that radio's earlier commands)
static long long dev_ticks_after(const std::vector<Lane*>& G) {
    long long t = 0;
    for (Lane* p : G) { std::lock_guard<std::mutex> g(g_ctl); t = std::max(t, p->radio->get_time_now().to_ticks(TICK_HZ)); }
    return t;
}

static int lo_locked(Ctx& C, Lane& L) {
    if (L.lock_path.empty()) return -1;
    std::lock_guard<std::mutex> g(g_ctl);
    return C.tree->access<uhd::sensor_value_t>(L.lock_path).get().to_bool() ? 1 : 0;
}

// halt + drain one lane (D4 step 1); returns "" or a problem
static std::string halt_lane(Ctx& C, Lane& L) {
    L.running = false;
    { uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); c.stream_now = true;
      std::lock_guard<std::mutex> g(g_ctl); L.st->issue_stream_cmd(c); }
    if (!L.raw) wr(L, SR_HALT, 1);
    const double t0 = host_s();
    while (host_s() - t0 < C.o.drain_ms / 1e3) {             // drained: socket empty and no packet for 10 ms
        sleep_s(0.005);
        int q = 0; if (L.data_fd >= 0 && ioctl(L.data_fd, FIONREAD, &q) != 0) q = 0;
        if (q == 0 && now_ns() - L.last_rx_ns > 10000000ull) break;
    }
    std::string why;
    if (now_ns() - L.last_rx_ns <= 10000000ull) why = "packets still arriving after --drain-ms";
    if (L.raw) return why;
    const double t1 = host_s();
    while (host_s() - t1 < 0.05 && !((rd(L, RB_SYNC) >> 15) & 1)) sleep_s(0.002);   // arm_quiet
    if (!((rd(L, RB_SYNC) >> 15) & 1)) why += (why.empty() ? "" : "; ") + std::string("arm_quiet not reached in 50 ms");
    return why;
}

// tune + rate (D4 step 2) for one lane; "" or a problem
static std::string configure_lane(Ctx& C, Lane& L, double freq, double bw, double gain) {
    v6::Plan p = v6::plan_bw(bw, TICK_HZ);
    if (L.raw && p.ok) { p.bw_actual = p.ddc_rate; p.r = 1.0; }   // raw lane: the host gets the DDC output itself
    if (!p.ok) return "bandwidth " + std::to_string(bw) + ": " + p.why + " (radio rate " + std::to_string(TICK_HZ / 1e6) + " MS/s)";
    double got;
    {   std::lock_guard<std::mutex> g(g_ctl);
        const double a = host_s();
        L.lo = L.radio->set_rx_frequency(freq, L.rport); L.freq_req = freq;
        const double b = host_s();
        L.gain = L.radio->set_rx_gain(gain, L.rport);
        const double c = host_s();
        L.ddc->set_arg<double>("output_rate", p.ddc_rate, 0);
        L.ddc->set_arg<double>("freq", 0.0, 0);              // block 9 finding 12
        got = L.ddc->get_arg<double>("output_rate", 0);
        L.tm_lo = (b - a) * 1e3; L.tm_gain = (c - b) * 1e3; L.tm_bw = (host_s() - c) * 1e3; }
    if (std::fabs(got - p.ddc_rate) > 1.0) return "DDC output rate " + std::to_string(got) + " != " + std::to_string(TICK_HZ) + " / " + std::to_string(p.n);
    L.plan = p;
    const double t0 = host_s();
    while (host_s() - t0 < 0.5) {                             // LO lock (sensor), at least --lo-min-ms after the tune
        if (host_s() - t0 >= C.o.lo_min_ms / 1e3 && lo_locked(C, L) != 0) break;
        sleep_s(0.001);
    }
    L.tm_lock = (host_s() - t0) * 1e3;
    if (lo_locked(C, L) == 0) return "LO not locked 500 ms after the tune";
    if (p.r < 0.65 && L.noted_bw.insert(p.bw).second) {   // 2026-11-26: r down to 1/2 (TwinRX 50 .. 65 MS/s); once per lane and
        const v6::FilterQ q = v6::filter_q(p.r);              // bandwidth, after success; meta "N <lane> ..." (the GUIs show it)
        char b[320]; std::snprintf(b, sizeof b, "BW %.3f MS/s = resampler r %.3f at this %.0f MS/s radio: alias rejection about %.0f dB, "
                                   "passband ripple about %.2f dB (design ~83 dB / 0.03 dB; the 32-tap filter below r 0.65)",
                                   p.bw / 1e6, p.r, TICK_HZ / 1e6, -q.alias_db, q.ripple_db);
        say("  NOTE lane %d: %s\n", L.l, b); C.meta.push("N " + std::to_string(L.l) + " " + b);
    }
    L.lo_half = uint32_t(std::llround(L.lo / 2.0));
    return "";
}

// ------------------------------------------------------------------------------------------------ --mainapp additions
// (2026-12-02, MAIN_APP_V6; HemP: "all the inputs ... UART thing ... LO tuning has to happen to maintain coherence").
// Used only with --mainapp. LO sharing follows MAIN_APP's verified DF rules (MAIN_APP/cpp/src/sched/uhd_radio.cpp:131-228,
// guru DF work): ONE LO exported by board B's first channel (lane 2), lanes 0 + 1 external, lane 3 companion; routing
// UNTIMED while nothing streams; the DDC never gets a command time; RF tune timed on the RADIO blocks, lane l at
// T + l x 0.4 ms and the same RF again at T + 3 ms (one pass leaves the LO dividers in a random 90-degree state);
// lo_locked read on lane 2 only, after T + 7 ms (host clock). UHD channel k of their multi_usrp setup = lane k here.
static const double DF_STEP_S = 0.0004, DF_SECOND_PASS_S = 0.003, DF_CMD_LEAD_S = 0.05, DF_LOCK_CHECK_S = 0.007;
static const int DF_LO_MASTER = 2;

static Lane* lane_of(Ctx& C, int l) { for (auto& p : C.L) if (p->l == l) return p.get(); return nullptr; }

// look info (2026-12-03): what the FPGA sent per channel since the lane's last look start, from the counters the work thread
// already keeps (LaneStats ch_frames / ch_pow: one sample per open channel per frame). dBFS = mean I^2 + Q^2 of the channel's
// samples over 32768^2 (a full-scale complex tone = 0 dBFS); "-" = the channel was not open. "s=<look seconds> fr=f0,f1,f2,f3
// db=d0,d1,d2,d3"
static void look_mark(Lane& L) {
    for (int c = 0; c < 4; ++c) { L.look_pow0[c] = L.stats.ch_pow[c]; L.look_fr0[c] = L.stats.ch_frames[c]; }
    L.look_t0 = host_s();
}
static std::string look_stats(Lane& L) {
    char b[200]; int u = std::snprintf(b, sizeof b, "s=%.3f fr=", L.look_t0 > 0 ? host_s() - L.look_t0 : 0.0);
    uint64_t fr[4], pw[4];
    for (int c = 0; c < 4; ++c) { fr[c] = L.stats.ch_frames[c] - L.look_fr0[c]; pw[c] = L.stats.ch_pow[c] - L.look_pow0[c]; }
    for (int c = 0; c < 4; ++c) u += std::snprintf(b + u, sizeof b - u, "%s%llu", c ? "," : "", (unsigned long long)fr[c]);
    u += std::snprintf(b + u, sizeof b - u, " db=");
    for (int c = 0; c < 4; ++c) {
        if (fr[c]) u += std::snprintf(b + u, sizeof b - u, "%s%.1f", c ? "," : "", 10.0 * std::log10(std::max(double(pw[c]) / double(fr[c]), 1e-3) / 1073741824.0));
        else u += std::snprintf(b + u, sizeof b - u, "%s-", c ? "," : "");
    }
    return b;
}

// every lane on its own LO, no export (MON; also at start: a run killed in DF may have left the routing)
static void lo_internal_all(Ctx& C) {
    std::lock_guard<std::mutex> g(g_ctl);
    for (auto& p : C.L) p->radio->set_rx_lo_export_enabled(false, uhd::rfnoc::radio_ctrl::ALL_LOS, p->rport);
    for (auto& p : C.L) p->radio->set_rx_lo_source("internal", uhd::rfnoc::radio_ctrl::ALL_LOS, p->rport);
    C.lo_shared = false;
    C.lo_proof = "-";
}

// command time off on both radios, as multi_usrp::clear_command_time does (it writes time 0, which set_command_time also
// hands to the front ends, rx_frontends/*/time/cmd); block_ctrl_base::clear_command_time alone only forgets the block's own
// copy (review 2026-12-02 S1). Caller holds g_ctl.
static void clear_cmd_time(Ctx& C) {
    for (auto& r : { C.r0, C.r1 }) { r->set_command_time(uhd::time_spec_t(0.0)); for (size_t pt = 0; pt < 2; ++pt) r->clear_command_time(pt); }
}

static void df_lo_proof(Ctx& C);
// DF on one shared LO: every lane is halted by the caller, who holds C.grp. "" or a problem.
static std::string df_share_tune(Ctx& C, double lo, double bw) {
    const v6::Plan p = v6::plan_bw(bw, TICK_HZ);
    if (!p.ok) return "bandwidth " + std::to_string(bw) + ": " + p.why;
    Lane* M = lane_of(C, DF_LO_MASTER);
    if (!C.share_ok || !M || C.L.size() != 4) return "LO sharing needs lanes 0,1,2,3 on TwinRX";
    for (auto& q : C.L) {                                      // DDC rate + freq 0, UNTIMED (never a command time on a DDC)
        if (q->raw) continue;                                  // a raw lane keeps its own LO + rate (not in DF)
        std::lock_guard<std::mutex> g(g_ctl);
        q->ddc->set_arg<double>("output_rate", p.ddc_rate, 0);
        q->ddc->set_arg<double>("freq", 0.0, 0);
        const double got = q->ddc->get_arg<double>("output_rate", 0);
        if (std::fabs(got - p.ddc_rate) > 1.0) return "lane " + std::to_string(q->l) + " DDC output rate " + std::to_string(got);
    }
    {   std::lock_guard<std::mutex> g(g_ctl);                  // routing, untimed, nothing streaming
        for (auto& q : C.L) if (!q->raw) q->radio->set_rx_lo_export_enabled(false, uhd::rfnoc::radio_ctrl::ALL_LOS, q->rport);
        static const char* SRC[4] = { "external", "external", "internal", "companion" };
        for (auto& q : C.L) if (!q->raw) q->radio->set_rx_lo_source(SRC[q->l], uhd::rfnoc::radio_ctrl::ALL_LOS, q->rport);
        M->radio->set_rx_lo_export_enabled(true, uhd::rfnoc::radio_ctrl::ALL_LOS, M->rport);
        C.lo_shared = true;
    }
    std::vector<Lane*> by_l(4, nullptr); for (auto& q : C.L) by_l[size_t(q->l)] = q.get();
    const auto h0 = std::chrono::steady_clock::now();
    double sent = 0;
    {   // the timed tune: g_ctl held throughout, so no other control call of this program goes out with these times
        std::lock_guard<std::mutex> g(g_ctl);
        const uhd::time_spec_t T = C.r0->get_time_now() + uhd::time_spec_t(DF_CMD_LEAD_S);
        try {
            for (int l = 0; l < 4; ++l) {
                if (by_l[size_t(l)]->raw) continue;
                for (auto& r : { C.r0, C.r1 }) r->set_command_time(T + uhd::time_spec_t(l * DF_STEP_S));
                by_l[size_t(l)]->radio->set_rx_frequency(lo, by_l[size_t(l)]->rport);
            }
            for (auto& r : { C.r0, C.r1 }) r->set_command_time(T + uhd::time_spec_t(DF_SECOND_PASS_S));
            for (int l = 0; l < 4; ++l) if (!by_l[size_t(l)]->raw) by_l[size_t(l)]->radio->set_rx_frequency(lo, by_l[size_t(l)]->rport);
        } catch (...) {
            clear_cmd_time(C);
            throw;
        }
        clear_cmd_time(C);
        sent = std::chrono::duration<double>(std::chrono::steady_clock::now() - h0).count();
    }
    if (sent > DF_CMD_LEAD_S - 0.005) return "DF tune commands took " + std::to_string(sent * 1e3) + " ms to send: they may have reached the radio late";
    std::this_thread::sleep_until(h0 + std::chrono::duration_cast<std::chrono::steady_clock::duration>(std::chrono::duration<double>(DF_CMD_LEAD_S + DF_LOCK_CHECK_S)));
    if (lo_locked(C, *M) == 0) {
        const double lo1 = lo - 1.25e9;
        say("  DF: LO not locked at %.6f MHz; low-side LO1 fallback %.6f MHz on lane %d\n", lo / 1e6, lo1 / 1e6, DF_LO_MASTER);
        { std::lock_guard<std::mutex> g(g_ctl); M->radio->set_rx_lo_freq(lo1, "LO1", M->rport); }
        sleep_s(0.02);
        if (lo_locked(C, *M) == 0) return "DF: shared LO did not lock at " + std::to_string(lo / 1e6) + " MHz";
        C.meta.push("N " + std::to_string(DF_LO_MASTER) + " DF low-side LO1 at " + std::to_string(lo1 / 1e6) + " MHz: lane 2 phase can step 180 deg; recalibrate at this CF");
    }
    for (auto& q : C.L) {
        if (q->raw) continue;
        std::lock_guard<std::mutex> g(g_ctl);
        q->lo = q->radio->get_rx_frequency(q->rport); q->freq_req = lo; q->plan = p;
        q->lo_half = uint32_t(std::llround(q->lo / 2.0));
    }
    df_lo_proof(C);
    if (C.lo_proof != "PASS") return "DF LO-share proof FAIL (see the D lo_proof lines)";
    return "";
}

// DF LO-share proof (2026-12-11, HemP: "I need proof for LO sharing"): read back what every lane's TwinRX really uses after
// the DF tune -- per LO stage (LO1, LO2) its source, export flag and frequency, the channel's lo_locked sensor and its RF
// frequency -- and compare with what df_share_tune set: lane 2 internal + exported, lanes 0 / 1 external, lane 3 companion,
// one LO1 / LO2 / RF frequency on every lane. One "D lo_proof" line per lane + a verdict line (meta + log), C.lo_proof.
// A FAIL refuses the DF tune ("mode df" answers ERR). HW 2026-12-11, 5.8 GHz: all 4 lanes locked=1, routing as set: PASS.
static std::string lo_proof_lane(Ctx& C, Lane& q, double ref[3], std::string& bad) {
    static const char* WANT_SRC[4] = { "external", "external", "internal", "companion" };
    const int lk = lo_locked(C, q);
    std::lock_guard<std::mutex> g(g_ctl);
    char b[400];
    const double rf = q.radio->get_rx_frequency(q.rport);
    int u = std::snprintf(b, sizeof b, "D lo_proof lane=%d rf=%.0f locked=%d", q.l, rf, lk);
    if (lk != 1) bad += " lane" + std::to_string(q.l) + ":not_locked";
    if (!std::isfinite(ref[2])) ref[2] = rf; else if (std::fabs(rf - ref[2]) > 1.0) bad += " lane" + std::to_string(q.l) + ":rf_differs";
    // TwinRX in UHD 3.15 keeps source + export only for "all" LO stages (radio_ctrl::get_rx_lo_source looks for
    // los/<LO1|LO2>/source, which does not exist: read 2026-12-11); the stage frequencies are los/LO1, LO2/freq/value
    const std::string fe = std::string("/mboards/0/dboards/") + LANE[q.l].dboard + "/rx_frontends/" + LANE[q.l].fe + "/los/";
    const std::string src = C.tree->access<std::string>(fe + "all/source/value").get();
    const bool exp = C.tree->access<bool>(fe + "all/export").get();
    u += std::snprintf(b + u, sizeof b - u, " src=%s export=%d", src.c_str(), int(exp));
    if (src != WANT_SRC[q.l]) bad += " lane" + std::to_string(q.l) + ":src=" + src;
    if (exp != (q.l == DF_LO_MASTER)) bad += " lane" + std::to_string(q.l) + (exp ? ":exported" : ":not_exported");
    const char* NAMES[2] = { "LO1", "LO2" };
    for (int s = 0; s < 2; ++s) {
        const double f = C.tree->access<double>(fe + NAMES[s] + "/freq/value").get();
        u += std::snprintf(b + u, sizeof b - u, " %s=%.0f", NAMES[s], f);
        if (!std::isfinite(ref[s])) ref[s] = f; else if (std::fabs(f - ref[s]) > 1.0) bad += " lane" + std::to_string(q.l) + ":" + NAMES[s] + "_freq_differs";
    }
    return b;
}
static void df_lo_proof(Ctx& C) {
    double ref[3] = { NAN, NAN, NAN };
    std::string bad;
    for (auto& q : C.L) {
        if (q->raw) continue;
        std::string line;
        try { line = lo_proof_lane(C, *q, ref, bad); }
        catch (const std::exception& e) { line = "D lo_proof lane=" + std::to_string(q->l) + " read failed: " + e.what(); bad += " lane" + std::to_string(q->l) + ":read_failed"; }
        C.meta.push(line); say("  %s\n", line.c_str());
    }
    C.lo_proof = bad.empty() ? "PASS" : "FAIL";
    const std::string v = "D lo_proof verdict=" + C.lo_proof + (bad.empty() ? "" : bad);
    C.meta.push(v); say("  %s\n", v.c_str());
}

// antenna switch (fp_uart on Radio_0 port 0, the antsw_host sequence): bring-up, then one byte per "ant" command
static uint64_t sw_read(Ctx& C) { std::lock_guard<std::mutex> g(g_ctl); return C.r0->user_reg_read64(antsw::RB_STATUS, 0); }
static void sw_write(Ctx& C, uint32_t a, uint32_t d) { std::lock_guard<std::mutex> g(g_ctl); C.r0->sr_write(a, d, 0); }
static std::string sw_bring_up(Ctx& C) {
    const uint64_t rb = sw_read(C);
    if (uint32_t(rb >> 32) != antsw::MARKER) return "readback 24 is " + antsw::hex32(uint32_t(rb >> 32)) + antsw::hex32(uint32_t(rb)) + ", not the fp_uart marker FPUA (no front-panel UART in this image)";
    C.sw_cpb = antsw::clks_per_bit(C.sw_clk, C.o.baud);
    sw_write(C, antsw::SR_CTRL, 0);
    sw_write(C, antsw::SR_CTRL, antsw::ctrl_word(true, 0, C.sw_cpb));
    sw_write(C, antsw::SR_CLEAR, 0);
    const uint32_t st = uint32_t(sw_read(C));
    if (!(st & antsw::ST_ENABLE) || (st & (antsw::ST_OVF | antsw::ST_REJ))) return "UART not enabled after bring-up (status " + antsw::hex32(st) + ")";
    C.sw_ok = true;
    return "";
}
static std::string sw_send(Ctx& C, uint8_t byte) {
    if (!C.sw_ok) return "ERR antenna switch not available (bring-up failed at start)";
    const uint32_t st0 = uint32_t(sw_read(C));
    if (!(st0 & antsw::ST_ENABLE) || (st0 & (antsw::ST_OVF | antsw::ST_REJ))) return "ERR UART not ready (status " + antsw::hex32(st0) + ")";
    const uint32_t before = st0 & 0xFFFF;
    const auto t0 = std::chrono::steady_clock::now();
    sw_write(C, antsw::SR_PAIR, antsw::pair_word(0, byte));
    const double frame_s = 10.0 * C.sw_cpb / C.sw_clk;
    const auto deadline = t0 + std::chrono::duration_cast<std::chrono::steady_clock::duration>(std::chrono::duration<double>(4 * frame_s + 0.25));
    uint32_t st = 0;
    for (;;) {
        st = uint32_t(sw_read(C));
        const uint32_t n = ((st & 0xFFFF) - before) & 0xFFFF;   // 16-bit frame counter, wrap handled
        if (st & (antsw::ST_OVF | antsw::ST_REJ)) return "ERR uart flag set (status " + antsw::hex32(st) + ")";
        if (!(st & antsw::ST_ENABLE)) return "ERR UART disabled while sending (status " + antsw::hex32(st) + ")";
        if (n >= 2 && !(st & antsw::ST_BUSY) && antsw::queue(st) == 0) break;
        if (std::chrono::steady_clock::now() > deadline) return "ERR timeout: pair not sent (status " + antsw::hex32(st) + ")";
        std::this_thread::sleep_for(std::chrono::microseconds(200));
    }
    const double ms = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count() * 1e3;
    C.sw_known = true; C.sw_byte = byte;
    // the UART clock is taken as /mboards/0/tick_rate (the radio_clk) unless --uart-clk-hz: not yet measured on the 2945 (TwinRX
    // radio 100 MS/s, tick rate 200 MHz). A wrong clock shows as a pair time far from 2 frames: said in the reply (clock=suspect)
    const double want_ms = 2e3 * frame_s;
    const bool clk_ok = ms > 0.7 * want_ms && ms < 1.6 * want_ms + 1.0;
    char b[240]; std::snprintf(b, sizeof b, "OK ant=%s byte=%02x frames=%u pair_ms=%.2f want_ms=%.2f clock=%s",
                               antsw::mask_name(byte).c_str(), byte, st & 0xFFFF, ms, want_ms, clk_ok ? "ok" : "suspect");
    return b;
}

// RB_FAULT bits newly SET since the baseline (bit 4 order error is cleared by every arm, rtl/noc DESIGN 4 -- a 1 -> 0
// change is not a fault; bit 0 is the OR of the others)
static uint64_t fault_new(uint64_t now, uint64_t base) { return now & ~base & 0x1Eull; }

// Dead-lane recovery (review B1 / S1): a radio overflow or late command ends the radio's burst with EOB; the lane closes
// its gate for good (v6_sync_lane.v:211) and the DDC's rate changer can keep stale time state after a burst shorter
// than N (axi_rate_change.v:240-241, 396-411). With the radio stopped and the lane IDLE and drained, clear the
// DDC -> pfbquad edge the way UHD clears a connection (block_ctrl_base::_clear: 126 then 125): SR 126 on the DDC
// (clear_tx_seqnum: the DDC's own clear, v6_noc_block_ddc.v:247,281) and SR 125 on the pfbquad (its input port's
// expected sequence number). NOT yet verified on hardware.
static void clear_edge(Lane& L) {
    std::lock_guard<std::mutex> g(g_ctl);
    L.ddc->sr_write(126, 1); L.ddc->sr_write(126, 0);
    L.q->sr_write(125, 1); L.q->sr_write(125, 0);
}

static std::string hex64(uint64_t v) { char b[24]; std::snprintf(b, sizeof b, "%016llx", (unsigned long long)v); return b; }

// one start of group G (D4 steps 3-7). G is every DF lane, or one MON lane. Returns "" when started with a clean proof.
static std::string start_group_once(Ctx& C, std::vector<Lane*> G, const std::string& why);
// start a group; if it fails (refused / late / exception), mark its lanes for an automatic restart (review B1, 2026-11-24:
// "a lane must never stay dead") -- the main loop retries them with the restart backoff
static std::string start_group(Ctx& C, std::vector<Lane*> G, const std::string& why) {
    std::string r;
    try { r = start_group_once(C, G, why); }
    catch (const std::exception& e) { r = std::string("exception: ") + e.what(); note_exc("start", e.what()); }
    if (!r.empty() && C.o.auto_max != 0 && !g_ctl_lost) {
        for (Lane* p : G) { p->recover = true; p->need_restart = true; }
        say("  *** start (%s) failed: %s -- automatic retry\n", why.c_str(), r.c_str());
        C.meta.push("E start failed, retrying: " + r);
    }
    return r;
}
static std::string start_group_once(Ctx& C, std::vector<Lane*> G, const std::string& why) {
    std::lock_guard<std::mutex> grp(C.grp);
    const Opt& o = C.o;
    std::sort(G.begin(), G.end(), [](Lane* a, Lane* b) { return a->l < b->l; });   // lane 0 first: its checks are read first
    char line[1024];
    if (G.size() == 1 && G[0]->raw) {                           // raw lane: halt + drain, then stream now (no T, no proof registers)
        Lane& L = *G[0];
        const std::string h = halt_lane(C, L); if (!h.empty()) say("  lane %d halt: %s\n", L.l, h.c_str());
        { uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS); c.stream_now = true;
          std::lock_guard<std::mutex> g(g_ctl); L.st->issue_stream_cmd(c); }
        L.raw_t0 = host_s(); ++L.run_id; L.running = true; L.fc_still = 0; L.fc_prev = 0;
        ++C.starts;
        std::snprintf(line, sizeof line, "G start why=%s lanes=%x raw=1 rate=%.0f lo=%.0f proof=PASS (raw lane: DDC -> host, no channelizer)",
                      why.c_str(), 1u << L.l, L.plan.bw_actual, L.lo);
        C.meta.push(line); say("  %s\n", line);
        return "";
    }
    uint32_t gmask = 0; for (Lane* p : G) gmask |= 1u << p->l;
    if (g_mode == DF) {                                         // H3: same N and step on every DF lane
        for (Lane* p : G) if (p->plan.n != G[0]->plan.n || p->plan.step != G[0]->plan.step) return "DF lanes differ in N / step";
    }
    for (int attempt = 0; attempt < 3; ++attempt) {
        for (Lane* p : G) { const std::string h = halt_lane(C, *p); if (!h.empty()) say("  lane %d halt: %s\n", p->l, h.c_str()); }
        for (Lane* p : G) if (p->recover.exchange(false)) { clear_edge(*p); say("  lane %d: DDC -> pfbquad edge cleared (recovery)\n", p->l); }
        // step 3: lane registers while IDLE
        for (Lane* p : G) {
            Lane& L = *p;
            wr(L, SR_THRESH_T, uint32_t(std::min(65535.0, std::max(0.0, std::round(std::pow(10.0, o.thr_db / 10.0) * 256.0)))));
            wr(L, SR_FCAP, uint32_t(o.fcap)); wr(L, SR_WIN_HALF, uint32_t(o.win_half));
            wr(L, SR_LO_HALF, L.lo_half); wr(L, SR_ANT, uint32_t(L.l)); wr(L, SR_RS_STEP, L.plan.step);
            wr(L, SR_N_TICK, uint32_t(L.plan.n) * TICK_M); wr(L, SR_GMASK, gmask);
            if (g_pfmt == v6::FMT_V61) wr(L, SR_MODE, (g_mode == MON && L.want_raw) ? 1u : 0u);   // DF: channelizer only
            L.lo_half_now = L.lo_half;
        }
        // step 4: T, beyond the tap load
        std::vector<Lane*> load;                                // DF: one decision for the whole group (review S4)
        for (Lane* p : G) if (p->loaded_r != p->plan.r) load.push_back(p);
        if (g_mode == DF && !load.empty()) load = G;
        const bool bcast = !load.empty() && g_mode == DF && std::find_if(load.begin(), load.end(), [](Lane* p) { return p->l == 0; }) != load.end();
        const double n_loads = load.empty() ? 0.0 : (bcast ? 1.0 : double(load.size()));
        const double margin_s = (n_loads * v6::TAP_WRITES * C.write_s * 2.0 + o.margin_ms / 1e3) * double(1 << attempt);
        const long long T = dev_ticks(C) + (long long)std::llround(margin_s * TICK_HZ);
        for (Lane* p : G) { wr(*p, SR_T_START_LO, uint32_t(T & 0xFFFFFFFFll)); wr(*p, SR_T_START_HI, uint32_t(uint64_t(T) >> 32)); }
        // step 5: arm, load, check, taps_done
        for (Lane* p : G) {
            const bool ld = std::find(load.begin(), load.end(), p) != load.end();
            wr(*p, SR_ARM, ld ? 1u : 0u);
        }
        std::string err;
        for (Lane* p : G) {                                     // the arm must have been accepted (review S4)
            const uint64_t sy = rd(*p, RB_SYNC);
            if ((sy & 3) != 1 || ((sy >> 7) & 1)) { std::snprintf(line, sizeof line, "lane %d arm not accepted (RB_SYNC %016llx)", p->l, (unsigned long long)sy);
                err += std::string(err.empty() ? "" : "; ") + line; }
        }
        if (err.empty() && !load.empty()) {
            const v6::Taps taps = v6::design_taps(load[0]->plan.r);
            const uint32_t cs = v6::tw_checksum(taps);
            std::vector<Lane*> writers;
            if (bcast) {
                for (Lane* p : load) if (p->l != 0) wr(*p, SR_TW_BCAST, 1);
                for (Lane* p : load) if (p->l == 0) writers.push_back(p);
            } else writers = load;
            for (Lane* p : writers) {
                const v6::Taps t2 = v6::design_taps(p->plan.r);
                std::lock_guard<std::mutex> g(g_ctl);
                p->q->sr_write(SR_TW_ADDR, 0);
                for (int a = 0; a < v6::TAP_WRITES; ++a) p->q->sr_write(SR_TW_DATA, uint32_t(t2[size_t(a)]) & 0x1FFFFFFu);
            }
            for (Lane* p : load) {                              // O2 / H9: every loading lane checks itself
                const uint64_t rs = rd(*p, RB_RS), sum = rd(*p, RB_TW_SUM) & 0xFFFFFFFFull;
                const uint32_t want = v6::tw_checksum(v6::design_taps(p->plan.r));
                const unsigned cnt = unsigned(rs & 0x3FFF), terr = unsigned((rs >> 33) & 1);
                if (cnt != unsigned(v6::TAP_WRITES) || terr || sum != want) {
                    std::snprintf(line, sizeof line, "lane %d tap load: tw_cnt %u (want %d) tw_err %u tw_sum %08llx (want %08x)",
                                  p->l, cnt, v6::TAP_WRITES, terr, (unsigned long long)sum, want);
                    err += std::string(err.empty() ? "" : "; ") + line;
                }
            }
            (void)cs;
            if (err.empty()) for (Lane* p : load) { wr(*p, SR_TAPS_DONE, 1); p->loaded_r = p->plan.r; }
        }
        if (!err.empty()) {
            for (Lane* p : G) { wr(*p, SR_HALT, 1); p->loaded_r = -1; }
            ++C.start_fail; C.meta.push("E start FAIL " + err); say("  *** start refused: %s\n", err.c_str());
            return err;
        }
        // step 6: timed start at T on every lane, then the late check through every radio
        const uhd::time_spec_t ts = uhd::time_spec_t::from_ticks(T, TICK_HZ);
        const long long t_before = dev_ticks(C);
        for (Lane* p : G) ++p->run_id;                          // per ATTEMPT (review 2026-12-14 S5): a "possibly late" start
                                                                // that did happen must not share the previous run's id (v6.1 W3)
        for (Lane* p : G) {                                     // radio time of this run (2026-12-17): x[0] at vita_first =
            std::lock_guard<std::mutex> g(p->tb_mu);            // T + FIRST_OFS (checked by the proof below), N ticks per raw sample
            p->tb.run = p->run_id; p->tb.x0_ticks = T + FIRST_OFS; p->tb.n_ticks = uint32_t(p->plan.n); p->tb.tick_hz = TICK_HZ;
            p->tb.host_start_ns = now_ns(); p->tb.ok = g_pfmt == v6::FMT_V61 && p->plan.step == 0 && p->plan.n > 0;   // raw at r = 1 only
        }
        for (Lane* p : G) {
            uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS);
            c.stream_now = false; c.time_spec = ts;
            std::lock_guard<std::mutex> g(g_ctl); p->st->issue_stream_cmd(c);
        }
        const long long t_after = dev_ticks_after(G);
        if (t_after >= T - (long long)(1e-3 * TICK_HZ)) {
            std::snprintf(line, sizeof line, "start attempt %d possibly late: device %.3f ms past T - 1 ms; retry with 2x margin",
                          attempt + 1, double(t_after - (T - (long long)(1e-3 * TICK_HZ))) / TICK_HZ * 1e3);
            say("  %s\n", line); C.meta.push(std::string("E ") + line);
            continue;
        }
        for (Lane* p : G) { p->running = true; p->fc_still = 0; p->fc_prev = 0; }
        ++C.starts;
        // step 7: proof after T + 20 ms (device time)
        while (dev_ticks(C) < T + (long long)(0.02 * TICK_HZ)) sleep_s(0.002);
        std::vector<uint64_t> vf, tr, tf;
        std::string bad;
        for (Lane* p : G) {
            Lane& L = *p;
            const uint64_t sy = rd(L, RB_SYNC), sy2 = rd(L, RB_SYNC2), tu = rd(L, RB_T_USED), u1 = rd(L, RB_USED), u2 = rd(L, RB_USED2);
            const uint64_t vfi = rd(L, RB_VITA_FIRST), tri = rd(L, RB_T_REL), tfi = rd(L, RB_T_FIRST), flt = rd(L, RB_FAULT);
            vf.push_back(vfi); tr.push_back(tri); tf.push_back(tfi);
            std::string lb;
            const unsigned state = unsigned(sy & 3);
            if (state != 2) lb += " state=" + std::to_string(state);
            if (!((sy >> 2) & 1)) lb += " gate_closed";
            if (!((sy >> 3) & 1)) lb += " vita_not_ok";
            static const char* fl[] = { "late", "early_data", "rst_seen", "arm_refused", "eob_seen", "time_err", "fifo_full_seen", "mask_err", "member_missing" };
            static const int fb[] = { 4, 5, 6, 7, 8, 9, 10, 11, 12 };
            for (int i = 0; i < 9; ++i) if ((sy >> fb[i]) & 1) lb += std::string(" ") + fl[i];
            if (tu != uint64_t(T)) lb += " t_used!=T";
            if ((u1 & 0xFFFFFFFFull) != L.lo_half || ((u1 >> 32) & 0xFF) != uint64_t(L.l) || ((u1 >> 40) & 0xF) != gmask) lb += " used!=written";
            if ((u2 & 0xFFFFFFFFull) != L.plan.step || ((u2 >> 32) & 0xFFFF) != uint64_t(L.plan.n) * TICK_M) lb += " used2!=written";
            if (vfi != uint64_t(T + FIRST_OFS)) lb += FIRST_OFS ? " vita_first!=T+1" : " vita_first!=T";
            if (fault_new(flt, L.fault0)) lb += " fault_set";
            if ((sy2 >> 8) & 1) lb += " clr_bad";
            std::snprintf(line, sizeof line, "T %d why=%s T=%lld vita_first=%llu t_first=%llu t_rel=%llu sync=%s sync2=%s fault=%llx n=%d step=%08x lo_half=%u gmask=%x bad=%s",
                          L.l, why.c_str(), T, (unsigned long long)vfi, (unsigned long long)tfi, (unsigned long long)tri, hex64(sy).c_str(),
                          hex64(sy2).c_str(), (unsigned long long)flt, L.plan.n, L.plan.step, L.lo_half, gmask, lb.empty() ? "-" : lb.c_str());
            C.meta.push(line); say("  %s\n", line);
            if (!lb.empty()) bad += " lane" + std::to_string(L.l) + ":" + lb;
            {   std::lock_guard<std::mutex> g(L.tb_mu);           // a failed proof: no radio time for this run's samples from now on
                if (L.tb.run == L.run_id) { if (!lb.empty()) L.tb.ok = false; else L.tb.x0_ticks = (int64_t)vfi; }
            }
        }
        std::string info;
        if (G.size() > 1) {                                     // DF: same first sample, same release, t_first within TSKEW
            for (size_t i = 1; i < G.size(); ++i) {
                if (vf[i] != vf[0]) bad += " vita_first_differs";
                if (tr[i] != tr[0]) bad += " t_rel_differs";
            }
            // TSKEW is the independent check that the two radios' timekeepers agree (sync DESIGN 4 (2)). The two ports of ONE
            // radio share one timekeeper and one crossbar port: one port's first packet queues behind the other's, and WHICH
            // port goes first changes from start to start (2945, 2026-11-25: 205-237 ce_clk, lane 1 late in one start, lane 0
            // in the next, independently per radio). So compare per radio: the earliest arrival of radio 0 with the earliest of
            // radio 1, and the latest with the latest (2945 starts: 1..20 clk apart). One lane per radio = the old check.
            long long mn[2] = { 0, 0 }, mx[2] = { 0, 0 }; bool have[2] = { false, false };
            for (size_t i = 0; i < G.size(); ++i) {
                const int ri = G[i]->radio == C.r0 ? 0 : 1; const long long v = (long long)tf[i];
                if (!have[ri]) { mn[ri] = mx[ri] = v; have[ri] = true; } else { mn[ri] = std::min(mn[ri], v); mx[ri] = std::max(mx[ri], v); }
            }
            if (have[0] && have[1]) {
                const long long dmin = mn[1] - mn[0], dmax = mx[1] - mx[0];
                if (dmin > TSKEW || dmin < -TSKEW) bad += " t_first_skew(first)=" + std::to_string(dmin);
                if (dmax > TSKEW || dmax < -TSKEW) bad += " t_first_skew(last)=" + std::to_string(dmax);
            }
            const long long port_skew = std::max(have[0] ? mx[0] - mn[0] : 0, have[1] ? mx[1] - mn[1] : 0);
            if (port_skew) info = " port_skew=" + std::to_string(port_skew);
        }
        std::snprintf(line, sizeof line, "G start why=%s lanes=%x T=%lld cmd_slack_ms=%.3f proof=%s%s%s", why.c_str(), gmask, T,
                      double(T - t_after) / TICK_HZ * 1e3, bad.empty() ? "PASS" : "FAIL", bad.c_str(), info.c_str());
        C.meta.push(line); say("  %s\n", line);
        if (!bad.empty()) { for (Lane* p : G) ++p->proof_fail; ++C.start_fail; }
        (void)t_before;
        return bad;
    }
    for (Lane* p : G) wr(*p, SR_HALT, 1);
    ++C.start_fail;
    return "three start attempts were late";
}

// ------------------------------------------------------------------------------------------------ options
static bool parse_dlist(const std::string& s, std::vector<double>& v) {
    v.clear(); std::stringstream ss(s); std::string t;
    while (std::getline(ss, t, ',')) { char* e = nullptr; const double d = std::strtod(t.c_str(), &e); if (t.empty() || *e) return false; v.push_back(d); }
    return !v.empty();
}
static int bad(const std::string& m) { std::fprintf(stderr, "rx_channelize_v6: %s\n", m.c_str()); return 2; }

static int parse_opts(int argc, char** argv, Opt& o) {
    auto num = [](const char* s, double& d) { char* e = nullptr; d = std::strtod(s, &e); return *s && !*e && std::isfinite(d); };
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto val = [&]() -> const char* { return i + 1 < argc ? argv[++i] : nullptr; };
        const char* v = nullptr; double d = 0;
        if (a == "--check-args") { o.check_args = true; continue; }
        if (a == "--oversubscribe") { o.oversub = true; continue; }
        if (a == "--tuning") { o.tuning = true; continue; }
        if (a == "--mainapp") { o.mainapp = true; continue; }
        if (!(v = val())) return bad("option " + a + " needs a value (or is unknown)");
        if (a == "--lanes") {
            o.lanes.clear(); std::vector<double> t; if (!parse_dlist(v, t)) return bad("--lanes: list of 0..3");
            for (double x : t) { if (x != std::floor(x) || x < 0 || x > 3) return bad("--lanes: each lane is 0..3");
                if (std::find(o.lanes.begin(), o.lanes.end(), int(x)) != o.lanes.end()) return bad("--lanes: a lane is listed twice");
                o.lanes.push_back(int(x)); }
        }
        else if (a == "--freq") { if (!parse_dlist(v, o.freq)) return bad("--freq: Hz or a list"); }
        else if (a == "--bw")   { if (!parse_dlist(v, o.bw)) return bad("--bw: S/s or a list"); }
        else if (a == "--gain") { if (!parse_dlist(v, o.gain)) return bad("--gain: dB or a list"); }
        else if (a == "--mode") { const std::string m = v; if (m == "df") o.mode = DF; else if (m == "mon") o.mode = MON; else return bad("--mode df|mon"); }
        else if (a == "--thr-db") { if (!num(v, d) || d < 0 || d > 24) return bad("--thr-db 0..24"); o.thr_db = d; }
        else if (a == "--fcap") { if (!num(v, d) || d != std::floor(d) || d < 8 || d > 349) return bad("--fcap 8..349 (gate README finding 1: keep it large)"); o.fcap = int(d); }
        else if (a == "--win-half") { if (!num(v, d) || d != std::floor(d) || d < 1 || d > 4095) return bad("--win-half 1..4095"); o.win_half = int(d); }
        else if (a == "--k") { if (!num(v, d) || d != std::floor(d) || d < 5 || d > 10) return bad("--k 5..10"); o.k = int(d); }
        else if (a == "--tmo") { if (!num(v, d) || d != std::floor(d) || d < 2 || d > 1048575) return bad("--tmo 2..1048575"); o.tmo = int(d); }
        else if (a == "--secs") { if (!num(v, d) || d < 0) return bad("--secs >= 0"); o.secs = d; }
        else if (a == "--link-pct") { if (!num(v, d) || d < 10 || d > 100) return bad("--link-pct 10..100"); o.link_pct = d; }
        else if (a == "--margin-ms") { if (!num(v, d) || d < 5 || d > 2000) return bad("--margin-ms 5..2000"); o.margin_ms = d; }
        else if (a == "--lo-min-ms") { if (!num(v, d) || d < 0 || d > 200) return bad("--lo-min-ms 0..200"); o.lo_min_ms = d; }
        else if (a == "--drain-ms") { if (!num(v, d) || d < 20 || d > 5000) return bad("--drain-ms 20..5000"); o.drain_ms = d; }
        else if (a == "--uhd-defaults") { const std::string m = v; if (m == "on") o.uhd_defaults = true; else if (m == "off") o.uhd_defaults = false; else return bad("--uhd-defaults on|off"); }
        else if (a == "--pin") { o.pin = v; if (o.pin != "auto" && o.pin != "on" && o.pin != "off") return bad("--pin auto|on|off"); }
        else if (a == "--queue-check") { o.queue_check = v; if (o.queue_check != "retry" && o.queue_check != "warn" && o.queue_check != "exit" && o.queue_check != "off") return bad("--queue-check retry|warn|exit|off"); }
        else if (a == "--restart-max-s") { if (!num(v, d) || d < 0.05 || d > 60) return bad("--restart-max-s 0.05..60"); o.restart_max_s = d; }
        else if (a == "--raw-wedge-s") { if (!num(v, d) || (d != 0 && (d < 2 || d > 120))) return bad("--raw-wedge-s 0 or 2..120"); o.raw_wedge_s = d; }
        else if (a == "--auto-max") { if (!num(v, d) || d != std::floor(d) || d < 0 || d > 100) return bad("--auto-max 0..100"); o.auto_max = int(d); }
        else if (a == "--zbase") { if (!num(v, d) || d != std::floor(d) || d < 1024 || d > 65504) return bad("--zbase 1024..65504 (v6.1: zbase .. zbase + 31)"); o.zbase = int(d); }
        else if (a == "--meta-port") { if (!num(v, d) || d != std::floor(d) || d < 1024 || d > 65535) return bad("--meta-port 1024..65535"); o.meta_port = int(d); }
        else if (a == "--ctl-port") { if (!num(v, d) || d != std::floor(d) || d < 1024 || d > 65535) return bad("--ctl-port 1024..65535"); o.ctl_port = int(d); }
        else if (a == "--zfmt") { o.zfmt = v; if (o.zfmt != "fc32" && o.zfmt != "sc16") return bad("--zfmt fc32|sc16"); }
        else if (a == "--addr") o.addr = v;
        else if (a == "--addr2") o.addr2 = v;
        else if (a == "--net-cpus") { o.net_cpus = v; if (o.net_cpus != "avoid" && o.net_cpus != "off") return bad("--net-cpus avoid|off"); }
        else if (a == "--antenna") { o.antenna = v; if (o.antenna != "auto" && o.antenna != "RX1" && o.antenna != "RX2" && o.antenna != "TX/RX") return bad("--antenna auto|RX1|RX2|TX/RX"); }
        else if (a == "--devargs") o.devargs = v;
        else if (a == "--sargs") o.sargs = v;
        else if (a == "--record") o.record = v;
        else if (a == "--log") o.log = v;
        else if (a == "--raw-lanes") {
            o.raw_lanes.clear(); std::vector<double> t; if (!parse_dlist(v, t)) return bad("--raw-lanes: list of 0..3");
            for (double x : t) { if (x != std::floor(x) || x < 0 || x > 3) return bad("--raw-lanes: each lane is 0..3"); o.raw_lanes.push_back(int(x)); }
        }
        else if (a == "--mon-raw-lanes") {
            o.mon_raw_lanes.clear(); std::vector<double> t; if (!parse_dlist(v, t)) return bad("--mon-raw-lanes: list of 0..3");
            for (double x : t) { if (x != std::floor(x) || x < 0 || x > 3) return bad("--mon-raw-lanes: each lane is 0..3"); o.mon_raw_lanes.push_back(int(x)); }
        }
        else if (a == "--uart-clk-hz") { if (!num(v, d) || d < 1e6 || d > 500e6) return bad("--uart-clk-hz 1e6..500e6"); o.uart_clk = d; o.uart_opt = true; }
        else if (a == "--uart-baud") { if (!num(v, d) || d != std::floor(d) || d < 300 || d > 1000000) return bad("--uart-baud 300..1000000"); o.baud = int(d); o.uart_opt = true; }
        else return bad("unknown option " + a);
    }
    if (o.uart_opt && !o.mainapp) return bad("--uart-clk-hz / --uart-baud: unknown option without --mainapp");
    for (int l : o.raw_lanes) if (std::find(o.lanes.begin(), o.lanes.end(), l) == o.lanes.end()) return bad("--raw-lanes: lane " + std::to_string(l) + " is not in --lanes");
    for (int l : o.mon_raw_lanes) {
        if (std::find(o.lanes.begin(), o.lanes.end(), l) == o.lanes.end()) return bad("--mon-raw-lanes: lane " + std::to_string(l) + " is not in --lanes");
        if (std::find(o.raw_lanes.begin(), o.raw_lanes.end(), l) != o.raw_lanes.end()) return bad("--mon-raw-lanes: lane " + std::to_string(l) + " is also in --raw-lanes (DDC -> host bypass): one or the other");
    }
    auto ipv4 = [](const std::string& s) { unsigned a, b, c, d; char x; return std::sscanf(s.c_str(), "%u.%u.%u.%u%c", &a, &b, &c, &d, &x) == 4 && a < 256 && b < 256 && c < 256 && d < 256; };
    if (!ipv4(o.addr)) return bad("--addr must be an IPv4 address");
    if (!o.addr2.empty() && (!ipv4(o.addr2) || o.addr2 == o.addr)) return bad("--addr2 must be another IPv4 address (the USRP's second 10 GbE port)");
    const size_t N = o.lanes.size();
    for (auto* v : { &o.freq, &o.bw, &o.gain }) if (v->size() != 1 && v->size() != N) return bad("--freq / --bw / --gain: one value or one per lane");
    if (o.freq.size() == 1) o.freq.assign(N, o.freq[0]);
    if (o.bw.size() == 1) o.bw.assign(N, o.bw[0]);
    if (o.gain.size() == 1) o.gain.assign(N, o.gain[0]);
    for (size_t i = 0; i < N; ++i) {
        if (!(o.freq[i] >= 10e6 && o.freq[i] <= 6e9)) return bad("--freq 10e6 .. 6e9 Hz");
        if (!(o.gain[i] >= 0 && o.gain[i] <= 93.0)) return bad("--gain 0 .. 93 dB (UBX 0 .. 31.5, TwinRX 0 .. 93; checked against the board after open)");
        const v6::Plan p = v6::plan_bw(o.bw[i]); if (!p.ok) return bad("--bw " + std::to_string(o.bw[i]) + ": " + p.why);
    }
    if (o.mode == DF) {                                         // raw lanes are not in the DF group
        auto rw = [&](size_t i) { return std::find(o.raw_lanes.begin(), o.raw_lanes.end(), o.lanes[i]) != o.raw_lanes.end(); };
        size_t f = 0; while (f < N && rw(f)) ++f;
        for (size_t i = f + 1; i < N; ++i) if (!rw(i) && (o.freq[i] != o.freq[f] || o.bw[i] != o.bw[f])) return bad("--mode df: one LO and one bandwidth for every lane (use --mode mon)");
    }
    {   // link budget, worst case every channel open (D1)
        const int nl = o.addr2.empty() ? 1 : 2; double per[2] = { 0, 0 };
        for (size_t i = 0; i < N; ++i) per[i % size_t(nl)] += v6::lane_wire_Bps(v6::plan_bw(o.bw[i]).bw_actual, 4, o.fcap);
        const double need = per[0] > per[1] ? per[0] : per[1];      // the fuller link
        const double cap = v6::LINK_10G_BPS * o.link_pct / 100.0;
        if (need > cap && !o.oversub) {
            char b[320]; std::snprintf(b, sizeof b, "worst case (every channel open) needs %.2f Gb/s of wire on one link, a link allows %.2f Gb/s at --link-pct %.0f: lower --bw, or --oversubscribe (the gate must then keep the real traffic below the link)",
                need * 8e-9, cap * 8e-9, o.link_pct);
            return bad(b);
        }
    }
    return 0;
}

static void print_tuning() {
    say("  host tuning for 10 GbE line rate (needs root, HemP runs it; nothing here is done by this program):\n"
        "    /etc/sysctl.d/99-uhd-x310.conf: net.core.rmem_max = 134217728, net.core.netdev_max_backlog = 250000\n"
        "    cat /proc/sys/net/core/rmem_max        # now %s (UHD asks for recv_buff_size 100e6; the kernel caps at rmem_max)\n"
        "    ring 8184 (AQC113 maximum), IRQ placement and RPS on BOTH NICs, re-applied at every link-up by a NetworkManager\n"
        "      dispatcher script: sudo bash v6/runs/cores_20261123/make_permanent.sh apply  (show = what is set now)\n"
        "      NEVER put ethtool.ring-rx in an NM profile: the atlantic driver resets the link at every activation (2026-11-25 flap)\n"
        "    enp101s0 (--addr 192.168.40.2): queue q IRQ -> CPU 1+q, RPS 1ff; enp180s0 (--addr2 192.168.30.2): IRQ -> CPU 17+q, RPS CPUs 17-24\n"
        "    lane cores 10-15 / 26-31, host rest 9 / 25, GUI 0 / 16: no NIC interrupt or RPS there\n"
        "    lanes on separate interrupt CPUs: see the start-up 'queue check' line (--queue-check exit stops on a collision)\n",
        [] { static char b[32]; FILE* f = std::fopen("/proc/sys/net/core/rmem_max", "r");
            if (f) { if (!std::fgets(b, sizeof b, f)) b[0] = 0; std::fclose(f); char* e = std::strchr(b, '\n'); if (e) *e = 0; } return b; }());
}

// ------------------------------------------------------------------------------------------------ main
static int run_main(int argc, char** argv) {
    Ctx C; Opt& o = C.o;
    if (const int rc = parse_opts(argc, argv, o)) return rc;
    const size_t N = o.lanes.size();
    void* zctx = zmq_ctx_new(); zmq_ctx_set(zctx, ZMQ_IO_THREADS, 4);   // 2026-12-17: 4 (was 2): ~1.6 GB/s indexed IQ at 4 raw lanes
    int lin = 0;
    std::vector<void*> socks;
    auto close_all = [&]() { for (void* s : socks) zmq_close(s); socks.clear(); zmq_ctx_destroy(zctx); };
    // ix (2026-12-17): the v6.1 indexed stream (the core's input). 64 messages (~64 ms at 50 MS/s raw) overflowed whenever the core's
    // reader stalled and ZMQ dropped whole messages SILENTLY (core: index gaps, 10,904 [ovf] in 10 min while zdrop stayed 0). Now
    // 512 messages (~0.4-0.5 s) and XPUB_NODROP: a full queue makes zmq_send(DONTWAIT) fail, which is counted in zdrop.
    auto bind = [&](int type, int port, bool ix = false) -> void* {
        void* s = zmq_socket(zctx, type); zmq_setsockopt(s, ZMQ_LINGER, &lin, sizeof lin);
        if (type == ZMQ_XPUB || type == ZMQ_PUB) { int hwm = type == ZMQ_PUB ? 10000 : (ix ? 512 : 64); zmq_setsockopt(s, ZMQ_SNDHWM, &hwm, sizeof hwm); }
        if (ix) { int one = 1; zmq_setsockopt(s, ZMQ_XPUB_NODROP, &one, sizeof one); }
        const std::string ep = "tcp://127.0.0.1:" + std::to_string(port);
        if (zmq_bind(s, ep.c_str()) != 0) { std::fprintf(stderr, "  zmq_bind FAILED %s: port in use?\n", ep.c_str()); zmq_close(s); return nullptr; }
        socks.push_back(s); return s;
    };
    std::vector<std::array<void*, 4>> zs(N), zx(N);
    for (size_t k = 0; k < N; ++k) for (int c = 0; c < 4; ++c)
        if (!(zs[k][size_t(c)] = bind(ZMQ_XPUB, o.zbase + 4 * o.lanes[k] + c))) { close_all(); return 4; }
    for (size_t k = 0; k < N; ++k) for (int c = 0; c < 4; ++c)     // v6.1 indexed stream (bound with any image: used only on v6.1)
        if (!(zx[k][size_t(c)] = bind(ZMQ_XPUB, o.zbase + 16 + 4 * o.lanes[k] + c, true))) { close_all(); return 4; }
    void* zm = bind(ZMQ_PUB, o.meta_port); if (!zm) { close_all(); return 4; }
    void* zc = bind(ZMQ_REP, o.ctl_port); if (!zc) { close_all(); return 4; }
    {   std::string lp = o.log;
        if (lp.empty() && !o.check_args) {
            char ts[32]; const std::time_t t = std::time(nullptr); std::strftime(ts, sizeof ts, "%Y%m%d_%H%M%S", std::localtime(&t));
            const char* hm = std::getenv("HOME"); const std::string rdir = std::string(hm && *hm ? hm : ".") + "/MyAV/v6/runs";
            ::mkdir(rdir.c_str(), 0775); lp = rdir + "/rx_v6_" + ts + "_" + std::to_string(::getpid()) + ".log";
        }
        if (!lp.empty()) g_log = std::fopen(lp.c_str(), "a");
        if (!lp.empty()) say("  run log: %s%s\n", lp.c_str(), g_log ? "" : "  (could NOT be opened: terminal only)");
        std::string cl; for (int i = 0; i < argc; ++i) { cl += argv[i]; cl += ' '; } say("  command line: %s\n", cl.c_str());
    }
    g_mode = o.mode; g_qretry = o.queue_check == "retry";
    say("\n=== rx_channelize_v6: %zu lane(s), mode %s ===\n", N, o.mode == DF ? "DF" : "MON");
    say("  (lane plans below at the default 200 MS/s radio; after the device opens they are recomputed at its real rate)\n");
    double need = 0;
    for (size_t k = 0; k < N; ++k) {
        const v6::Plan p = v6::plan_bw(o.bw[k]);
        const double w = v6::lane_wire_Bps(p.bw_actual, 4, o.fcap); need += w;
        say("  lane %d: LO %.6f MHz  bw %.3f MS/s -> DDC N %d (%.6f MS/s) x r %.9f (step %08x, bw %.6f MS/s)  gain %.1f dB  all-open wire %.2f Gb/s  ZMQ :%d..%d\n",
            o.lanes[k], o.freq[k] / 1e6, o.bw[k] / 1e6, p.n, p.ddc_rate / 1e6, p.r, p.step, p.bw_actual / 1e6, o.gain[k], w * 8e-9,
            o.zbase + 4 * o.lanes[k], o.zbase + 4 * o.lanes[k] + 3);
    }
    {   const int nlk = o.addr2.empty() ? 1 : 2; double per[2] = { 0, 0 };
        for (size_t k = 0; k < N; ++k) per[k % size_t(nlk)] += v6::lane_wire_Bps(v6::plan_bw(o.bw[k]).bw_actual, 4, o.fcap);
        C.accepted_need = per[0] > per[1] ? per[0] : per[1];
        if (C.accepted_need > v6::LINK_10G_BPS)
            say("  WARNING every channel open would need %.2f Gb/s on one 10 GbE link (> 10): with that many channels open the lanes WILL lose data / die\n", C.accepted_need * 8e-9); }
    const double cap = v6::LINK_10G_BPS * (o.addr2.empty() ? 1.0 : 2.0);
    say("  link: %s%s%s: worst case %.2f Gb/s = %.0f %% of %.0f Gb/s line rate%s\n", o.addr.c_str(), o.addr2.empty() ? "" : " + ",
        o.addr2.c_str(), need * 8e-9, 100.0 * need / cap, cap * 8e-9, need > cap * o.link_pct / 100.0 ? "  (--oversubscribe)" : "");
    for (int r = 0; r < 2; ++r)                                  // review S7: both channels of one radio core
        if (std::find(o.lanes.begin(), o.lanes.end(), 2 * r) != o.lanes.end() && std::find(o.lanes.begin(), o.lanes.end(), 2 * r + 1) != o.lanes.end())
            say("  WARNING lanes %d + %d share Radio_%d's ONE crossbar port: 2 x 800 MB/s > 1,500 MB/s (block 9 finding 4); a sustained run can\n"
                "          overflow the radio -- the dead-lane watchdog then restarts the group (2945 case, untested on hardware)\n", 2 * r, 2 * r + 1, r);
    if (o.tuning) print_tuning();
    if (o.check_args) { say("  --check-args: options valid, every port bound; no device opened\n"); close_all(); return 0; }

    std::string args = "type=x300,addr=" + o.addr;
    if (!o.addr2.empty()) args += ",second_addr=" + o.addr2;
    if (!uhd::device_addr_t(o.devargs).has_key("recv_frame_size")) args += ",recv_frame_size=1472";   // D5 (v5_emit.hpp:44-57)
    if (!o.devargs.empty()) args += "," + o.devargs;
    if (o.uhd_defaults) {                                       // the tested receive-path defaults (PERMFIX H1)
        const uhd::device_addr_t da(o.devargs);
        const bool small = da.has_key("recv_buff_size") && std::strtod(da["recv_buff_size"].c_str(), nullptr) < 256.0 * 8000;
        if (!da.has_key("num_recv_frames") && !small) args += ",num_recv_frames=256";      // UHD's RX hand-off depth (default 2)
        if (small) say("  WARNING your recv_buff_size is < 256 x 8000 B: num_recv_frames left at UHD's default 2 (the lane-death cause of 2026-11-23)\n");
        if (!da.has_key("recv_buff_size")) args += ",recv_buff_size=100000000";
    }
    {   // start-up check of the root tuning the zero-drop runs had (PERMFIX H5); warnings only; every link's interface
        const long rmem = v6sys::read_long("/proc/sys/net/core/rmem_max"), blog = v6sys::read_long("/proc/sys/net/core/netdev_max_backlog");
        std::string w, ifs;
        if (rmem >= 0 && rmem < 100000000) w += " rmem_max " + std::to_string(rmem) + " < 100000000 (the socket buffer is capped);";
        if (blog >= 0 && blog < 250000) w += " netdev_max_backlog " + std::to_string(blog) + " < 250000;";
        {   // 2026-11-25 D2: governor schedutil doubled the NIC softirq time per packet -> NIC drops at 49 % per link
            int other = 0; const long nc = sysconf(_SC_NPROCESSORS_CONF); std::string g0;
            for (long c = 0; c < nc; ++c) { const std::string g = v6sys::trim(v6sys::read_text("/sys/devices/system/cpu/cpu" + std::to_string(c) + "/cpufreq/scaling_governor"));
                if (!g.empty() && g != "performance") { ++other; if (g0.empty()) g0 = g; } }
            if (other) w += " CPU governor " + g0 + " on " + std::to_string(other) + " CPUs (not performance);";
        }
        std::set<std::string> seen;
        for (const std::string* a : { &o.addr, &o.addr2 }) {
            if (a->empty()) continue;
            const std::string ifn = v6sys::iface_for_peer(ntohl(inet_addr(a->c_str())));
            const long ring = ifn.empty() ? -1 : v6sys::rx_ring(ifn);
            int nq = 0; const std::set<int> rc = ifn.empty() ? std::set<int>() : v6sys::rps_cpus(ifn, nq);
            ifs += std::string(ifs.empty() ? "" : ", ") + *a + " -> " + (ifn.empty() ? "(no interface)" : ifn) + " RX ring " + std::to_string(ring) + " RPS CPUs " + std::to_string(rc.size());
            if (ifn.empty()) w += " no local interface reaches " + *a + ";";
            else if (!seen.insert(ifn).second) w += " " + *a + " uses " + ifn + " too (both links on ONE NIC: no gain from --addr2);";
            if (ring >= 0 && ring < 8184) w += " " + ifn + " RX ring " + std::to_string(ring) + " < 8184;";
            if (!ifn.empty() && rc.empty()) w += " " + ifn + " RPS off;";
        }
        say("  host tuning: rmem_max %ld, netdev_max_backlog %ld; %s%s\n", rmem, blog, ifs.c_str(), w.empty() ? "  OK" : "");
        if (!w.empty()) say("  WARNING host tuning below what the zero-drop runs had:%s see --tuning\n", w.c_str());
    }
    if (o.net_cpus == "avoid") {   // 2026-11-26 permanent fix: BEFORE UHD starts its threads (they inherit it), every thread of this
        // program leaves the CPUs that do network work for its links (IRQ + RPS) and their hyperthread twins
        std::set<int> net; std::string from;
        for (const std::string* a : { &o.addr, &o.addr2 }) {
            if (a->empty()) continue;
            const std::string ifn = v6sys::iface_for_peer(ntohl(inet_addr(a->c_str()))); if (ifn.empty()) continue;
            int ni = 0, nq = 0; const std::set<int> ic = v6sys::irq_cpus(ifn, ni), rc = v6sys::rps_cpus(ifn, nq);
            net.insert(ic.begin(), ic.end()); net.insert(rc.begin(), rc.end());
            from += (from.empty() ? "" : ", ") + ifn + " IRQ " + v6sys::cpu_list_str(ic) + " RPS " + v6sys::cpu_list_str(rc);
        }
        cpu_set_t cs; CPU_ZERO(&cs); sched_getaffinity(0, sizeof cs, &cs);
        std::set<int> allowed; std::map<int, std::set<int>> sib;
        for (int c = 0; c < CPU_SETSIZE; ++c) if (CPU_ISSET(c, &cs)) allowed.insert(c);
        for (int c : net) sib[c] = v6sys::siblings(c);
        const std::set<int> mine = v6sys::host_cpus(allowed, net, sib);
        if (net.empty()) say("  CPU placement: no NIC interrupt / RPS CPUs found: threads stay on CPUs %s\n", v6sys::cpu_list_str(allowed).c_str());
        else if (mine.size() < 4) say("  WARNING CPU placement: only %zu CPUs left off the network CPUs (%s): threads stay on CPUs %s\n",
                                      mine.size(), from.c_str(), v6sys::cpu_list_str(allowed).c_str());
        else {
            int bad = 0; for (auto& t : v6sys::tasks()) if (!v6sys::set_affinity(t.first, mine)) ++bad;   // ZMQ threads already exist
            say("  CPU placement: every host thread on CPUs %s, off the network CPUs %s and their twins (%s)%s; --net-cpus off to disable\n",
                v6sys::cpu_list_str(mine).c_str(), v6sys::cpu_list_str(net).c_str(), from.c_str(), bad ? " -- WARNING some threads refused" : "");
        }
    }
    say("  device: %s\n", args.c_str());
    C.dev = uhd::device3::make(uhd::device_addr_t(args));
    C.tree = C.dev->get_tree();
    for (int l : o.lanes) {
        const std::string fe = std::string("/mboards/0/dboards/") + LANE[l].dboard + "/rx_frontends/" + LANE[l].fe;
        if (!C.tree->exists(fe)) { say("  *** lane %d needs RX frontend %s, absent on this board (lanes 1 / 3 need the 2945)\n", l, fe.c_str()); close_all(); return 3; }
    }
    try {
        C.r0 = C.dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(uhd::rfnoc::block_id_t("0/Radio_0"));
        C.r1 = C.dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(uhd::rfnoc::block_id_t("0/Radio_1"));
        for (int l = 0; l < 4; ++l) C.all_q.push_back(C.dev->get_block_ctrl(uhd::rfnoc::block_id_t("0/pfbquad_" + std::to_string(l))));
    } catch (const std::exception& e) {
        say("  *** %s\n  *** not the v6 image, or the block XML pfb_quad_v6.xml is not installed in rfnoc3 (H14)\n", e.what()); close_all(); return 3;
    }
    for (int l = 0; l < 4; ++l) {                               // H8 identity of every lane in the image
        auto& q = C.all_q[size_t(l)];
        const uint64_t ver = q->user_reg_read64(RB_VERSION), iid = q->user_reg_read64(RB_INST_ID), fm = q->user_reg_read64(RB_FFT_MAX);
        const int pf = ver == V61_VERSION ? v6::FMT_V61 : v6::FMT_V60;
        if ((ver != V6_VERSION && ver != V61_VERSION) || iid != uint64_t(l) || fm != 4 || (l > 0 && pf != g_pfmt)) {
            say("  *** pfbquad_%d: RB_VERSION %016llx INST_ID %llu FFT_MAX %llu -- not the v6 / v6.1 image%s\n", l, (unsigned long long)ver,
                (unsigned long long)iid, (unsigned long long)fm, (l > 0 && pf != g_pfmt) ? " (lanes report different versions)" : "");
            close_all(); return 3;
        }
        g_pfmt = pf;
    }
    if (g_pfmt == v6::FMT_V61) {                                 // v6.1: every lane back on the channelizer (SR_MODE survives a host
        say("  image: v6.1 (register map 2: packets A6 / A7, W3 index, W4 dBFS, live channelizer <-> raw switch)\n");   // restart, DESIGN 4)
        if (o.fcap > 347) { say("  fcap %d -> 347 (v6.1 payload cap)\n", o.fcap); o.fcap = 347; }
        for (int l = 0; l < 4; ++l) {
            auto& q = C.all_q[size_t(l)];
            q->sr_write(SR_MODE, 0);
            const uint64_t m = q->user_reg_read64(RB_MODE);
            if (m & 1) { say("  *** pfbquad_%d: SR_MODE 0 written but RB_MODE %016llx still requests raw\n", l, (unsigned long long)m); close_all(); return 3; }
        }
        say("  SR_MODE = 0 on pfbquad_0..3 (every lane on the channelizer)\n");
    } else say("  image: v6.0 (register map 1: packets A5)\n");
    {   // the radio's sample rate = the device tick rate (x300_radio_ctrl_impl.cpp:951-956): 200 MHz UBX, 100 MHz TwinRX
        const double r0 = C.r0->get_rate(), r1 = C.r1->get_rate();
        if (!(r0 > 1e6) || std::fabs(r0 - r1) > 1.0) { say("  *** radio rates differ or invalid: Radio_0 %.0f, Radio_1 %.0f S/s\n", r0, r1); close_all(); return 3; }
        TICK_HZ = r0;
        say("  radio sample rate = tick rate %.3f MS/s%s\n", TICK_HZ / 1e6, TICK_HZ < 150e6 ? " (TwinRX-class: lane plans use DDC N from 100 MS/s)" : "");
        const std::string trp = "/mboards/0/tick_rate";
        const double tr = C.tree->exists(trp) ? C.tree->access<double>(trp).get() : TICK_HZ;
        TICK_M = unsigned(tr / TICK_HZ);                         // the same integer cast as ddc_block_ctrl_impl.cpp:234
        FIRST_OFS = TICK_HZ < 150e6 ? 0 : 1;
        if (TICK_M < 1 || TICK_M > 4) { say("  *** UHD tick_rate %.0f / radio rate %.0f gives m %u: unsupported\n", tr, TICK_HZ, TICK_M); close_all(); return 3; }
        say("  UHD tick_rate %.3f MHz -> DDC timestamp step m %u x N per sample; first sample expected at T%s\n", tr / 1e6, TICK_M, FIRST_OFS ? " + 1" : "");
        for (size_t k = 0; k < o.bw.size(); ++k) {
            const v6::Plan p = v6::plan_bw(o.bw[k], TICK_HZ);
            if (!p.ok) { say("  *** lane %d: --bw %.0f impossible at a %.0f MS/s radio: %s\n", o.lanes[k], o.bw[k], TICK_HZ / 1e6, p.why.c_str()); close_all(); return 2; }
            say("  lane %d plan at this radio: DDC N %d (%.6f MS/s) x r %.9f (step %08x) -> %.6f MS/s\n", o.lanes[k], p.n, p.ddc_rate / 1e6, p.r, p.step, p.bw_actual / 1e6);
        }
        {   // review 2026-11-26: the load accepted at start, recomputed from the plans at THIS radio's rate (the start check
            // above ran before the device was open, at the default 200 MS/s)
            const size_t nl = o.addr2.empty() ? 1 : 2; double per[2] = { 0, 0 };
            for (size_t k = 0; k < o.bw.size(); ++k) per[k % nl] += v6::lane_wire_Bps(v6::plan_bw(o.bw[k], TICK_HZ).bw_actual, 4, o.fcap);
            C.accepted_need = per[0] > per[1] ? per[0] : per[1];
        }
    }
    {   // the radios' timekeepers were synchronised at device open (never set here, H2)
        const double a = C.r0->get_time_now().get_real_secs(), b = C.r1->get_time_now().get_real_secs(), c = C.r0->get_time_now().get_real_secs();
        say("  device time %.6f s; Radio_1 - Radio_0 = %.1f us (read spread %.1f us)\n", a, (b - 0.5 * (a + c)) * 1e6, (c - a) * 1e6);
    }
    // H6 / review B2: UHD clears a block in get_rx_stream (SR 126) and at connect. Before that: stop every radio channel
    // directly (a previous run may have left one streaming), halt every lane of the image, wait for quiet.
    for (auto& r : { C.r0, C.r1 }) for (size_t ch = 0; ch < 2; ++ch) {
        uhd::stream_cmd_t c(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); c.stream_now = true;
        try { r->issue_stream_cmd(c, ch); } catch (const std::exception& e) { say("  radio stop ch %zu: %s\n", ch, e.what()); }
    }
    sleep_s(0.05);
    {   const double t0 = host_s();
        for (auto& q : C.all_q) q->sr_write(SR_HALT, 1);
        for (int i = 0; i < 64; ++i) C.all_q[0]->sr_write(SR_TW_ADDR, 0);   // harmless while IDLE: the pointer is reloaded at every load
        C.write_s = (host_s() - t0) / 68.0;
        sleep_s(0.05);
        for (int l = 0; l < 4; ++l) {
            const uint64_t sy = C.all_q[size_t(l)]->user_reg_read64(RB_SYNC);
            if (!((sy >> 15) & 1)) say("  lane %d: not quiet 50 ms after the halt (RB_SYNC %016llx): UHD's connect-time clear may cut a packet (clr_bad)\n", l, (unsigned long long)sy);
            const uint64_t s2 = C.all_q[size_t(l)]->user_reg_read64(RB_SYNC2);
            if ((s2 >> 12) & 3) say("  lane %d: flush level left on before this run (RB_SYNC2 %016llx)\n", l, (unsigned long long)s2);
        }
        say("  settings write %.1f us each (measured over 68 writes): a tap load of %d writes ~ %.0f ms\n", C.write_s * 1e6, v6::TAP_WRITES, C.write_s * v6::TAP_WRITES * 1e3);
        C.all_q[0]->sr_write(SR_K, uint32_t(o.k)); C.all_q[0]->sr_write(SR_TMO, uint32_t(o.tmo));   // H5 / H7: no lane ARMED now
    }
    auto graph = C.dev->create_graph("rx_v6");
    for (size_t k = 0; k < N; ++k) {
        const int l = o.lanes[k];
        C.L.emplace_back(new Lane); Lane& L = *C.L.back();
        L.l = l; L.rport = LANE[l].rport; L.q = C.all_q[size_t(l)];
        L.raw = std::find(o.raw_lanes.begin(), o.raw_lanes.end(), l) != o.raw_lanes.end();
        if (std::find(o.mon_raw_lanes.begin(), o.mon_raw_lanes.end(), l) != o.mon_raw_lanes.end()) {
            if (g_pfmt == v6::FMT_V61) { L.want_raw = true; say("  lane %d: MON path RAW (v6.1 live bypass, whole lane band); DF: channelizer\n", l); }
            else say("  WARNING --mon-raw-lanes %d ignored: needs the v6.1 image (this one is v6.0); the lane stays on the channelizer\n", l);
        }
        L.ddc = C.dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(uhd::rfnoc::block_id_t("0/DDC_" + std::to_string(l)));
        L.radio = l < 2 ? C.r0 : C.r1;
        if (!L.ddc) { say("  *** DDC_%d missing -- not the v6 image\n", l); close_all(); return 3; }
        L.ring.reset(new v6::PktRing(16));
        for (int c = 0; c < 4; ++c) { L.zs[c] = zs[k][size_t(c)]; L.zx[c] = zx[k][size_t(c)]; }
        const std::string lp = std::string("/mboards/0/dboards/") + LANE[l].dboard + "/rx_frontends/" + LANE[l].fe + "/sensors/lo_locked";
        if (C.tree->exists(lp)) L.lock_path = lp;
        {   // RX input per lane (2026-11-25, NI 2945 = 2 x TwinRX): a TwinRX channel takes its signal from RX1 or RX2; channel 0
            // of each board -> RX1, channel 1 -> RX2, so the four lanes use the four inputs; UBX / SBX: RX2 as before
            const std::string fe = std::string("/mboards/0/dboards/") + LANE[l].dboard + "/rx_frontends/" + LANE[l].fe + "/name";
            const std::string name = C.tree->exists(fe) ? C.tree->access<std::string>(fe).get() : "";
            L.twinrx = name.find("TwinRX") != std::string::npos;
            L.antenna = o.antenna != "auto" ? o.antenna : (L.twinrx ? (L.rport == 0 ? "RX1" : "RX2") : "RX2");
            L.radio->set_rx_antenna(L.antenna, L.rport);
            say("  lane %d: front end '%s', antenna %s\n", l, name.c_str(), L.radio->get_rx_antenna(L.rport).c_str());
            if (L.twinrx && o.bw[k] > 80e6) say("  WARNING lane %d: TwinRX analog bandwidth is 80 MHz; above 80 MS/s the band edges are filtered\n", l);
        }
        L.ddc->set_arg<double>("input_rate", TICK_HZ, 0);
        if (o.mainapp && L.twinrx) {                            // --mainapp: own LO, no export (a run killed in DF may have left it)
            L.radio->set_rx_lo_export_enabled(false, uhd::rfnoc::radio_ctrl::ALL_LOS, L.rport);
            L.radio->set_rx_lo_source("internal", uhd::rfnoc::radio_ctrl::ALL_LOS, L.rport);
        }
        const std::string e = configure_lane(C, L, o.freq[k], o.bw[k], o.gain[k]);
        if (!e.empty()) { say("  *** lane %d: %s\n", l, e.c_str()); close_all(); return 1; }
        if (std::fabs(L.gain - o.gain[k]) > 0.6) say("  WARNING lane %d: gain %.1f dB asked, the board set %.1f dB (outside its range?)\n", l, o.gain[k], L.gain);
        L.fault0 = L.q->user_reg_read64(RB_FAULT);
        graph->connect(uhd::rfnoc::block_id_t(LANE[l].radio), L.rport, uhd::rfnoc::block_id_t("0/DDC_" + std::to_string(l)), 0);
        if (!L.raw) graph->connect(uhd::rfnoc::block_id_t("0/DDC_" + std::to_string(l)), 0, uhd::rfnoc::block_id_t("0/pfbquad_" + std::to_string(l)), 0);
        if (L.raw) say("  lane %d: %s:%zu -> DDC_%d -> host (RAW, channelizer bypassed: %.6f MS/s continuous on port %d)  LO %.6f MHz (asked %.6f) gain %.1f  lock sensor %s\n",
                       l, LANE[l].radio, L.rport, l, L.plan.bw_actual / 1e6, o.zbase + 4 * l, L.lo / 1e6, L.freq_req / 1e6, L.gain, L.lock_path.empty() ? "absent" : "yes");
        else say("  lane %d: %s:%zu -> DDC_%d -> pfbquad_%d  LO %.6f MHz (asked %.6f) gain %.1f  lock sensor %s  RB_FAULT %llx\n", l, LANE[l].radio, L.rport, l, l,
            L.lo / 1e6, L.freq_req / 1e6, L.gain, L.lock_path.empty() ? "absent" : "yes", (unsigned long long)L.fault0);
        if (L.fault0) say("  lane %d: RB_FAULT already %llx at start: those sticky flags cannot certify this run (H10)\n", l, (unsigned long long)L.fault0);
    }
    if (o.mainapp) {                                             // --mainapp: LO sharing check, antenna switch, start-up DF
        C.share_ok = C.L.size() == 4;
        for (auto& Lp : C.L) if (!Lp->twinrx) C.share_ok = false;
        say("  mainapp: DF LO sharing %s\n", C.share_ok ? "ON (lane 2 exports, lanes 0 + 1 external, lane 3 companion)" : "OFF (needs lanes 0,1,2,3 on TwinRX)");
        const std::string trp = "/mboards/0/tick_rate";
        C.sw_clk = o.uart_clk > 0 ? o.uart_clk : (C.tree->exists(trp) ? C.tree->access<double>(trp).get() : TICK_HZ);
        std::string se;
        try { se = sw_bring_up(C); } catch (const std::exception& ex) { se = ex.what(); note_exc("antenna switch", ex.what()); }
        if (se.empty()) say("  mainapp: antenna switch UART on (clock %.3f MHz, %d baud, clks_per_bit %u); antennas unknown until the first 'ant'\n", C.sw_clk / 1e6, o.baud, C.sw_cpb);
        else { say("  *** mainapp: antenna switch not available: %s\n", se.c_str()); C.meta.push("E antenna switch: " + se); }
        if (C.share_ok && o.mode == DF) {
            std::string e;
            try { std::lock_guard<std::mutex> g(C.grp); e = df_share_tune(C, o.freq[0], o.bw[0]); }
            catch (const std::exception& ex) { e = ex.what(); note_exc("DF LO sharing", ex.what()); }
            if (!e.empty()) { say("  *** mainapp: start-up DF tune: %s\n", e.c_str()); close_all(); return 1; }
            say("  mainapp: start-up DF on one shared LO at %.6f MHz\n", C.L[0]->lo / 1e6);
        }
    }
    for (auto& Lp : C.L) {                                       // streamers last, once the graph is wired
        uhd::stream_args_t sa(Lp->raw && o.zfmt == "fc32" ? "fc32" : "sc16", "sc16");
        sa.args["block_id"] = (Lp->raw ? "0/DDC_" : "0/pfbquad_") + std::to_string(Lp->l); sa.args["block_port"] = "0";
        if (!o.sargs.empty()) { std::string kv; for (char ch : o.sargs + ",") { if (ch != ',') { kv += ch; continue; }
            const size_t e = kv.find('='); if (e != std::string::npos) sa.args[kv.substr(0, e)] = kv.substr(e + 1); kv.clear(); } }
        const auto fd0 = v6sys::socket_fds(); const auto tk0 = v6sys::tasks();
        Lp->st = C.dev->get_rx_stream(sa);
        {   // the one new UDP socket connected to the USRP and the one new "zero_copy_recv" thread belong to this lane
            int best = -1, best_rb = -1, n_best = 0;
            for (auto& f : v6sys::socket_fds()) {
                const auto o0 = fd0.find(f.first); if (o0 != fd0.end() && o0->second == f.second) continue;   // same fd AND inode: old
                const v6sys::UdpEnds u = v6sys::udp_ends(f.first); if (!u.ok || u.rport != 49153) continue;
                int rb = 0; socklen_t lr = sizeof rb; getsockopt(f.first, SOL_SOCKET, SO_RCVBUF, &rb, &lr);
                if (rb > best_rb) { best = f.first; best_rb = rb; n_best = 1; } else if (rb == best_rb) ++n_best;
            }
            Lp->data_fd = n_best == 1 ? best : (n_best > 1 ? -2 : -1);                          // -2: ambiguous, -1: none
            for (auto& t : v6sys::tasks()) if (!tk0.count(t.first) && t.second == "zero_copy_recv") { if (Lp->uhd_tid < 0) Lp->uhd_tid = t.first; else Lp->uhd_tid = -2; }
        }
        {   // the link this lane's data really uses (UHD 3.15 x300_eth_mgr.cpp:212-230: RX streamer k -> link k % 2); the
            // link budget and the per-link report assume k % 2, so a different answer is said loudly
            const size_t k = size_t(&Lp - &C.L[0]); const int nl = o.addr2.empty() ? 1 : 2;
            const v6sys::UdpEnds u = Lp->data_fd >= 0 ? v6sys::udp_ends(Lp->data_fd) : v6sys::UdpEnds();
            Lp->link = int(k) % nl;
            if (u.ok) {
                Lp->ifn = v6sys::iface_of_ip(u.lip);
                const uint32_t a2 = o.addr2.empty() ? 0 : ntohl(inet_addr(o.addr2.c_str()));
                const int real = (nl == 2 && u.rip == a2) ? 1 : 0;
                if (real != Lp->link) say("  WARNING lane %d: data on link %c (%s) although the budget assumed link %c: per-link numbers are wrong\n",
                                          Lp->l, 'A' + real, v6sys::ip_str(u.rip).c_str(), 'A' + Lp->link);
                Lp->link = real;
            }
            say("  lane %d: data on link %c = %s via %s\n", Lp->l, 'A' + Lp->link, Lp->link ? o.addr2.c_str() : o.addr.c_str(), Lp->ifn.empty() ? "(interface not found)" : Lp->ifn.c_str());
        }
        if (Lp->raw) continue;                                      // the pfbquad is not in a raw lane's path
        const uint64_t s2 = Lp->q->user_reg_read64(RB_SYNC2);       // H12: what UHD's connect-time clear did
        say("  lane %d: after connect RB_SYNC2 %016llx (clr_bad %d, clear_tx %llu, clear_rx %llu, flush_tx %d, flush_rx %d)\n", Lp->l,
            (unsigned long long)s2, int((s2 >> 8) & 1), (unsigned long long)(s2 & 15), (unsigned long long)((s2 >> 4) & 15), int((s2 >> 12) & 1), int((s2 >> 13) & 1));
        if ((s2 >> 8) & 1) { ++C.connect_clr_bad; say("  *** lane %d: UHD's connect-time clear hit a lane that was not quiet (clr_bad): the first packets may be cut\n", Lp->l); }
        Lp->q->sr_write(SR_CLR_FLAGS, 1);
    }
    if (!o.record.empty()) {
        ::mkdir(o.record.c_str(), 0775);
        for (auto& Lp : C.L) {
            if (Lp->raw) { say("  record lane %d: not recorded (raw lane)\n", Lp->l); continue; }
            v6::RecHeader h{}; std::memcpy(h.magic, g_pfmt == v6::FMT_V61 ? "V6PK0002" : "V6PK0001", 8); h.lane = uint32_t(Lp->l); h.fcap = uint32_t(o.fcap);
            h.lo_hz = Lp->lo; h.bw = Lp->plan.bw_actual; h.n = uint32_t(Lp->plan.n); h.step = Lp->plan.step;
            h.start_unix_ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::system_clock::now().time_since_epoch()).count();
            const std::string p = o.record + "/lane" + std::to_string(Lp->l) + ".v6pk";
            Lp->rec_on = Lp->rec.open(p, h);
            say("  record lane %d -> %s%s\n", Lp->l, p.c_str(), Lp->rec_on ? "" : "  *** could NOT be created (exists already?): not recording");
        }
    }

    // ---- NIC queue check (PERMFIX H4; dual 10 GbE 2026-11-25): predict each lane's RSS queue from its data socket's
    // 4-tuple, then that queue's interrupt CPU (MSI-X vector q of the lane's NIC). Two lanes on one IRQ CPU = one CPU takes
    // both lanes' interrupts (also across two NICs); on the two threads of one core = a warning only.
    if (o.queue_check != "off" && N >= 2) {
        std::map<std::string, std::map<int, int>> used;                                // iface -> queue -> lane (IRQ CPU unknown)
        std::map<int, int> on_cpu, on_core;                                            // IRQ CPU / its core -> lane
        std::string line, clash, share; bool unknown = false;
        for (auto& Lp : C.L) {
            const v6sys::UdpEnds u = Lp->data_fd >= 0 ? v6sys::udp_ends(Lp->data_fd) : v6sys::UdpEnds();
            if (!u.ok) { line += " lane" + std::to_string(Lp->l) + ":socket?"; unknown = true; continue; }
            const std::string ifn = v6sys::iface_of_ip(u.lip);
            std::vector<uint8_t> key; std::vector<uint32_t> tbl;
            const int q = v6sys::read_rss(ifn, key, tbl) ? v6sys::rss_queue(key, tbl, u.rip, u.lip, u.rport, u.lport) : -1;
            int irq = -1; const int cpu = q >= 0 ? v6sys::queue_irq_cpu(ifn, q, irq) : -1;
            if (q < 0 || tbl.size() < 2) unknown = true;
            line += " lane" + std::to_string(Lp->l) + ":" + v6sys::ip_str(u.lip) + ":" + std::to_string(u.lport) + "->" + ifn + " q" + std::to_string(q)
                  + " IRQ " + std::to_string(irq) + " CPU " + std::to_string(cpu);
            const std::string me = std::to_string(Lp->l);
            if (cpu >= 0) {
                const int core = v6sys::core_of(v6sys::siblings(cpu));
                if (on_cpu.count(cpu)) clash += " lanes " + std::to_string(on_cpu[cpu]) + "+" + me + " on IRQ CPU " + std::to_string(cpu);
                else if (core >= 0 && on_core.count(core)) share += " lanes " + std::to_string(on_core[core]) + "+" + me + " on core " + std::to_string(core);
                on_cpu[cpu] = Lp->l; if (core >= 0) on_core[core] = Lp->l;
            } else if (q >= 0) {
                unknown = true; auto& m = used[ifn];
                if (m.count(q)) clash += " lanes " + std::to_string(m[q]) + "+" + me + " on " + ifn + " q" + std::to_string(q); else m[q] = Lp->l;
            }
        }
        say("  queue check (predicted NIC RSS queue per lane and that queue's interrupt CPU):%s%s\n", line.c_str(), !clash.empty() ? "" : unknown ? "  UNKNOWN" : "  OK");
        if (unknown && clash.empty()) say("  WARNING queue check could not predict every lane's NIC queue / IRQ CPU (socket not found / no RSS / no MSI-X line): lanes may share one CPU\n");
        if (!share.empty() && (o.queue_check == "exit" || o.queue_check == "retry")) clash += share;   // two NICs share cores 1-8 (enp101s0 CPU 1+q, enp180s0 17+q): exit mode refuses it too
        else if (!share.empty()) say("  WARNING%s: two lanes' interrupts on the two threads of ONE core (thin margin; --queue-check exit refuses it)\n", share.c_str());
        if (!clash.empty()) {
            say("  WARNING%s share one interrupt CPU: one CPU takes both lanes' interrupts (2026-11-24 S13: 19,426 NIC drops at 72 + 72)%s\n",
                clash.c_str(), o.queue_check == "exit" ? " -- stopping (--queue-check exit, exit code 5): start again for new ports"
                             : o.queue_check == "retry" ? " -- starting again with new ports (--queue-check retry)" : "; restart for new ports or use --queue-check retry");
            C.meta.push("E queue clash" + clash);
            if (o.queue_check == "exit" || o.queue_check == "retry") {
                for (auto& Lp : C.L) if (Lp->rec_on) { Lp->rec.close(); ::unlink((o.record + "/lane" + std::to_string(Lp->l) + ".v6pk").c_str()); }
                C.L.clear(); close_all(); if (g_log) { std::fclose(g_log); g_log = nullptr; } return 5; }
        }
    }
    // ---- thread pinning (PERMFIX H3): lane k's UHD receive / rx / work threads on CPUs 10+3k / 11+3k / 12+3k (k < 2),
    // everything else of this program on CPUs 9 + 25; only on a machine that fits (checked), never fatal.
    std::vector<int> hot_uz, hot_rx, hot_wk; std::set<int> rest{ 9, 25 }; bool pin = false;
    cpu_set_t allowed0; CPU_ZERO(&allowed0); sched_getaffinity(0, sizeof allowed0, &allowed0);   // the user's own taskset / cpuset
    if (o.pin != "off") {
        std::string why;
        if (N > 2) why = "more than 2 lanes (the layout has cores for 2)";
        const long ncpu = sysconf(_SC_NPROCESSORS_CONF);
        if (why.empty() && ncpu < 32) why = std::to_string(ncpu) + " CPUs (< 32)";
        for (size_t k = 0; why.empty() && k < N; ++k) { hot_uz.push_back(10 + 3 * int(k)); hot_rx.push_back(11 + 3 * int(k)); hot_wk.push_back(12 + 3 * int(k)); }
        std::set<int> hot; for (auto* v : { &hot_uz, &hot_rx, &hot_wk }) for (int c : *v) { hot.insert(c); hot.insert(c + 16); }
        for (int c : { 10, 11, 12, 13, 14, 15 }) if (why.empty() && hot.count(c) && v6sys::siblings(c) != std::set<int>{ c, c + 16 }) why = "CPU " + std::to_string(c) + " siblings are not " + std::to_string(c) + "," + std::to_string(c + 16);
        std::set<std::string> ifs; for (auto& Lp : C.L) { const v6sys::UdpEnds u = Lp->data_fd >= 0 ? v6sys::udp_ends(Lp->data_fd) : v6sys::UdpEnds(); if (u.ok) ifs.insert(v6sys::iface_of_ip(u.lip)); }
        if (why.empty() && ifs.empty()) why = "the lanes' network interface was not found";
        for (const auto& ifn : ifs) {
            int nirq = 0, nq = 0; const std::set<int> ic = v6sys::irq_cpus(ifn, nirq), rc = v6sys::rps_cpus(ifn, nq);
            if (why.empty() && nirq == 0) why = "no interrupts found for " + ifn;
            for (int c : ic) if (why.empty() && hot.count(c)) why = ifn + " interrupt on CPU " + std::to_string(c);
            for (int c : rc) if (why.empty() && hot.count(c)) why = ifn + " RPS mask includes CPU " + std::to_string(c) + " (sudo bash v6/runs/cores_20261123/tune_cores.sh rps 1ff)";
        }
        for (auto& Lp : C.L) if (why.empty() && Lp->uhd_tid < 0) why = "lane " + std::to_string(Lp->l) + ": UHD receive thread not identified";
        for (auto* v : { &hot_uz, &hot_rx, &hot_wk }) for (int c : *v) if (why.empty() && !CPU_ISSET(c, &allowed0)) why = "CPU " + std::to_string(c) + " is outside this process's allowed CPUs (taskset / cpuset)";
        for (int c : rest) if (why.empty() && !hot_uz.empty() && !CPU_ISSET(c, &allowed0)) why = "CPU " + std::to_string(c) + " is outside this process's allowed CPUs (taskset / cpuset)";
        if (!why.empty() && (o.pin == "auto" || hot_uz.empty())) { say("  pinning: OFF (%s) -- above ~60 MS/s per lane expect losses; see --tuning\n", why.c_str()); hot_uz.clear(); }
        else {
            if (!why.empty()) say("  WARNING --pin on although: %s\n", why.c_str());
            pin = !hot_uz.empty();
            if (pin && !v6sys::set_affinity(0, rest)) { say("  WARNING pinning: sched_setaffinity refused (cpuset?): not pinned\n"); pin = false; }
            for (auto& t : v6sys::tasks()) if (pin && t.first != int(getpid())) v6sys::set_affinity(t.first, rest);    // ZMQ / UHD helper threads
        }
    }
    std::signal(SIGINT, on_signal); std::signal(SIGTERM, on_signal);
    std::atomic<bool> run{true}, run_aux{true};
    std::vector<std::thread> th;
    const v6::ZFmt zf = o.zfmt == "sc16" ? v6::Z_SC16 : v6::Z_FC32;
    for (auto& Lp : C.L) { Lane* p = Lp.get();
        if (p->raw) { th.emplace_back([&, p] { raw_rx_thread(*p, run, zf); }); th.emplace_back([] {}); continue; }
        th.emplace_back([&, p] { rx_thread(*p, run); }); th.emplace_back([&, p] { work_thread(*p, run, zf, o.fcap); }); }
    if (pin) {
        std::string m;
        for (size_t k = 0; k < N; ++k) {
            Lane& L = *C.L[k]; bool ok = v6sys::set_affinity(L.uhd_tid, { hot_uz[k] });
            cpu_set_t a; CPU_ZERO(&a); CPU_SET(hot_rx[k], &a); ok = pthread_setaffinity_np(th[2 * k].native_handle(), sizeof a, &a) == 0 && ok;
            CPU_ZERO(&a); CPU_SET(hot_wk[k], &a); ok = pthread_setaffinity_np(th[2 * k + 1].native_handle(), sizeof a, &a) == 0 && ok;
            m += " lane" + std::to_string(L.l) + ": UHD receive " + std::to_string(hot_uz[k]) + " rx " + std::to_string(hot_rx[k]) + " work " + std::to_string(hot_wk[k]) + (ok ? "" : " (FAILED)");
            if (!ok) pin = false;
        }
        if (!pin) {                                               // never leave the lanes squeezed onto the rest core
            for (auto& t : v6sys::tasks()) sched_setaffinity(t.first, sizeof allowed0, &allowed0);
            say("  WARNING pinning failed (%s): every thread back on its original CPUs\n", m.c_str());
        } else
        say("  pinning: ON%s, everything else on CPUs 9 + 25; keep other load (GUI: taskset -c 0,16 ...) off CPUs 10-15 / 26-31; GUI View at full rate is untested\n", m.c_str());
    }
    std::thread tm([&] {
        while (run_aux) {
            std::deque<std::string> b; { std::lock_guard<std::mutex> l(C.meta.mu); b.swap(C.meta.q); }
            for (auto& s : b) zmq_send(zm, s.data(), s.size(), ZMQ_DONTWAIT);
            sleep_s(0.05);
        }
    });
    auto groups = [&]() { std::vector<std::vector<Lane*>> g;
        if (g_mode == DF) { std::vector<Lane*> a; for (auto& Lp : C.L) if (!Lp->raw) a.push_back(Lp.get()); if (!a.empty()) g.push_back(a);
                            for (auto& Lp : C.L) if (Lp->raw) g.push_back({ Lp.get() }); }
        else for (auto& Lp : C.L) g.push_back({ Lp.get() });
        return g; };
    for (auto& G : groups()) start_group(C, G, "start");

    // control REP (status / stop / start / thr / gain); bandwidth and LO changes need a restart: freq / bw
    std::thread tc([&] {
        while (run_aux) {
            zmq_pollitem_t it = { zc, 0, ZMQ_POLLIN, 0 };
            if (zmq_poll(&it, 1, 100) <= 0) continue;
            char b[512]; const int n = zmq_recv(zc, b, sizeof b - 1, 0); if (n < 0) continue; b[n] = 0;
            std::istringstream is(b); std::string cmd; is >> cmd; std::string rep;
            try {
                if (cmd == "status") { rep = "OK"; for (auto& Lp : C.L) rep += " lane" + std::to_string(Lp->l) + (Lp->running ? "=run" : "=stop"); }
                else if (cmd == "stop") { std::lock_guard<std::mutex> g(C.grp); for (auto& Lp : C.L) { Lp->need_restart = false; halt_lane(C, *Lp); Lp->need_restart = false; } rep = "OK stopped"; }
                else if (cmd == "start") { C.clear_auto = true; std::string r; for (auto& G : groups()) r += start_group(C, G, "cmd_start"); rep = r.empty() ? "OK started" : "ERR " + r; }
                else if (cmd == "thr") { double db; if (!(is >> db) || db < 0 || db > 24) rep = "ERR thr 0..24";
                    else { o.thr_db = db; for (auto& Lp : C.L) if (!Lp->raw) wr(*Lp, SR_THRESH_T, uint32_t(std::min(65535.0, std::round(std::pow(10.0, db / 10.0) * 256.0)))); rep = "OK"; } }
                else if (cmd == "gain") { double db; int l = -1; if (!(is >> db) || db < 0 || db > 93.0) rep = "ERR gain 0..93 (UBX: up to 31.5)"; else { is >> l;
                    for (auto& Lp : C.L) { if (l < 0 || Lp->l == l) { std::lock_guard<std::mutex> g(g_ctl); Lp->gain = Lp->radio->set_rx_gain(db, Lp->rport); } }
                    rep = "OK"; } }
                else if (cmd == "freq" || cmd == "bw") {
                    double v; int l = -1; if (!(is >> v)) rep = "ERR value"; else {
                        is >> l;
                        const bool rawl = l >= 0 && lane_of(C, l) && lane_of(C, l)->raw;   // a raw lane is never in DF
                        if (g_mode == DF && l >= 0 && !rawl) rep = "ERR DF mode: one LO / bandwidth for every lane (mode mon first)";
                        else if (o.mainapp && g_mode == DF && C.lo_shared && !rawl) rep = "ERR DF on a shared LO: use mode df <LO Hz> <BW S/s> (a per-lane tune would break the coherence)";
                        else if (cmd == "bw" && !v6::plan_bw(v, TICK_HZ).ok) rep = "ERR " + v6::plan_bw(v, TICK_HZ).why;
                        else if (l >= 0 && std::none_of(C.L.begin(), C.L.end(), [&](const std::unique_ptr<Lane>& p) { return p->l == l; })) rep = "ERR lane " + std::to_string(l) + " is not in --lanes";
                        else if (cmd == "bw" && [&] {   // runtime link budget (PERMFIX H2): every lane's current plan, the changed ones at v
                            std::vector<double> cur, nw; std::vector<int> lks; for (size_t k = 0; k < N; ++k) lks.push_back(C.L[k]->link);
                            for (size_t k = 0; k < N; ++k) { cur.push_back(v6::lane_wire_Bps(C.L[k]->plan.bw_actual, 4, o.fcap));
                                nw.push_back(v6::lane_wire_Bps((l < 0 || C.L[k]->l == l) ? v6::plan_bw(v, TICK_HZ).bw_actual : C.L[k]->plan.bw_actual, 4, o.fcap)); }
                            double need = 0, lim = 0;
                            if (v6sys::runtime_bw_ok(cur, nw, o.addr2.empty() ? 1 : 2, v6::LINK_10G_BPS, (o.oversub ? v6::LINK_10G_BPS : v6::LINK_10G_BPS * o.link_pct / 100.0), C.accepted_need, need, lim, &lks)) return false;
                            char b[200]; std::snprintf(b, sizeof b, "ERR link budget: every channel open would need %.2f Gb/s on one link, allowed %.2f Gb/s", need * 8e-9, lim * 8e-9);
                            rep = b; return true; }()) {}
                        else {
                            std::string r;
                            C.clear_auto = true;
                            // --mainapp look info (2026-12-03): the previous look's per-channel counters (read before the halt) and
                            // the time of every step of this retune; measured only, the sequence is the same as without --mainapp
                            const bool info = o.mainapp && cmd == "freq" && l >= 0;
                            std::string prev; double t_halt = 0, t_start = 0; const double t_all = host_s();
                            if (info) prev = look_stats(*lane_of(C, l));
                            for (auto& G : groups()) {
                                bool hit = false; for (Lane* p : G) if (l < 0 || p->l == l) hit = true;
                                if (!hit) continue;
                                const double h0 = host_s();
                                { std::lock_guard<std::mutex> g(C.grp); for (Lane* p : G) halt_lane(C, *p); }
                                t_halt += host_s() - h0;
                                for (Lane* p : G) { const std::string e = configure_lane(C, *p, cmd == "freq" ? v : p->freq_req, cmd == "bw" ? v : p->plan.bw, p->gain); if (!e.empty()) r += e; }
                                if (o.mainapp) for (Lane* p : G) look_mark(*p);      // the new look starts here (lane halted)
                                const double s0 = host_s();
                                if (r.empty()) r += start_group(C, G, cmd);
                                t_start += host_s() - s0;
                            }
                            rep = r.empty() ? "OK" : "ERR " + r;
                            if (info && r.empty()) {
                                const Lane* L = lane_of(C, l); char b[400];
                                std::snprintf(b, sizeof b, " halt_ms=%.1f lo_ms=%.1f gain_ms=%.1f bw_ms=%.1f lock_ms=%.1f start_ms=%.1f total_ms=%.1f prev_%s",
                                              t_halt * 1e3, L->tm_lo, L->tm_gain, L->tm_bw, L->tm_lock, t_start * 1e3, (host_s() - t_all) * 1e3,
                                              prev.c_str());
                                rep += b;
                            }
                        }
                    }
                }
                else if (cmd == "mode" && [&] { std::istringstream t(b); std::string c2, a; t >> c2 >> a; return !a.empty() && std::isdigit((unsigned char)a[0]); }()) {
                    // v6.1 live switch (2026-12-14): mode <lane> chan|raw. One SR_MODE write; the FPGA flips between packets
                    // (the active path's packet in progress ends first, DESIGN 4) and refuses raw while the lane is in a DF
                    // group (RB_MODE refused). The host refuses raw in DF itself, and on the v6.0 image / a --raw-lanes lane.
                    int l = -1; std::string m; is >> l >> m; Lane* L = lane_of(C, l);
                    if (m != "chan" && m != "raw") rep = "ERR mode <lane> chan|raw";
                    else if (g_pfmt != v6::FMT_V61) rep = "ERR mode <lane>: needs the v6.1 image (this one is v6.0: use --raw-lanes)";
                    else if (!L) rep = "ERR mode <lane>: lane not in --lanes";
                    else if (L->raw) rep = "ERR mode <lane>: lane " + std::to_string(l) + " is a --raw-lanes bypass lane (DDC -> host)";
                    else if (m == "raw" && g_mode == DF) rep = "ERR mode <lane> raw: DF is channelizer only (mode mon first)";
                    else {
                        std::lock_guard<std::mutex> gl(C.grp);           // never between a start's SR_MODE read and write (review S3)
                        L->want_raw = m == "raw";
                        wr(*L, SR_MODE, L->want_raw ? 1u : 0u);
                        uint64_t mb = 0; const double t0s = host_s();     // the flip waits for a packet boundary: report what is seen
                        do { mb = rd(*L, RB_MODE); if (((mb >> 1) & 1) == uint64_t(L->want_raw) || ((mb >> 2) & 1)) break; sleep_s(0.005); } while (host_s() - t0s < 0.1);
                        if ((mb >> 2) & 1) { L->want_raw = false; wr(*L, SR_MODE, 0); }   // refused: never left armed (review S4)
                        L->rb_mode = mb;
                        char bb[300];
                        std::snprintf(bb, sizeof bb, "%s lane=%d path=%s requested=%d active=%s refused=%d switches=%llu raw_discards=%llu (RB_MODE %016llx)",
                                      ((mb >> 2) & 1) ? "ERR refused by the FPGA (lane in a DF group / mask error; SR_MODE back to 0):" : "OK", l, m.c_str(), int(mb & 1), ((mb >> 1) & 1) ? "raw" : "chan",
                                      int((mb >> 2) & 1), (unsigned long long)((mb >> 16) & 0xFFFF), (unsigned long long)((mb >> 32) & 0xFFFF), (unsigned long long)mb);
                        rep = bb;
                        if (((mb >> 1) & 1) != uint64_t(L->want_raw) && !((mb >> 2) & 1)) rep += " -- not active yet: switches at the next packet boundary";
                        C.meta.push("E path " + std::to_string(l) + " " + m + ": " + rep);
                        say("  lane %d path -> %s: %s\n", l, m.c_str(), rep.c_str());
                    }
                }
                else if (cmd == "mode") {
                    // mode mon | mode df [<LO Hz> <BW S/s>]: every lane halts, the mode changes, the lanes restart in the new
                    // mode (DF: one group, every lane on ONE LO / BW -- the given one, else lane <first>'s current one; MON:
                    // each lane its own group with its current LO / BW). Nothing changes when a check fails.
                    std::string m; is >> m; double lo = 0, bw = 0; const bool given = bool(is >> lo >> bw);
                    if (m != "df" && m != "mon") rep = "ERR mode df [<LO Hz> <BW S/s>] | mode mon";
                    else if (m == "df" && given && !(lo >= 10e6 && lo <= 6e9)) rep = "ERR mode df: LO 10e6 .. 6e9 Hz";
                    else if (m == "df" && given && !v6::plan_bw(bw, TICK_HZ).ok) rep = "ERR mode df: " + v6::plan_bw(bw, TICK_HZ).why;
                    else {
                        if (m == "df" && !given) { Lane* f0 = C.L[0].get(); for (auto& Lp : C.L) if (!Lp->raw) { f0 = Lp.get(); break; }
                                                   lo = f0->freq_req; bw = f0->plan.bw; }
                        std::string r;
                        if (m == "df") {           // the same runtime link budget as "bw" (PERMFIX H2), every lane at bw
                            std::vector<double> cur, nw; std::vector<int> lks; for (size_t k = 0; k < N; ++k) lks.push_back(C.L[k]->link);
                            for (size_t k = 0; k < N; ++k) { cur.push_back(v6::lane_wire_Bps(C.L[k]->plan.bw_actual, 4, o.fcap));
                                nw.push_back(v6::lane_wire_Bps(C.L[k]->raw ? C.L[k]->plan.bw_actual : v6::plan_bw(bw, TICK_HZ).bw_actual, 4, o.fcap)); }
                            double need = 0, lim = 0;
                            if (!v6sys::runtime_bw_ok(cur, nw, o.addr2.empty() ? 1 : 2, v6::LINK_10G_BPS, (o.oversub ? v6::LINK_10G_BPS : v6::LINK_10G_BPS * o.link_pct / 100.0), C.accepted_need, need, lim, &lks)) {
                                char b[200]; std::snprintf(b, sizeof b, "link budget: every channel open would need %.2f Gb/s on one link, allowed %.2f Gb/s", need * 8e-9, lim * 8e-9);
                                r = b; }
                        }
                        if (r.empty()) {
                            const double t_mode = host_s();
                            C.clear_auto = true;
                            { std::lock_guard<std::mutex> g(C.grp); for (auto& Lp : C.L) { Lp->need_restart = false; halt_lane(C, *Lp); Lp->need_restart = false; } }
                            if (m == "df" && g_mode == MON)              // 2026-12-15: MON -> DF saves every lane's MON settings (a DF
                                for (auto& Lp : C.L) {                   // retune, DF -> DF, keeps the saved ones)
                                    Lp->mon_freq = Lp->freq_req; Lp->mon_bw = Lp->plan.bw; Lp->mon_gain = Lp->gain; Lp->mon_saved = true; }
                            g_mode = m == "df" ? DF : MON; o.mode = g_mode;
                            if (m == "df" && g_pfmt == v6::FMT_V61) {   // v6.1: DF = channelizer only. 2026-12-15: want_raw (the MON path)
                                std::string back;                        // is KEPT: the start writes SR_MODE 0 in DF and want_raw again in MON
                                for (auto& Lp : C.L) if (Lp->want_raw) { wr(*Lp, SR_MODE, 0); back += " " + std::to_string(Lp->l); }
                                if (!back.empty()) { say("  mode df: lane(s)%s raw -> channelizer for DF (raw again at mode mon)\n", back.c_str());
                                                     C.meta.push("E mode df: lane(s)" + back + " raw -> channelizer for DF (raw again at mode mon)"); }
                            }
                            say("  mode -> %s%s\n", m == "df" ? "DF" : "MON", m == "df" ? (" (every lane: LO " + std::to_string(lo / 1e6) + " MHz, BW " + std::to_string(bw / 1e6) + " MS/s)").c_str() : "");
                            C.meta.push(std::string("E mode ") + m);
                            if (m == "df" && o.mainapp && C.share_ok) {   // --mainapp: one shared LO, timed two-pass tune
                                try { std::lock_guard<std::mutex> g(C.grp); r += df_share_tune(C, lo, bw); }
                                catch (const std::exception& e) { r += e.what(); note_exc("DF LO sharing", e.what()); }
                            }
                            else if (m == "df") for (auto& Lp : C.L) { if (Lp->raw) continue; const std::string e = configure_lane(C, *Lp, lo, bw, Lp->gain); if (!e.empty()) r += e; }
                            // MON: every lane back to its own LO (--mainapp) and to the MON LO / BW / gain saved at "mode df" (2026-12-15:
                            // in this one restart, so the client needs no per-lane bw / freq afterwards); the start writes SR_MODE =
                            // want_raw (v6.1: the lane's MON path, raw or channelizer)
                            std::string restored;
                            if (m == "mon") {
                                auto restore = [&] { for (auto& Lp : C.L) {
                                    const bool sv = Lp->mon_saved;
                                    const std::string e = configure_lane(C, *Lp, sv ? Lp->mon_freq : Lp->freq_req, sv ? Lp->mon_bw : Lp->plan.bw, sv ? Lp->mon_gain : Lp->gain);
                                    if (!e.empty()) r += e;
                                    Lp->mon_saved = false;
                                    char b[64]; std::snprintf(b, sizeof b, " %d:%.0f%s", Lp->l, Lp->plan.bw_actual, (g_pfmt == v6::FMT_V61 && Lp->want_raw) ? "r" : "");
                                    restored += b; } };
                                try { std::lock_guard<std::mutex> g(C.grp); if (o.mainapp && C.share_ok) lo_internal_all(C); restore(); }
                                catch (const std::exception& e) { r += e.what(); note_exc(o.mainapp && C.share_ok ? "LO sharing off" : "MON restore", e.what()); }
                            }
                            if (r.empty()) for (auto& G : groups()) r += start_group(C, G, "mode");
                            char tb[48]; std::snprintf(tb, sizeof tb, " ms=%.0f", (host_s() - t_mode) * 1e3);
                            if (r.empty() && m == "mon") rep = "OK mode mon restored" + restored + tb;
                            else if (r.empty()) rep = std::string("OK mode df") + ((o.mainapp && C.lo_shared) ? " lo_share=1" : "") + tb;
                            say("  mode %s: %s\n", m.c_str(), r.empty() ? (rep.c_str() + 3) : r.c_str());
                            if (r.empty()) C.meta.push("E switch " + rep.substr(3));   // UIs show the switch time (2026-12-15)
                        }
                        if (rep.empty()) rep = r.empty() ? "OK mode " + m : "ERR " + r;
                    }
                }
                else if (cmd == "info") {                     // FPGA UI (2026-12-07): image identity + how this host runs (read-only)
                    auto tree_str = [&](const std::string& p) -> std::string {
                        try { std::lock_guard<std::mutex> g(g_ctl); if (C.tree->exists(p)) return C.tree->access<std::string>(p).get(); }
                        catch (...) {}
                        return "?";
                    };
                    std::string raw, lanes;
                    for (auto& Lp : C.L) { lanes += (lanes.empty() ? "" : ",") + std::to_string(Lp->l); if (Lp->raw) raw += (raw.empty() ? "" : ",") + std::to_string(Lp->l); }
                    uint64_t ver = 0; { std::lock_guard<std::mutex> g(g_ctl); ver = C.all_q[0]->user_reg_read64(RB_VERSION); }
                    char b[700];
                    std::snprintf(b, sizeof b, "OK fpga=%s fpga_hash=%s v6_version=%016llx noc_id=56364348414E3434 blocks=DDC_0..3,pfbquad_0..3 "
                                  "radio_rate=%.0f tick_m=%u lanes=%s raw=%s addr=%s addr2=%s oversub=%d link_pct=%.0f mainapp=%d mode=%s fcap=%d win_half=%d image=%s",
                                  tree_str("/mboards/0/fpga_version").c_str(), tree_str("/mboards/0/fpga_version_hash").c_str(),
                                  (unsigned long long)ver, TICK_HZ, TICK_M, lanes.c_str(), raw.empty() ? "-" : raw.c_str(), o.addr.c_str(),
                                  o.addr2.empty() ? "-" : o.addr2.c_str(), int(o.oversub), o.link_pct, int(o.mainapp), g_mode == DF ? "df" : "mon",
                                  o.fcap, o.win_half, g_pfmt == v6::FMT_V61 ? "v6.1" : "v6.0");
                    rep = b;
                }
                else if (cmd == "regs") {                     // FPGA UI: live register readback of one lane (read-only)
                    int l = -1; is >> l; Lane* L = lane_of(C, l);
                    if (!L) rep = "ERR regs <lane>: lane not in --lanes";
                    else if (L->raw) {
                        char b[200]; std::snprintf(b, sizeof b, "OK lane=%d raw=1 ddc_rate=%.0f n=%d lo=%.0f (pfbquad_%d not in the path)", l, L->plan.ddc_rate, L->plan.n, L->lo, l);
                        rep = b;
                    } else {
                        static const std::pair<const char*, uint32_t> RB[] = { { "RB_SYNC", RB_SYNC }, { "RB_SYNC2", RB_SYNC2 }, { "RB_FAULT", RB_FAULT },
                            { "RB_FRAME_COUNT", RB_FRAME_COUNT }, { "RB_STATUS", RB_STATUS }, { "RB_RS", RB_RS }, { "RB_TW_SUM", RB_TW_SUM },
                            { "RB_T_USED", RB_T_USED }, { "RB_VITA_FIRST", RB_VITA_FIRST }, { "RB_T_FIRST", RB_T_FIRST }, { "RB_T_REL", RB_T_REL },
                            { "RB_USED", RB_USED }, { "RB_USED2", RB_USED2 } };
                        rep = "OK lane=" + std::to_string(l) + " raw=0";
                        for (auto& r : RB) rep += std::string(" ") + r.first + "=" + hex64(rd(*L, r.second));
                        if (g_pfmt == v6::FMT_V61) rep += " RB_MODE=" + hex64(rd(*L, RB_MODE)) + " SR_MODE=" + std::to_string(int(L->want_raw.load()));
                        char b[300];
                        std::snprintf(b, sizeof b, " SR_THRESH_T=%u SR_ANT=%d SR_LO_HALF=%u SR_RS_STEP=%08x SR_N_TICK=%u SR_FCAP=%d SR_WIN_HALF=%d fault0=%016llx",
                                      unsigned(std::min(65535.0, std::max(0.0, std::round(std::pow(10.0, o.thr_db / 10.0) * 256.0)))), L->l, L->lo_half,
                                      L->plan.step, unsigned(L->plan.n) * TICK_M, o.fcap, o.win_half, (unsigned long long)L->fault0);
                        rep += b;
                    }
                }
                else if (cmd == "tree") {                    // read-only: tree <path> lists the property tree children (2026-12-11)
                    std::string p; is >> p;
                    try { std::lock_guard<std::mutex> g(g_ctl); std::string l; for (const auto& n : C.tree->list(p)) l += " " + n; rep = "OK" + l; }
                    catch (const std::exception& e) { rep = std::string("ERR ") + e.what(); }
                }
                else if (cmd == "lo" && o.mainapp) {         // --mainapp: read the LO routing back now (2026-12-11, read-only)
                    if (!C.lo_shared) rep = "OK lo_share=0 (MON: every lane on its own LO) lo_proof=-";
                    else { std::lock_guard<std::mutex> g(C.grp); df_lo_proof(C); rep = "OK lo_share=1 lo_proof=" + C.lo_proof + " (lines: D lo_proof on the metadata port / log)"; }
                }
                else if (cmd == "pwr" && o.mainapp) {        // --mainapp: pwr <lane> = this look so far (look info, 2026-12-03)
                    int l = -1; is >> l; Lane* L = lane_of(C, l);
                    rep = L ? "OK " + look_stats(*L) : "ERR pwr <lane>: lane not in --lanes";
                }
                else if (cmd == "ant" && o.mainapp) {        // --mainapp: antenna switch, antennas 1..7 (HemP 2026-12-02)
                    const antsw::Cmd ac = antsw::parse_cmd(b);
                    if (ac.t != antsw::Cmd::ANT) rep = "ERR " + (ac.err.empty() ? std::string("ant") : ac.err) + " (here: antennas 1..7 as a list, all or none)";
                    else if (ac.until_ms) rep = "ERR until= is not used here";
                    else { const uint8_t m = ac.mask == 0xFF ? uint8_t(0x7F) : ac.mask;
                           if (m & 0x80) rep = "ERR ant: antennas are 1..7";
                           else { rep = sw_send(C, m); C.meta.push("E ant " + rep); } }
                }
                else rep = std::string("ERR commands: status | stop | start | thr <dB> | gain <dB> [lane] | freq <Hz> [lane] | bw <S/s> [lane] | mode df [<LO Hz> <BW S/s>] | mon | info | regs <lane>")
                           + (g_pfmt == v6::FMT_V61 ? " | mode <lane> chan|raw" : "")
                           + (o.mainapp ? " | ant <1..7 list | all | none> | pwr <lane>" : "");
            } catch (const std::exception& e) { rep = std::string("ERR ") + e.what(); note_exc("control command", e.what()); }
            zmq_send(zc, rep.data(), rep.size(), 0);
        }
    });

    // per-second report and automatic restart after an overflow / late command
    struct Prev { uint64_t pk = 0, wd = 0, wb = 0, fr[4] = { 0, 0, 0, 0 }, rs = 0; };
    std::vector<Prev> pv(N);
    const double t0 = host_s(); int tick = 0; bool fault_seen = false;
    double t_rep = host_s();                    // I7: per-second figures over the MEASURED interval
    try {
    while (!g_stop && !g_ctl_lost && !g_raw_wedged && (o.secs <= 0 || host_s() - t0 < o.secs)) {
        sleep_s(0.1);
        // dead-lane watchdog (review B1): the radio's overflow / late error never reaches UHD (the DDC re-sends it as
        // data, axi_rate_change.v:424); the lane sees EOB and closes for good. Seen here, then the group restarts.
        if (C.grp.try_lock()) {
            for (auto& Lp : C.L) {
                Lane& L = *Lp; if (!L.running) continue;
                if (L.raw) {                            // raw lane: no pfbquad status; dead = no sample for 1 s after the start
                    const double now = host_s(), last = double(L.last_rx_ns.load()) * 1e-9;
                    const uint64_t lr = L.last_rx_ns.load();   // wedge check: wall time since the last sample, across restarts
                    if (lr != L.raw_seen_ns) { L.raw_seen_ns = lr; L.raw_ok = true; L.raw_mark_run = L.run_id; L.raw_mark_t = now; }
                    if (o.raw_wedge_s > 0 && L.raw_ok && now - L.raw_mark_t > o.raw_wedge_s && L.run_id - L.raw_mark_run >= 3) {
                        char b[240]; std::snprintf(b, sizeof b, "lane %d wedged: no samples for %.1f s over %u starts (stop + start does not revive a raw lane) -- host exits 7, its supervisor starts it again",
                                                   L.l, now - L.raw_mark_t, unsigned(L.run_id - L.raw_mark_run));
                        C.meta.push(std::string("E ") + std::to_string(L.l) + " " + b); say("  *** %s\n", b);
                        g_raw_wedged = true; L.dead_why = " wedged (raw lane)"; break;
                    }
                    if (now - L.raw_t0 > 1.0 && now - std::max(last, L.raw_t0) > 1.0) {
                        L.running = false; L.need_restart = true; ++L.dead; L.dead_why = " no samples for 1 s (raw lane)";
                        C.meta.push("E " + std::to_string(L.l) + " lane dead: no samples for 1 s (raw lane)"); say("  *** lane %d dead: no samples for 1 s (raw lane)\n", L.l); }
                    continue;
                }
                uint64_t sy = 0;
                try { sy = rd(L, RB_SYNC); }
                catch (const std::exception& e) {       // dual 10 GbE: UHD spreads the control paths over BOTH links (x300_eth_mgr.cpp:212-230)
                    note_exc("watchdog", e.what());
                    if (L.ctl_err++ % 10 == 0) { say("  *** lane %d: control read failed (%s) -- a link down?\n", L.l, e.what());
                        C.meta.push("E " + std::to_string(L.l) + " control read failed: " + e.what()); }
                    continue;
                }
                std::string w;
                if ((sy >> 8) & 1) w += " eob_seen (radio overflow or late command)";
                if ((sy >> 10) & 1) w += " fifo_full_seen";
                if ((sy >> 9) & 1) w += " time_err (a radio packet was lost)";
                if (!((sy >> 2) & 1)) w += " gate_closed";
                if (!w.empty()) { L.running = false; L.need_restart = true; L.recover = true; ++L.dead; L.dead_why = w;
                    C.meta.push("E " + std::to_string(L.l) + " lane dead:" + w + " RB_SYNC " + hex64(sy)); say("  *** lane %d dead:%s\n", L.l, w.c_str()); }
            }
            C.grp.unlock();
        }
        if (C.clear_auto.exchange(false)) {                       // operator start / freq / bw: it restarts the lanes itself
            C.hist.clear();
            for (auto& Lp : C.L) if (Lp->running) Lp->need_restart = false;
        }
        for (auto& G : groups()) {
            bool need = false; for (Lane* p : G) need = need || p->need_restart.load();
            if (!need) continue;
            if (g_ctl_lost || g_raw_wedged) break;                 // no restart can work on an out-of-step control path / wedged raw lane
            const double now = host_s();
            Ctx::Hist& H = C.hist[G[0]->l];
            while (!H.t.empty() && now - H.t.front() > 60.0) H.t.pop_front();
            // at most --auto-max automatic restarts per 60 s; a further request stays pending (never dropped) and runs as
            // soon as the oldest restart leaves the 60 s window, so a lane is never left dead for good
            if (o.auto_max < 0) {                                  // backoff mode (default): never a long hold
                std::deque<double> w10; for (double x : H.t) if (now - x <= 10.0) w10.push_back(x);
                const double wait = v6sys::restart_wait_s(int(w10.size()), o.restart_max_s);
                if (now - H.last < wait) {
                    if (!H.said) { say("  restart backoff lane %d: %.2f s (%zu automatic restarts in 10 s)\n", G[0]->l, wait, w10.size()); H.said = true; }
                    continue;
                }
                H.said = false;
            }
            else if (o.auto_max > 0 && int(H.t.size()) >= o.auto_max) {
                if (!H.held) {
                    const double wait = 60.0 - (now - H.t.front());
                    say("  *** %d automatic restarts within 60 s: next restart held %.0f s (link / host too slow?)\n", o.auto_max, wait);
                    C.meta.push("E restart held " + std::to_string(int(wait + 0.5)) + " s: " + std::to_string(o.auto_max) + " automatic restarts within 60 s");
                    H.held = true;
                }
                continue;
            }
            if (o.auto_max == 0) { for (Lane* p : G) p->need_restart = false; continue; }   // --auto-max 0: automatic restart off
            for (Lane* p : G) p->need_restart = false;
            H.held = false;
            H.t.push_back(now); H.last = now; ++C.autos; for (Lane* p : G) ++p->restarts;
            start_group(C, G, "auto");                            // a failure marks the lanes for the next (backed-off) retry
        }
        if (++tick % 10) continue;
        double tot = 0, per_link[2] = { 0, 0 };
        const double now_r = host_s(), dt = std::max(1e-3, now_r - t_rep); t_rep = now_r;   // I7: the loop's '1 s' is 10 sleeps + work
        say("  t=%3ds", tick / 10);
        for (size_t k = 0; k < N; ++k) {
            Lane& L = *C.L[k];
            uint64_t flt = L.fault0, fc = 0;
            if (!L.raw) try { flt = rd(L, RB_FAULT); fc = rd(L, RB_FRAME_COUNT); if (g_pfmt == v6::FMT_V61) L.rb_mode = rd(L, RB_MODE); } catch (const std::exception& e) { C.meta.push(std::string("E read ") + e.what()); note_exc("status read", e.what()); }
            if (fault_new(flt, L.fault0)) fault_seen = true;
            if (L.running && !L.raw) {                                 // frame counter stall (v5 watchdog, rx_channelize_v5.cpp:1252)
                if (L.fc_prev && fc == L.fc_prev) { if (++L.fc_still >= 1) { L.running = false; L.need_restart = true; L.recover = true; ++L.dead;
                    L.dead_why = " frame counter stopped"; C.meta.push("E " + std::to_string(L.l) + " lane dead: RB_FRAME_COUNT stopped for 1 s");
                    say("\n  *** lane %d dead: RB_FRAME_COUNT stopped for 1 s\n", L.l); } }
                else L.fc_still = 0;
                L.fc_prev = fc;
            }
            const uint64_t pk = L.stats.pkts, wd = L.stats.iq_words, wb = L.stats.wire_bytes;
            uint64_t rej = 0; for (auto& r : L.stats.rejected) rej += r;
            double open[4]; const uint64_t dfr_tot = 0; (void)dfr_tot;
            const double gbps = double(wb - pv[k].wb) * 8e-9 / dt; tot += gbps; per_link[L.link & 1] += gbps;
            const double frames_s = L.raw ? L.plan.bw_actual : L.plan.bw_actual / 2.0;   // a lane's frame rate (one sample per channel per frame; raw: per sample)
            for (int c = 0; c < 4; ++c) { open[c] = 100.0 * double(L.stats.ch_frames[c] - pv[k].fr[c]) / (frames_s * dt); pv[k].fr[c] = L.stats.ch_frames[c]; }
            {   // v6.1 live raw (A7): its samples are in ch_frames[0] at the lane rate (2 x the frame rate): ch0 open % = channelizer
                // frames / frame rate + raw samples / lane rate (a second with a switch is split correctly)
                const uint64_t rs = L.stats.raw_samples, drs = rs - pv[k].rs; pv[k].rs = rs;
                if (drs && !L.raw) open[0] -= 100.0 * double(drs) / (frames_s * dt) - 100.0 * double(drs) / (L.plan.bw_actual * dt);
            }
            const unsigned long long pk_s = (unsigned long long)std::llround(double(pk - pv[k].pk) / dt), wd_s = (unsigned long long)std::llround(double(wd - pv[k].wd) / dt);
            say(" | lane%d %s %6llu pkt/s %7.2f MW/s %5.2f Gb/s mask %x open%% %3.0f %3.0f %3.0f %3.0f rej %llu gap %llu ovf %llu drop %llu ring %llu",
                L.l, L.running ? "run" : "STOP", pk_s, double(wd_s) / 1e6, gbps, unsigned(L.stats.last_mask),
                open[0], open[1], open[2], open[3], (unsigned long long)rej, (unsigned long long)L.stats.seq_gaps.load(), (unsigned long long)L.uhd_ovf.load(),
                (unsigned long long)L.host_drop.load(), (unsigned long long)L.ring_max.exchange(0));
            char ln[2048];
            std::snprintf(ln, sizeof ln, "S %d t=%d running=%d pkts_s=%llu words_s=%llu gbps=%.3f mask=%x open=%.1f,%.1f,%.1f,%.1f rejected=%llu "
                "seq_gaps=%llu uhd_ovf=%llu uhd_late=%llu uhd_other=%llu frag=%llu host_drop=%llu lo_mismatch=%llu partial=%llu fault=%llx "
                "frame_count=%llu rx_pkts=%llu subs=%d,%d,%d,%d rec_fail=%llu lo=%.0f bw=%.0f n=%d step=%08x restarts=%d proof_fail=%d link=%d dt=%.3f mode=%s",
                L.l, tick / 10, int(L.running.load()), pk_s, wd_s, gbps,
                unsigned(L.stats.last_mask), open[0], open[1], open[2], open[3], (unsigned long long)rej, (unsigned long long)L.stats.seq_gaps.load(),
                (unsigned long long)L.uhd_ovf.load(), (unsigned long long)L.uhd_late.load(), (unsigned long long)L.uhd_other.load(),
                (unsigned long long)L.frag.load(), (unsigned long long)L.host_drop.load(), (unsigned long long)L.stats.lo_mismatch.load(),
                (unsigned long long)L.stats.partial_words.load(), (unsigned long long)flt, (unsigned long long)fc, (unsigned long long)L.rx_pkts.load(),
                L.subs[0].load(), L.subs[1].load(), L.subs[2].load(), L.subs[3].load(), (unsigned long long)L.rec_fail.load(), L.lo, L.plan.bw_actual,
                L.plan.n, L.plan.step, L.restarts, L.proof_fail, L.link, dt, g_mode == DF ? "df" : "mon");
            {   const size_t u = std::strlen(ln); std::snprintf(ln + u, sizeof ln - u, " gain=%.1f%s", L.gain, L.raw ? " raw=1" : ""); }   // FPGA UI
            if (g_pfmt == v6::FMT_V61 && !L.raw) {               // v6.1 (2026-12-14): path from RB_MODE, W3 / W4 checks
                const uint64_t m = L.rb_mode.load(); const uint32_t cd = L.stats.last_code;
                auto code = [&](int c) { const unsigned v = (cd >> (8 * c)) & 0xFFu; char t[12]; if (v == 0xFF) std::snprintf(t, sizeof t, "-"); else std::snprintf(t, sizeof t, "%.1f", -0.5 * v); return std::string(t); };
                const size_t u = std::strlen(ln);
                std::snprintf(ln + u, sizeof ln - u, " path=%s want=%s refused=%d switches=%llu raw_discards=%llu idx=%u idx_raw=%u idx_back=%llu raw_gap=%llu "
                              "dbfs=%s,%s,%s,%s dbfs_bad=%llu dbfs_checked=%llu",
                              ((m >> 1) & 1) ? "raw" : "chan", L.want_raw ? "raw" : "chan", int((m >> 2) & 1), (unsigned long long)((m >> 16) & 0xFFFF),
                              (unsigned long long)((m >> 32) & 0xFFFF), L.stats.last_idx.load(), L.stats.last_raw.load(), (unsigned long long)L.stats.idx_back.load(),
                              (unsigned long long)L.stats.raw_gap.load(), code(0).c_str(), code(1).c_str(), code(2).c_str(), code(3).c_str(),
                              (unsigned long long)L.stats.dbfs_bad.load(), (unsigned long long)L.stats.dbfs_checked.load());
            }
            if (o.mainapp) {                                    // --mainapp extra fields (2026-12-02)
                const size_t u = std::strlen(ln);
                std::snprintf(ln + u, sizeof ln - u, " zdrop=%llu lo_share=%d lo_proof=%s ant=%s", (unsigned long long)L.zdrop.load(), int(C.lo_shared), C.lo_proof.c_str(),
                              C.sw_known ? antsw::mask_name(C.sw_byte).c_str() : (C.sw_ok ? "unknown" : "unavailable"));
            }
            C.meta.push(ln);
            pv[k].pk = pk; pv[k].wd = wd; pv[k].wb = wb;
        }
        if (o.addr2.empty()) say(" | link %.2f Gb/s = %.0f %%\n", tot, 100.0 * tot / (cap * 8e-9));
        else say(" | link %.2f Gb/s = %.0f %% (A %.2f Gb/s %.0f %%, B %.2f Gb/s %.0f %%)\n", tot, 100.0 * tot / (cap * 8e-9),
                 per_link[0], 100.0 * per_link[0] / (v6::LINK_10G_BPS * 8e-9), per_link[1], 100.0 * per_link[1] / (v6::LINK_10G_BPS * 8e-9));
    }
    } catch (const std::exception& e) {          // never leave run_main with joinable threads (that is std::terminate)
        note_exc("main loop", e.what()); say("  *** main loop: %s -- stopping\n", e.what()); fault_seen = true;
    } catch (...) { say("  *** main loop: unknown exception -- stopping\n"); fault_seen = true; }
    // shutdown: halt every lane before UHD's destructor (H6); every halt in its own try (a throw here used to leave
    // run_main with joinable threads = "terminate called without an active exception", the 11-23 signature)
    run_aux = false; tc.join();
    { std::lock_guard<std::mutex> g(C.grp); for (auto& Lp : C.L) {
        try { const std::string h = halt_lane(C, *Lp); if (!h.empty()) say("  lane %d halt at exit: %s\n", Lp->l, h.c_str()); }
        catch (const std::exception& e) { note_exc("halt at exit", e.what()); say("  lane %d halt at exit failed: %s\n", Lp->l, e.what()); }
        catch (...) { say("  lane %d halt at exit failed: unknown exception\n", Lp->l); } } }
    run = false; for (auto& t : th) t.join();
    tm.join();
    say("\n=== SUMMARY (v6) ===\n");
    bool ok = C.start_fail == 0 && !fault_seen;
    for (auto& Lp : C.L) {
        Lane& L = *Lp; uint64_t rej = 0; std::string rs;
        for (int r = 1; r < v6::REJ_NUM; ++r) { rej += L.stats.rejected[r]; if (L.stats.rejected[r]) rs += std::string(" ") + v6::reject_name(r) + "=" + std::to_string(L.stats.rejected[r].load()); }
        const bool lk = rej == 0 && L.uhd_ovf == 0 && L.stats.seq_gaps == 0 && L.host_drop == 0 && L.uhd_other == 0 && L.frag == 0 && L.proof_fail == 0 && L.rec_fail == 0 && L.dead == 0 && L.ctl_err == 0 && L.rx_exc == 0 && L.wk_exc == 0
                       && L.stats.idx_back == 0 && L.stats.dbfs_bad == 0 && L.stats.raw_gap == 0   // v6.1: overlapping indexes / W4 !=
                       && !((L.rb_mode.load() >> 3) & 1);                                           // host code / raw loss = a fault
        if (g_pfmt == v6::FMT_V61 && !L.raw)
            say("  lane %d (v6.1): raw packets %llu (%llu samples), index going back %llu, raw index gaps (raw packets discarded) %llu, "
                "dBFS codes checked %llu, differing from the host's code %llu, FPGA raw discards %llu%s\n", L.l, (unsigned long long)L.stats.raw_pkts.load(),
                (unsigned long long)L.stats.raw_samples.load(), (unsigned long long)L.stats.idx_back.load(), (unsigned long long)L.stats.raw_gap.load(),
                (unsigned long long)L.stats.dbfs_checked.load(), (unsigned long long)L.stats.dbfs_bad.load(),
                (unsigned long long)((L.rb_mode.load() >> 32) & 0xFFFF), ((L.rb_mode.load() >> 3) & 1) ? " (raw_discard_seen)" : "");
        if (L.rx_exc || L.wk_exc) say("  lane %d: exceptions caught: rx thread %llu, work thread %llu\n", L.l, (unsigned long long)L.rx_exc.load(), (unsigned long long)L.wk_exc.load());
        if (L.ctl_err) say("  lane %d: %llu watchdog control reads failed (link %c)\n", L.l, (unsigned long long)L.ctl_err, 'A' + L.link);
        ok = ok && lk;
        say("  lane %d: packets %llu, IQ words %llu, wire %.3f GB, rejected %llu%s, seq gaps %llu, uhd ovf %llu late %llu other %llu, host_drop %llu, "
            "partial words %llu, LO mismatch %llu, restarts %d, proof fails %d, dead %d%s -> %s\n", L.l, (unsigned long long)L.stats.pkts.load(),
            (unsigned long long)L.stats.iq_words.load(), double(L.stats.wire_bytes.load()) * 1e-9, (unsigned long long)rej, rs.c_str(),
            (unsigned long long)L.stats.seq_gaps.load(), (unsigned long long)L.uhd_ovf.load(), (unsigned long long)L.uhd_late.load(),
            (unsigned long long)L.uhd_other.load(), (unsigned long long)L.host_drop.load(), (unsigned long long)L.stats.partial_words.load(),
            (unsigned long long)L.stats.lo_mismatch.load(), L.restarts, L.proof_fail, L.dead, L.dead_why.empty() ? "" : (" (last:" + L.dead_why + ")").c_str(), lk ? "PASS" : "FAIL");
        if (L.rec_on) L.rec.close();
    }
    say("  starts %d, failed %d, automatic %d, RB_FAULT new bits: %s, connect-time clear on a busy lane: %d\n", C.starts.load(), C.start_fail.load(),
        C.autos.load(), fault_seen ? "YES" : "no", C.connect_clr_bad);
    if (C.meta.dropped) say("  metadata lines dropped: %llu\n", (unsigned long long)C.meta.dropped);
    if (g_ctl_lost) say("  CONTROL PATH LOST: a control channel is out of step; exit code 6 (restart the host: a new UHD session clears it)\n");
    if (g_raw_wedged) say("  RAW LANE WEDGED: exit code 7 (the supervisor starts the host again: a new UHD session revives the lane)\n");
    say("  V6 VERDICT: %s\n", ok && !g_ctl_lost && !g_raw_wedged ? "PASS" : "FAIL");
    C.L.clear();
    close_all();
    if (g_log) { std::fclose(g_log); g_log = nullptr; }
    return g_ctl_lost ? 6 : g_raw_wedged ? 7 : (ok ? 0 : 1);
}

int main(int argc, char** argv) {
    std::setvbuf(stdout, nullptr, _IOLBF, 0);
    try {
        const int r = run_main(argc, argv);
        if (r == 5 && g_qretry) {   // 2026-11-26 (HemP: link B 32 % NIC drops, lanes 1 + 3 on one RSS queue): a fresh process gets
            const char* e = std::getenv("V6_QUEUE_TRY");   // new UDP ports = a new RSS hash; run_main has closed UHD and ZMQ
            const int n = e ? std::atoi(e) : 0;
            if (n < 7) {
                std::printf("\n  queue check: lanes collided -- start %d of 8 with new ports\n\n", n + 2); std::fflush(stdout);
                setenv("V6_QUEUE_TRY", std::to_string(n + 1).c_str(), 1);
                sleep_s(1.0);                                 // let the USRP see the old session's claim released
                execv("/proc/self/exe", argv);
                std::perror("  execv /proc/self/exe");
            } else std::printf("  queue check: 8 starts in a row put two lanes on one NIC queue / core: giving up (exit 5)\n");
        }
        return r;
    }
    catch (const std::exception& e) {
        std::fflush(stdout); std::fprintf(stderr, "\n*** ERROR: %s\n", e.what());
        if (g_log) { std::fprintf(g_log, "\n*** ERROR: %s\n", e.what()); std::fclose(g_log); }
        return 1;
    }
}
