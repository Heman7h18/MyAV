// Small DSP blocks of the monitoring chain, ported from the GNU Radio blocks mon_server.py used:
//   single_pole_iir_filter_cc + sub_cc  (DC removal)   and   firdes.low_pass + fir_filter_ccf(decim)  (lane 1 200 kHz view)
#pragma once
#include <complex>
#include <cstddef>
#include <vector>

namespace mon {

typedef std::complex<float> cf32;

// firdes.low_pass(1.0, fs, cutoff, transition_width) with a Hamming window (GNU Radio's design, DC gain 1).
std::vector<float> lowpass_taps(double fs, double cutoff, double transition);

// y = x - single_pole_lowpass(x), lowpass: s += alpha * (x - s). Runs continuously across looks.
class DcBlocker {
public:
    explicit DcBlocker(float alpha) : a_(alpha), s_(0, 0) {}
    void process(const cf32* in, cf32* out, size_t n);
private:
    float a_;
    cf32 s_;
};

// FIR low-pass + decimation, streaming (state carried between calls).
class FirDecimator {
public:
    FirDecimator(const std::vector<float>& taps, int decim);
    void process(const cf32* in, size_t n, std::vector<cf32>& out);   // appends to out
    void reset() { buf_.assign(taps_.size() - 1, cf32(0, 0)); }       // forget the history (a new look starts)
private:
    std::vector<float> taps_;
    int d_;
    std::vector<cf32> buf_;
};

}  // namespace mon
