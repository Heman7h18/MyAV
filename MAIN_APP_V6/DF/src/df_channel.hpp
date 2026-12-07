// df_channel.hpp - the requested radio's CHANNEL out of a DF capture (MAIN_APP 2026-11-30, stage 2 of the user's DF plan:
// P1 carries a BW per request). The radio captures 5 MHz around the request's CF (DDC at 0 Hz, so the channel is at DC);
// everything outside +-bw/2 (and a few bins right at DC, the receiver's own LO leakage) is removed before the IQ goes to the
// AoA, so the AoA can only see the requested radio, not other signals in the 5 MHz.
// Measured per capture (real numbers from the IQ, nothing assumed):
//   snr_db       in-channel power over the noise in the same bandwidth (noise = median bin power outside the channel)
//   peak_off_hz  where inside the channel the signal is (offset from the CF)
//   wide_*       the strongest line in the whole capture (outside DC): what else is in the 5 MHz
// Self-contained radix-2 FFT (no global state: safe next to the core's own FFTW use). Sizes must be powers of two.
#pragma once
#include <algorithm>
#include <cmath>
#include <complex>
#include <cstdint>
#include <map>
#include <vector>

namespace df {

struct ChannelStats {
    bool ok = false;
    double snr_db = std::nan("");
    double peak_off_hz = std::nan("");
    double wide_peak_off_hz = std::nan("");
    double wide_peak_over_noise_db = std::nan("");
    unsigned in_bins = 0;
};

class ChannelFilter {
public:
    static bool pow2(uint32_t n) { return n >= 2 && (n & (n - 1)) == 0; }

    // iq: n_ant rows of n samples (row after row). Filters in place; returns the measurements.
    ChannelStats run(std::vector<std::complex<float>>& iq, unsigned n_ant, uint32_t n, double samp_rate_hz, double bw_hz,
                     double dc_exclude_hz) {
        ChannelStats st;
        if (!pow2(n) || n_ant == 0 || iq.size() < size_t(n_ant) * n || !(samp_rate_hz > 0) || !(bw_hz > 0)) return st;
        const double df = samp_rate_hz / double(n);
        auto freq = [&](uint32_t k) { return (k < n / 2 ? double(k) : double(k) - double(n)) * df; };
        std::vector<std::vector<std::complex<double>>> spec(n_ant, std::vector<std::complex<double>>(n));
        std::vector<double> pw(n, 0.0);
        for (unsigned a = 0; a < n_ant; ++a) {
            auto& x = spec[a];
            for (uint32_t k = 0; k < n; ++k) x[k] = std::complex<double>(iq[size_t(a) * n + k]);
            fft(x, false);
            for (uint32_t k = 0; k < n; ++k) pw[k] += std::norm(x[k]);
        }
        std::vector<double> out;
        out.reserve(n);
        double p_in = 0, best_in = -1, best_wide = -1;
        for (uint32_t k = 0; k < n; ++k) {
            const double f = freq(k), af = std::fabs(f);
            const bool dc = af < dc_exclude_hz;
            if (af <= bw_hz / 2 && !dc) {
                p_in += pw[k];
                ++st.in_bins;
                if (pw[k] > best_in) { best_in = pw[k]; st.peak_off_hz = f; }
            } else if (af > bw_hz / 2 && af < 0.45 * samp_rate_hz) {
                out.push_back(pw[k]);   // noise reference (inside the radio's own passband)
            }
            if (!dc && pw[k] > best_wide) { best_wide = pw[k]; st.wide_peak_off_hz = f; }
        }
        if (out.empty() || st.in_bins == 0) return st;
        std::nth_element(out.begin(), out.begin() + long(out.size() / 2), out.end());
        const double noise = std::max(out[out.size() / 2], 1e-300);
        const double noise_in = noise * double(st.in_bins);
        st.snr_db = 10.0 * std::log10(std::max(p_in - noise_in, noise_in * 1e-6) / noise_in);
        st.wide_peak_over_noise_db = 10.0 * std::log10(std::max(best_wide, 1e-300) / noise);
        for (unsigned a = 0; a < n_ant; ++a) {          // keep only the channel, back to time
            auto& x = spec[a];
            for (uint32_t k = 0; k < n; ++k) {
                const double af = std::fabs(freq(k));
                if (af > bw_hz / 2 || af < dc_exclude_hz) x[k] = 0;
            }
            fft(x, true);
            for (uint32_t k = 0; k < n; ++k) iq[size_t(a) * n + k] = std::complex<float>(x[k] / double(n));
        }
        st.ok = true;
        return st;
    }

private:
    // iterative radix-2, in place; inverse without the 1/n scale
    void fft(std::vector<std::complex<double>>& x, bool inverse) {
        const uint32_t n = uint32_t(x.size());
        for (uint32_t i = 1, j = 0; i < n; ++i) {
            uint32_t bit = n >> 1;
            for (; j & bit; bit >>= 1) j ^= bit;
            j ^= bit;
            if (i < j) std::swap(x[i], x[j]);
        }
        const auto& w = twiddles(n);
        for (uint32_t len = 2; len <= n; len <<= 1) {
            const uint32_t step = n / len;
            for (uint32_t i = 0; i < n; i += len)
                for (uint32_t k = 0; k < len / 2; ++k) {
                    const std::complex<double> t = (inverse ? std::conj(w[k * step]) : w[k * step]) * x[i + k + len / 2];
                    x[i + k + len / 2] = x[i + k] - t;
                    x[i + k] += t;
                }
        }
    }
    const std::vector<std::complex<double>>& twiddles(uint32_t n) {
        auto it = tw_.find(n);
        if (it != tw_.end()) return it->second;
        std::vector<std::complex<double>> w(n / 2);
        for (uint32_t k = 0; k < n / 2; ++k) w[k] = std::polar(1.0, -2.0 * M_PI * double(k) / double(n));
        return tw_.emplace(n, std::move(w)).first->second;
    }
    std::map<uint32_t, std::vector<std::complex<double>>> tw_;
};

}  // namespace df
