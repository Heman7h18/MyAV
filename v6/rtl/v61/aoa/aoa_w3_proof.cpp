// aoa_w3_proof.cpp (v6.1, 2026-12-13): the AoA side of the W3 proof. Uses the main application's own AoA code unchanged:
//   - the AoA team's steering model (df::steering, AOA/original/df-scan-track-cpp) to make the 4 antenna phases,
//   - aoa::Engine::check (MAIN_APP_V6 AOA/aoa_bridge/src/aoa_engine.cpp = their DfMusic, stateless) on the 4-lane IQ,
//   - mon::v6_align (MAIN_APP_V6 cpp/src/sched/v6_align.hpp) = what V6Radio::df_capture does today without W3.
// Modes:
//   aoa_w3_proof steer AZ EL F                 -> 4 lines "re im" (antenna 0..3, lane k = antenna k)
//   aoa_w3_proof music F AZ EL FILE            -> MUSIC az / el / error vs (AZ, EL); FILE: "mask n" then n lines per lane "re im"
//   aoa_w3_proof xcorr FILE                    -> v6_align of every lane against lane 0: ok / lag
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

#include "aoa_engine.hpp"
#include "df/geometry.hpp"
#include "v6_align.hpp"

static bool load(const char* fn, unsigned* mask, unsigned* n, std::vector<std::complex<float>>* d) {
    std::ifstream f(fn);
    if (!(f >> *mask >> *n)) return false;
    unsigned rows = 0;
    for (int l = 0; l < 4; l++) rows += (*mask >> l) & 1u;
    d->resize(size_t(rows) * *n);
    for (auto& v : *d) { float re, im; if (!(f >> re >> im)) return false; v = {re, im}; }
    return true;
}

int main(int argc, char** argv) {
    if (argc >= 5 && std::string(argv[1]) == "steer") {
        aoa::EngineConfig c;
        const auto a = df::steering(atof(argv[2]), atof(argv[3]), atof(argv[4]), c.radius_m, c.ant0_az_deg);
        for (const auto& v : a) std::printf("%.12f %.12f\n", v.real(), v.imag());
        return 0;
    }
    if (argc >= 6 && std::string(argv[1]) == "music") {
        unsigned mask, n; std::vector<std::complex<float>> d;
        if (!load(argv[5], &mask, &n, &d)) { std::fprintf(stderr, "bad file %s\n", argv[5]); return 2; }
        aoa::EngineConfig c;                         // the bridge's defaults = aoa_bridge_flowtest.cfg values
        aoa::Engine e(c);
        aoa::Iq iq; iq.ant_mask = mask; iq.n_samples = n; iq.data = d.data();
        const aoa::LanePhases corr{};                // no calibration: the simulated paths have equal phase
        const auto r = e.check(atof(argv[2]), iq, corr, atof(argv[3]), atof(argv[4]));
        if (!r.found) { std::printf("MUSIC found=0\n"); return 1; }
        std::printf("MUSIC found=1 az=%.2f el=%.2f err_deg=%.3f n=%u\n", r.az_deg, r.el_deg, r.err_deg, n);
        return 0;
    }
    if (argc >= 3 && std::string(argv[1]) == "xcorr") {
        unsigned mask, n; std::vector<std::complex<float>> d;
        if (!load(argv[2], &mask, &n, &d)) { std::fprintf(stderr, "bad file %s\n", argv[2]); return 2; }
        std::vector<std::complex<float>> ref(d.begin(), d.begin() + n);
        unsigned row = 0;
        for (int l = 0; l < 4; l++) {
            if (!((mask >> l) & 1u)) continue;
            std::vector<std::complex<float>> x(d.begin() + size_t(row) * n, d.begin() + size_t(row + 1) * n);
            long lag = 0;
            const bool ok = mon::v6_align(ref, x, &lag);
            std::printf("XCORR lane %d ok=%d lag=%ld\n", l, ok ? 1 : 0, lag);
            row++;
        }
        return 0;
    }
    std::fprintf(stderr, "usage: steer AZ EL F | music F AZ EL FILE | xcorr FILE\n");
    return 2;
}
