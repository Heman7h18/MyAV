// V6Radio (MAIN_APP_V6, 2026-12-02): mon::Radio on the v6 channelizer image, through rx_channelize_v6 --mainapp.
// See v6_radio.hpp. Facts this file relies on (MyAV/v6/host/rx_channelize_v6.cpp, v6_stream.hpp, INTEGRATION_GUIDE_v6.md):
//   * control REP: one command at a time; freq / bw / mode / start answer "OK..." only after the lane's start proof
//     (halt, LO, DDC, lock wait, timed start at T, proof): ~70-90 ms for an LO, 185-295 ms with a tap reload
//   * IQ XPUB: raw fc32 samples, no header; only channels with a subscriber are sent; a channel the FPGA detector has
//     closed is zeros while another channel of its lane is open, and nothing at all while the whole lane is closed
//   * status PUB: "S <lane> t=<s since start> running=.. seq_gaps=.. uhd_ovf=.. host_drop=.. ... restarts=.. zdrop=.." each s
// v6.1 image (MAIN_APP_V61, 2026-12-14; the host reports image=v6.1 in "info"): channel 0 is read from the INDEXED XPUB
// iq_base + 16 + 4 x lane (MyAV/v61/host v6_stream.hpp IxHdr): every message = 24-byte header {"V6IX", 1, kind, first, run, n}
// + n samples contiguous in index. kind 0 = channelizer (index = FPGA frame index W3, rate = lane BW / 2), kind 1 = raw
// (the lane was switched live with "mode <lane> raw": index = sample index, rate = lane BW, whole band). A kind change =
// a rate change: the queue is emptied, rate() returns the new rate and rate_changed() tells the scheduler once (it
// re-announces the module ports). DF captures are lined up by the frame index (exact for any signal: CW, narrowband,
// a carrier at DC), not by cross-correlation (v6.0 path, kept for the v6.0 image).
// The IQ never carries a time: recv() reports TIME_UNKNOWN. Samples after a freq reply are all from the new LO (the old
// LO's last samples leave the host <= ~10 ms after the halt, the reply comes >= 68 ms later; the reader drops both).
#include "v6_radio.hpp"

#include <zmq.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstring>
#include <deque>
#include <mutex>
#include <sstream>
#include <stdexcept>
#include <thread>

#include "plan.hpp"
#include "protocol.hpp"
#include "v6_align.hpp"

