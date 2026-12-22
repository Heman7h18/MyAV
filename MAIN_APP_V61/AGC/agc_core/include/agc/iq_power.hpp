#pragma once

// dBFS from the IQ of the capture - the only level input of the AGC (the FPGA's own dBFS, W4 of the
// v6.1 packet, is not used):
//
//     dBFS = 10 log10( mean(I^2 + Q^2) / 2^31 )        I, Q = int16 counts (-32768 .. 32767)
//     ADC dBm = dBFS + 10                              (agc::Params::fs_dbm, agreed)
//
// 2^31 = 32768^2 + 32768^2 (I and Q both at full scale). A full-scale complex sine reads -3.01 dBFS.
// The formula measures the TOTAL power in the capture bandwidth: tone + noise + spurs + any other
// signal. It equals the tone level only when the tone dominates the band.

#include "agc/agc.hpp"

#include <complex>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace agc {

struct IqMeasurement {
    std::optional<double> dbfs;   // empty: no IQ, or all samples 0 -> the AGC is not run
    double peak_dbfs = -300;      // 20 log10(max |I| or |Q| / 32768)
    bool clipped = false;         // a sample reached full scale: the real signal is stronger than dbfs
    std::size_t n = 0;            // I/Q pairs
};

// int16 IQ interleaved I0 Q0 I1 Q1 ... (n_complex pairs)
IqMeasurement measureSc16(const std::int16_t* iq_interleaved, std::size_t n_complex, double clip_dbfs = -0.1);
// float IQ, 1.0 = full scale (= int16 / 32768, like UHD fc32); same formula on the counts
IqMeasurement measureFc32(const std::complex<float>* iq, std::size_t n, double clip_dbfs = -0.1);

// Run the AGC with the measured dBFS. With no dBFS the AGC is not run: the command now in use for this
// frequency is returned with action Keep (first visit: the lookup command).
Command updateWithIq(RffeAgc& agc, double freq_hz, const IqMeasurement& m);

inline Command updateWithIqSc16(RffeAgc& agc, double freq_hz, const std::int16_t* iq, std::size_t n_complex,
                                IqMeasurement* out = nullptr) {
    const IqMeasurement m = measureSc16(iq, n_complex);
    if (out) *out = m;
    return updateWithIq(agc, freq_hz, m);
}
inline Command updateWithIqFc32(RffeAgc& agc, double freq_hz, const std::complex<float>* iq, std::size_t n,
                                IqMeasurement* out = nullptr) {
    const IqMeasurement m = measureFc32(iq, n);
    if (out) *out = m;
    return updateWithIq(agc, freq_hz, m);
}

}  // namespace agc
