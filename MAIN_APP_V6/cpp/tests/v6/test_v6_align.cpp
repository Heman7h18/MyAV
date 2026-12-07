// TEST ONLY (MAIN_APP_V6): v6_align, the DF lane alignment of V6Radio (no time / frame index in the v6 IQ).
// A wideband signal (noise) shifted by a known lag must give exactly that lag; a CW tone and a narrowband signal must be
// refused (they correlate over many lags: a guessed lag would silently break the AoA phase).
#include <cstdio>
#include <random>

#include "v6_align.hpp"

using mon::cf32;

static int fails = 0;
#define CHECK(c, ...) do { std::printf("  [%s] ", (c) ? "PASS" : "FAIL"); std::printf(__VA_ARGS__); std::printf("\n"); if (!(c)) fails++; } while (0)

int main() {
    const size_t m = 65536;
    std::mt19937 rng(1);
    std::normal_distribution<float> g(0.f, 1.f);
    std::vector<cf32> src(m + 40000);
    for (auto& v : src) v = cf32(g(rng), g(rng));
    for (long lag : {0L, 1L, -1L, 777L, -5000L, 12345L}) {
        // ref = src from 15000; x = src from 15000 - lag (so x[i + lag] = ref[i]), with independent noise on x
        std::vector<cf32> ref(src.begin() + 15000, src.begin() + 15000 + (long)m), x(m);
        for (size_t i = 0; i < m; i++) x[i] = src[(size_t)(15000 - lag + (long)i)] * cf32(0.6f, 0.8f) + 0.3f * cf32(g(rng), g(rng));
        long got = 99999;
        const bool ok = mon::v6_align(ref, x, &got);
        CHECK(ok && got == lag, "noise, lag %ld: accepted %d, found %ld", lag, (int)ok, got);
    }
    {
        std::vector<cf32> ref(m), x(m);
        for (size_t i = 0; i < m; i++) { ref[i] = std::polar(1.f, 0.3f * (float)i); x[i] = std::polar(1.f, 0.3f * (float)(i + 50)); }
        long got = 0;
        CHECK(!mon::v6_align(ref, x, &got), "CW tone refused (ambiguous lag)");
    }
    {   // narrowband: noise through a long moving average (bandwidth ~1/400 of the rate, like 12.5 kHz in 5 MS/s)
        std::vector<cf32> nb(m + 1000), ref(m), x(m);
        cf32 acc(0, 0);
        std::vector<cf32> w(m + 1000);
        for (auto& v : w) v = cf32(g(rng), g(rng));
        for (size_t i = 0; i < nb.size(); i++) { acc += w[i]; if (i >= 400) acc -= w[i - 400]; nb[i] = acc; }
        for (size_t i = 0; i < m; i++) { ref[i] = nb[i + 500]; x[i] = nb[i + 480]; }
        long got = 0;
        CHECK(!mon::v6_align(ref, x, &got), "narrowband signal refused (wide correlation peak)");
    }
    std::printf(fails ? "FAILED (%d failed)\n" : "ALL PASS\n", fails);
    return fails ? 1 : 0;
}