namespace mon {

namespace {

double steady_s() {
    using namespace std::chrono;
    return duration_cast<duration<double>>(steady_clock::now().time_since_epoch()).count();
}
double epoch_s() {
    using namespace std::chrono;
    return duration_cast<duration<double>>(system_clock::now().time_since_epoch()).count();
}
// "key=value" from a status line (0 when absent)
double field(const std::string& line, const char* key) {
    const std::string k = std::string(" ") + key + "=";
    const size_t p = line.find(k);
    return p == std::string::npos ? 0.0 : std::atof(line.c_str() + p + k.size());
}

constexpr int NLANE = 4;
constexpr int CMD_MS = 5000;          // status / gain / thr / ant
constexpr int PARTIAL_MS = 10;        // recv: a queue that does not fill a chunk is handed on this long after its first sample
constexpr int RESTART_MS = 20000;     // freq / bw / start / stop / mode: halts lanes (drain <= 1 s each), taps, up to 3 starts
constexpr double ALIVE_S = 3.0;       // status lines of a lane older than this: the lane is not alive
constexpr double S_GAP_S = 5.0;       // status lines of a lane silent this long, then back: rx_channelize_v6 restarted or hung
constexpr double IDLE_BW = 1e6;       // lane BW of a lane that is off (DF leaves every lane at the DF BW)
// look info (2026-12-03): "key=<number>" / "key=a,b,c,d" out of a host reply; NaN / empty when the key is absent
static double reply_field(const std::string& r, const char* key) {
    const size_t p = r.find(std::string(" ") + key);
    if (p == std::string::npos) return NAN;
    char* e = nullptr;
    const double v = std::strtod(r.c_str() + p + 1 + std::strlen(key), &e);
    return e == r.c_str() + p + 1 + std::strlen(key) ? NAN : v;
}
static std::vector<std::string> field_list(const std::string& r, const char* key) {
    std::vector<std::string> out;
    const size_t p = r.find(std::string(" ") + key);
    if (p == std::string::npos) return out;
    std::stringstream ss(r.substr(p + 1 + std::strlen(key)).substr(0, r.substr(p + 1 + std::strlen(key)).find(' ')));
    std::string t;
    while (std::getline(ss, t, ',')) out.push_back(t);
    return out;
}
constexpr double DF_GAP_S = 0.030;    // DF: no message from a lane this long = the FPGA closed it (host flush period ~10 ms)
constexpr double DF_WAIT_S = 3.0;     // DF: longest wait for every lane to deliver a contiguous capture
constexpr size_t DF_ZGAP = 16;        // v6.1 DF: this many exact zeros in a row = channel 0 closed (the host pads it): a gap

// 2026-12-15 (HemP, step 2): the lane queue as a ring of cf32 copied in blocks (at most 2 memcpy per push / pop). The std::deque copied
// element by element under L.mu: at lane 0 50 MS/s the copy-out took ~17 % of the core's reading thread and the reader waited ~10 % for
// the lock; the queue grew to ~0.5 s during a drone visit and was flushed at the retune (the drone got 60 % of real time).
class IqRing {
public:
    size_t size() const { return n_; }
    bool empty() const { return n_ == 0; }
    void clear() { head_ = n_ = 0; }
    void push(const cf32* x, size_t m) {
        if (n_ + m > b_.size()) grow(n_ + m);
        size_t tail = (head_ + n_) % b_.size();
        const size_t k = std::min(m, b_.size() - tail);
        std::memcpy(b_.data() + tail, x, k * sizeof(cf32));
        if (m > k) std::memcpy(b_.data(), x + k, (m - k) * sizeof(cf32));
        n_ += m;
    }
    void pop(cf32* out, size_t m) {                       // m <= size()
        const size_t k = std::min(m, b_.size() - head_);
        std::memcpy(out, b_.data() + head_, k * sizeof(cf32));
        if (m > k) std::memcpy(out + k, b_.data(), (m - k) * sizeof(cf32));
        head_ = (head_ + m) % b_.size();
        n_ -= m;
        if (n_ == 0) head_ = 0;
    }
private:
    void grow(size_t need) {                              // keeps the order; never shrinks (sized by the lane's 1 s cap)
        std::vector<cf32> nb(std::max<size_t>({need, 2 * b_.size(), (size_t)1 << 20}));
        const size_t n = n_;
        if (n) pop(nb.data(), n);                         // the old contents, in order, to nb[0 .. n)
        b_.swap(nb);
        head_ = 0;
        n_ = n;
    }
    std::vector<cf32> b_;
    size_t head_ = 0, n_ = 0;
};

struct Lane {
    int l = 0;
    std::string tune_txt;             // look info: settle times of the last retune (host reply + the core's round trip)
    bool mon = false;                 // the core monitors this lane
    double rate_out = 0;              // IQ rate given to the core (MON)
    double bw_mon = 0;                // lane bandwidth in MON = 2 x decim x rate_out (raw lane: rate_out)
    bool raw = false;                 // V6Options::raw_mask: DDC -> host, IQ at rate_out, no decimation, not in DF
    bool mon_raw = false;             // V6Options::mon_raw_mask (v6.1): raw in MON at rate_out = lane BW, channelizer in DF
    int decim = 1;                    // host samples per delivered sample (drop accounting)
    double gain = NAN;                // last gain set by the core (MON)
    void* sub = nullptr;
    std::thread th;
    std::mutex mu;
    std::condition_variable cv;
    IqRing q;                         // MON samples at rate_out (2026-12-15: ring, block copies)
    // 2026-12-17 radio time (indexed stream v2): one mark per message pushed into q = {position in q's sample count, radio time of
    // that sample or TIME_UNKNOWN, gap before it}; recv() stamps a read from the last mark at or before it and never reads across a
    // gap mark. q_in / q_out = samples pushed / popped since the start (qclear() empties q and the marks together).
    struct Mark { uint64_t pos; int64_t t; bool gap; };
    std::deque<Mark> marks;
    uint64_t q_in = 0, q_out = 0;
    uint32_t ix_run = 0, ix_next = 0; bool ix_have = false;   // raw index continuity of the MON stream (reader thread)
    std::atomic<uint64_t> ix_gaps{0}, ix_timed{0}, ix_untimed{0};   // raw messages after an index gap / with / without radio time
    size_t cap = 0;
    std::unique_ptr<FirDecimator> dec;
    std::vector<cf32> decbuf;
    std::atomic<bool> discard{false};             // a retune is in flight: drop everything
    std::atomic<unsigned> flush_req{0}, flush_ack{0};
    std::atomic<bool> lost{false};                // this radio's own queue overflowed
    // look info (2026-12-03): channel 0 samples (as the host sent them, before the / 2) dropped here, cumulative: while a
    // retune was in flight, drained from the socket after the retune reply, and left in the queue at the retune
    std::atomic<uint64_t> drop_flight{0}, drop_drain{0}, drop_residue{0};
    uint64_t seen_flight = 0, seen_drain = 0, seen_residue = 0;   // scan thread: values at the previous look info
    // DF capture (under mu)
    bool df_on = false;
    size_t df_want = 0;
    std::vector<cf32> df_buf;
    double df_last = 0;               // arrival time of the last DF message
    int df_resets = 0;                // captures restarted because the lane closed in between
    // v6.1 indexed stream (reader thread unless said otherwise)
    double rate_chan = 0;             // delivered rate on the channelizer (= rate_out at start)
    std::atomic<double> rate_now{0};  // delivered rate now (channelizer: rate_chan, raw: lane BW); 0 = rate_out
    std::atomic<bool> rate_flag{false};   // set with the queue emptied (under mu) at a kind change; cleared by rate_changed()
    int kind = 0;                     // kind of the samples in q (0 channelizer, 1 raw)
    uint64_t kind_switches = 0;
    // DF capture by index (under mu): df_buf holds samples df_first .. df_first + size - 1 of run df_run, contiguous
    uint32_t df_first = 0, df_run = 0; bool df_ix = false;
    uint32_t df_ep = 0;               // DF epoch (V6Radio::df_epoch_) the buffer's samples belong to (review 2026-12-14 B1)
    uint32_t df_seen_run = 0; bool df_seen_ok = false;   // last run seen on this lane during the capture
    bool df_frozen = false;           // a full capture of this epoch is kept (later gaps do not restart it)
    size_t df_zrun = 0;               // exact zeros at the end of df_buf (closed channel 0 inside the capture)
    std::atomic<uint64_t> ix_bad{0};  // messages with a bad header (counted, dropped, logged)
    // from the status lines
    std::atomic<double> s_time{0}, s_t{-1}, s_bw{0};
    std::atomic<int> s_lo_share{-1};
    std::atomic<int> running{0};
    std::atomic<uint64_t> loss{0};                // seq_gaps + uhd_ovf + host_drop + zdrop + restarts (cumulative)
    uint64_t loss_seen = 0;                       // recv thread
    std::atomic<int> tuned{-1};                   // 1 the last tune was accepted (start proof PASS), 0 refused, -1 unknown
};

static void qclear(Lane& L) { L.q.clear(); L.marks.clear(); L.q_out = L.q_in; L.ix_have = false; }   // under L.mu

class V6Radio : public Radio {
public:
    V6Radio(const V6Options& o, const double* rates, const bool* off) : o_(o) {
        if (o_.decim < 1 || o_.decim > 8) throw std::runtime_error("--v6-decim 1..8");
        ctx_ = zmq_ctx_new();
        zmq_ctx_set(ctx_, ZMQ_IO_THREADS, 4);                          // 2026-12-17: 4 (was 1): all 4 lanes (~1.6 GB/s) came in through ONE thread
        for (int l = 0; l < NLANE; l++) lane_[l].l = l;
        open_ctl();
        // rx_channelize_v6 may still be starting (device open, lane starts): wait for its control port
        std::string r;
        for (int i = 0; i < 60; i++) {
            r = cmd("status", CMD_MS);
            if (r.compare(0, 2, "OK") == 0) break;
            std::this_thread::sleep_for(std::chrono::seconds(1));
        }
        if (r.compare(0, 2, "OK") != 0) { shutdown(); throw std::runtime_error("rx_channelize_v6 does not answer on " + o_.ctl + " (" + r + ")"); }
        run_ = true;
        meta_th_ = std::thread([this] { meta_loop(); });
        for (int i = 0; i < 50 && !all_lanes_seen(); i++) std::this_thread::sleep_for(std::chrono::milliseconds(100));
        if (!all_lanes_seen()) { shutdown(); throw std::runtime_error("rx_channelize_v6 must run with --lanes 0,1,2,3 --mainapp (no status lines of every lane on " + o_.meta + ")"); }
        r = cmd("mode mon", RESTART_MS);
        if (r.compare(0, 2, "OK") != 0) { shutdown(); throw std::runtime_error("rx_channelize_v6 'mode mon': " + r); }
        {   const std::string inf = cmd("info", CMD_MS);           // v6.1 image + v6.1 host: the indexed stream (W3)
            v61_ = inf.find(" image=v6.1") != std::string::npos;
            std::printf("[v6] image: %s (%s)\n", v61_ ? "v6.1: indexed IQ stream (W3), DF lined up by frame index, live raw switch followed"
                                                     : "v6.0 (or a v6.0 host): header-less IQ, DF lined up by cross-correlation",
                        inf.compare(0, 2, "OK") == 0 ? "host info" : "host has no info command");
        }
        for (int lane = 0; lane < NLANES; lane++) {
            Lane& L = lane_[lane];
            L.rate_out = rates[lane];                                    // also for an off lane: the core announces it (old driver did)
            if (off[lane]) {                                             // an off lane idles at a small BW (DF still uses it)
                r = cmd(bwcmd(L, IDLE_BW), RESTART_MS);
                if (r.compare(0, 2, "OK") != 0) { shutdown(); throw std::runtime_error("lane " + std::to_string(L.l) + " idle bw: " + r); }
                continue;
            }
            L.mon = true;
            L.rate_chan = L.rate_out;
            L.raw = (o_.raw_mask >> lane) & 1u;
            L.mon_raw = !L.raw && ((o_.mon_raw_mask >> lane) & 1u);
            if (L.mon_raw && !v61_) {
                std::printf("[v6] lane %d: --v6-mon-raw-lanes needs the v6.1 image/host (this is v6.0): the lane runs on the channelizer\n", lane);
                L.mon_raw = false;
            }
            L.decim = (L.raw || L.mon_raw) ? 1 : o_.decim;
            L.bw_mon = (L.raw || L.mon_raw) ? rates[lane] : 2.0 * o_.decim * rates[lane];
            if (L.mon_raw) {                                             // 2026-12-15: starts raw (the host's --mon-raw-lanes): the first
                L.rate_chan = rates[lane] / 2.0;                         // message is kind 1, so no rate flip / re-announce at the start
                L.kind = 1;
                L.rate_now = rates[lane];
            }
            L.cap = (size_t)(L.rate_out * 1.0) + 65536;               // 1 s of IQ
            if (L.decim > 1) L.dec.reset(new FirDecimator(lowpass_taps(o_.decim * L.rate_out, 0.40 * L.rate_out, 0.20 * L.rate_out), o_.decim));
            r = cmd(bwcmd(L, L.bw_mon), RESTART_MS);
            if (r.compare(0, 2, "OK") != 0) { shutdown(); throw std::runtime_error("lane " + std::to_string(lane) + " bw " + std::to_string(L.bw_mon) + ": " + r); }
            groups_.push_back(lane);
            if (L.raw) std::printf("[v6] lane %d (%s): RAW, channelizer bypassed, DDC output continuous, no decimation here, delivered %.3f MS/s\n",
                                   lane, lane_port(lane), L.rate_out / 1e6);
            else if (L.mon_raw) std::printf("[v6] lane %d (%s): MON RAW (v6.1 live bypass, whole lane band) lane BW %.3f MS/s, delivered %.3f MS/s; DF: channelizer\n",
                                   lane, lane_port(lane), L.bw_mon / 1e6, L.rate_out / 1e6);
            else std::printf("[v6] lane %d (%s): lane BW %.3f MS/s, channel 0 at %.3f MS/s, delivered %.3f MS/s\n",
                        lane, lane_port(lane), L.bw_mon / 1e6, o_.decim * L.rate_out / 1e6, L.rate_out / 1e6);
        }
        if (groups_.empty()) { shutdown(); throw std::runtime_error("every lane is off"); }
        const std::string bad = bw_check();
        if (!bad.empty()) { shutdown(); throw std::runtime_error("rx_channelize_v6 lane bandwidth after start:" + bad); }
        if (!o_.ant_mon.empty()) std::printf("[v6] antennas (MON) %s: %s\n", o_.ant_mon.c_str(), cmd("ant " + o_.ant_mon, CMD_MS).c_str());
        for (auto& L : lane_) L.th = std::thread([this, &L] { reader(L); });
        std::fflush(stdout);
    }
    ~V6Radio() override { shutdown(); }

