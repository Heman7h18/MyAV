#include "dsp.hpp"

#include <cmath>

namespace mon {

std::vector<float> lowpass_taps(double fs, double cutoff, double tw) {
    int ntaps = (int)(53.0 / (22.0 * (tw / fs)));          // Hamming: 53 dB attenuation
    if ((ntaps & 1) == 0) ntaps++;
    const int M = (ntaps - 1) / 2;
    const double wc = 2.0 * M_PI * cutoff / fs;
    std::vector<double> t(ntaps);
    for (int n = -M; n <= M; n++) {
        double w = 0.54 - 0.46 * std::cos(2.0 * M_PI * (n + M) / (ntaps - 1));
        t[n + M] = (n == 0 ? wc / M_PI : std::sin(n * wc) / (n * M_PI)) * w;
    }
    double sum = t[M];
    for (int n = 1; n <= M; n++) sum += 2.0 * t[n + M];
    std::vector<float> out(ntaps);
    for (int i = 0; i < ntaps; i++) out[i] = (float)(t[i] / sum);
    return out;
}

void DcBlocker::process(const cf32* in, cf32* out, size_t n) {
    cf32 s = s_;
    const float a = a_;
    for (size_t i = 0; i < n; i++) {
        s += a * (in[i] - s);
        out[i] = in[i] - s;
    }
    s_ = s;
}

FirDecimator::FirDecimator(const std::vector<float>& taps, int decim)
    : taps_(taps), d_(decim), buf_(taps.size() - 1, cf32(0, 0)) {}

void FirDecimator::process(const cf32* in, size_t n, std::vector<cf32>& out) {
    buf_.insert(buf_.end(), in, in + n);
    const size_t nt = taps_.size();
    size_t t = 0;
    for (; t + nt <= buf_.size(); t += d_) {
        float re = 0, im = 0;
        for (size_t j = 0; j < nt; j++) {
            re += taps_[j] * buf_[t + j].real();
            im += taps_[j] * buf_[t + j].imag();
        }
        out.emplace_back(re, im);
    }
    buf_.erase(buf_.begin(), buf_.begin() + t);
}

}  // namespace mon
