// TEST ONLY: deterministic synthetic IQ (own RNG + Box-Muller, so the samples do not depend on the C++ library).
#pragma once
#include <cmath>
#include <complex>
#include <cstdint>
#include <vector>

namespace sig {
typedef std::complex<float> cf32;
struct Rng {
    uint64_t s;
    explicit Rng(uint64_t seed) : s(seed) {}
    double u() { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; return ((s * 2685821657736338717ULL) >> 11) * (1.0 / 9007199254740992.0) + 1e-18; }
    double g() { return std::sqrt(-2.0 * std::log(u())) * std::cos(2.0 * M_PI * u()); }
};
inline std::vector<cf32> noise(Rng& r, size_t n, double sd) {
    std::vector<cf32> v(n);
    for (auto& x : v) x = cf32((float)(sd * r.g()), (float)(sd * r.g()));
    return v;
}
inline void add_tone(std::vector<cf32>& v, size_t from, size_t n, double fs, double f, double a) {
    for (size_t i = 0; i < n && from + i < v.size(); i++) {
        double p = 2.0 * M_PI * f * (double)i / fs;
        v[from + i] += cf32((float)(a * std::cos(p)), (float)(a * std::sin(p)));
    }
}
struct Case { const char* name; double fs; int nfft; double pct; std::vector<cf32> x; };
inline std::vector<Case> detector_cases() {
    Rng r(7);
    std::vector<Case> c;
    {   // lane 0-like: 1 MS/s, a tone at +123.456 kHz and a 3 ms burst
        Case k{"ch1_tone_burst", 1e6, 2048, -1.0, noise(r, 240000, 0.01)};
        add_tone(k.x, 0, 240000, 1e6, 123456.0, 0.05);
        auto b = noise(r, 3000, 0.2);
        for (size_t i = 0; i < b.size(); i++) k.x[100000 + i] += b[i];
        c.push_back(std::move(k));
    }
    {   // lane 1-like: 200 kS/s, narrow signal for the whole look and a broader one for 50 ms, 80th-percentile spectrum
        Case k{"ch2_fsk_like", 200e3, 512, 80.0, noise(r, 60000, 0.01)};
        add_tone(k.x, 0, 60000, 200e3, 7000.0, 0.03);
        add_tone(k.x, 20000, 10000, 200e3, -15000.0, 0.1);
        c.push_back(std::move(k));
    }
    c.push_back(Case{"noise_only", 1e6, 2048, -1.0, noise(r, 120000, 0.02)});
    return c;
}
}  // namespace sig