    // ---------------------------------------------------------------- monitoring
    double rate(int lane) const override { const double r = lane_[lane].rate_now.load(); return r > 0 ? r : lane_[lane].rate_out; }
    bool rate_changed(int lane, double* r) override {             // v6.1: once per kind change (the scheduler re-announces)
        if (!lane_[lane].rate_flag.exchange(false)) return false;
        *r = rate(lane);
        return true;
    }
    int groups() const override { return (int)groups_.size(); }
    std::vector<int> group_lanes(int g) const override { return {groups_[(size_t)g]}; }
    // start / stop never throw: an "ERR" from rx_channelize_v6 means a start proof failed and the host retries that lane by
    // itself; a throw here would leave the core paused for good after DF (resume_mon has no catch)
    void start() override {
        const std::string r = cmd("start", RESTART_MS);
        if (r.compare(0, 2, "OK") != 0) std::printf("[v6] start: %s (rx_channelize_v6 retries the lane by itself)\n", r.c_str());
        for (auto& L : lane_) { flush(L); L.lost = false; L.loss_seen = L.loss; }
        std::fflush(stdout);
    }
    void stop() override {
        const std::string r = cmd("stop", RESTART_MS);
        if (r.compare(0, 2, "OK") != 0) { std::printf("[v6] stop: %s\n", r.c_str()); std::fflush(stdout); }
    }
    // freq <cf> <lane>: the lane's LO = cf, channel 0 = cf at DC. A refusal is logged, not thrown: the host
    // restarts the lane by itself and a throw would end the core (MonScheduler::measure has no catch).
    void tune(int lane, double cf) override {
        Lane& L = lane_[lane];
        L.discard = true;
        char b[96];
        std::snprintf(b, sizeof b, "freq %.3f %d", cf, L.l);
        const auto t0 = std::chrono::steady_clock::now();
        const std::string r = cmd(b, RESTART_MS);
        const double rt = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - t0).count();
        L.tuned = r.compare(0, 2, "OK") == 0 ? 1 : 0;
        if (!L.tuned) std::printf("[v6] lane %d tune to %.6f MHz refused: %s\n", lane, cf / 1e6, r.c_str());
        // look info: rx_channelize_v6 --mainapp times every step of the retune (2026-12-03); CF settle = LO tune + LO lock wait,
        // BW settle = DDC rate setup (the lane's BW is the same every look: no tap reload); a host without them: round trip only
        const double lo = reply_field(r, "lo_ms="), lock = reply_field(r, "lock_ms="), bwm = reply_field(r, "bw_ms="), halt = reply_field(r, "halt_ms="),
                     st = reply_field(r, "start_ms="), gain = reply_field(r, "gain_ms=");
        char t[220];
        if (std::isfinite(lo) && std::isfinite(lock) && std::isfinite(bwm))
            std::snprintf(t, sizeof t, "settle cf %.1f ms (tune %.1f + lock %.1f)  bw %.1f ms  | halt %.1f gain %.1f start %.1f  total %.1f ms",
                          lo + lock, lo, lock, bwm, halt, gain, st, rt);
        else std::snprintf(t, sizeof t, "retune %.1f ms", rt);
        L.tune_txt = t;
        flush(L);
    }
    // look info: the host's per-channel counters of this look so far ("pwr <lane>", --mainapp) + the last retune's times
    std::string look_info(int lane, bool retuned, bool* other_open, bool* ch0_open) override {
        Lane& L = lane_[lane];
        *other_open = false;
        *ch0_open = false;
        const std::string r = cmd("pwr " + std::to_string(L.l), CMD_MS);
        std::string txt;
        if (r.compare(0, 2, "OK") == 0) {
            const std::vector<std::string> fr = field_list(r, "fr="), db = field_list(r, "db=");
            for (size_t c = 0; c < 4 && c < fr.size() && c < db.size(); c++) {
                if (fr[c] == "0" || db[c] == "-") continue;
                if (c > 0) *other_open = true; else *ch0_open = true;
                txt += (txt.empty() ? "" : " ") + std::string("ch") + std::to_string(c) + " " + db[c];
            }
            txt = txt.empty() ? "no channel open" : txt + " dBFS";
            // where channel 0 samples went (diagnostic, 2026-12-03): host count this look, and what this radio dropped since
            // the previous look line (in host samples): during the retune, drained after its reply, left in the queue
            const uint64_t f = L.drop_flight, d = L.drop_drain, r2 = L.drop_residue;
            char b[256];
            std::snprintf(b, sizeof b, " | ch0: host sent %s since the retune; dropped here since the last line: retune %llu drain %llu queue %llu", fr.empty() ? "?" : fr[0].c_str(),
                          (unsigned long long)(f - L.seen_flight), (unsigned long long)(d - L.seen_drain), (unsigned long long)(r2 - L.seen_residue));
            L.seen_flight = f; L.seen_drain = d; L.seen_residue = r2;
            txt += b;
        }
        return txt + (txt.empty() ? "" : "  ") + (retuned ? L.tune_txt : std::string("no retune (same band)"));
    }
    double set_gain(int lane, double db) override {
        Lane& L = lane_[lane];
        char b[64];
        std::snprintf(b, sizeof b, "gain %.2f %d", db, L.l);
        const std::string r = cmd(b, CMD_MS);
        if (r.compare(0, 2, "OK") != 0) { std::printf("[v6] lane %d gain %.1f dB refused: %s\n", lane, db, r.c_str()); return L.gain; }
        L.gain = db;
        return db;
    }
    void gain_range(int lane, double* lo, double* hi) override { (void)lane; *lo = 0.0; *hi = 93.0; }   // TwinRX (rx_channelize_v6 checks 0..93)
    double set_bandwidth(int lane, double bw_hz) override { (void)bw_hz; return rate(lane); }   // BW fixed per lane: a change = tap reload + new rate
    // A lane the FPGA has closed sends nothing, so a short burst may never fill a chunk of n samples; waiting for n kept it
    // queued until the next retune cleared it (it never reached the modules; offline test tests/v6/test_short_bursts.py).
    // Now: wait up to 100 ms for the first sample, then at most PARTIAL_MS from then for a full chunk, and hand on what is
    // there (1..n samples). Review 2026-12-03: two-phase wait (few wake-ups on a closed lane), shutdown wakes it.
    long recv(int g, cf32* const* bufs, size_t n, bool* overflow, int64_t* t0_ns) override {
        *t0_ns = TIME_UNKNOWN;
        *overflow = false;
        if (fatal_) return -1;
        Lane& L = lane_[groups_[(size_t)g]];
        const uint64_t loss = L.loss;
        if (L.lost.exchange(false) || loss > L.loss_seen) { *overflow = true; L.loss_seen = loss; }
        if (n == 0 || !run_) { std::this_thread::sleep_for(std::chrono::milliseconds(10)); return 0; }   // never spin, never write
        std::unique_lock<std::mutex> lk(L.mu);
        if (L.rate_flag) return 0;                                     // v6.1: the scheduler takes the new rate before any new-rate sample
        const auto t_end = std::chrono::steady_clock::now() + std::chrono::milliseconds(100);
        if (!L.cv.wait_until(lk, t_end, [&] { return !L.q.empty() || fatal_ || !run_; })) return 0;     // nothing for 100 ms
        if (fatal_) return -1;
        if (!run_) return 0;
        L.cv.wait_for(lk, std::chrono::milliseconds(PARTIAL_MS), [&] { return L.q.size() >= n || fatal_ || !run_; });
        if (fatal_) return -1;
        if (L.q.empty() || L.rate_flag) return 0;                      // a retune flushed it meanwhile / a kind change emptied it
        size_t m = std::min(n, L.q.size());
        // 2026-12-17 radio time: the read starts at q_out; the last mark at or before it gives the time, a gap mark AT it is reported
        // once as an overflow (the scheduler ends the entry), and the read stops before the next gap mark (never across a gap)
        while (L.marks.size() >= 2 && L.marks[1].pos <= L.q_out) L.marks.pop_front();
        if (!L.marks.empty() && L.marks.front().pos <= L.q_out) {
            Lane::Mark& b = L.marks.front();
            if (b.gap && b.pos == L.q_out) { *overflow = true; b.gap = false; }
            const double r = L.rate_now > 0 ? L.rate_now.load() : L.rate_out;
            if (b.t != TIME_UNKNOWN && r > 0) *t0_ns = b.t + (int64_t)std::llround((double)(L.q_out - b.pos) * 1e9 / r);
            for (size_t i = 1; i < L.marks.size(); ++i)
                if (L.marks[i].gap) { if (L.marks[i].pos > L.q_out) m = std::min<size_t>(m, (size_t)(L.marks[i].pos - L.q_out)); break; }
        }
        L.q.pop(bufs[0], m);
        L.q_out += m;
        return (long)m;
    }
    int lo_locked(int lane) override { return lane_[lane].tuned.load(); }
    void drain_streams() override { for (auto& L : lane_) { std::lock_guard<std::mutex> g(L.mu); qclear(L); } }
    bool has_time() const override { return false; }   // nothing to re-anchor: the v6.1 stream stamps every read (time_per_read)
    bool time_per_read() const override { return v61_; }
    bool alive(int lane) override {
        const Lane& L = lane_[lane];
        return !fatal_ && steady_s() - L.s_time < ALIVE_S && L.running == 1;
    }
    double settle_ms() const override { return 0.0; }          // samples after a tune reply are already from the new LO
    std::string set_threshold(double db) override {
        char b[48];
        std::snprintf(b, sizeof b, "thr %.2f", db);
        return cmd(b, CMD_MS);
    }
    std::string set_antennas(const std::string& sel) override { return cmd("ant " + sel, CMD_MS); }
    // 2026-12-15: live lane BW (MON). One host "bw" (one lane restart, ~70-90 ms); then the lane's MON bandwidth, the rate it
    // delivers now (raw path: = BW; channelizer: channel 0 = BW / 2 / decim) and the queue are reset, and rate_changed() makes
    // the scheduler re-announce the module ports. DF keeps the radio: refused there (the host restores the new MON BW after DF).
    std::string set_lane_bw(int lane, double bw_hz) override {
        if (lane < 0 || lane >= NLANES) return "ERR lane";
        Lane& L = lane_[lane];
        if (df_mode_) return "ERR DF has the radio: try again in MON";
        if (!L.mon) return "ERR lane " + std::to_string(lane) + " is off";
        if (!(bw_hz >= 50e3 && bw_hz <= 100e6)) return "ERR BW 50 kHz .. 100 MS/s";
        const std::string r = cmd(bwcmd(L, bw_hz), RESTART_MS);
        if (r.compare(0, 2, "OK") != 0) return r;
        {
            std::lock_guard<std::mutex> g(L.mu);
            L.bw_mon = bw_hz;
            L.rate_chan = (L.raw || L.mon_raw) ? bw_hz / 2.0 : bw_hz / (2.0 * L.decim);
            if (L.raw) L.rate_chan = bw_hz;                          // --raw-lanes bypass: always the DDC rate
            L.rate_out = (L.raw || L.mon_raw) ? bw_hz : L.rate_chan;
            const double nr = (L.raw || L.kind == 1) ? bw_hz : L.rate_chan;
            if (L.decim > 1 && !L.raw && !L.mon_raw)
                L.dec.reset(new FirDecimator(lowpass_taps(L.decim * L.rate_chan, 0.40 * L.rate_chan, 0.20 * L.rate_chan), L.decim));
            L.drop_residue += (uint64_t)L.q.size() * (uint64_t)std::max(1, L.decim);
            qclear(L);
            if (L.dec) L.dec->reset();
            L.rate_now = nr;
            L.cap = (size_t)nr + 65536;
            L.rate_flag = true;
            L.cv.notify_all();
        }
        std::printf("[v6] lane %d: live BW %.3f MS/s (%s), delivered %.3f MS/s: module ports re-announce the rate\n", lane, bw_hz / 1e6,
                    (L.raw || L.kind == 1) ? "raw path" : "channelizer", rate(lane) / 1e6);
        std::fflush(stdout);
        return "OK lane " + std::to_string(lane) + " bw " + std::to_string((long long)bw_hz) + " delivered " + std::to_string((long long)rate(lane));
    }

