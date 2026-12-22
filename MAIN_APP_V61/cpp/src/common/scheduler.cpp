#include "scheduler.hpp"

#include "agc_link.hpp"

#include <algorithm>
#include <cstdarg>
#include <cstdio>
#include <ctime>
#include <filesystem>
#include <sstream>
#include <stdexcept>

namespace mon {

namespace {
// MAIN_APP_V6 (2026-12-02): the core's own energy detector (LookDetector, floor + 2.5 dB, narrowband line search) is gone.
// The FPGA's activity detector decides: a lane is ACTIVE in a look when the FPGA sent non-zero samples of its channel 0.
constexpr double MAX_ENTRY_S = 0.25;      // one buffer entry = at most 250 ms of settled IQ
constexpr double CHUNK_S = 0.002;         // each radio read = 2 ms of every lane of a stream
// 2026-12-15 (HemP, drone at 50 MS/s raw): 2 ms reads = 500 locked deque copies per second per lane; measured lane 0 delivered only
// 60 % of real time to the drone (backlog flushed at every retune, sub-GHz captures timed out). Fast lanes read 20 ms per call.
constexpr double CHUNK_FAST_S = 0.020, FAST_LANE_HZ = 5e6;
static size_t chunk_len(double rate) { return std::max<size_t>(1, (size_t)((rate >= FAST_LANE_HZ ? CHUNK_FAST_S : CHUNK_S) * rate + 0.5)); }

double epoch_s() {
    using namespace std::chrono;
    return duration_cast<duration<double>>(system_clock::now().time_since_epoch()).count();
}
double steady_s() {
    using namespace std::chrono;
    return duration_cast<duration<double>>(steady_clock::now().time_since_epoch()).count();
}
std::string jstr(const std::string& s) {
    std::string o = "\"";
    for (unsigned char c : s) {
        if (c == '"' || c == '\\') { o += '\\'; o += (char)c; }
        else if (c < 0x20) { char b[8]; snprintf(b, sizeof b, "\\u%04x", c); o += b; }
        else o += (char)c;
    }
    return o + "\"";
}
std::string jnum(double v, const char* fmt = "%.10g") {
    if (!std::isfinite(v)) return "null";
    char b[64];
    snprintf(b, sizeof b, fmt, v);
    return b;
}
std::string jbool(bool b) { return b ? "true" : "false"; }

// Look spectrum for the dashboard (2026-12-03, HemP: the waterfall was empty since the core's own detector was removed):
// Welch average of 256-point Hann-windowed FFTs over the last samples of the look, DC at bin 128, 0 dBFS = a full-scale tone.
// Own small radix-2 FFT: four scan threads call this at once (FFTW's planner is not thread-safe).
constexpr size_t SPEC_N = 256, SPEC_KEEP = 16 * SPEC_N;
// 2026-12-15 (HemP, step 3): entry buffers are reused. Each entry (lane 0 at 50 MS/s: 12.5 M samples = 100 MB) used to be freed after
// the module server sent it and the next one grown from empty: the kernel mapped + zeroed ~400 MB/s of fresh memory and the reading
// thread spent ~80 % of its time in process_chunk (offline: 43 % of real time grow-from-empty, 8 % pooled). A released entry now goes
// back to its lane's pool (at most POOL_MAX buffers kept) and the next entry starts from one with its memory already mapped.
constexpr size_t POOL_MAX = 8;
// AGC (2026-12-21): a look on the LO the previous look of the lane was on waits at most this long for the AGC's answer to it
// (the AGC answers in about a millisecond; a look on another LO never waits: that LO's decision is in long before its next visit)
constexpr int AGC_WAIT_MS = 20;
struct EntryPool {
    std::mutex m;
    std::vector<std::vector<cf32>> free;
    void give(std::vector<cf32>&& v) {
        std::lock_guard<std::mutex> g(m);
        if (free.size() < POOL_MAX) { v.clear(); free.push_back(std::move(v)); }
    }
    std::vector<cf32> take() {
        std::lock_guard<std::mutex> g(m);
        if (free.empty()) return {};
        std::vector<cf32> v = std::move(free.back());
        free.pop_back();
        return v;
    }
};
void fft256(std::complex<float>* a) {
    for (size_t i = 1, j = 0; i < SPEC_N; i++) {
        size_t bit = SPEC_N >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(a[i], a[j]);
    }
    for (size_t len = 2; len <= SPEC_N; len <<= 1) {
        const std::complex<float> w = std::polar(1.0f, (float)(-2.0 * M_PI / (double)len));
        for (size_t i = 0; i < SPEC_N; i += len) {
            std::complex<float> u(1, 0);
            for (size_t k = 0; k < len / 2; k++, u *= w) {
                const std::complex<float> t = a[i + k + len / 2] * u;
                a[i + k + len / 2] = a[i + k] - t;
                a[i + k] += t;
            }
        }
    }
}
std::vector<float> look_spectrum(const std::vector<cf32>& x) {
    std::vector<float> out;
    const size_t segs = x.size() / SPEC_N;
    if (!segs) return out;
    static const std::vector<float> win = [] {
        std::vector<float> w(SPEC_N);
        for (size_t i = 0; i < SPEC_N; i++) w[i] = 0.5f - 0.5f * std::cos(2.0f * (float)M_PI * (float)i / (float)SPEC_N);
        return w;
    }();
    double wsum = 0;
    for (float v : win) wsum += v;
    std::vector<double> acc(SPEC_N, 0.0);
    std::vector<std::complex<float>> b(SPEC_N);
    for (size_t s = 0; s < segs; s++) {
        const cf32* p = x.data() + x.size() - (s + 1) * SPEC_N;
        for (size_t i = 0; i < SPEC_N; i++) b[i] = p[i] * win[i];
        fft256(b.data());
        for (size_t i = 0; i < SPEC_N; i++) acc[i] += std::norm(b[i]);
    }
    out.resize(SPEC_N);
    for (size_t i = 0; i < SPEC_N; i++) {
        const double pw = acc[(i + SPEC_N / 2) % SPEC_N] / (double)segs / (wsum * wsum);
        out[i] = (float)(10.0 * std::log10(std::max(pw, 1e-15)));
    }
    return out;
}
}  // namespace

struct MonScheduler::LaneState {
    int lane;
    std::vector<Look> frame, bands;
    double plan_gain;
    std::atomic<double> rate_in{0};     // stream rate of this lane's radio stream (MAIN_APP_V61: changes at a live raw switch)
    std::atomic<double> rate_out{0};    // IQ rate after the host DSP (lane 1: 200 kS/s); read by the scan thread too
    bool dc_on;
    DcBlocker dc;
    std::unique_ptr<FirDecimator> dec;
    bool wide_ok = false;                     // lane 1: the ADS-B look is delivered at the full stream rate (no decimation)
    // look statistics (recv thread -> scan thread): what the FPGA sent during the look with key st_key
    std::mutex st_mu;
    uint64_t st_key = 0, st_n = 0, st_nz = 0;
    size_t st_skip = 0;                       // raw samples of the retune transient not counted (recv thread only)
    double st_pow = 0;
    bool cur_wide = false;                    // the look in progress is a wide one (recv thread)
    std::vector<cf32> dcbuf, decbuf;
    std::vector<cf32> specbuf;                // last samples of the look as delivered (under st_mu): the look spectrum
    // recv thread state
    size_t skip = 0, entry_cap = 0;
    std::vector<cf32> entry;
    std::shared_ptr<EntryPool> pool = std::make_shared<EntryPool>();   // step 3: reused entry buffers (see EntryPool)
    double entry_cf = 0;
    int64_t entry_t0_ns = TIME_UNKNOWN;  // radio time of entry[0] (timed entries, "MODT" modules)
    uint32_t entry_flags = 0;            // ENTRY_TIME_VALID | ENTRY_RADIO_GAP
    bool gap_pending = false;            // the radio lost samples since the last entry: the next entry says so
    bool look_open = false;
    // look tag handed from the scan thread to the recv thread
    std::mutex tag_mu;
    bool tag_pending = false;
    LookTag tag;
    std::unique_ptr<ModuleServer> mods;
    std::atomic<uint64_t> module_cycles{0};   // DF plan 2026-12-21: 'C' (CYCLE_DONE) bytes from this lane's modules (lane 0: drone cycles)
    // UI controls
    std::atomic<double> gain_override{NAN};
    bool off = false;                    // --off: the radio sends no monitoring stream for this lane (always disabled)
    std::atomic<bool> disabled{false};   // UI: the lane is not scanned (DISABLE / ENABLE); a disabled lane is never reported as monitored
    double entry_s = MAX_ENTRY_S;        // --entry-ms: the longest entry of this lane (s)
    // module look timing (2026-12-16): hold received -> look starts -> tune returned -> first entry published (medians every 60 looks)
    std::atomic<double> tm_hold{0}, tm_first{0};
    std::atomic<bool> tm_pending{false};
    double tm_m0 = 0, tm_tuned = 0, tm_hold_of = 0;
    std::vector<double> tm_a, tm_b, tm_c;
    bool driven = false;                 // --module-driven: follows its module's own schedule (any frequency it asks for)
    std::atomic<bool> following{false};  // driven and the module asked recently: the core's plan is not run on this lane
    std::atomic<bool> retarget{false};   // driven: the module asked for another frequency - cut the look in progress short
    double hold_cf = 0, last_req = -1e9; // driven: the frequency the module asked for last, and when (steady clock s); under hold_mu
    std::mutex pin_mu;
    std::string pin;
    std::mutex hold_mu;                  // a module asked the core to hold a band (buffer protocol 'H')
    std::string hold_band, hold_owner;
    double hold_until = 0;               // steady clock seconds
    bool parked_rel = false;             // 2026-12-17: driven lane released by its module ('U'): no looks until its next hold; under hold_mu
    std::atomic<long long> hold_requests{0}, hold_refused{0}, rel_parks{0};   // rel_parks: 2026-12-17 parks after a module release
    // scan thread state
    std::atomic<double> last_tick{0};
    std::atomic<double> last_rx{0};      // steady-clock time of this lane's last radio chunk (recv thread)
    std::atomic<double> gain_now{NAN};
    double cur_gain = NAN;               // gain in effect (scan thread)
    double glo = 0, ghi = 0;
    std::map<double, double> cf_gain;
    double lo_t = -10;
    int lo_v = -1;
    bool bw_warned = false;
    // AGC (2026-12-21)
    std::vector<cf32> agc_iq;            // the look's last raw samples (non-zero, after the retune transient), under st_mu: the AGC input
    uint8_t rffe_lna = 0, rffe_dca = 0;  // RFFE words in effect (scan thread)
    bool rffe_set = false;               // the radio took RFFE words (false: never set, or the radio has no RFFE control)
    bool rffe_none = false;              // the radio said it has no RFFE control: not asked again
    bool agc_gain = false;               // the gain in effect is an AGC decision (scan thread): stepping off it settles too
    bool gain_resend = false;            // DF set this lane's gain on its own: the next look sets the gain again (scan thread)
    std::map<uint32_t, uint32_t> agc_seen;   // LO / 2 -> the decision last applied there (LNA, DCA, gain x 2), for the change log (scan thread)
    std::atomic<bool> agc_seen_clear{false};   // AGC ON / OFF / RESET: the scan thread empties agc_seen
    std::mutex agc_mu;
    std::string agc_action;              // the AGC decision of the lane's last look ("" = none), under agc_mu (status line)
    double agc_sent_cf = 0;              // the last look's input (scan thread): its LO and look key, so a look right after it on the
    uint32_t agc_sent_tag = 0;           // same LO waits for its answer (at most AGC_WAIT_MS)

