// HARDWARE TOOL (MAIN_APP_V6, 2026-12-02): drive V6Radio's DF path on the real USRP through a running
// rx_channelize_v6 --mainapp (the core must NOT run at the same time). It enters DF, tunes all 4 lanes on the shared LO
// to cf A and cf B in turn, captures n samples per tune, and prints per lane its power and, against lane 2 (the LO master),
// the phase and the coherence |sum x conj(ref)| / sqrt(Px Pref). With a coherent shared LO the phases at the same cf repeat
// after every retune (for the same dominant emitter).
//   df_probe [cfA_Hz] [cfB_Hz] [rounds] [bw_hz] [gain_dB] [n]
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <memory>

#include "v6_radio.hpp"

using namespace mon;

int main(int argc, char** argv) {
    const double cfa = argc > 1 ? std::atof(argv[1]) : 2437e6, cfb = argc > 2 ? std::atof(argv[2]) : 2412e6;
    const int rounds = argc > 3 ? std::atoi(argv[3]) : 6;
    const double bw = argc > 4 ? std::atof(argv[4]) : 5e6, gain = argc > 5 ? std::atof(argv[5]) : 40.0;
    const uint32_t n = argc > 6 ? (uint32_t)std::atoi(argv[6]) : 262144;
    V6Options o;
    const double rates[4] = {20e6, 200e3, 1e6, 1e6};
    const bool off[4] = {false, false, false, true};
    std::unique_ptr<Radio> r = make_v6_radio(o, rates, off);
    r->df_enter();
    const double rate = std::max(50e3, 2.0 * bw);              // = DfLink's rule
    for (int k = 0; k < 2 * rounds; k++) {
        const double cf = (k % 2) ? cfb : cfa;
        r->df_tune(cf, gain, rate);
        Radio::DfCapture c;
        r->df_capture(n, &c);
        double p[4];
        for (int l = 0; l < 4; l++) { p[l] = 0; for (const cf32& v : c.lane[(size_t)l]) p[l] += std::norm(v); }
        std::printf("tune %2d  %.3f MHz  power dBFS:", k, cf / 1e6);
        for (int l = 0; l < 4; l++) std::printf(" L%d %6.1f", l, p[l] > 0 ? 10 * std::log10(p[l] / n) : -999.0);
        std::printf("   vs L2:");
        for (int l = 0; l < 4; l++) {
            if (l == 2) continue;
            std::complex<double> s(0, 0);
            for (uint32_t i = 0; i < n; i++) s += std::complex<double>(c.lane[(size_t)l][i]) * std::conj(std::complex<double>(c.lane[2][i]));
            const double coh = (p[l] > 0 && p[2] > 0) ? std::abs(s) / std::sqrt(p[l] * p[2]) : 0;
            std::printf("  L%d %7.1f deg coh %.2f", l, std::arg(s) * 180 / M_PI, coh);
        }
        std::printf("\n");
        std::fflush(stdout);
    }
    r->df_exit();
    std::printf("DF exit OK\n");
    return 0;
}
