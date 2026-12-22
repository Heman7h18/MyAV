// df_scheduler_test - TEST BENCH ONLY. The Freq Scheduler with a TEST-PATTERN radio,
// so the whole 12-step flow can be tested without the X310. The IQ is a known
// formula (below), not RF: nothing from this program is a measurement.
// The real radio (UHD / X310) comes in stage 3 and replaces TestPatternRadio.
//
//   df_scheduler_test [--config FILE] [--fail-capture N]
// Prints "READY <module_port> <aoa_port> <sub_port> <status_port>" on stdout once listening (status_port -1 = off).
#include "df_scheduler.hpp"

#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>
#include <complex>
#include <cmath>

namespace {

// Test pattern: antenna a (0-based row), sample k:
//   iq = exp(j * (2*pi*(k mod 100)/100 + a*pi/4)) * (1 + 0.1*a)
// Same formula in python/tests/test_scheduler_e2e.py, which checks the IQ the AoA gets.
class TestPatternRadio : public df::Radio {
public:
    struct Tone { double hz, amp; };
    TestPatternRadio(int fail_capture, int quiet_after, std::vector<Tone> tones)
        : fail_capture_(fail_capture), quiet_after_(quiet_after), tones_(std::move(tones)) {}
    std::string name() const override { return "TEST-PATTERN (not RF)"; }
    bool supports(double cf_hz) const override { return cf_hz >= 10e6 && cf_hz <= 6e9; }
    void tune(const df::P1& p1) override {
        if (p1.bw_hz <= 0) throw df::RadioError("bandwidth must be > 0");
        samp_rate_ = p1.bw_hz * 1.25;
        // the tests read these lines to check which CF the radio was really tuned to, and when
        std::fprintf(stderr, "test radio: tune %.6f MHz\n", p1.cf_hz / 1e6);
    }
    df::Capture capture(uint8_t ant_mask, uint32_t n_samples) override {
        if (++captures_ == fail_capture_) throw df::RadioError("test: capture failure requested");
        if (samp_rate_ <= 0) throw df::RadioError("capture before tune");
        // take as long as real samples would
        std::this_thread::sleep_for(std::chrono::duration<double>(n_samples / samp_rate_));
        df::Capture c;
        c.time_ns = time_ns_;
        time_ns_ += uint64_t(n_samples / samp_rate_ * 1e9);
        c.samp_rate_hz = samp_rate_;
        c.ant_mask = ant_mask;
        c.n_samples = n_samples;
        unsigned n_ant = df::ant_count(ant_mask);
        // --quiet-after N: from capture N+1 on the "transmitter" is off: the same pattern 60 dB weaker
        const float amp = quiet_after_ > 0 && captures_ > quiet_after_ ? 0.001f : 1.0f;
        c.iq.resize(size_t(n_ant) * n_samples);
        if (!tones_.empty()) {   // --tones: tone i at hz_i, antenna a phase a*(i+1)*pi/4, plus noise (std 0.01 per I/Q)
            uint64_t lcg = 0x9E3779B97F4A7C15ull ^ uint64_t(captures_);
            auto rnd = [&] { lcg = lcg * 6364136223846793005ull + 1442695040888963407ull; return double(lcg >> 11) / double(1ull << 53) - 0.5; };
            for (unsigned a = 0; a < n_ant; ++a)
                for (uint32_t k = 0; k < n_samples; ++k) {
                    std::complex<double> v(0.01 * std::sqrt(12.0) * rnd(), 0.01 * std::sqrt(12.0) * rnd());
                    if (amp == 1.0f)   // quiet = the tones are off (noise stays)
                        for (size_t i = 0; i < tones_.size(); ++i)
                            v += std::polar(tones_[i].amp, 2 * M_PI * tones_[i].hz * double(k) / samp_rate_ + double(a) * double(i + 1) * M_PI / 4);
                    c.iq[size_t(a) * n_samples + k] = std::complex<float>(v);
                }
            return c;
        }
        for (unsigned a = 0; a < n_ant; ++a)
            for (uint32_t k = 0; k < n_samples; ++k)
                c.iq[size_t(a) * n_samples + k] =
                    std::polar(amp * (1.0f + 0.1f * float(a)),
                               float(2 * M_PI * (k % 100) / 100.0 + a * M_PI / 4));
        return c;
    }

private:
    int fail_capture_;
    int quiet_after_ = 0;
    std::vector<Tone> tones_;
    int captures_ = 0;
    double samp_rate_ = 0;
    uint64_t time_ns_ = 1000000000ull;
};

df::Scheduler* g_sched = nullptr;
void on_signal(int) { if (g_sched) g_sched->stop(); }

}  // namespace

int main(int argc, char** argv) {
    df::Config cfg;
    int fail_capture = 0, quiet_after = 0;
    std::vector<TestPatternRadio::Tone> tones;
    for (int i = 1; i < argc; ++i) {
        if (!std::strcmp(argv[i], "--config") && i + 1 < argc) {
            try { cfg = df::load_config(argv[++i]); }
            catch (const std::exception& e) { std::fprintf(stderr, "config: %s\n", e.what()); return 2; }
        } else if (!std::strcmp(argv[i], "--fail-capture") && i + 1 < argc) {
            fail_capture = std::atoi(argv[++i]);
        } else if (!std::strcmp(argv[i], "--quiet-after") && i + 1 < argc) {
            quiet_after = std::atoi(argv[++i]);
        } else if (!std::strcmp(argv[i], "--tones") && i + 1 < argc) {   // "hz:amp,hz:amp"
            for (char* t = std::strtok(argv[++i], ","); t; t = std::strtok(nullptr, ",")) {
                double hz = 0, a = 1;
                if (std::sscanf(t, "%lf:%lf", &hz, &a) >= 1) tones.push_back({hz, a});
            }
        } else {
            std::fprintf(stderr, "usage: %s [--config FILE] [--fail-capture N] [--quiet-after N] [--tones HZ:AMP,...]\n", argv[0]);
            return 2;
        }
    }
    TestPatternRadio radio(fail_capture, quiet_after, tones);
    df::Scheduler sched(cfg, radio);
    try {
        sched.start();
    } catch (const std::exception& e) {
        std::fprintf(stderr, "start failed: %s\n", e.what());
        return 1;
    }
    g_sched = &sched;
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    std::printf("READY %d %d %d %d\n", sched.module_port(), sched.aoa_port(), sched.sub_port(), sched.status_port());
    std::fflush(stdout);
    sched.run();
    return 0;
}
