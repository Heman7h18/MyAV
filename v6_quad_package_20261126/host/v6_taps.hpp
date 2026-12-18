// v6_taps.hpp -- v6 host: resampler tap table (port of v6/rtl/resamp/model/resamp_model.py design_taps / identity_taps)
// and the tap-write checksum the resampler computes (v6_resampler.v:136-147; gen_noc.py tw_checksum).
// The integer table is the golden reference: this port must equal the Python table exactly (test_v6_host.cpp compares
// against tables the Python model writes). Every floating-point step follows the Python expression order and calls the
// same libm functions (sin, sqrt, pow); k! is formed exactly in 128-bit integers and converted once (Python converts
// the exact int k! to the nearest double, as here). Pure C++14 (GCC __int128). Local only, 2026-11-16.
#pragma once
#include <cmath>
#include <cstdint>
#include <vector>

namespace v6 {

static const int TAP_P = 256, TAP_T = 32, TAP_ROWS = TAP_P + 1;   // 257 rows x 32 taps
static const int TAP_FB = 22;                                     // signed 25 bit, unit 2^-22
static const int32_t TAP_ONE = 1 << TAP_FB, TAP_MAX = (1 << 24) - 1;
static const int TAP_WRITES = TAP_ROWS * TAP_T;                   // 8,224

using Taps = std::vector<int32_t>;                                // row-major: row p, tap j at p * 32 + j

inline Taps identity_taps() {                                     // r = 1: y[m] = x[m - 16]
    Taps h(size_t(TAP_WRITES), 0);
    for (int p = 0; p < TAP_ROWS; ++p) h[size_t(p * TAP_T + 16)] = TAP_ONE;
    return h;
}

namespace detail {
inline double fact_d(int k) {                                     // float(math.factorial(k)), correctly rounded
    unsigned __int128 f = 1;
    for (int i = 2; i <= k; ++i) f *= unsigned(i);
    return double(f);
}
inline double i0(double v) {                                      // sum(((v / 2) ** k / factorial(k)) ** 2 for k < 30)
    double s = 0.0;
    for (int k = 0; k < 30; ++k) {
        const double a = std::pow(v / 2.0, double(k)) / fact_d(k);
        s = s + std::pow(a, 2.0);
    }
    return s;
}
inline double kaiser(double t, double half, double beta) {
    const double a = t / half;
    if (std::fabs(a) > 1.0) return 0.0;
    return i0(beta * std::sqrt(1.0 - a * a)) / i0(beta);
}
}  // namespace detail

inline Taps design_taps(double r, double beta = 8.6) {
    if (r >= 1.0) return identity_taps();
    const double fc = 0.485 * r;
    const double pi = 3.141592653589793;                          // math.pi
    Taps h; h.reserve(size_t(TAP_WRITES));
    for (int p = 0; p < TAP_ROWS; ++p) {
        double g[TAP_T];
        for (int j = 0; j < TAP_T; ++j) {
            const double t = (double(j) + double(p) / double(TAP_P)) - double(TAP_T) / 2.0;
            const double s = (t == 0.0) ? 2.0 * fc : std::sin(2.0 * pi * fc * t) / (pi * t);
            g[j] = s * detail::kaiser(t, double(TAP_T) / 2.0, beta);
        }
        double sg = 0.0;
        for (int j = 0; j < TAP_T; ++j) sg = sg + g[j];
        const double sc = double(TAP_ONE) / sg;
        int32_t row[TAP_T]; int64_t sum = 0;
        for (int j = 0; j < TAP_T; ++j) { row[j] = int32_t(std::nearbyint(g[j] * sc)); sum += row[j]; }
        int jm = 0;                                               // first index of the largest |tap|
        for (int j = 1; j < TAP_T; ++j) if (std::abs(row[j]) > std::abs(row[jm])) jm = j;
        row[jm] += int32_t(TAP_ONE - sum);
        for (int j = 0; j < TAP_T; ++j) h.push_back(row[j]);
    }
    return h;
}

// true when every tap fits signed 25 bit and every row sums to exactly 1.0 (the Python model's assert)
inline bool taps_valid(const Taps& h) {
    if (h.size() != size_t(TAP_WRITES)) return false;
    for (int p = 0; p < TAP_ROWS; ++p) {
        int64_t s = 0;
        for (int j = 0; j < TAP_T; ++j) {
            const int32_t v = h[size_t(p * TAP_T + j)];
            if (v < -TAP_MAX - 1 || v > TAP_MAX) return false;
            s += v;
        }
        if (s != TAP_ONE) return false;
    }
    return true;
}

// tw_sum after writing the table in address order 0..8223 from a clear (the host writes it exactly so):
// sum = rotl1(sum) + ((addr << 18) ^ sign_extend32(tap25)) mod 2^32
inline uint32_t tw_checksum(const Taps& h) {
    uint32_t s = 0;
    for (size_t a = 0; a < h.size(); ++a) {
        const uint32_t t = uint32_t(h[a]) & 0x1FFFFFFu;            // the 25 bits written
        const uint32_t se = (t & 0x1000000u) ? (t | 0xFE000000u) : t;
        s = ((s << 1) | (s >> 31)) + ((uint32_t(a) << 18) ^ se);
    }
    return s;
}

}  // namespace v6