    LaneState(int c, double alpha) : lane(c), dc_on(alpha > 0), dc((float)alpha) {}
};

// AGC (2026-12-21): the gain a look runs at. Precedence: the operator's GAIN override > the AGC's decision for this LO > the plan.
struct MonScheduler::GainStep {
    double gain = NAN;
    bool agc = false;                    // from the AGC: rffe words below, d = the decision
    bool show = false;                   // AGC SHOW (2026-12-22): d is calculated and shown only; gain = the plan's, no RFFE words
    AgcLink::Decision d;
};

MonScheduler::MonScheduler(Radio& radio, const SchedConfig& cfg) : radio_(radio), cfg_(cfg) {
    for (int lane = 0; lane < NLANES; lane++) force_retune_[lane] = false;
    std::vector<std::vector<Look>> frames;
    for (int lane = 0; lane < NLANES; lane++) frames.push_back(frame_for(lane, lane == LANE_TERR ? cfg_.lane1_gain : cfg_.gain));
    if (!cfg_.bands_file.empty()) {
        std::string err = load_band_overrides(cfg_.bands_file, frames);
        if (!err.empty()) throw std::runtime_error(err);
    }
    for (int lane = 0; lane < NLANES; lane++) {                   // --only: keep the looks whose name contains one of the texts given for this lane
        std::vector<std::string> keep;
        for (const auto& o : cfg_.only) {
            if (o.first < 0 || o.first >= NLANES || o.second.empty()) throw std::runtime_error("--only: expects LANE=text with LANE 0..3");
            if (o.first == lane) keep.push_back(o.second);
        }
        if (keep.empty()) continue;
        std::vector<Look> f;
        for (const Look& l : frames[lane])
            for (const std::string& k : keep)
                if (l.name.find(k) != std::string::npos) { f.push_back(l); break; }
        if (f.empty()) throw std::runtime_error("--only: no band of lane " + std::to_string(lane) + " matches");
        frames[lane] = distinct_bands(f);                  // one look per band, in plan order
        std::string names;
        for (const Look& l : frames[lane]) names += (names.empty() ? "" : ", ") + l.name;
        log("[plan] lane %d limited to %zu band(s) by --only: %s", lane, frames[lane].size(), names.c_str());
    }
    for (int lane = 0; lane < NLANES; lane++) {
        std::unique_ptr<LaneState> c(new LaneState(lane, cfg_.dc_alpha));
        c->plan_gain = (lane == LANE_TERR) ? cfg_.lane1_gain : cfg_.gain;
        c->frame = frames[lane];
        c->bands = distinct_bands(c->frame);
        for (const auto& e : cfg_.entry_ms)
            if (e.first == lane) c->entry_s = e.second / 1000.0;
        const double rate = radio_.rate(lane);
        set_lane_rate(*c, rate, true);
        if (lane == LANE_TERR) c->wide_ok = true;   // ADS-B at the full stream rate
        c->entry_cap = (size_t)(c->entry_s * c->rate_out);
        c->mods.reset(new ModuleServer(lane, cfg_.module_base_port + lane_port_offset(lane), c->rate_out));
        c->mods->set_hold_handlers([this, lane](const std::string& m, double cf, uint32_t ms) { on_hold(lane, m, cf, ms); },
                                   [this, lane](const std::string& m) { on_release(lane, m); });
        LaneState* cp = c.get();
        c->mods->set_cycle_handler([this, cp, lane](const std::string& m) {   // DF plan 2026-12-21: shown as "module_cycles" in the status
            const uint64_t n = ++cp->module_cycles;
            log("[cycle] lane %d: '%s' finished cycle %llu", lane, m.c_str(), (unsigned long long)n);
        });
        lanes_.push_back(std::move(c));
    }
    for (const auto& p : cfg_.pins) {
        Look b;
        if (p.first < 0 || p.first >= NLANES || !find_in(*lanes_[p.first], p.second, &b))
            throw std::runtime_error("--pin: lane " + std::to_string(p.first) + " has no band '" + p.second + "'");
        lanes_[p.first]->pin = p.second;
    }
    for (int d : cfg_.module_driven) {
        if (d < 0 || d >= NLANES) throw std::runtime_error("--module-driven: lane " + std::to_string(d) + " is not 0..3");
        lanes_[d]->driven = true;
        log("[plan] lane %d MODULE-DRIVEN: follows its module's schedule (any frequency 10 MHz - 6 GHz); the core plan runs only after %.0f s "
            "without a module request", d, cfg_.module_idle_s);
    }
    if (!(cfg_.module_idle_s > 0)) throw std::runtime_error("--module-idle-s must be > 0");
    for (const auto& e : cfg_.entry_ms) {
        if (e.first < 0 || e.first >= NLANES || !(e.second >= 5.0 && e.second <= MAX_ENTRY_S * 1000.0))
            throw std::runtime_error("--entry-ms L:MS: lane 0..3, 5 .. 250 ms");
        log("[plan] lane %d: entries at most %.0f ms", e.first, e.second);
    }
    for (int d : cfg_.disabled) {
        if (d < 0 || d >= NLANES) throw std::runtime_error("--disable: lane " + std::to_string(d) + " is not 0..3");
        lanes_[d]->disabled = true;
        log("[plan] lane %d DISABLED from the start (--disable): not scanned until ENABLE %d", d, d);
    }
    for (int d : cfg_.off) {
        if (d < 0 || d >= NLANES) throw std::runtime_error("--off: lane " + std::to_string(d) + " is not 0..3");
        lanes_[d]->off = true;
        lanes_[d]->disabled = true;
        log("[plan] lane %d OFF (--off): the radio sends no monitoring stream for it; not scanned (DF still uses this input)", d);
    }
}

MonScheduler::~MonScheduler() { stop(); }

void MonScheduler::log(const char* fmt, ...) const {
    if (!cfg_.verbose) return;
    va_list ap;
    va_start(ap, fmt);
    vprintf(fmt, ap);
    va_end(ap);
    putchar('\n');
    fflush(stdout);
}

// tick / rx (2026-12-01): a long look (cellular dwell 40 s) must not look like a wedged scan thread to the watchdog (it restarts the core after 20 s
// without a tick). During the look the thread reports it is alive - but only while its radio stream really delivers samples (rx = the time of
// the lane's last chunk), so a stalled radio is still caught.
bool MonScheduler::sleep_look_ms(double ms, const std::atomic<bool>* abort_flag, const std::atomic<bool>* abort_flag2,
                                 std::atomic<double>* tick, const std::atomic<double>* rx, int lane) {
    using namespace std::chrono;
    auto end = steady_clock::now() + duration_cast<steady_clock::duration>(duration<double, std::milli>(ms));
    while (run_ && !paused_ && !(abort_flag && abort_flag->load()) && !(abort_flag2 && abort_flag2->load())) {
        auto now = steady_clock::now();
        if (now >= end) return true;
        if (tick && rx) {   // MAIN_APP_V6: or the radio says the stream is healthy (the FPGA sends nothing while its detector is closed)
            const double t = steady_s();
            if (t - rx->load() < 2.0 || (lane >= 0 && radio_.alive(lane))) tick->store(t);
        }
        std::this_thread::sleep_until(std::min(end, now + milliseconds(20)));
    }
    return false;
}

// ---------------------------------------------------------------- DF: pause / resume monitoring
void MonScheduler::park(LaneState* c) {
    std::unique_lock<std::mutex> lk(park_mu_);
    ++parked_;
    park_cv_.notify_all();
    while (paused_ && run_) {
        park_cv_.wait_for(lk, std::chrono::milliseconds(100));
        if (c) c->last_tick = steady_s();                   // alive: paused on purpose, not wedged
    }
    --parked_;
    park_cv_.notify_all();
}

bool MonScheduler::take_force_retune(int lane) { return force_retune_[lane].exchange(false); }

void MonScheduler::pause_mon() {
    std::lock_guard<std::mutex> rg(reanchor_mu_);              // not while a re-anchor is in progress
    pause_locked();
}

void MonScheduler::pause_locked() {
    if (paused_.exchange(true)) return;
    const int want = NLANES + radio_.groups();
    {
        std::unique_lock<std::mutex> lk(park_mu_);
        if (!park_cv_.wait_for(lk, std::chrono::seconds(5), [&] { return parked_ >= want || !run_; })) {
            paused_ = false;
            park_cv_.notify_all();
            throw std::runtime_error("monitoring threads did not pause within 5 s");
        }
    }
    {
        std::lock_guard<std::mutex> g(radio_mu_);
        radio_.stop();
    }
    if (!reanchoring_) log("[df] MONITORING PAUSED: the radio is given to DF");
}

void MonScheduler::resend_gains() {
    for (auto& c : lanes_) c->gain_resend = true;   // the scan threads are parked (DF has the radio)
}

void MonScheduler::resume_mon() {
    if (!paused_) return;
    for (int lane = 0; lane < NLANES; lane++) force_retune_[lane] = true;   // DF left the LOs elsewhere: every lane retunes
    for (auto& c : lanes_) c->rffe_set = false;   // AGC: DF set its own RFFE words: each lane sends its own again (threads are parked)
    {
        std::lock_guard<std::mutex> g(radio_mu_);
        radio_.start();
    }
    paused_ = false;
    park_cv_.notify_all();
    if (!reanchoring_) log("[df] MONITORING RESUMED");
}

void MonScheduler::reanchor() {
    std::lock_guard<std::mutex> g(reanchor_mu_);
    if (paused_ || !run_) return;                              // DF has the radio: it starts the streams afresh when it is done
    reanchoring_ = true;
    log("[time] re-anchoring the radio time after an overflow: the streams restart (monitoring pauses for ~0.5 s)");
    try {
        pause_locked();
        { std::lock_guard<std::mutex> rg(radio_mu_); radio_.drain_streams(); }
        resume_mon();
        log("[time] radio time re-anchored: every lane is timed again");
    } catch (const std::exception& e) {
        log("[time] re-anchor failed: %s", e.what());
        if (paused_) { try { resume_mon(); } catch (...) {} }
    }
    reanchoring_ = false;
    last_reanchor_s_ = steady_s();
}

void MonScheduler::reanchor_loop() {
    while (run_) {
        std::this_thread::sleep_for(std::chrono::milliseconds(250));
        if (!radio_.has_time()) continue;                      // MAIN_APP_V6: the radio gives no time, nothing to re-anchor
        const double lo = last_ovf_s_, now = steady_s();
        if (lo <= 0 || lo <= last_reanchor_s_) continue;       // no overflow since the last anchor
        if (now - lo < 2.0 || now - last_reanchor_s_ < 10.0) continue;   // let an overflow burst pass; at most one per 10 s
        reanchor();
    }
}

bool MonScheduler::sleep_ms(double ms) {
    using namespace std::chrono;
    auto end = steady_clock::now() + duration_cast<steady_clock::duration>(duration<double, std::milli>(ms));
    while (run_) {
        auto now = steady_clock::now();
        if (now >= end) return true;
        std::this_thread::sleep_until(std::min(end, now + milliseconds(100)));
    }
    return false;
}

bool MonScheduler::start() {
    std::filesystem::create_directories(cfg_.results_dir);
    char ts[32];
    time_t t = time(nullptr);
    struct tm tmv;
    localtime_r(&t, &tmv);
    strftime(ts, sizeof ts, "%Y%m%d_%H%M%S", &tmv);
    std::string fn = cfg_.results_dir + "/activity_" + ts + ".csv";
    logf_ = fopen(fn.c_str(), "w");
    if (logf_) { fputs("iso_time,lane,port,band,freq_mhz,power_dbfs,floor_dbfs\n", logf_); fflush(logf_); }
    log("[server] activity log: %s", fn.c_str());

    for (auto& c : lanes_) {                                   // gain of every lane, then the first band
        radio_.gain_range(c->lane, &c->glo, &c->ghi);
        double g = std::max(c->glo, std::min(c->ghi, c->plan_gain));
        c->cur_gain = radio_.set_gain(c->lane, g);
        c->gain_now = c->cur_gain;
        log("[setup] lane %d gain = %.0f dB (range %.0f..%.0f dB)", c->lane, (double)c->gain_now, c->glo, c->ghi);
        radio_.tune(c->lane, c->frame[0].cf_hz);
    }
    for (auto& c : lanes_) {
        if (!c->mods->start()) { log("[server] cannot listen on module port %d", c->mods->port()); return false; }
        log("[server] lane %d module buffer on 127.0.0.1:%d (%.0f S/s, IQ + CF per look%s)", c->lane, c->mods->port(), c->rate_out.load(), c->wide_ok && c->dec ? "; the ADS-B look is delivered at the full lane rate" : c->dec ? "" : "; no host DSP: the FPGA samples as received");
    }
    feed_.reset(new FeedServer(cfg_.feed_port, [this] { return hello_lines(); },
                               [this](const std::string& l) { handle_control(l); }));
    if (!feed_->start()) { log("[server] cannot listen on feed port %d", cfg_.feed_port); return false; }
    log("[server] dashboard feed on 127.0.0.1:%d", cfg_.feed_port);

    t0_ = std::chrono::steady_clock::now();
    run_ = true;
    radio_.start();
    for (int g = 0; g < radio_.groups(); g++) recv_.emplace_back(&MonScheduler::recv_group, this, g);
    // a UHD error (lost link, ...) in any thread must not abort the process: log it, stop cleanly, exit non-zero so the supervisor restarts us
    for (int lane = 0; lane < NLANES; lane++)
        scan_.emplace_back([this, lane] { try { scan_lane(lane); } catch (const std::exception& e) { fatal("a scan thread", e); } });
    stat_ = std::thread([this] { try { stat_loop(); } catch (const std::exception& e) { fatal("the status thread", e); } });
    reanchor_th_ = std::thread([this] { try { reanchor_loop(); } catch (const std::exception& e) { fatal("the re-anchor thread", e); } });
    return true;
}

void MonScheduler::stop() {
    bool was = run_.exchange(false);
    for (auto& t : scan_) if (t.joinable()) t.join();
    scan_.clear();
    for (auto& t : recv_) if (t.joinable()) t.join();
    recv_.clear();
    if (stat_.joinable()) stat_.join();
    if (reanchor_th_.joinable()) reanchor_th_.join();
    if (was) radio_.stop();
    if (feed_) feed_->stop();
    for (auto& c : lanes_) c->mods->stop();
    if (logf_) { fclose(logf_); logf_ = nullptr; }
}

double MonScheduler::oldest_tick_age(int* lane) const {
    double now = steady_s(), worst = 0;
    for (auto& c : lanes_) {
        double a = now - c->last_tick;
        if (a > worst) { worst = a; if (lane) *lane = c->lane; }
    }
    return worst;
}

// ---------------------------------------------------------------- IQ path (one thread: all four lanes)
uint64_t MonScheduler::begin_look(LaneState& c, double cf, bool retuned, bool wide) {
    uint64_t k = ++key_;
    std::lock_guard<std::mutex> g(c.tag_mu);
    c.tag.key = k;
    c.tag.cf = cf;
    c.tag.retuned = retuned;
    c.tag.wide = wide;
    c.tag.close = false;
    c.tag_pending = true;
    return k;
}

// The look ends here, BEFORE the radio is touched: the retune (LO switch, gain step) puts a transient into the stream while tune() is still
// blocking, and without this those samples were appended to the look that was just measured (seen on the X310: a 2 ms tail entry at -71 dBFS
// against -80.6 dBFS, and one-chunk "activity" at the band centre in the modules' detector, which asked the core for holds on idle bands).
void MonScheduler::end_look(LaneState& c) {
    std::lock_guard<std::mutex> g(c.tag_mu);
    c.tag = LookTag();
    c.tag.close = true;
    c.tag_pending = true;
}

// The lane's stream rate: at start (throws when a host-DSP lane's bandwidth does not divide it) and at a v6.1 live
// channelizer <-> raw switch (MAIN_APP_V61, 2026-12-14; recv thread): the decimator follows (off when it no longer divides),
// the entry cap follows, and the module port re-announces (every module reconnects and gets the new StreamHello rate).
void MonScheduler::set_lane_rate(LaneState& c, double rate, bool at_start) {
    const int lane = c.lane;
    c.rate_in = rate;
    c.rate_out = rate;
    c.dec.reset();
    const double out_bw = lane == LANE_TERR ? cfg_.lane1_module_hz : lane == LANE_CELLULAR ? cfg_.cell_module_hz : 0.0;   // lane 1 (every look except ADS-B) and lane 3 cellular are narrowed on the host
    if (out_bw > 0) {                     // low-pass + decimate (lane 1 as the old GNU Radio chain did)
        int d = (int)std::lround(rate / out_bw);
        if (d > 1 && std::fabs(rate / d - out_bw) > 1.0) {
            if (at_start) throw std::runtime_error("lane " + std::to_string(lane) + " bandwidth must divide the sample rate");
            log("[rate] lane %d: %.0f S/s is not a multiple of the module bandwidth %.0f: no host decimation at this rate", lane, rate, out_bw);
            d = 1;
        }
        if (d > 1) {
            c.dec.reset(new FirDecimator(lowpass_taps(rate, 0.45 * out_bw, 0.1 * out_bw), d));
            c.rate_out = rate / d;
        }
    }
    c.entry_cap = (size_t)(c.entry_s * c.rate_out);
    if (at_start) return;
    // the old-rate samples are handed on as one entry; a module that is disconnected below may lose it (review 2026-12-14 #6)
    flush_entry(c);
    if (std::fabs(c.mods->rate() - c.rate_out) < 0.5) {   // what the modules see did not change: keep them connected (#7)
        log("[rate] lane %d: stream %.3f MS/s, modules still get %.3f MS/s (no re-announce)", lane, rate / 1e6, c.rate_out.load() / 1e6);
        return;
    }
    c.mods->set_rate(c.rate_out);
    log("[rate] lane %d: stream %.3f MS/s, modules get %.3f MS/s: module port %d re-announced (modules reconnect)",
        lane, rate / 1e6, c.rate_out.load() / 1e6, c.mods->port());
}

void MonScheduler::flush_entry(LaneState& c) {
    if (c.entry.empty()) return;
    if (c.tm_pending.exchange(false)) c.tm_first = steady_s();
    // the module server may hold the entry after this lane is gone: the deleter keeps the pool alive
    IqPtr p(new std::vector<cf32>(std::move(c.entry)), [pool = c.pool](const std::vector<cf32>* q) {
        auto* v = const_cast<std::vector<cf32>*>(q);
        pool->give(std::move(*v));
        delete v;
    });
    c.entry = c.pool->take();
    if (c.entry.capacity() < c.entry_cap) c.entry.reserve(c.entry_cap);
    c.mods->publish(c.entry_cf, p, c.entry_t0_ns, c.entry_flags);
}

void MonScheduler::sink(LaneState& c, const cf32* x, size_t n, int64_t t_ns) {
    if (c.skip) {                                           // retune / switch transient: not in the detector, not in the entry
        size_t d = std::min(c.skip, n);
        x += d;
        n -= d;
        c.skip -= d;
        if (t_ns != TIME_UNKNOWN) t_ns += (int64_t)std::llround(d * 1e9 / c.rate_in);
    }
    if (!n) return;
    if (c.entry.empty()) {                                  // a new entry starts at x[0]
        c.entry_t0_ns = t_ns;
        c.entry_flags = (t_ns != TIME_UNKNOWN ? ENTRY_TIME_VALID : 0u) | (c.gap_pending ? ENTRY_RADIO_GAP : 0u);
        c.gap_pending = false;
    }
    c.entry.insert(c.entry.end(), x, x + n);
    {   // the last samples of the look as the modules get them: the dashboard's spectrum / waterfall
        std::lock_guard<std::mutex> g(c.st_mu);
        const size_t k = std::min(n, SPEC_KEEP);
        c.specbuf.insert(c.specbuf.end(), x + (n - k), x + n);
        if (c.specbuf.size() > SPEC_KEEP) c.specbuf.erase(c.specbuf.begin(), c.specbuf.end() - (long)SPEC_KEEP);
    }
    if (c.entry.size() >= c.entry_cap) flush_entry(c);
}

// recv thread: the look ended (end_look) and no chunk arrived since: close it and publish its entry now. A pending NEW look's
// tag is left for the next chunk (a look starts exactly at a chunk boundary).
void MonScheduler::close_if_pending(LaneState& c) {
    {
        std::lock_guard<std::mutex> g(c.tag_mu);
        if (!c.tag_pending || !c.tag.close) return;
        c.tag_pending = false;
    }
    flush_entry(c);
    c.look_open = false;
}

void MonScheduler::process_chunk(LaneState& c, const cf32* x, size_t n, int64_t t0_ns, bool gap) {
    c.last_rx.store(steady_s(), std::memory_order_relaxed);
    if (gap) {                                              // samples were lost: an entry never spans the gap (each entry is contiguous)
        flush_entry(c);
        c.gap_pending = true;
    }
    LookTag nt;
    bool have = false;
    {
        std::lock_guard<std::mutex> g(c.tag_mu);
        if (c.tag_pending) { nt = c.tag; c.tag_pending = false; have = true; }
    }
    if (have && nt.close) {                                 // the look ended: what comes now belongs to no look until begin_look
        flush_entry(c);
        c.look_open = false;
        have = false;
    }
    if (have) {                                             // a new look starts exactly at this chunk boundary
        flush_entry(c);
        c.cur_wide = nt.wide && c.wide_ok;
        const double r = c.cur_wide ? c.rate_in.load() : c.rate_out.load();                   // rate of the IQ of this look
        {
            std::lock_guard<std::mutex> g(c.st_mu);
            c.st_key = nt.key; c.st_n = c.st_nz = 0; c.st_pow = 0; c.specbuf.clear(); c.agc_iq.clear();
        }
        const double settle = radio_.settle_ms() < 0 ? SETTLE_MS : radio_.settle_ms();
        c.skip = nt.retuned ? (size_t)(settle / 1000.0 * r) : 0;                // no retune (locked band): no transient
        c.st_skip = nt.retuned ? (size_t)(settle / 1000.0 * c.rate_in) : 0;     // the same transient in raw samples
        c.entry_cap = (size_t)(c.entry_s * r);
        if (c.dec) c.dec->reset();
        c.entry_cf = nt.cf;
        c.look_open = true;
    }
    c.dcbuf.resize(n);
    if (c.dc_on) c.dc.process(x, c.dcbuf.data(), n);
    else std::copy(x, x + n, c.dcbuf.begin());
    if (!c.look_open) return;                               // nothing was asked for yet
    {   // what the FPGA sent in this look (raw samples: a closed channel inside a partly open lane arrives as exact zeros)
        const size_t k0 = std::min(c.st_skip, n);
        c.st_skip -= k0;
        uint64_t nz = 0;
        double pw = 0;
        for (size_t i = k0; i < n; i++)
            if (x[i].real() != 0.f || x[i].imag() != 0.f) { nz++; pw += std::norm(x[i]); }
        // AGC (2026-12-21): the last raw samples of the look as the radio gave them (no DC removal, no host decimation), only
        // what the FPGA sent (a closed channel arrives as exact zeros), after the transient: the IQ of the AGC's v6.1 input
        thread_local std::vector<cf32> tail;
        tail.clear();
        if (nz && agc_ && agc_->active()) {
            for (size_t i = n; i > k0 && tail.size() < agcw::V61_MAX_IQ_WORDS;) {
                --i;
                if (x[i].real() != 0.f || x[i].imag() != 0.f) tail.push_back(x[i]);
            }
            std::reverse(tail.begin(), tail.end());
        }
        std::lock_guard<std::mutex> g(c.st_mu);
        c.st_n += n - k0; c.st_nz += nz; c.st_pow += pw;
        if (!tail.empty()) {
            c.agc_iq.insert(c.agc_iq.end(), tail.begin(), tail.end());
            if (c.agc_iq.size() > agcw::V61_MAX_IQ_WORDS) c.agc_iq.erase(c.agc_iq.begin(), c.agc_iq.end() - long(agcw::V61_MAX_IQ_WORDS));
        }
    }
    if (c.dec && !c.cur_wide) {
        c.decbuf.clear();
        c.dec->process(c.dcbuf.data(), n, c.decbuf);
        sink(c, c.decbuf.data(), c.decbuf.size(), TIME_UNKNOWN);   // decimated: the filter delay is not tracked, no time claimed
    } else {
        sink(c, c.dcbuf.data(), n, t0_ns);
    }
}

void MonScheduler::fatal(const char* where, const std::exception& e) {
    log("[server] fatal in %s: %s - stopping", where, e.what());
    failed_ = true;
    run_ = false;
}

void MonScheduler::recv_group(int g) {
    try {
        const std::vector<int> lane_ids = radio_.group_lanes(g);
        size_t n = chunk_len(radio_.rate(lane_ids[0]));     // 2 ms (20 ms on a fast lane) of every lane of the stream
        std::vector<std::vector<cf32>> b(lane_ids.size(), std::vector<cf32>(n));
        std::vector<cf32*> p(lane_ids.size());
        for (size_t i = 0; i < lane_ids.size(); i++) p[i] = b[i].data();
        int timeouts = 0;
        double r = radio_.rate(lane_ids[0]);
        // Radio time of the samples. On this X310 the RX packet time_spec steps at 2x the sample rate; only the first packet after the
        // timed stream start is stamped at the true time (measured 2026-09-28, guru_fast). So: anchor = that first stamp, and every
        // sample is anchor + n / rate. After an overflow the number of lost samples is not known exactly: the samples claim no time
        // until the streams start again (DF pause / resume or a core restart).
        int64_t anchor = TIME_UNKNOWN;
        uint64_t counted = 0;                               // samples since the anchor
        bool lost = false;                                  // an overflow since the streams started
        bool ovf_carry = false;                             // an overflow was reported: the next samples come after a gap
        const bool exact = radio_.time_per_read();          // 2026-12-17: the radio stamps every read (v6.1 radio time)
        while (run_) {
            if (paused_) {                                  // DF has the radio; the streams start again afterwards: a new anchor
                park(nullptr); timeouts = 0;
                anchor = TIME_UNKNOWN; counted = 0; lost = false; ovf_carry = true;   // the first samples after a restart follow a gap
                continue;
            }
            bool rc = false;
            for (int lane : lane_ids) {                     // MAIN_APP_V61: a live raw switch changed the lane's rate
                double nr = 0;
                if (radio_.rate_changed(lane, &nr)) { close_if_pending(*lanes_[lane]); set_lane_rate(*lanes_[lane], nr, false); rc = true; }
            }
            if (rc) {                                       // review #8: chunk of 2 ms (20 ms fast) at the new rate
                n = chunk_len(radio_.rate(lane_ids[0]));
                for (size_t i = 0; i < lane_ids.size(); i++) { b[i].resize(n); p[i] = b[i].data(); }
                r = radio_.rate(lane_ids[0]); anchor = TIME_UNKNOWN; counted = 0;   // time stamps restart at the new rate
            }
            bool ovf = false;
            int64_t t0 = TIME_UNKNOWN;
            long got = radio_.recv(g, p.data(), n, &ovf, &t0);
            if (ovf) {
                overflows_++;
                // where it happened: the stream and the look each of its lanes is on (an overflow loses samples of exactly these looks)
                std::string where;
                for (int lane : lane_ids) { char b[64]; std::snprintf(b, sizeof b, " lane %d@%.4fMHz", lane, lanes_[lane]->entry_cf / 1e6); where += b; }
                log("[ovf] radio stream %d overflow (total %llu):%s", g, (unsigned long long)overflows_.load(), where.c_str());
            }
            if (got < 0) { log("[server] radio stream %d failed - stopping", g); failed_ = true; run_ = false; break; }
            if (ovf) last_ovf_s_ = steady_s();
            if (ovf && !lost && !exact) {
                lost = true;
                log("[time] radio stream %d: overflow - its samples claim no radio time until the streams are re-anchored (automatic, ~2 s)", g);
            }
            if (got == 0) {
                // a closed lane delivers nothing: apply a pending look end now, so the ended look's entry (a short burst) is
                // published at once instead of when the lane next opens (review 2026-12-03)
                // ... and publish what a quiet lane holds: 100 ms without a sample ends its entry (review 2026-12-03: a burst
                // on a pinned / held look or after a missed close otherwise waited for the lane's next burst)
                for (int lane : lane_ids) { close_if_pending(*lanes_[lane]); flush_entry(*lanes_[lane]); }
                if (ovf) ovf_carry = true;                  // UHD reports the overflow with no samples: the next samples come after the gap
                if (++timeouts % 10 == 0 && !radio_.alive(lane_ids[0])) log("[server] no samples from radio stream %d for %d reads", g, timeouts);
                continue;
            }
            timeouts = 0;
            const bool gap = ovf || ovf_carry;             // samples were lost before these (an overflow now or reported earlier)
            ovf_carry = ovf && !exact;                      // an overflow with samples: the gap may be after them too (UHD; a
                                                            // time_per_read radio reports a gap exactly where it is, 2026-12-17)
            if (!lost && anchor == TIME_UNKNOWN && t0 != TIME_UNKNOWN) { anchor = t0; counted = 0; }   // the first packet's stamp
            const int64_t tc = exact ? t0                   // exact per read, also after a gap (index-derived radio time)
                             : (!lost && anchor != TIME_UNKNOWN) ? anchor + (int64_t)std::llround(counted * 1e9 / r) : TIME_UNKNOWN;
            counted += (uint64_t)got;
            for (size_t i = 0; i < lane_ids.size(); i++) process_chunk(*lanes_[lane_ids[i]], p[i], (size_t)got, tc, gap);
        }
    } catch (const std::exception& e) { fatal("the radio stream", e); }
}

// ---------------------------------------------------------------- scheduling (one thread per lane)
MonScheduler::GainStep MonScheduler::gain_wanted(LaneState& c, const Look& lk) {
    GainStep s;
    const double ov = c.gain_override;
    if (std::isfinite(ov)) s.gain = ov;
    else if (agc_ && agc_->on() && agc_->decision(agcw::MON, uint8_t(c.lane), lk.cf_hz, &s.d)) {
        s.agc = true;
        s.show = agc_->show_only();
        s.gain = s.show ? lk.gain_db : s.d.gain;
    }
    else s.gain = lk.gain_db;
    s.gain = std::max(c.glo, std::min(c.ghi, s.gain));
    return s;
}

bool MonScheduler::gain_changes(const LaneState& c, const GainStep& s) const {
    if (c.gain_resend || std::fabs(s.gain - c.cur_gain) > 0.01) return true;
    return s.agc && !s.show && !c.rffe_none && (!c.rffe_set || c.rffe_lna != s.d.lna_bits || c.rffe_dca != s.d.dca_code);
}

// The AGC guide's order (SCHEDULER_INTEGRATION.md section 2): the RFFE words (LNA, DCA) first, then the 2945 gain.
void MonScheduler::apply_gain(LaneState& c, const GainStep& s, const Look& lk) {
    if (s.agc && !s.show && !c.rffe_none && (!c.rffe_set || c.rffe_lna != s.d.lna_bits || c.rffe_dca != s.d.dca_code)) {   // RFFE words (FPGA -> RFFE)
        std::string r;
        { std::lock_guard<std::mutex> g(radio_mu_); r = radio_.set_rffe(c.lane, s.d.lna_bits, s.d.dca_code); }
        if (r.empty()) {
            c.rffe_none = true;
            c.rffe_set = false;
            log("[agc] lane %d: this radio has no RFFE control: LNA / DCA words not sent, only the 2945 gain is applied "
                "(the AGC is told the RFFE gain is not known)", c.lane);
        } else {
            c.rffe_set = true;
            c.rffe_lna = s.d.lna_bits;
            c.rffe_dca = s.d.dca_code;
        }
    }
    if (c.gain_resend || std::fabs(s.gain - c.cur_gain) > 0.01) {
        std::lock_guard<std::mutex> g(radio_mu_);
        c.cur_gain = radio_.set_gain(c.lane, s.gain);
        c.gain_now = c.cur_gain;
        c.gain_resend = false;
    }
    c.cf_gain[lk.cf_hz] = c.cur_gain;
    c.agc_gain = s.agc && !s.show;
    if (!s.agc) return;
    if (!s.show) agc_->note_applied();
    const uint32_t packed = uint32_t(s.d.lna_bits) << 16 | uint32_t(s.d.dca_code) << 8 | uint32_t(std::lround(2 * s.d.gain) & 0xFF);
    const uint32_t lo = agcw::lo_half(lk.cf_hz);
    if (c.agc_seen_clear.exchange(false)) c.agc_seen.clear();
    auto it = c.agc_seen.find(lo);
    if (it == c.agc_seen.end() || it->second != packed) {   // the change log: once per new decision at this LO
        if (c.agc_seen.size() > 4096) c.agc_seen.clear();
        c.agc_seen[lo] = packed;
        log("[agc] lane %d %-18s %.4f MHz: %-10s 2945 gain %.1f dB (set %.1f), LNA %s, DCA %.1f dB%s  (seq %d, P %s dBm)", c.lane,
            lk.name.c_str(), lk.cf_hz / 1e6, s.d.action.c_str(), s.d.gain, c.cur_gain, s.d.lna_word().c_str(), s.d.dca_db(),
            s.show ? " [SHOW: calculated only, not applied]" : c.rffe_set ? "" : " [RFFE not set]", s.d.seq, jnum(s.d.p_dbm, "%.1f").c_str());
    }
}

void MonScheduler::set_agc(AgcLink* agc) {
    agc_ = agc;
    if (agc_) agc_->on_connect = [this] { agc_prefetch(); };
}

void MonScheduler::agc_prefetch() {
    size_t n = 0;
    for (auto& c : lanes_) {
        if (c->off) continue;
        for (const Look& b : c->bands)
            if (!agc_->has_decision(agcw::MON, uint8_t(c->lane), b.cf_hz)) { agc_->send_mon(c->lane, b.cf_hz, 0, {}, NAN, NAN); n++; }
    }
    log("[agc] AGC connected: lookups asked for %zu plan bands (each band's first look then runs at its lookup gain)", n);
}

void MonScheduler::measure(int lane, const Look& lk, int idx, int frame_no, bool retune) {
    LaneState& c = *lanes_[lane];
    c.last_tick = steady_s();
    if (c.driven && c.entry_s < MAX_ENTRY_S && c.tm_tuned > 0 && c.tm_first > c.tm_tuned) {   // only on a --entry-ms lane (lane 0's holds never retarget)      // the previous module look's timing (2026-12-16)
        c.tm_a.push_back(c.tm_m0 - c.tm_hold_of); c.tm_b.push_back(c.tm_tuned - c.tm_m0); c.tm_c.push_back(c.tm_first - c.tm_tuned);
        c.tm_tuned = 0;
        if (c.tm_a.size() >= 60) {
            auto med = [](std::vector<double>& v) { std::nth_element(v.begin(), v.begin() + v.size() / 2, v.end()); return 1e3 * v[v.size() / 2]; };
            log("[looktm] lane %d module looks (median ms of %zu): hold -> look start %.1f, look start -> tune returned %.1f, tune -> first entry %.1f",
                lane, c.tm_a.size(), med(c.tm_a), med(c.tm_b), med(c.tm_c));
            c.tm_a.clear(); c.tm_b.clear(); c.tm_c.clear();
        }
    }
    c.tm_m0 = steady_s();
    c.tm_hold_of = c.tm_hold;
    // AGC (2026-12-21): a gain / RFFE step on a band the lane stays on (no retune) is settled like a retune: the look ends
    // before the step, and the first samples after it are skipped (SCHEDULER_INTEGRATION.md 3.3: capture after the gains settled)
    if (agc_ && agc_->active() && !agc_->show_only() && c.agc_sent_tag && agcw::lo_half(c.agc_sent_cf) == agcw::lo_half(lk.cf_hz))
        agc_->wait_decision(agcw::MON, uint8_t(lane), lk.cf_hz, c.agc_sent_tag, AGC_WAIT_MS);   // the same LO again at once
    c.agc_sent_tag = 0;
    const GainStep gs = gain_wanted(c, lk);
    // only steps to or from an AGC decision; without the AGC a gain step is not settled, exactly as before (operator GAIN)
    const bool settle = retune || ((gs.agc || c.agc_gain) && gain_changes(c, gs));
    if (settle) end_look(c);                                // before the first command to the radio (gain, bandwidth, tune)
    apply_gain(c, gs, lk);
    double bw;
    {   // every control command goes through the one radio lock (see radio_mu_ in scheduler.hpp)
        std::lock_guard<std::mutex> g(radio_mu_);
        bw = radio_.set_bandwidth(lane, lk.bw_hz);
    }
    if (!c.bw_warned && std::fabs(bw - lk.bw_hz) > 1.0) {
        c.bw_warned = true;
        log("[bw] lane %d: %.0f Hz asked, the radio runs %.0f Hz (one shared stream rate)", lane, lk.bw_hz, bw);
    }
    if (retune) {
        std::lock_guard<std::mutex> g(radio_mu_);
        radio_.tune(lane, lk.cf_hz);
    }
    if (c.driven && retune && c.tm_hold_of > 0) { c.tm_tuned = steady_s(); c.tm_first = 0; c.tm_pending = true; }
    const bool wide = c.wide_ok && lk.rate_hz > c.rate_out + 1.0;      // the ADS-B look: full 2 MS/s
    uint64_t key = begin_look(c, lk.cf_hz, settle, wide);
    if (settle && !sleep_look_ms(SWITCH_MS, &c.disabled, &c.retarget)) return;
    if (!sleep_look_ms(lk.dwell_ms, &c.disabled, &c.retarget, &c.last_tick, &c.last_rx, lane)) return;      // stopped, or paused for DF: this look is dropped

    // verdict of THIS look = the FPGA's: ACTIVE when it sent non-zero samples of the lane's channel 0 (its last samples may still
    // be in flight: wait up to 40 ms). No floor, no narrowband search, no spectrum in the core any more.
    bool got = false;
    uint64_t n_nz = 0;
    double pw = 0;
    const bool flowing = steady_s() - c.last_rx < 0.1;        // a lane the FPGA has closed sends nothing: do not wait 40 ms for it
    auto poll = [&](int ms) {
        for (int i = 0; i < ms && run_; i++) {
            {
                std::lock_guard<std::mutex> g(c.st_mu);
                if (c.st_key == key) { got = true; n_nz = c.st_nz; pw = c.st_pow; }
            }
            if (got && n_nz) break;
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
        }
    };
    poll(flowing ? 40 : 2);
    // look info (2026-12-03, HemP): the radio's own numbers for this look -- dBFS of every channel of the lane the FPGA opened and
    // the settle times of the retune (V6Radio: rx_channelize_v6 --mainapp). One short control transaction per look. When the
    // radio saw channel 0 samples in this RETUNED look (its count runs from the retune) and the core has none yet, a burst at the
    // end of the dwell is still on its way (host flush ~10 ms + V6Radio's partial-chunk wait 10 ms): wait up to 30 ms more.
    bool other_open = false, ch0_open = false;
    std::string info;
    {
        std::lock_guard<std::mutex> g(radio_mu_);
        info = radio_.look_info(lane, retune, &other_open, &ch0_open);
    }
    if (!n_nz && ch0_open && retune) poll(30);
    const bool active = n_nz > 0, power_on = active, nb_on = false;
    const double db = active ? 10.0 * std::log10(std::max(pw / (double)n_nz, 1e-30)) : NAN;   // mean power of what was sent (dBFS)
    const double fl = NAN;
    if (!active && other_open)                            // channel 0 (what the modules get) stayed closed, another channel opened
        log("[OPEN]   lane %d %-18s %.4f MHz  no ch0 samples at the core; %s", lane, lk.name.c_str(), lk.cf_hz / 1e6, info.c_str());
    if (active) {
        if (info.empty())
            log("[ACTIVE] lane %d %-18s %.4f MHz  %6.1f dBFS  (FPGA detector, %llu samples)", lane, lk.name.c_str(),
                lk.cf_hz / 1e6, db, (unsigned long long)n_nz);
        else log("[ACTIVE] lane %d %-18s %.4f MHz  %s, core got %llu", lane, lk.name.c_str(), lk.cf_hz / 1e6, info.c_str(), (unsigned long long)n_nz);
        if (logf_) {
            char ts[32];
            time_t t = time(nullptr);
            struct tm tmv;
            localtime_r(&t, &tmv);                       // localtime() is not thread-safe: four scan threads log
            strftime(ts, sizeof ts, "%Y-%m-%dT%H:%M:%S", &tmv);
            std::lock_guard<std::mutex> g(logmu_);
            fprintf(logf_, "%s,%d,%s,%s,%.4f,%.1f,\n", ts, lane, lane_port(lane), lk.name.c_str(), lk.cf_hz / 1e6, db);
            fflush(logf_);
        }
    }
    if (c.lo_t < steady_s() - 2.0) {
        std::lock_guard<std::mutex> g(radio_mu_);      // a sensor read is a control transaction too
        c.lo_v = radio_.lo_locked(lane);
        c.lo_t = steady_s();
    }

    std::vector<float> spec;
    {
        std::vector<cf32> tail;
        {
            std::lock_guard<std::mutex> g(c.st_mu);
            if (c.st_key == key) tail = c.specbuf;
        }
        spec = look_spectrum(tail);                         // empty (null) when fewer than 256 samples arrived in this look
    }
    // AGC (2026-12-21): this look's IQ + the gains it ran at -> the AGC; its decision is used at the lane's next look on this LO.
    // A look without IQ (the FPGA sent nothing) is sent only while there is no decision for this LO yet: the AGC answers the lookup.
    if (agc_ && agc_->active()) {
        std::vector<cf32> iq;
        {
            std::lock_guard<std::mutex> g(c.st_mu);
            if (c.st_key == key) iq = c.agc_iq;
        }
        // the AGC guide (3.3, 5): a level counts only with the gains it was taken at. A look that ran neither at an AGC
        // decision nor with known RFFE words (a radio with RFFE control) is no measurement: at most a lookup request.
        if (!(gs.agc || c.rffe_set || c.rffe_none)) iq.clear();
        if (!iq.empty() || !agc_->has_decision(agcw::MON, uint8_t(lane), lk.cf_hz)) {
            // AGC SHOW: the RFFE words were not applied (no RFFE fitted): the AGC is told the RFFE adds 0 dB, so its P is the real level
            agc_->send_mon(lane, lk.cf_hz, uint32_t(key), iq, c.cur_gain,
                           gs.show ? 0.0 : c.rffe_set ? 22.0 * __builtin_popcount(c.rffe_lna & 0xF) - 0.5 * c.rffe_dca : NAN);
            c.agc_sent_cf = lk.cf_hz;
            c.agc_sent_tag = uint32_t(key);
        }
    }
    {
        std::lock_guard<std::mutex> g(c.agc_mu);
        c.agc_action = gs.agc ? gs.d.action : "";
    }
    std::ostringstream o;
    o << "{\"type\":\"look\",\"lane\":" << lane << ",\"band\":" << jstr(lk.name) << ",\"cf\":" << jnum(lk.cf_hz)
      << ",\"idx\":" << idx << ",\"frame\":" << frame_no << ",\"peak\":" << jnum(db, "%.1f")
      << ",\"floor\":" << jnum(fl, "%.1f") << ",\"active\":" << jbool(active) << ",\"power_on\":" << jbool(power_on)
      << ",\"nb_active\":" << jbool(nb_on) << ",\"nb_db\":null,\"nb_mhz\":null,\"nb_dbfs\":null,\"nb_bw_khz\":null"
      << ",\"gain\":" << jnum(c.cur_gain, "%.1f") << ",\"dwell\":" << jnum(lk.dwell_ms)
      << ",\"lo_locked\":" << (c.lo_v < 0 ? "null" : jbool(c.lo_v == 1)) << ",\"time\":" << jnum(epoch_s(), "%.3f")
      << ",\"span_hz\":" << jnum(wide ? c.rate_in.load() : c.rate_out.load()) << ",\"agc\":";
    if (!gs.agc) o << "null";   // AGC (2026-12-21): the decision this look ran at
    else   // 2026-12-22: + the words and the three packets as the AGC sent them; rffe_set = the radio took the LNA / DCA words,
           // rffe_none = the radio has no RFFE control (V6Radio: the FPGA register path is not built), so they were NOT written
        o << "{" << gs.d.json_fields() << ",\"rffe_set\":" << jbool(c.rffe_set) << ",\"rffe_none\":" << jbool(c.rffe_none)
          << ",\"show_only\":" << jbool(gs.show) << "}";   // show_only (2026-12-22): calculated only, gain = plan, words not applied
    o << ",\"spec\":";
    if (spec.empty()) o << "null";
    else {
        o << "[";
        for (size_t i = 0; i < spec.size(); i++) o << (i ? "," : "") << jnum(spec[i], "%.1f");
        o << "]";
    }
    o << "}";
    if (feed_) feed_->broadcast(o.str());
}

bool MonScheduler::find_in(LaneState& c, const std::string& name, Look* out) {
    for (const Look& l : c.bands)
        if (l.name == name) { *out = l; return true; }
    return false;
}

void MonScheduler::on_hold(int lane, const std::string& module, double cf_hz, uint32_t ms) {
    LaneState& c = *lanes_[lane];
    c.hold_requests++;
    if (c.disabled) {
        c.hold_refused++;
        log("[hold] lane %d: '%s' asked for %.4f MHz / %u ms: the lane is DISABLED - refused", lane, module.c_str(), cf_hz / 1e6, ms);
        return;
    }
    if (c.driven) {                                        // the module's own schedule: any frequency the radio can tune
        if (!(cf_hz >= 10e6 && cf_hz <= 6e9) || !(ms > 0)) {
            c.hold_refused++;
            log("[hold] lane %d: '%s' asked for %.4f MHz / %u ms: outside 10 MHz - 6 GHz (TwinRX) - refused", lane, module.c_str(), cf_hz / 1e6, ms);
            return;
        }
        std::lock_guard<std::mutex> g(c.hold_mu);
        const double now = steady_s();
        if (std::fabs(c.hold_cf - cf_hz) > 1.0 || now >= c.hold_until) { c.retarget = true; c.tm_hold = now; }
        char nm[64];
        std::snprintf(nm, sizeof nm, "module %.4f MHz", cf_hz / 1e6);
        c.hold_cf = cf_hz;
        c.hold_band = nm;
        c.hold_owner = module;
        c.hold_until = now + std::min<double>(ms, 60000.0) / 1000.0;
        c.last_req = now;
        c.parked_rel = false;
        return;
    }
    const Look* best = nullptr;
    for (const Look& l : c.bands)
        if (std::fabs(l.cf_hz - cf_hz) <= 50e3 && (!best || std::fabs(l.cf_hz - cf_hz) < std::fabs(best->cf_hz - cf_hz))) best = &l;
    if (!best || !(ms > 0)) {
        c.hold_refused++;
        log("[hold] lane %d: '%s' asked for %.4f MHz / %u ms: no band of this lane there - refused", lane, module.c_str(), cf_hz / 1e6, ms);
        return;
    }
    std::lock_guard<std::mutex> g(c.hold_mu);
    c.hold_band = best->name;
    c.hold_owner = module;
    c.hold_until = steady_s() + std::min<double>(ms, 60000.0) / 1000.0;
}

void MonScheduler::on_release(int lane, const std::string& module) {
    LaneState& c = *lanes_[lane];
    std::lock_guard<std::mutex> g(c.hold_mu);
    if (c.hold_owner == module) {                          // only the module that holds the band can release it
        c.hold_until = 0;
        // 2026-12-17 (drone stale data): a module-driven lane kept running its module's last frequency for module_idle_s after the
        // module had what it wanted, so the module's next visit first had to read and throw away that band's entries. A release
        // from the owner now ends the look at once and parks the lane until that module's next hold (a module that never
        // releases keeps the old behaviour).
        if (c.driven) { c.parked_rel = true; c.retarget = true; }
    }
}

std::string MonScheduler::hold_of(LaneState& c) {
    std::lock_guard<std::mutex> g(c.hold_mu);
    return steady_s() < c.hold_until ? c.hold_band : std::string();
}

// The look a module-driven lane runs now: the frequency its module asked for last, while that request is recent (module_idle_s).
// Gain / bandwidth / rate come from the lane's plan band nearest in frequency (the per-band gains are measured settings).
bool MonScheduler::module_look(LaneState& c, Look* out, std::string* owner) {
    double cf;
    {
        std::lock_guard<std::mutex> g(c.hold_mu);
        if (!(steady_s() < c.last_req + cfg_.module_idle_s) || !(c.hold_cf > 0)) return false;
        cf = c.hold_cf;
        *out = Look();
        out->name = c.hold_band;
        *owner = c.hold_owner;
    }
    const Look* near = nullptr;
    for (const Look& l : c.bands)
        if (!near || std::fabs(l.cf_hz - cf) < std::fabs(near->cf_hz - cf)) near = &l;
    if (!near) return false;
    const std::string name = out->name;
    *out = *near;
    out->name = name;
    out->cf_hz = cf;
    out->dwell_ms = MAX_ENTRY_S * 1000.0;               // one buffer entry per look: the module gets its IQ in 250 ms pieces, no retune between
    return true;
}

std::string MonScheduler::pin_of(LaneState& c) {
    std::lock_guard<std::mutex> g(c.pin_mu);
    return c.pin;
}

void MonScheduler::scan_lane(int lane) {
    LaneState& c = *lanes_[lane];
    size_t idx = 0;
    int frame_no = 0;
    std::string held, held_why;                             // band this lane is locked on ("" = MON plan) and why
    bool rel_parked = false;                                // 2026-12-17: parked after a module release (look closed once)
    while (run_) {
        if (paused_) {                                      // DF has the radio: close the look, wait, then retune
            end_look(c);
            park(&c);
            continue;
        }
        if (c.disabled) {                                   // switched off in the UI: close the look, no radio command, stay alive for the watchdog
            end_look(c);
            held.clear();
            c.following = false;
            c.last_tick = steady_s();
            sleep_ms(100.0);
            continue;
        }
        std::string pin = pin_of(c), why = "by the UI";
        if (pin.empty() && c.driven) {                      // module-driven: the module's schedule, no core plan while it asks
            bool pk;
            {   std::lock_guard<std::mutex> g(c.hold_mu); pk = c.parked_rel && steady_s() < c.last_req + cfg_.module_idle_s; }
            if (pk) {                                       // released by its module: no look, no entry until its next hold
                if (!rel_parked) { end_look(c); rel_parked = true; c.rel_parks++; }
                c.last_tick = steady_s();
                if (!sleep_ms(2.0)) break;
                continue;
            }
            rel_parked = false;
            Look m;
            std::string owner;
            if (module_look(c, &m, &owner)) {
                if (!c.following.exchange(true))
                    log("[module] lane %d follows the schedule of '%s' (the core plan is not run on this lane)", lane, owner.c_str());
                c.retarget = false;
                const bool first = held != m.name;
                held = m.name;
                measure(lane, m, 0, frame_no, first || take_force_retune(lane));
                continue;
            }
            if (c.following.exchange(false)) {
                log("[module] lane %d: no request from the module for %.0f s -> back to the core plan", lane, cfg_.module_idle_s);
                held.clear();
                idx = 0;
            }
        }
        if (pin.empty() && !c.driven) { pin = hold_of(c); why = "by a module"; }   // the dashboard's lock has priority over a module's hold request
        Look b;
        if (!pin.empty() && find_in(c, pin, &b)) {
            bool first = held != pin;
            if (first) {
                std::string who;
                if (why == "by a module") { std::lock_guard<std::mutex> g(c.hold_mu); who = " '" + c.hold_owner + "'"; }
                log("[pin] lane %d LOCKED on '%s' (%.4f MHz) %s%s", lane, b.name.c_str(), b.cf_hz / 1e6, why.c_str(), who.c_str());
                held = pin;
                held_why = why;
            }
            measure(lane, b, 0, frame_no, first || take_force_retune(lane));   // no retune on the band it already holds (except after DF)
            continue;
        }
        if (!held.empty()) {
            log("[pin] lane %d back to the MON plan", lane);
            held.clear();
            idx = 0;
        }
        take_force_retune(lane);                              // the plan path always retunes
        measure(lane, c.frame[idx], (int)idx, frame_no, true);
        if (++idx >= c.frame.size()) { idx = 0; frame_no++; }
    }
}

// ---------------------------------------------------------------- dashboard
std::vector<std::string> MonScheduler::hello_lines() const {
    std::vector<std::string> v;
    std::ostringstream h;
    h << "{\"type\":\"hello\",\"ver\":" << PROTO_VERSION << ",\"nlanes\":" << NLANES << ",\"samp_rate\":" << jnum(radio_.rate(0))
      << ",\"switch_ms\":" << jnum(SWITCH_MS) << "}";
    v.push_back(h.str());
    for (auto& c : lanes_) {
        std::ostringstream o;
        o << "{\"type\":\"plan\",\"lane\":" << c->lane << ",\"name\":" << jstr(lane_name(c->lane)) << ",\"port\":"
          << jstr(lane_port(c->lane)) << ",\"gain_min\":" << jnum(c->glo) << ",\"gain_max\":" << jnum(c->ghi) << ",\"frame_looks\":" << c->frame.size() << ",\"frame_ms\":" << jnum(frame_ms(c->frame))
          << ",\"bands\":[";
        for (size_t i = 0; i < c->bands.size(); i++) {
            const Look& l = c->bands[i];
            o << (i ? "," : "") << "{\"name\":" << jstr(l.name) << ",\"cf\":" << jnum(l.cf_hz) << ",\"dwell\":"
              << jnum(l.dwell_ms) << ",\"bw\":" << jnum(l.bw_hz) << ",\"gain\":" << jnum(l.gain_db) << ",\"rate\":" << jnum(l.rate_hz) << "}";
        }
        o << "]}";
        v.push_back(o.str());
    }
    return v;
}

void MonScheduler::stat_loop() {
    while (run_) {
        if (!sleep_ms(1000.0)) break;
        for (auto& c : lanes_) {
            std::ostringstream o;
            o << "{\"type\":\"modules\",\"lane\":" << c->lane << ",\"clients\":[";
            auto cl = c->mods->clients();
            for (size_t i = 0; i < cl.size(); i++)
                o << (i ? "," : "") << "{\"name\":" << jstr(cl[i].name) << ",\"sent\":" << cl[i].sent << ",\"drops\":"
                  << cl[i].drops << ",\"stale\":" << cl[i].stale << "}";
            o << "]}";
            feed_->broadcast(o.str());
        }
        std::ostringstream s;
        double up = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0_).count();
        s << "{\"type\":\"status\",\"uptime\":" << jnum(up, "%.1f") << ",\"overflows\":" << overflows_ << ",\"gain\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jnum(lanes_[i]->gain_now, "%.1f");
        s << "],\"module_driven\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jbool(lanes_[i]->driven);
        s << "],\"following_module\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jbool(lanes_[i]->following);
        s << "],\"disabled\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jbool(lanes_[i]->disabled);
        s << "],\"off\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jbool(lanes_[i]->off);
        s << "],\"pin\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jstr(pin_of(*lanes_[i]));
        s << "],\"hold\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jstr(hold_of(*lanes_[i]));
        s << "],\"plan_gain\":[";
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jnum(lanes_[i]->plan_gain, "%.1f");
        s << "],\"module_cycles\":[";                    // DF plan 2026-12-21: 'C' bytes per lane (lane 0 = drone cycles, df_gate's switch)
        for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << (unsigned long long)lanes_[i]->module_cycles;
        s << "],\"df_active\":" << jbool(paused_ && !reanchoring_);
        s << ",\"thr_db\":" << jnum(thr_db_, "%.1f") << ",\"antennas\":";   // MAIN_APP_V6: FPGA detector threshold, antenna switch
        { std::lock_guard<std::mutex> g(ant_mu_); s << jstr(antennas_); }
        if (paused_ && df_cf_ > 0)   // all 4 lanes on this CF (shared LO, DDC 0 Hz) while DF has the radio
            s << ",\"df_cf\":" << jnum(df_cf_, "%.1f") << ",\"df_rate\":" << jnum(df_rate_, "%.1f");
        s << ",\"agc\":";            // AGC (2026-12-21): the AGC link and the decision each lane's last look ran at ("" = none)
        if (!agc_) s << "null";
        else {
            s << "{" << agc_->status_fields() << ",\"lane_action\":[";
            for (int i = 0; i < NLANES; i++) {
                std::lock_guard<std::mutex> g(lanes_[i]->agc_mu);
                s << (i ? "," : "") << jstr(lanes_[i]->agc_action);
            }
            s << "],\"rffe_set\":[";
            for (int i = 0; i < NLANES; i++) s << (i ? "," : "") << jbool(lanes_[i]->rffe_set);
            s << "]}";
        }
        s << ",\"df_agc\":";         // 2026-12-22: the AGC words the DF lanes run at (DfLink; the last DF after it ends), null = none
        {
            std::lock_guard<std::mutex> g(df_agc_mu_);
            s << (df_agc_.empty() ? std::string("null") : df_agc_);
        }
        s << "}";
        feed_->broadcast(s.str());
    }
}

