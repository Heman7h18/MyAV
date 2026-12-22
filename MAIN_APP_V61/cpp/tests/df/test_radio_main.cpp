// mon_scheduler_testradio - TEST ONLY. mon_scheduler's own code (run_app) on a TEST RADIO instead of the X310, so the DF
// integration (monitoring pause / DF mode / resume, DF scheduler inside, AoA bridge, results) can be tested without hardware.
// Nothing from this program is a measurement.
//
//   mon_scheduler_testradio [--test-source AZ,EL[,POWER_DB]]... [--test-df-fail-capture N] [--test-phase-offsets D0,D1,D2,D3]
//                           [--test-gap-every S] <mon_scheduler options>
// Radio time: each stream's own sample clock (samples delivered / rate, from a base that keeps running across stop/start like the
// X310's time). --test-gap-every S: every S s of stream time each stream loses 1000 samples and reports an overflow with no samples,
// as UHD does (for the timed-entry test).
// --test-phase-offsets: SIMULATED receive-path phases (deg) added to DF lane k, like the TwinRX after a power-up (for the
// over-the-air calibration test; default none).
//
// Monitoring mode: noise on every lane (streams: lanes 2+3, lane 1, lane 0), paced in real time.
// DF mode: SIMULATED IQ of sources at the given angles, made with the AoA team's steering model (df_core geometry.cpp):
//   a_k = exp(j 2 pi f r / c sin(el) cos(az - 90 k)), r = 1.85 cm, antenna k on lane k, plus noise (20 dB SNR).
// It is strict about ORDER and prints "test radio: ERROR ..." (and refuses) when the core:
//   * calls a DF method while the monitoring streams run, or df_tune/df_capture outside DF mode
//   * tunes / sets a gain for monitoring while in DF mode, or starts the streams before df_exit
// Every radio event is printed as "test radio: ..." so the tests can check the sequence.
// AGC (2026-12-21): set_rffe() is supported (printed); --test-agc-level P_DBM,COMP_DB makes the monitoring noise follow the gains
// as the AGC's model of the hardware does (agc_scheduler_demo): ADC dBm = P - 3 (RFFE loss) + RFFE gain + (2945 setting - COMP),
// RFFE gain = 22 dB x LNAs on - DCA (0 before any set_rffe). The lane then carries a complex tone (as agc_scheduler_demo's
// FakeHardware) at dBFS = ADC dBm - 10 by the AGC's formula 10 log10(mean(I^2+Q^2) / 2^31): a tone has an exact level (noise
// read over 347 samples moves it by +-0.3 dB, a DCA step). --test-agc-level P_DBM,COMP_DB,O0:O1:O2:O3 adds O dB to lane L's
// level. In DF the simulated sources are scaled per lane to that level (phases kept): df_tune sets the gain of all four lanes,
// df_set_gain (supported, printed) one lane's.
// --test-no-rffe (2026-12-22): set_rffe() is NOT supported (returns "", as V6Radio on the real 2945 today: the FPGA register path for
// the LNA / DCA words is not built), so the core runs the hardware's path: the words are shown, not written.
#include <atomic>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <random>
#include <string>
#include <thread>
#include <vector>

#include "app.hpp"

namespace {

using clk = std::chrono::steady_clock;
using cf = std::complex<float>;

struct Source {
    double az, el, p_db;
};

class TestRadio : public mon::Radio {
public:
    TestRadio(std::vector<Source> src, int fail_capture, const double* offs_deg = nullptr, double gap_every_s = 0, const bool* off = nullptr,
              const double* agc_level = nullptr)
        : src_(std::move(src)), fail_capture_(fail_capture), t0_(clk::now()), gap_every_(gap_every_s) {
        if (agc_level) { agc_p_dbm_ = agc_level[0]; agc_comp_ = agc_level[1]; agc_model_ = true; for (int l = 0; l < 4; l++) agc_off_[l] = agc_level[2 + l]; }
        for (const std::vector<int>& grp : std::vector<std::vector<int>>{{2, 3}, {1}, {0}}) {
            std::vector<int> keep;
            for (int lane : grp) if (!off || !off[lane]) keep.push_back(lane);
            if (!keep.empty()) groups_.push_back(keep);
        }
        for (int a = 0; a < 4; a++) off_rad_[a] = offs_deg ? offs_deg[a] * M_PI / 180.0 : 0.0;
    }

