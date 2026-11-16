// v6_plan.hpp -- v6 host: bandwidth -> DDC decimation N, resampler ratio r and step, and the link budget.
// Pure C++14 (no UHD), tested offline by test_v6_host.cpp. Local only (HemP / Avgarde Systems), 2026-11-16.
// Sources: BUILD_PLAN.md A ("bandwidth", "rate ceiling") and B (packet), v6/rtl/resamp/DESIGN.md 1 (step),
// v6/host/DESIGN.md 1 and 3.
#pragma once
#include <cmath>
#include <cstdint>
#include <string>

namespace v6 {

static const double MASTER_CLOCK = 200e6;      // radio / DDC input rate (X310)
static const double BW_MIN = 100e3, BW_MAX = 100e6;   // host range; FPGA ceiling 107.14 MS/s (PFB 1 sample / 2 ce_clk)
static const int    NUM_HB = 3, CIC_MAX = 255;  // stock noc_block_ddc: 3 halfbands, CIC 1..255

// N is a decimation the stock DDC realises: N = c x 2^h, c 1..255, h 0..3. UHD 3.15 takes halfbands greedily
// (factors of 2 first, at most 3) and the rest must fit the CIC; that set is the same set (DESIGN 3, proof in the
// unit test by enumeration).
inline bool ddc_representable(int n) {
    if (n < 1) return false;
    int h = 0;
    while (h < NUM_HB && n % 2 == 0) { n /= 2; ++h; }
    return n <= CIC_MAX;
}
static const int N_MAX = CIC_MAX << NUM_HB;     // 2040

struct Plan {
    bool ok = false;
    std::string why;                           // refusal reason when !ok
    double bw = 0;                             // requested = the resampler output rate (PFB input rate), S/s
    int n = 0;                                 // DDC decimation
    double ddc_rate = 0;                       // 200 MHz / N
    double r = 1;                              // bw / ddc_rate, in (2/3, 1]
    uint32_t step = 0;                         // round(2^32 (1/r - 1)); 0 = r 1.0
    double bw_actual = 0;                      // the rate the step really gives: ddc_rate / (1 + step / 2^32)
};

// step = round(2^32 (1/r - 1)) as resamp_model.step_of (Python round = half-even; std::nearbyint in the default
// rounding mode is half-even too)
inline uint32_t step_of(double r) { return uint32_t(std::nearbyint((1.0 / r - 1.0) * 4294967296.0)); }

// The largest representable N with 200 MHz / N >= bw (BUILD_PLAN A). N >= 2 always (bw <= 100 MS/s).
inline Plan plan_bw(double bw) {
    Plan p; p.bw = bw;
    if (!(bw >= BW_MIN && bw <= BW_MAX)) { p.why = "bandwidth must be 100e3 .. 100e6 S/s"; return p; }
    int best = 0;
    for (int n = 1; n <= N_MAX; ++n)
        if (ddc_representable(n) && MASTER_CLOCK / n >= bw) best = n;
    if (best == 0) { p.why = "no DDC decimation gives that bandwidth"; return p; }
    p.n = best; p.ddc_rate = MASTER_CLOCK / best; p.r = bw / p.ddc_rate;
    if (!(p.r > 2.0 / 3.0 && p.r <= 1.0)) { p.why = "resampler ratio out of (2/3, 1]"; return p; }
    // r just above 2/3 (bw within ~1e-10 of 200e6 / 3 above it) rounds to step 2^31 = r 2/3 exactly, outside the
    // taps' range (resamp_model.step_of asserts s < 2^31): coerce to 2^31 - 1; bw_actual states the result
    p.step = p.r >= 1.0 ? 0u : (p.r <= 2.0 / 3.0 + 1e-9 && step_of(p.r) >= 0x80000000u ? 0x7FFFFFFFu : step_of(p.r));
    p.bw_actual = p.ddc_rate / (1.0 + p.step / 4294967296.0);
    p.ok = true;
    return p;
}

// ---- link budget (DESIGN 1). Wire bytes of one packet with w IQ words: IQ + 3 header words (12) + CHDR 8 +
// UDP 8 + IPv4 20 + Ethernet 14 + FCS 4 + preamble/SFD 8 + IFG 12 = 4 w + 86.
static const double WIRE_OVERHEAD_B = 86.0, LINK_10G_BPS = 1.25e9;   // 10 GbE line rate in bytes/s of wire time
inline int frames_per_packet(int k, int fcap) {                       // gate: F = min(clamp(fcap, 1, 349), floor(349 / k))
    const int c = fcap < 1 ? 1 : (fcap > 349 ? 349 : fcap);
    const int m = 349 / k;
    return c < m ? c : m;
}
// wire bytes/s of one lane at bandwidth bw with k channels open (each channel bw / 2 words/s)
inline double lane_wire_Bps(double bw, int k, int fcap) {
    if (k <= 0) return 0.0;
    const double words = k * bw / 2.0;
    const double pkts = words / double(k * frames_per_packet(k, fcap));
    return words * 4.0 + pkts * WIRE_OVERHEAD_B;
}

}  // namespace v6
