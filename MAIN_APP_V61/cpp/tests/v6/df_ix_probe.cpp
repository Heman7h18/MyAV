// TEST ONLY (MAIN_APP_V61, 2026-12-14): V6Radio's v6.1 DF capture (lined up by the FPGA frame index W3) against the v6.1
// stand-in host (tests/v6/fake_rx_channelize_v61.py). The stand-in opens the 4 lanes at different frames with a chirp of the
// frame index x exp(j 30 l deg): a correct line-up gives coherence 1.00 and phase -60 / -30 / +30 deg vs lane 2 on every
// capture; a one-frame slip drops the coherence (chirp). Exit 0 only when every capture passes.
//   df_ix_probe <ctl port> <meta port> <iq base> [captures] [n] [zero mask: lanes that MUST come back as zeros]
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <memory>
#include <string>

#include "v6_radio.hpp"

using namespace mon;

int main(int argc, char** argv) {
    if (argc < 4) { std::fprintf(stderr, "usage: df_ix_probe <ctl> <meta> <iq base> [captures] [n]\n"); return 2; }
    V6Options o;
    o.ctl = std::string("tcp://127.0.0.1:") + argv[1];
    o.meta = std::string("tcp://127.0.0.1:") + argv[2];
    o.iq_base = std::atoi(argv[3]);
    const int caps = argc > 4 ? std::atoi(argv[4]) : 4;
    const uint32_t n = argc > 5 ? (uint32_t)std::atoi(argv[5]) : 8192;
    const int zmask = argc > 6 ? std::atoi(argv[6]) : 0;
    const double rates[4] = {100e3, 100e3, 100e3, 100e3};
    const bool off[4] = {false, false, false, false};
    std::unique_ptr<Radio> r = make_v6_radio(o, rates, off);
    r->df_enter();
    int bad = 0;
    for (int k = 0; k < caps; k++) {
        r->df_tune(446e6 + k * 1e5, 30.0, 200e3);               // lane BW 400 kS/s, channel 0 200 kS/s
        Radio::DfCapture c;
        r->df_capture(n, &c);
        double p[4];
        for (int l = 0; l < 4; l++) { p[l] = 0; for (const cf32& v : c.lane[(size_t)l]) p[l] += std::norm(v); }
        std::printf("capture %d:", k);
        for (int l = 0; l < 4; l++) {
            if ((zmask >> l) & 1) {                              // must be all zeros (never a shifted window)
                const bool ok = p[l] == 0; bad += !ok;
                std::printf("  L%d %s", l, ok ? "zeros (as required) ok" : "NOT ZEROS BAD");
                continue;
            }
            if (l == 2) continue;
            std::complex<double> s(0, 0);
            for (uint32_t i = 0; i < n; i++) s += std::complex<double>(c.lane[(size_t)l][i]) * std::conj(std::complex<double>(c.lane[2][i]));
            const double coh = (p[l] > 0 && p[2] > 0) ? std::abs(s) / std::sqrt(p[l] * p[2]) : 0;
            const double ph = std::arg(s) * 180 / M_PI, want = 30.0 * (l - 2);
            const bool ok = coh > 0.999 && std::fabs(ph - want) < 0.5;
            bad += !ok;
            std::printf("  L%d coh %.4f phase %7.2f deg (want %+.0f) %s", l, coh, ph, want, ok ? "ok" : "BAD");
        }
        std::printf("\n");
        std::fflush(stdout);
    }
    r->df_exit();
    std::printf("DF_IX_PROBE %s (%d bad)\n", bad ? "FAIL" : "PASS", bad);
    return bad ? 1 : 0;
}