    double rate(int lane) const override { return lane == 1 ? 2e6 : 1e6; }
    // streams of this test radio: lanes 2+3, lane 1, lane 0; an --off lane is left out of its stream (2026-12-01)
    int groups() const override { return (int)groups_.size(); }
    std::vector<int> group_lanes(int g) const override { return groups_[g]; }
    void start() override {
        std::lock_guard<std::mutex> g(mu_);
        if (in_df_) error("start() while in DF mode (df_exit missing)");
        say("start (monitoring streams on)");
        for (int k = 0; k < 3; k++) n_[k] = 0;
        ts_ = clk::now();
        for (int k = 0; k < 3; k++) {             // the radio clock keeps running while the streams are off
            base_ns_[k] = std::chrono::duration_cast<std::chrono::nanoseconds>(ts_ - t0_).count();
            next_gap_[k] = gap_every_;
        }
        on_ = true;
    }
    void stop() override {
        std::lock_guard<std::mutex> g(mu_);
        say("stop (monitoring streams off)");
        on_ = false;
    }
    void tune(int lane, double cf_hz) override {
        std::lock_guard<std::mutex> g(mu_);
        if (in_df_) error("monitoring tune(lane " + std::to_string(lane) + ") while in DF mode");
        mon_tunes_++;
        (void)cf_hz;
    }
    double set_gain(int lane, double db) override {
        std::lock_guard<std::mutex> g(mu_);
        if (in_df_) error("monitoring set_gain(lane " + std::to_string(lane) + ") while in DF mode");
        gain_[lane] = db;
        if (agc_model_) { char b[64]; std::snprintf(b, sizeof b, "set_gain lane %d %.1f dB", lane, db); say(b); }
        return db;
    }
    std::string set_rffe(int lane, uint8_t lna, uint8_t dca) override {
        if (no_rffe_) return "";                      // --test-no-rffe: no RFFE control, as V6Radio today
        std::lock_guard<std::mutex> g(mu_);
        if (lane < 0 || lane > 3 || dca > 63) error("set_rffe: bad lane / DCA code");
        rffe_g_[lane] = 22.0 * __builtin_popcount(lna & 0xF) - 0.5 * dca;
        char b[96];
        std::snprintf(b, sizeof b, "rffe lane %d lna %d%d%d%d dca %u (%.1f dB) -> RFFE gain %.1f dB%s", lane, lna >> 3 & 1, lna >> 2 & 1,
                      lna >> 1 & 1, lna & 1, dca, 0.5 * dca, rffe_g_[lane], in_df_ ? " (DF)" : "");
        say(b);
        return "OK";
    }
    void gain_range(int, double* lo, double* hi) override { *lo = 0; *hi = 60; }
    double set_bandwidth(int lane, double) override { return rate(lane); }
    int lo_locked(int) override { return 1; }
    long recv(int g, mon::cf32* const* bufs, size_t n, bool* overflow, int64_t* t0_ns) override {
        *t0_ns = mon::TIME_UNKNOWN;
        {
            std::lock_guard<std::mutex> lk(mu_);
            if (in_df_) error("monitoring recv() while in DF mode");
        }
        if (!on_) { std::this_thread::sleep_for(std::chrono::milliseconds(20)); return 0; }
        const auto lane_ids = group_lanes(g);
        const double r = rate(lane_ids[0]);
        if (gap_every_ > 0 && n_[g] / r >= next_gap_[g]) {   // test: 1000 samples lost, the overflow reported with no samples (as UHD)
            next_gap_[g] += gap_every_;
            n_[g] += 1000;
            *overflow = true;
            return 0;
        }
        auto due = ts_ + std::chrono::duration<double>((n_[g] + n) / r);   // real-time pacing
        std::this_thread::sleep_until(due);
        if (!on_) return 0;
        std::normal_distribution<float> nd(0.f, 0.003f);
        for (size_t i = 0; i < lane_ids.size(); i++) {
            if (agc_model_) {   // AGC test: a tone at the level the gains give (|x|^2 = 2 x 10^(dBFS / 10), 1.0 = full scale)
                double adc;
                {
                    std::lock_guard<std::mutex> lk(mu_);
                    const int l = lane_ids[i];
                    adc = agc_level_adc(l);
                }
                const double amp = std::sqrt(2.0) * std::pow(10.0, (adc - 10.0) / 20.0);
                for (size_t s = 0; s < n; s++)
                    bufs[i][s] = cf(std::polar(amp, 2 * M_PI * 0.0195 * double(n_[g] + s)));
                continue;
            }
            for (size_t s = 0; s < n; s++) bufs[i][s] = cf(nd(rng_[g]), nd(rng_[g]));
        }
        *t0_ns = base_ns_[g] + (int64_t)std::llround(n_[g] * 1e9 / r);     // the stream's sample clock
        n_[g] += n;
        return long(n);
    }