void MonScheduler::handle_control(const std::string& line) {
    {   // MAIN_APP_V6: radio-wide commands, no lane number: THR <dB> (FPGA detector threshold), ANT <1..7 list | all | none>
        std::istringstream in0(line);
        std::string c0, rest0;
        in0 >> c0;
        std::getline(in0, rest0);
        const size_t a0 = rest0.find_first_not_of(' ');
        rest0 = a0 == std::string::npos ? "" : rest0.substr(a0);
        if (c0 == "THR") {
            char* e = nullptr;
            const double db = strtod(rest0.c_str(), &e);
            if (rest0.empty() || *e || !(db >= 6.0 && db <= 24.0)) { log("[ctl] THR needs 6..24 dB (the FPGA detector clamps below 6): '%s'", line.c_str()); return; }
            std::string r;
            { std::lock_guard<std::mutex> g(radio_mu_); r = radio_.set_threshold(db); }
            if (r.compare(0, 2, "OK") == 0) thr_db_ = db;
            log("[ctl] detector threshold %.1f dB: %s", db, r.empty() ? "not supported by this radio" : r.c_str());
            return;
        }
        if (c0 == "BW") {                               // 2026-12-15: BW <lane> <Hz> = live lane bandwidth (no restart)
            std::istringstream ib(rest0);
            int bl = -1; double bw = 0;
            if (!(ib >> bl >> bw) || bl < 0 || bl >= NLANES) { log("[ctl] BW needs <lane 0..3> <Hz>: '%s'", line.c_str()); return; }
            std::string r;
            { std::lock_guard<std::mutex> g(radio_mu_); r = radio_.set_lane_bw(bl, bw); }
            log("[ctl] lane %d live BW %.3f MS/s: %s", bl, bw / 1e6, r.empty() ? "not supported by this radio" : r.c_str());
            return;
        }
        if (c0 == "AGC") {                              // 2026-12-21: AGC ON | SHOW | OFF | RESET [lane 0..3 | DF]
            if (!agc_) { log("[ctl] AGC: the core runs without an AGC port (--agc-port 0)"); return; }
            if (rest0 == "ON" || rest0 == "SHOW") {    // ON = decisions applied, SHOW = calculated + shown only (2026-12-22)
                const bool show = rest0 == "SHOW";
                if (show != agc_->show_only()) {        // other inputs (RFFE 0 dB vs its own words): the AGC starts again from its lookup
                    agc_->set_show(show);
                    agc_->reset(agcw::MON, agcw::LANE_ALL);
                    agc_->reset(agcw::DF, agcw::LANE_ALL);
                }
                agc_->set_on(true);
            }
            else if (rest0 == "OFF") agc_->set_on(false);
            else if (rest0 == "RESET") { agc_->reset(agcw::MON, agcw::LANE_ALL); agc_->reset(agcw::DF, agcw::LANE_ALL); }
            else if (rest0 == "RESET DF") agc_->reset(agcw::DF, agcw::LANE_ALL);
            else if (rest0.size() == 7 && rest0.compare(0, 6, "RESET ") == 0 && rest0[6] >= '0' && rest0[6] <= '3')
                agc_->reset(agcw::MON, uint8_t(rest0[6] - '0'));
            else { log("[ctl] AGC needs ON, SHOW, OFF, RESET, RESET <lane 0..3> or RESET DF: '%s'", line.c_str()); return; }
            for (auto& lp : lanes_) lp->agc_seen_clear = true;   // the change log starts again (the scan thread clears its map)
            return;
        }
        if (c0 == "ANT") {
            if (rest0.empty()) { log("[ctl] ANT needs antennas (1..7 list, all or none)"); return; }
            std::string r;
            { std::lock_guard<std::mutex> g(radio_mu_); r = radio_.set_antennas(rest0); }
            if (r.compare(0, 2, "OK") == 0) { std::lock_guard<std::mutex> g(ant_mu_); antennas_ = rest0; }
            log("[ctl] antennas %s: %s", rest0.c_str(), r.empty() ? "not supported by this radio" : r.c_str());
            if (r.compare(0, 2, "OK") == 0 && agc_ && (agc_->connected() || agc_->holds(agcw::MON))) {   // AGC guide rule 5: the antennas changed, the levels learnt do not hold
                log("[agc] antennas changed: the monitoring AGC starts again from its lookup (AGC guide rule 5)");
                agc_->reset(agcw::MON, agcw::LANE_ALL);
                for (auto& lp : lanes_) lp->agc_seen_clear = true;
            }
            return;
        }
    }
    std::istringstream in(line);
    std::string cmd;
    int lane = 0;
    in >> cmd >> lane;
    if (!in || lane < 0 || lane >= NLANES) { log("[ctl] ignored: '%s'", line.c_str()); return; }
    LaneState& c = *lanes_[lane];
    std::string rest;
    std::getline(in, rest);
    size_t a = rest.find_first_not_of(' ');
    rest = a == std::string::npos ? "" : rest.substr(a);
    if (cmd == "GAIN") {
        if (rest == "AUTO") { c.gain_override = NAN; log("[ctl] lane %d gain -> plan (%.0f dB)", lane, c.plan_gain); return; }
        char* e = nullptr;
        double v = strtod(rest.c_str(), &e);
        if (rest.empty() || *e) { log("[ctl] ignored: '%s'", line.c_str()); return; }
        c.gain_override = v;
        log("[ctl] lane %d gain override %.1f dB", lane, v);
    } else if (cmd == "PIN") {
        Look b;
        if (!find_in(c, rest, &b)) { log("[ctl] lane %d: band '%s' not found", lane, rest.c_str()); return; }
        std::lock_guard<std::mutex> g(c.pin_mu);
        c.pin = rest;
    } else if (cmd == "UNPIN") {
        std::lock_guard<std::mutex> g(c.pin_mu);
        c.pin.clear();
    } else if (cmd == "DISABLE") {
        if (!c.disabled.exchange(true)) log("[ctl] lane %d DISABLED: not scanned (the other lanes keep scanning)", lane);
    } else if (cmd == "ENABLE" && c.off) {
        log("[ctl] lane %d is OFF (no radio stream): ENABLE refused - switch it on in the lane settings and restart the core", lane);
    } else if (cmd == "ENABLE") {
        if (c.disabled.exchange(false)) {
            force_retune_[lane] = true;
            log("[ctl] lane %d ENABLED: scanning again", lane);
        }
    } else {
        log("[ctl] ignored: '%s'", line.c_str());
    }
}

}  // namespace mon
