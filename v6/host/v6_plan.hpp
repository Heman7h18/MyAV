// v6_plan.hpp -- v6 host: bandwidth -> DDC decimation N, resampler ratio r and step, and the link budget.
// Pure C++14 (no UHD), tested offline by test_v6_host.cpp. Local only (HemP / Avgarde Systems), 2026-11-16.
// Sources: BUILD_PLAN.md A ("bandwidth", "rate ceiling") and B (packet), v6/rtl/resamp/DESIGN.md 1 (step),
// v6/host/DESIGN.md 1 and 3.
#pragma once
#include <cmath>
#include <algorithm>
#include <cstdint>
#include <string>

namespace v6 {

static const double MASTER_CLOCK = 200e6;      // radio / DDC input rate of the X310 with UBX / SBX; TwinRX (NI 2945): 100 MHz --
                                               // the host passes the radio's real rate after opening the device (2026-11-25)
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
    double ddc_rate = 0;                       // radio rate / N
    double r = 1;                              // bw / ddc_rate, in (1/2, 1] (the RTL step range, DESIGN.md 1); below
                                               // 2/3 only at a 100 MS/s radio (TwinRX, N 1, 50 < bw <= 66.67 MS/s)
    uint32_t step = 0;                         // round(2^32 (1/r - 1)); 0 = r 1.0
    double bw_actual = 0;                      // the rate the step really gives: ddc_rate / (1 + step / 2^32)
};

// step = round(2^32 (1/r - 1)) as resamp_model.step_of (Python round = half-even; std::nearbyint in the default
// rounding mode is half-even too)
inline uint32_t step_of(double r) {
    if (!(r < 1.0)) return 0u;                               // r >= 1 (or NaN): identity -- never a negative -> uint32 cast
    if (!(r > 0.5)) return 0xFFFFFFFFu;                      // outside the RTL range: the register's top (plan_bw refuses it)
    const double s = std::nearbyint((1.0 / r - 1.0) * 4294967296.0);
    return s >= 4294967295.0 ? 0xFFFFFFFFu : uint32_t(s);   // r just above 1/2: the 32-bit register's top
}
// Quality of the 32-tap resampler filter below r 0.65 (2026-11-26, DESIGN.md 2 method on the integer tap tables, every one
// of the 257 rows): worst-row alias rejection from 5/8 fout to fin/2 (dB, negative) and passband ripple to 3/8 fout (dB).
// Above r 0.65: rejection >= 83.3 dB (worst of the DESIGN table, r 0.765) and ripple < 0.03 dB (the design bar).
// Read PESSIMISTICALLY: between two grid points the worse of the two (review 2026-11-26: linear was up to 0.5 dB optimistic).
struct FilterQ { double alias_db, ripple_db; };
inline FilterQ filter_q(double r) {
    static const double A[16] = { -48.2, -50.0, -52.0, -54.4, -56.5, -58.9, -61.7, -64.9, -68.2, -72.2, -76.4, -82.0, -84.5, -83.7, -84.8, -84.8 };
    static const double P[16] = { 0.212, 0.191, 0.171, 0.153, 0.135, 0.120, 0.106, 0.093, 0.080, 0.071, 0.060, 0.053, 0.045, 0.039, 0.033, 0.028 };
    if (r >= 0.65) return { -83.3, 0.028 };           // grid r = 0.50 + 0.01 i, i = 0 .. 15 (0.50: measured at 0.5001)
    int i = int((r - 0.50) / 0.01); if (i < 0) i = 0; if (i > 14) i = 14;
    while (i > 0 && r < 0.50 + 0.01 * i) --i;         // guard the float floor
    return { std::max(A[i], A[i + 1]), std::max(P[i], P[i + 1]) };
}

// The largest representable N with in_rate / N >= bw (BUILD_PLAN A). in_rate = the radio's sample rate (200 MHz UBX:
// N >= 2 always; 100 MHz TwinRX: N = 1 above 50 MS/s).
inline Plan plan_bw(double bw, double in_rate = MASTER_CLOCK) {
    Plan p; p.bw = bw;
    if (!(bw >= BW_MIN && bw <= BW_MAX)) { p.why = "bandwidth must be 100e3 .. 100e6 S/s"; return p; }
    int best = 0;
    for (int n = 1; n <= N_MAX; ++n)
        if (ddc_representable(n) && in_rate / n >= bw) best = n;
    if (best == 0) { p.why = "no DDC decimation gives that bandwidth"; return p; }
    p.n = best; p.ddc_rate = in_rate / best; p.r = bw / p.ddc_rate;
    if (!(p.r > 0.5 && p.r <= 1.0)) { p.why = "resampler ratio out of (1/2, 1]"; return p; }
    // review 2026-11-26 S1: the resampler input was verified up to 100 MS/s (DESIGN.md 3; 1 output per 2 ce_clk); a radio
    // at another rate (e.g. master_clock_rate 184.32e6 via --devargs) must not hand it more at N 1
    if (p.ddc_rate > 100e6 * (1.0 + 1e-12)) { p.why = "DDC output " + std::to_string(p.ddc_rate / 1e6) + " MS/s above the resampler's verified 100 MS/s input"; return p; }
    // 2026-11-26: the old coercion of 2^31 to 2^31 - 1 near r 2/3 is gone -- the model and the RTL accept every step
    // up to 2^32 - 1 (DESIGN.md 1), the taps depend on r only; the step is exactly resamp_model.step_of(r)
    p.step = p.r >= 1.0 ? 0u : step_of(p.r);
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