    bool df_supported() const override { return true; }
    void df_enter() override {
        std::lock_guard<std::mutex> g(mu_);
        if (on_) error("df_enter() while the monitoring streams run (pause/stop missing)");
        if (in_df_) error("df_enter() twice");
        for (int lane = 0; lane < 4; lane++) saved_gain_[lane] = gain_[lane];
        in_df_ = true;
        say("df_enter (shared LO, DDC 0 Hz)");
    }
    void df_tune(double cf_hz, double gain_db, double rate_hz) override {
        std::lock_guard<std::mutex> g(mu_);
        if (!in_df_) error("df_tune() outside DF mode");
        if (on_) error("df_tune() while streaming");
        df_cf_ = cf_hz;
        df_rate_ = rate_hz;
        for (int lane = 0; lane < 4; lane++) gain_[lane] = gain_db;   // one gain on all four lanes (df_exit restores monitoring's)
        char b[160];
        std::snprintf(b, sizeof b, "df_tune %.6f MHz gain %.1f dB rate %.6f MS/s", cf_hz / 1e6, gain_db, rate_hz / 1e6);
        say(b);
    }
    std::string set_antennas(const std::string& sel) override {   // the antenna switch (control line ANT): accepted, printed
        say("antennas " + sel);
        return "OK ant " + sel;
    }
    std::string df_set_gain(int lane, double db) override {
        std::lock_guard<std::mutex> g(mu_);
        if (!in_df_ || df_cf_ <= 0) error("df_set_gain() outside DF mode / before df_tune");
        if (on_) error("df_set_gain() while streaming");
        if (lane < 0 || lane > 3) error("df_set_gain: bad lane");
        gain_[lane] = db;
        char b[64];
        std::snprintf(b, sizeof b, "df_set_gain lane %d %.1f dB", lane, db);
        say(b);
        return "OK";
    }
    void df_capture(uint32_t n, DfCapture* out) override {
        std::lock_guard<std::mutex> g(mu_);
        if (!in_df_ || df_cf_ <= 0) error("df_capture() outside DF mode / before df_tune");
        if (on_) error("df_capture() while streaming");
        if (++captures_ == fail_capture_) { say("df_capture FAILS (requested by the test)"); throw std::runtime_error("test: capture failure requested"); }
        std::this_thread::sleep_for(std::chrono::duration<double>(n / df_rate_));   // as long as the samples take
        const double t0 = std::chrono::duration<double>(clk::now() - t0_).count() + 1.0;
        out->t0_s = t0;
        out->rate_hz = df_rate_;
        out->lane.assign(4, std::vector<mon::cf32>(n, mon::cf32(0, 0)));
        const double c = 299792458.0, r = 0.0185, k = 2 * M_PI * df_cf_ * r / c;
        for (size_t i = 0; i < src_.size(); i++) {
            const Source& s = src_[i];
            const double amp = std::pow(10.0, s.p_db / 20.0) * 0.1;
            const double w = 2 * M_PI * 100e3 * (1 + 0.37 * double(i)) / df_rate_;
            for (int a = 0; a < 4; a++) {
                const double ph = k * std::sin(s.el * M_PI / 180) * std::cos((s.az - 90.0 * a) * M_PI / 180);
                const std::complex<double> st = std::polar(1.0, ph);
                for (uint32_t m = 0; m < n; m++)
                    out->lane[a][m] += mon::cf32(st * std::polar(amp, w * (sample_ + m) + double(i)));
            }
        }
        sample_ += n;
        std::normal_distribution<double> nd(0.0, 0.1 * std::sqrt(std::pow(10.0, -20.0 / 10.0) / 2.0));   // 20 dB SNR
        for (int a = 0; a < 4; a++)
            for (uint32_t m = 0; m < n; m++) out->lane[a][m] += mon::cf32(float(nd(rng_[3])), float(nd(rng_[3])));
        if (agc_model_)                                               // AGC test: each lane at the level its gains give, phases kept
            for (int a = 0; a < 4; a++) {
                double p = 0;
                for (uint32_t m = 0; m < n; m++) p += std::norm(out->lane[a][m]);
                p /= std::max<uint32_t>(n, 1);
                const double want = 2.0 * std::pow(10.0, (agc_level_adc(a) - 10.0) / 10.0);
                const float k = p > 0 ? float(std::sqrt(want / p)) : 0.f;
                for (uint32_t m = 0; m < n; m++) out->lane[a][m] *= k;
            }
        for (int a = 0; a < 4; a++)                                   // simulated receive-path phases (--test-phase-offsets)
            if (off_rad_[a] != 0.0) {
                const mon::cf32 r(float(std::cos(off_rad_[a])), float(std::sin(off_rad_[a])));
                for (uint32_t m = 0; m < n; m++) out->lane[a][m] *= r;
            }
        char b[96];
        std::snprintf(b, sizeof b, "df_capture %u samples x 4 lanes (simulated sources: %zu)", n, src_.size());
        say(b);
    }
    void df_exit() override {
        std::lock_guard<std::mutex> g(mu_);
        if (!in_df_) error("df_exit() outside DF mode");
        if (on_) error("df_exit() while streaming");
        for (int lane = 0; lane < 4; lane++) gain_[lane] = saved_gain_[lane];
        in_df_ = false;
        df_cf_ = 0;
        say("df_exit (own LOs, monitoring rates and gains)");
    }

private:
    static void say(const std::string& s) {
        std::printf("test radio: %s\n", s.c_str());
        std::fflush(stdout);
    }
    static void error(const std::string& s) {
        say("ERROR " + s);
        throw std::runtime_error("test radio: " + s);
    }
    std::vector<Source> src_;
    int fail_capture_;
    int captures_ = 0;
    clk::time_point t0_, ts_;
    std::mutex mu_;
    std::atomic<bool> on_{false};
    bool in_df_ = false;
    double df_cf_ = 0, df_rate_ = 0;
    uint64_t sample_ = 0;
    std::vector<std::vector<int>> groups_;
    uint64_t n_[3] = {0, 0, 0};
    int64_t base_ns_[3] = {0, 0, 0};
    double gap_every_ = 0, next_gap_[3] = {0, 0, 0};
    double gain_[4] = {0, 0, 0, 0}, saved_gain_[4] = {0, 0, 0, 0};
    int mon_tunes_ = 0;
    double off_rad_[4] = {0, 0, 0, 0};
    double rffe_g_[4] = {0, 0, 0, 0};                 // AGC: RFFE gain per lane from set_rffe
    bool agc_model_ = false;
public:
    bool no_rffe_ = false;                            // --test-no-rffe: set_rffe() not supported (as V6Radio today)
private:
    double agc_p_dbm_ = -90, agc_comp_ = 0, agc_off_[4] = {0, 0, 0, 0};
    // ADC dBm of lane l by the AGC's model: P - 3 (RFFE loss) + RFFE gain + (2945 setting - comp); caller holds mu_
    double agc_level_adc(int l) const { return agc_p_dbm_ + agc_off_[l] - 3.0 + rffe_g_[l] + (gain_[l] - agc_comp_); }
    std::mt19937 rng_[4] = {std::mt19937(1), std::mt19937(2), std::mt19937(3), std::mt19937(4)};
};

}  // namespace

