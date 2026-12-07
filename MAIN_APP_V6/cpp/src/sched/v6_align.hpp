// v6_align.hpp (MAIN_APP_V6, 2026-12-02): integer lag between two captures of one signal on two lanes of the v6
// channelizer (the IQ has no time / frame index, each lane's FPGA detector opens on its own). Used by V6Radio::df_capture.
#pragma once
#include <algorithm>
#include <cmath>
#include <vector>

#include <fftw3.h>

#include "dsp.hpp"

namespace mon {

// lag of x against ref (x[i + lag] lines up with ref[i]) from |IFFT(X conj(R))|, zero-padded (no wrap); accepted only when
// the peak stands > 8 x the median and > 1.5 x the next peak outside +-8 samples (a wide peak = narrowband / CW = ambiguous)
inline bool v6_align(const std::vector<cf32>& ref, const std::vector<cf32>& x, long* lag_out) {
    const size_t m = ref.size();
    size_t N = 1;
    while (N < 2 * m) N <<= 1;
    fftwf_complex* a = fftwf_alloc_complex(N);
    fftwf_complex* b = fftwf_alloc_complex(N);
    fftwf_plan pa = fftwf_plan_dft_1d((int)N, a, a, FFTW_FORWARD, FFTW_ESTIMATE);
    fftwf_plan pb = fftwf_plan_dft_1d((int)N, b, b, FFTW_FORWARD, FFTW_ESTIMATE);
    fftwf_plan pi = fftwf_plan_dft_1d((int)N, a, a, FFTW_BACKWARD, FFTW_ESTIMATE);
    for (size_t i = 0; i < N; i++) {
        a[i][0] = i < m ? x[i].real() : 0.f; a[i][1] = i < m ? x[i].imag() : 0.f;
        b[i][0] = i < m ? ref[i].real() : 0.f; b[i][1] = i < m ? ref[i].imag() : 0.f;
    }
    fftwf_execute(pa);
    fftwf_execute(pb);
    for (size_t i = 0; i < N; i++) {                          // a = X conj(R)
        const float xr = a[i][0], xi = a[i][1], rr = b[i][0], ri = b[i][1];
        a[i][0] = xr * rr + xi * ri;
        a[i][1] = xi * rr - xr * ri;
    }
    fftwf_execute(pi);
    std::vector<float> mag(N);
    for (size_t i = 0; i < N; i++) mag[i] = std::hypot(a[i][0], a[i][1]);
    fftwf_destroy_plan(pa); fftwf_destroy_plan(pb); fftwf_destroy_plan(pi);
    fftwf_free(a); fftwf_free(b);
    const size_t k = (size_t)(std::max_element(mag.begin(), mag.end()) - mag.begin());
    float second = 0;
    for (size_t i = 0; i < N; i++) {
        const size_t d = i > k ? i - k : k - i;
        if (std::min(d, N - d) > 8) second = std::max(second, mag[i]);
    }
    std::vector<float> srt(mag);
    std::nth_element(srt.begin(), srt.begin() + (long)(N / 2), srt.end());
    const float med = srt[N / 2];
    *lag_out = k < N / 2 ? (long)k : (long)k - (long)N;       // circular index -> signed lag
    return mag[k] > 0.f && mag[k] > 8.0f * med && mag[k] > 1.5f * second;
}

}  // namespace mon