    // ---------------------------------------------------------------- DF (all 4 lanes, one shared LO in rx_channelize_v6 --mainapp)
    bool df_supported() const override { return true; }
    bool v61_ = false;                                           // the host reported image=v6.1 (indexed stream)
    std::atomic<uint32_t> df_epoch_{0};                          // DF: host group starts seen (meta "G start") + run changes
    std::atomic<bool> df_mode_{false};                           // 2026-12-15: between df_enter and the end of df_exit: samples not
                                                                 // taken by a DF capture are dropped (no MON queue, no kind flip,
                                                                 // so a MON-raw lane is not re-announced twice per DF visit)
    void df_enter() override {
        df_mode_ = true;
        if (!o_.ant_df.empty()) {
            const std::string r = cmd("ant " + o_.ant_df, CMD_MS);
            std::printf("[v6] antennas (DF) %s: %s\n", o_.ant_df.c_str(), r.c_str());
            if (r.compare(0, 2, "OK") != 0) throw std::runtime_error("DF antenna switch: " + r);
        }
        df_rate_ = 0;
        std::fflush(stdout);
    }
    // rate_hz = channel 0's stream rate on every lane: lane BW = 2 x rate_hz (DfLink asks 2 x the DF bandwidth)
    void df_tune(double cf, double gain_db, double rate_hz) override {
        char b[96];
        std::snprintf(b, sizeof b, "gain %.2f", gain_db);
        check("DF gain", cmd(b, CMD_MS));
        std::snprintf(b, sizeof b, "mode df %.3f %.3f", cf, 2.0 * rate_hz);
        const double t0 = steady_s();
        const std::string r = cmd(b, RESTART_MS);
        if (r.compare(0, 2, "OK") != 0) throw std::runtime_error("DF tune: " + r);
        // the host answers OK also without LO sharing (no --mainapp, or not 4 TwinRX lanes): then the phases are not coherent.
        // 2026-12-15: the v6.1 host says "lo_share=1" in the reply: no wait for the next status line (up to 1 s)
        const bool said = r.find(" lo_share=1") != std::string::npos;
        if (!said) for (int i = 0; i < 30 && !all_lo_shared(); i++) std::this_thread::sleep_for(std::chrono::milliseconds(100));
        if (said) std::printf("[v6] DF tune: host '%s' (%.0f ms here)\n", r.c_str(), (steady_s() - t0) * 1e3);
        else if (!all_lo_shared()) throw std::runtime_error("DF: rx_channelize_v6 did not report lo_share=1 on every lane (run it with --mainapp, 4 TwinRX lanes)");
        df_rate_ = rate_hz;
        df_bw_ = 2.0 * rate_hz;
        std::printf("[v6] DF: 4 lanes on one shared LO at %.6f MHz, lane BW %.3f MS/s, channel 0 at %.3f MS/s\n",
                    cf / 1e6, 2.0 * rate_hz / 1e6, rate_hz / 1e6);
        std::fflush(stdout);
    }
    // AGC (2026-12-21): one lane's gain while DF has the radio (the host's "gain <dB> <lane>", after "mode df"). L.gain (the
    // lane's MON gain, returned when a MON gain is refused) is not touched; the core re-sends every MON gain after such a DF visit.
    std::string df_set_gain(int lane, double db) override {
        if (lane < 0 || lane >= NLANES || !df_mode_) return "ERR not in DF";
        char b[64];
        std::snprintf(b, sizeof b, "gain %.2f %d", db, lane_[lane].l);
        return cmd(b, CMD_MS);
    }
    // n samples of channel 0 of every lane. The IQ has no time or frame index, and each lane's FPGA detector opens
    // on its own, so the lanes are aligned in software: every lane is captured for 2 n samples from its first non-zero sample,
    // the lag to the strongest lane comes from an FFT cross-correlation over the whole capture, and a lag is used only when
    // its peak is sharp (a narrowband / CW signal correlates over hundreds of lags: that lane is returned as zeros, never
    // with a guessed lag). t0_s is the host time of the request (no radio time). A lane that never opened = zeros.
    void df_capture(uint32_t n, DfCapture* out) override {
        if (df_rate_ <= 0) throw std::runtime_error("DF: capture before tune");
        const size_t want = 2 * (size_t)n;
        for (auto& L : lane_) { if (L.raw) continue;             // a raw lane keeps its own LO / rate: never in a DF capture
            std::lock_guard<std::mutex> g(L.mu); L.df_buf.clear(); L.df_buf.reserve(want + 65536); L.df_want = want; L.df_resets = 0; L.df_last = 0;
            L.df_seen_ok = false; L.df_frozen = false; L.df_zrun = 0; L.df_on = true; }
        const double t_cap = epoch_s();
        const double deadline = steady_s() + std::max(DF_WAIT_S, 3.0 * want / df_rate_);
        for (;;) {
            bool done = true;
            for (auto& L : lane_) {
                if (L.raw) continue;
                std::lock_guard<std::mutex> g(L.mu);
                const size_t f = first_nz(L.df_buf);
                if (f == L.df_buf.size() || L.df_buf.size() - f < want) done = false;
                if (v61_ && L.df_ep != df_epoch_.load()) done = false;   // samples of an earlier host start
            }
            if (done || steady_s() > deadline || fatal_) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(2));
        }
        std::vector<std::vector<cf32>> seg(NLANE);
        if (v61_) { df_capture_ix(n, t_cap, out); return; }
        for (auto& L : lane_) {
            if (L.raw) { std::printf("[v6] DF capture: lane %d is a raw lane (LTE path, own LO): zeros\n", L.l); continue; }
            std::lock_guard<std::mutex> g(L.mu);
            L.df_on = false;
            const size_t f = first_nz(L.df_buf);
            if (f < L.df_buf.size() && L.df_buf.size() - f >= want) seg[(size_t)L.l].assign(L.df_buf.begin() + (long)f, L.df_buf.begin() + (long)(f + want));
            else std::printf("[v6] DF capture: lane %d delivered %zu of %zu contiguous samples (%d restarts: the FPGA closed the lane)\n",
                             L.l, L.df_buf.size() > f ? L.df_buf.size() - f : 0, want, L.df_resets);
            std::vector<cf32>().swap(L.df_buf);
        }
        out->t0_s = t_cap;
        out->rate_hz = df_rate_;
        out->lane.assign(NLANE, std::vector<cf32>(n, cf32(0, 0)));
        int ref = -1;
        double best = 0;
        for (int l = 0; l < NLANE; l++) {
            if (seg[(size_t)l].empty()) continue;
            double p = 0;
            for (const cf32& v : seg[(size_t)l]) p += std::norm(v);
            if (ref < 0 || p > best) { ref = l; best = p; }
        }
        if (ref < 0) { std::printf("[v6] DF capture: no lane opened (the FPGA detectors sent nothing) -> zeros\n"); std::fflush(stdout); return; }
        long lag[NLANE] = {0, 0, 0, 0};
        bool ok[NLANE] = {false, false, false, false};
        ok[ref] = true;
        for (int l = 0; l < NLANE; l++) {
            if (l == ref) continue;
            if (seg[(size_t)l].empty()) { if (!lane_[l].raw) std::printf("[v6] DF capture: lane %d never opened -> zeros\n", l); continue; }
            ok[l] = v6_align(seg[(size_t)ref], seg[(size_t)l], &lag[l]);
            if (!ok[l]) std::printf("[v6] DF capture: lane %d has no sharp correlation peak with lane %d (narrowband / CW, or other signals) -> zeros\n", l, ref);
        }
        // x_l[s + lag_l + i] lines up with ref[s + i]; one start s for every lane
        long s0 = 0;
        for (int l = 0; l < NLANE; l++) if (ok[l]) s0 = std::max(s0, -lag[l]);
        for (int l = 0; l < NLANE; l++) {
            if (!ok[l]) continue;
            const long st = s0 + lag[l];
            if (st < 0 || (size_t)st + n > want || (size_t)s0 + n > want) { std::printf("[v6] DF capture: lane %d lag %ld leaves fewer than n samples -> zeros\n", l, lag[l]); continue; }
            std::copy(seg[(size_t)l].begin() + st, seg[(size_t)l].begin() + st + (long)n, out->lane[(size_t)l].begin());
        }
        std::fflush(stdout);
    }
    // v6.1: the lanes are lined up by the FPGA frame index (W3): every DF lane was armed by ONE group start, so frame index
    // i is the same ADC-time on every lane (the block 9 system bench proves it on the real RTL). Window = n frames from the
    // latest first non-zero frame of all lanes; a lane that does not hold that whole window is zeros (never shifted).
    void df_capture_ix(uint32_t n, double t_cap, DfCapture* out) {
        std::vector<std::vector<cf32>> buf(NLANE);
        uint32_t first[NLANE] = {0, 0, 0, 0};
        bool have[NLANE] = {false, false, false, false};
        for (auto& L : lane_) {
            if (L.raw) { std::printf("[v6] DF capture: lane %d is a raw lane (own LO): zeros\n", L.l); continue; }
            std::lock_guard<std::mutex> g(L.mu);
            L.df_on = false;
            if (L.df_ep != df_epoch_.load()) std::printf("[v6] DF capture: lane %d holds frames of an earlier host start -> zeros\n", L.l);
            else if (L.df_buf.size() >= n) { buf[(size_t)L.l].swap(L.df_buf); first[L.l] = L.df_first; have[L.l] = true; }
            else std::printf("[v6] DF capture: lane %d delivered %zu of %u contiguous frames (%d restarts: the FPGA closed the lane) -> zeros\n",
                             L.l, L.df_buf.size(), n, L.df_resets);
            std::vector<cf32>().swap(L.df_buf);
        }
        out->t0_s = t_cap;
        out->rate_hz = df_rate_;
        out->lane.assign(NLANE, std::vector<cf32>(n, cf32(0, 0)));
        int ref = -1;
        for (int l = 0; l < NLANE; l++) if (have[l] && (ref < 0 || (int32_t)(first[l] - first[ref]) > 0)) ref = l;   // latest start
        if (ref < 0) { std::printf("[v6] DF capture: no lane opened (the FPGA detectors sent nothing) -> zeros\n"); std::fflush(stdout); return; }
        const uint32_t s0 = first[ref];
        std::string used;
        for (int l = 0; l < NLANE; l++) {
            if (!have[l]) continue;
            const int64_t off = (int64_t)(int32_t)(s0 - first[l]);    // >= 0: frames of lane l before the common start
            if (off < 0 || (size_t)off + n > buf[(size_t)l].size()) {
                std::printf("[v6] DF capture: lane %d holds frames %u..%u, the window %u..%u is not inside -> zeros\n",
                            l, first[l], first[l] + (uint32_t)buf[(size_t)l].size() - 1, s0, s0 + n - 1);
                continue;
            }
            std::copy(buf[(size_t)l].begin() + off, buf[(size_t)l].begin() + off + (long)n, out->lane[(size_t)l].begin());
            used += " " + std::to_string(l);
        }
        std::printf("[v6] DF capture (by frame index): frames %u..%u, lanes%s\n", s0, s0 + n - 1, used.c_str());
        std::fflush(stdout);
    }
    // Back to MON: antennas first (the detectors restart on the MON antennas at "mode mon"), then one LO per lane, then every
    // lane's MON bandwidth -- lanes that get NARROWER first, so the per-link budget of rx_channelize_v6 never sees a lane widen
    // while another still holds the DF bandwidth -- then the gains. The core's resume retunes every lane. Every lane's real
    // bandwidth is read back from the status lines; a lane left at the wrong rate would give the modules wrongly scaled IQ,
    // so that stops the core (the supervisor restarts it, the constructor sets everything again).
    void df_exit() override {
        std::string err;
        if (!o_.ant_mon.empty()) {
            const std::string r = cmd("ant " + o_.ant_mon, CMD_MS);
            if (r.compare(0, 2, "OK") != 0) err += " antennas: " + r;
        }
        struct DfModeOff { std::atomic<bool>& f; ~DfModeOff() { f = false; } } df_off{df_mode_};
        const double t0 = steady_s();
        std::string r = cmd("mode mon", RESTART_MS);
        if (r.compare(0, 2, "OK") != 0) err += " mode mon: " + r;
        // 2026-12-15: the v6.1 host restores every lane's MON LO / BW / gain / path in that one restart and lists the bandwidths
        // ("OK mode mon restored 0:20000000r 1:200000r ..."): when each equals this radio's target, no per-lane bw (a restart each)
        // and no wait for fresh status lines (>= 1.1 s) are needed
        bool restored = r.compare(0, 20, "OK mode mon restored") == 0;
        for (auto& L : lane_) {
            if (!restored) break;
            const std::string key = " " + std::to_string(L.l) + ":";
            const size_t p = r.find(key);
            const double got = p == std::string::npos ? -1 : std::atof(r.c_str() + p + key.size());
            const double want = target_bw(L);
            if (std::fabs(got - want) > 1e-3 * want + 1.0) restored = false;
        }
        if (restored) std::printf("[v6] back to MON: host restored every lane in one restart (%s; %.0f ms here)\n", r.c_str(), (steady_s() - t0) * 1e3);
        std::vector<Lane*> order;
        for (auto& L : lane_) order.push_back(&L);
        std::sort(order.begin(), order.end(), [this](Lane* a, Lane* b) { return target_bw(*a) - df_bw_ < target_bw(*b) - df_bw_; });
        if (!restored) for (Lane* L : order) {
            r = cmd(bwcmd(*L, target_bw(*L)), RESTART_MS);
            if (r.compare(0, 2, "OK") != 0) err += " lane " + std::to_string(L->l) + " bw: " + r;
        }
        for (auto& L : lane_) {
            if (!L.mon || !std::isfinite(L.gain)) continue;
            char b[64];
            std::snprintf(b, sizeof b, "gain %.2f %d", L.gain, L.l);
            r = cmd(b, CMD_MS);
            if (r.compare(0, 2, "OK") != 0) err += " lane " + std::to_string(L.l) + " gain: " + r;
        }
        df_rate_ = 0;
        const std::string bad = restored ? std::string() : bw_check();
        if (!bad.empty()) {
            std::printf("[v6] leaving DF: lane bandwidth wrong (%s): the core stops and is restarted\n", bad.c_str());
            std::fflush(stdout);
            fatal_ = true;
            for (auto& L : lane_) L.cv.notify_all();
            err += bad;
        }
        if (!err.empty()) throw std::runtime_error("leaving DF:" + err);
    }

private:
    static std::string bwcmd(const Lane& L, double bw) {
        char b[64];
        std::snprintf(b, sizeof b, "bw %.3f %d", bw, L.l);
        return b;
    }
    static size_t first_nz(const std::vector<cf32>& v) {
        for (size_t i = 0; i < v.size(); i++) if (v[i].real() != 0.f || v[i].imag() != 0.f) return i;
        return v.size();
    }
    double target_bw(const Lane& L) const { return L.mon ? L.bw_mon : IDLE_BW; }
    // every lane's bandwidth in the status lines (after the next line) == what this radio set; "" or the differences
    std::string bw_check() {
        const double t0 = steady_s();
        std::string bad;
        for (int i = 0; i < 40; i++) {
            bad.clear();
            for (auto& L : lane_) {
                const double want = target_bw(L), got = L.s_bw;
                if (std::fabs(got - want) > 1e-3 * want + 1.0) { char b[96]; std::snprintf(b, sizeof b, " lane %d %.0f S/s (want %.0f)", L.l, got, want); bad += b; }
            }
            if (bad.empty() && steady_s() - t0 > 1.1) return "";      // at least one fresh status line after the commands
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
        return bad.empty() ? "" : bad;
    }
    bool all_lo_shared() const {
        for (auto& L : lane_) if (L.s_lo_share != 1) return false;
        return true;
    }
    void check(const char* what, const std::string& r) {
        if (r.compare(0, 2, "OK") != 0) throw std::runtime_error(std::string("rx_channelize_v6 ") + what + ": " + r);
    }
    bool all_lanes_seen() const {
        for (auto& L : lane_) if (L.s_time <= 0) return false;
        return true;
    }
    // ask the reader to drop what is queued (old LO / before a restart) and wait until it did
    // The reader clears the queue itself, under L.mu, before it acks (review 2026-12-03: clearing here after the ack could
    // drop new-look samples the reader queued in between). Only when the reader does not ack (gone) is it cleared here.
    void flush(Lane& L) {
        const unsigned want = ++L.flush_req;
        for (int i = 0; i < 300 && L.flush_ack < want && run_; i++) std::this_thread::sleep_for(std::chrono::milliseconds(1));
        if (L.flush_ack >= want) return;
        std::lock_guard<std::mutex> g(L.mu);
        L.drop_residue += (uint64_t)L.q.size() * (uint64_t)std::max(1, L.decim);     // in host samples (before the / 2)
        qclear(L);
        if (L.dec) L.dec->reset();
    }

    // ---------------------------------------------------------------- control (REQ, one command at a time)
    void open_ctl() {
        ctl_ = zmq_socket(ctx_, ZMQ_REQ);
        int linger = 0;
        zmq_setsockopt(ctl_, ZMQ_LINGER, &linger, sizeof linger);
        if (zmq_connect(ctl_, o_.ctl.c_str()) != 0) throw std::runtime_error("cannot connect " + o_.ctl);
    }
    std::string cmd(const std::string& c, int timeout_ms) {
        std::lock_guard<std::mutex> g(ctl_mu_);
        zmq_setsockopt(ctl_, ZMQ_RCVTIMEO, &timeout_ms, sizeof timeout_ms);
        if (zmq_send(ctl_, c.data(), c.size(), 0) < 0) { reopen_ctl(); return "ERR send failed"; }
        char b[2048];
        const int n = zmq_recv(ctl_, b, sizeof b - 1, 0);
        if (n < 0) {                                        // the command may still run there: the REQ socket must be renewed
            std::printf("[v6] '%s': no reply within %d ms\n", c.c_str(), timeout_ms);
            std::fflush(stdout);
            reopen_ctl();
            return "ERR timeout";
        }
        b[std::min(n, (int)sizeof b - 1)] = 0;
        return b;
    }
    void reopen_ctl() { zmq_close(ctl_); open_ctl(); }

    // ---------------------------------------------------------------- IQ reader per lane (channel 0)
    void reader(Lane& L) {
        L.sub = zmq_socket(ctx_, ZMQ_SUB);
        int rcv = 5, hwm = 0, linger = 0;                               // 5 ms: a retune's flush is acked within ~5 ms
        zmq_setsockopt(L.sub, ZMQ_RCVTIMEO, &rcv, sizeof rcv);
        zmq_setsockopt(L.sub, ZMQ_RCVHWM, &hwm, sizeof hwm);           // never drop here: this thread keeps up or reports a loss
        zmq_setsockopt(L.sub, ZMQ_LINGER, &linger, sizeof linger);
        const bool ix = v61_ && !L.raw;                                // v6.1: the indexed stream (a --raw-lanes bypass lane has none)
        const std::string ep = o_.iq_host + ":" + std::to_string(o_.iq_base + (ix ? 16 : 0) + 4 * L.l + 0);
        zmq_connect(L.sub, ep.c_str());
        zmq_setsockopt(L.sub, ZMQ_SUBSCRIBE, "", 0);                   // the messages carry no topic
        zmq_msg_t msg;
        zmq_msg_init(&msg);
        while (run_) {
            const unsigned fr = L.flush_req;
            if (fr != L.flush_ack) {                                   // drop everything already queued on the socket
                while (zmq_msg_recv(&msg, L.sub, ZMQ_DONTWAIT) >= 0) L.drop_drain += zmq_msg_size(&msg) / sizeof(cf32);
                {
                    std::lock_guard<std::mutex> g(L.mu);                 // old-look samples still queued for the core
                    L.drop_residue += (uint64_t)L.q.size() * (uint64_t)std::max(1, L.decim);    // in host samples (before the / 2)
                    qclear(L);
                    if (L.dec) L.dec->reset();
                    L.cv.notify_all();
                }
                L.discard = false;
                L.flush_ack = fr;
            }
            if (zmq_msg_recv(&msg, L.sub, 0) < 0) continue;
            if (L.discard) { L.drop_flight += zmq_msg_size(&msg) / sizeof(cf32); continue; }
            size_t k = zmq_msg_size(&msg) / sizeof(cf32);
            const cf32* x = static_cast<const cf32*>(zmq_msg_data(&msg));
            uint32_t kind = 0, first = 0, run = 0;
            int64_t t_first = TIME_UNKNOWN;                            // v2: radio time of x[0] of this message
            if (ix) {   // {magic "V6IX", version 1, kind, first, run, n} + n fc32; version 2 (2026-12-17): + flags, pad, t_first_ns (40 bytes)
                const size_t sz = zmq_msg_size(&msg);
                uint32_t h[8] = {0, 0, 0, 0, 0, 0, 0, 0};
                if (sz >= 24) std::memcpy(h, zmq_msg_data(&msg), 24);
                const size_t hs = h[1] == 2u ? 40 : 24;
                if (hs == 40 && sz >= 40) std::memcpy(h, zmq_msg_data(&msg), 32);
                if (sz < hs || h[0] != 0x58493656u || (h[1] != 1u && h[1] != 2u) || h[2] > 1u || sz != hs + (size_t)h[5] * sizeof(cf32)) {
                    const uint64_t nb = ++L.ix_bad;                    // e.g. the host runs --zfmt sc16 (this reader needs fc32)
                    if (nb == 1 || nb % 10000 == 0)
                        std::printf("[v6] lane %d: %llu indexed messages refused (bad header: magic %08x version %u kind %u n %u, %zu bytes; the host must run --zfmt fc32)\n",
                                    L.l, (unsigned long long)nb, h[0], h[1], h[2], h[5], sz);
                    continue;
                }
                kind = h[2]; first = h[3]; run = h[4]; k = h[5];
                if (hs == 40 && (h[6] & 1u)) std::memcpy(&t_first, static_cast<const char*>(zmq_msg_data(&msg)) + 32, 8);   // IX_TIME_VALID
                x = reinterpret_cast<const cf32*>(static_cast<const char*>(zmq_msg_data(&msg)) + hs);
            }
            std::lock_guard<std::mutex> g(L.mu);
            if (L.df_on && ix) {
                // v6.1 DF: keep the newest CONTIGUOUS run of frame indexes (a gap / new start restarts the capture while it is
                // short), from the lane's first non-zero sample on; df_first = frame index of df_buf[0]. Raw samples (kind 1)
                // never enter a DF capture (the host and the FPGA keep DF on the channelizer).
                // Review 2026-12-14: (B1) the frame index restarts at every arm, so samples of two host starts must never meet:
                // a DF epoch counts every host group start ("G start" line) and every run change seen on any lane; a buffer of an
                // older epoch is dropped here and never used (df_capture_ix). (S2) the newest frames are kept (ring). (S3) a
                // stretch of >= DF_ZGAP exact zeros = channel 0 closed inside the capture: a gap, never data.
                if (kind != 0) continue;
                if (L.df_seen_ok && run != L.df_seen_run) df_epoch_.fetch_add(1);
                L.df_seen_run = run; L.df_seen_ok = true;
                const uint32_t ep = df_epoch_.load();
                if (L.df_ep != ep) { if (!L.df_buf.empty()) { L.df_buf.clear(); L.df_resets++; } L.df_frozen = false; L.df_zrun = 0; }
                if (L.df_frozen) continue;
                if (!L.df_buf.empty() && first != L.df_first + (uint32_t)L.df_buf.size()) {
                    if (L.df_buf.size() >= L.df_want) { L.df_frozen = true; continue; }
                    L.df_buf.clear(); L.df_resets++; L.df_zrun = 0;
                }
                for (size_t i = 0; i < k; ++i) {
                    const bool z = x[i].real() == 0.f && x[i].imag() == 0.f;
                    if (L.df_buf.empty()) { if (z) continue; L.df_first = first + (uint32_t)i; L.df_run = run; L.df_ep = ep; L.df_zrun = 0; }
                    L.df_buf.push_back(x[i]);
                    if (!z) { L.df_zrun = 0; continue; }
                    if (++L.df_zrun < DF_ZGAP) continue;
                    L.df_buf.resize(L.df_buf.size() - L.df_zrun);       // the zeros are not data
                    L.df_zrun = 0;
                    if (L.df_buf.size() >= L.df_want) { L.df_frozen = true; break; }
                    L.df_buf.clear(); L.df_resets++;
                }
                const size_t cap = L.df_want + 65536;
                if (L.df_buf.size() > cap) {                           // ring: the newest frames stay
                    const size_t d = L.df_buf.size() - cap;
                    L.df_buf.erase(L.df_buf.begin(), L.df_buf.begin() + (long)d);
                    L.df_first += (uint32_t)d;
                }
                L.df_ix = true;
                continue;
            }
            if (L.df_on) {
                // A lane the FPGA closed sends NOTHING (no zeros), so samples on both sides of a closed time would join as if
                // contiguous. The host flushes every ~10 ms; a longer silence = the lane was closed: start the capture again.
                const double now = steady_s();
                if (L.df_buf.size() < L.df_want && !L.df_buf.empty() && now - L.df_last > DF_GAP_S) { L.df_buf.clear(); L.df_resets++; }
                L.df_last = now;
                // 2026-12-11 (HW: ch3 opened 0.45 s before ch0, the host padded ch0 with 4.47 M zeros, the buffer filled with them):
                // a capture starts at the lane's first real sample, so zeros before it are not stored; zeros after it are kept
                // (the host's padding of a closed channel keeps the sample timing)
                size_t s = 0;
                if (L.df_buf.empty()) while (s < k && x[s].real() == 0.f && x[s].imag() == 0.f) ++s;
                const size_t room = L.df_want + 65536 > L.df_buf.size() ? L.df_want + 65536 - L.df_buf.size() : 0;
                L.df_buf.insert(L.df_buf.end(), x + s, x + s + std::min(k - s, room));
                continue;
            }
            if (!L.mon || df_mode_) continue;                         // DF: only a DF capture takes samples (2026-12-15)
            if (ix && (int)kind != L.kind) {                           // v6.1 live switch: channel 0 changed path = rate
                L.kind = (int)kind; L.kind_switches++;
                L.drop_residue += (uint64_t)L.q.size() * (uint64_t)std::max(1, L.decim);
                qclear(L);
                if (L.dec) L.dec->reset();
                const double nr = kind ? L.bw_mon : L.rate_chan;       // raw: the whole lane band at the lane rate, no decimation
                L.rate_now = nr;
                L.cap = (size_t)nr + 65536;
                L.rate_flag = true;
                L.cv.notify_all();
                std::printf("[v6] lane %d: channel 0 is now %s, delivered %.3f MS/s (switch %llu): module ports re-announce the rate\n",
                            L.l, kind ? "RAW (whole lane band)" : "the channelizer", nr / 1e6, (unsigned long long)L.kind_switches);
                std::fflush(stdout);
            }
            const cf32* y = x;
            size_t m = k;
            if (L.dec && L.kind == 0) { L.decbuf.clear(); L.dec->process(x, k, L.decbuf); y = L.decbuf.data(); m = L.decbuf.size(); }
            if (L.q.size() + m > L.cap) { qclear(L); L.lost = true; }   // the core fell more than 1 s behind
            int64_t tm = TIME_UNKNOWN; bool gp = false;
            if (ix && kind == 1) {                                     // raw: index continuous inside a run, else a gap (discarded raw packet)
                gp = L.ix_have && (run != L.ix_run || first != L.ix_next);
                L.ix_run = run; L.ix_next = first + (uint32_t)k; L.ix_have = true;
                tm = t_first;
                if (gp) L.ix_gaps++;
                (tm != TIME_UNKNOWN ? L.ix_timed : L.ix_untimed)++;
            }
            if (m) { L.marks.push_back({L.q_in, tm, gp}); L.q_in += m; }
            L.q.push(y, m);
            L.cv.notify_all();
        }
        zmq_msg_close(&msg);
        zmq_close(L.sub);
    }

    // ---------------------------------------------------------------- status lines
    void meta_loop() {
        void* s = zmq_socket(ctx_, ZMQ_SUB);
        int rcv = 200, linger = 0;
        zmq_setsockopt(s, ZMQ_RCVTIMEO, &rcv, sizeof rcv);
        zmq_setsockopt(s, ZMQ_LINGER, &linger, sizeof linger);
        zmq_connect(s, o_.meta.c_str());
        zmq_setsockopt(s, ZMQ_SUBSCRIBE, "", 0);
        char b[2048];
        double e_last = 0;
        int e_burst = 0;
        while (run_) {
            const int n = zmq_recv(s, b, sizeof b - 1, 0);
            if (n <= 0) continue;
            b[std::min(n, (int)sizeof b - 1)] = 0;
            const std::string line(b);
            if (line.compare(0, 8, "G start ") == 0) df_epoch_.fetch_add(1);   // v6.1 DF: frame indexes restart at every arm
            if (line.size() > 2 && line[0] == 'S' && line[1] == ' ') {
                const int l = std::atoi(line.c_str() + 2);
                if (l < 0 || l >= NLANE) continue;
                Lane& L = lane_[l];
                const double t = field(line, "t"), now = steady_s();
                const bool back = L.s_time > 0 && now - L.s_time > S_GAP_S;    // silent, then back
                if ((L.s_t >= 0 && t + 0.5 < L.s_t) || back) {        // the host started again (or hung): new LO phases, new lanes
                    std::printf("[v6] rx_channelize_v6 restarted or hung (lane %d t=%.0f after t=%.0f, %.1f s without status): the core stops so it is restarted cleanly\n",
                                l, t, (double)L.s_t, now - L.s_time);
                    std::fflush(stdout);
                    fatal_ = true;
                    for (auto& M : lane_) M.cv.notify_all();
                }
                L.s_t = t;
                L.running = (int)field(line, "running");
                L.loss = (uint64_t)(field(line, "seq_gaps") + field(line, "uhd_ovf") + field(line, "host_drop") + field(line, "zdrop") + field(line, "restarts"));
                L.s_bw = field(line, "bw");
                L.s_lo_share = line.find(" lo_share=") == std::string::npos ? -1 : (int)field(line, "lo_share");
                L.s_time = steady_s();
            } else if (line.size() > 2 && line[0] == 'E' && line[1] == ' ') {
                const double now = steady_s();
                if (now - e_last > 1.0) e_burst = 0;
                e_last = now;
                if (++e_burst <= 5) { std::printf("[v6] %s\n", line.c_str()); std::fflush(stdout); }
            }
        }
        zmq_close(s);
    }

    void shutdown() {
        run_ = false;
        for (auto& L : lane_) { L.cv.notify_all(); if (L.th.joinable()) L.th.join(); }
        if (meta_th_.joinable()) meta_th_.join();
        if (ctl_) { zmq_close(ctl_); ctl_ = nullptr; }
        if (ctx_) { zmq_ctx_term(ctx_); ctx_ = nullptr; }
    }

    V6Options o_;
    void* ctx_ = nullptr;
    void* ctl_ = nullptr;
    std::mutex ctl_mu_;
    std::atomic<bool> run_{false}, fatal_{false};
    Lane lane_[NLANE];
    std::vector<int> groups_;
    std::thread meta_th_;
    double df_rate_ = 0, df_bw_ = 0;
};

}  // namespace

std::unique_ptr<Radio> make_v6_radio(const V6Options& o, const double* rates, const bool* off) {
    return std::unique_ptr<Radio>(new V6Radio(o, rates, off));
}

}  // namespace mon