int main(int argc, char** argv) {
    std::vector<Source> src;
    int fail = 0;
    double gap_every = 0;
    double offs[4] = {0, 0, 0, 0};
    bool have_offs = false;
    double agc_level[6] = {0, 0, 0, 0, 0, 0};
    bool have_agc = false;
    bool no_rffe = false;
    std::vector<char*> rest{argv[0]};
    for (int i = 1; i < argc; i++) {
        if (!std::strcmp(argv[i], "--test-source") && i + 1 < argc) {
            Source s{0, 90, 0};
            if (std::sscanf(argv[++i], "%lf,%lf,%lf", &s.az, &s.el, &s.p_db) < 2) {
                std::fprintf(stderr, "--test-source AZ,EL[,POWER_DB]\n");
                return 2;
            }
            src.push_back(s);
        } else if (!std::strcmp(argv[i], "--test-phase-offsets") && i + 1 < argc) {
            if (std::sscanf(argv[++i], "%lf,%lf,%lf,%lf", &offs[0], &offs[1], &offs[2], &offs[3]) != 4) {
                std::fprintf(stderr, "--test-phase-offsets D0,D1,D2,D3 (degrees)\n");
                return 2;
            }
            have_offs = true;
        } else if (!std::strcmp(argv[i], "--test-agc-level") && i + 1 < argc) {
            const int got = std::sscanf(argv[++i], "%lf,%lf,%lf:%lf:%lf:%lf", &agc_level[0], &agc_level[1], &agc_level[2], &agc_level[3],
                                        &agc_level[4], &agc_level[5]);
            if (got != 2 && got != 6) {
                std::fprintf(stderr, "--test-agc-level P_DBM,COMP_DB[,O0:O1:O2:O3]\n");
                return 2;
            }
            have_agc = true;
        } else if (!std::strcmp(argv[i], "--test-no-rffe")) {
            no_rffe = true;
        } else if (!std::strcmp(argv[i], "--test-gap-every") && i + 1 < argc) {
            gap_every = std::atof(argv[++i]);
        } else if (!std::strcmp(argv[i], "--test-df-fail-capture") && i + 1 < argc) {
            fail = std::atoi(argv[++i]);
        } else {
            rest.push_back(argv[i]);
        }
    }
    std::printf("test radio: TEST RADIO (not RF): monitoring = noise; DF = simulated sources:");
    for (auto& s : src) std::printf(" (az %.1f, el %.1f, %.1f dB)", s.az, s.el, s.p_db);
    std::printf("\n");
    return run_app(int(rest.size()), rest.data(), [&](const std::string&, const double*, const bool* off) {
        auto* r = new TestRadio(src, fail, have_offs ? offs : nullptr, gap_every, off, have_agc ? agc_level : nullptr);
        r->no_rffe_ = no_rffe;
        return std::unique_ptr<mon::Radio>(r);
    });
}
