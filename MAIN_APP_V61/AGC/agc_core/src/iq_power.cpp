#include "agc/iq_power.hpp"

#include <algorithm>
#include <cmath>
#include <cstdlib>

namespace agc {

namespace {
constexpr double kTwo31 = 2147483648.0;   // 2^31
constexpr double kFullScale = 32768.0;

IqMeasurement finish(double sum, double peak, std::size_t n, double clip_dbfs) {
    IqMeasurement m;
    m.n = n;
    if (n == 0 || sum == 0) return m;
    m.dbfs = 10.0 * std::log10(sum / static_cast<double>(n) / kTwo31);
    m.peak_dbfs = 20.0 * std::log10(peak / kFullScale);
    m.clipped = m.peak_dbfs >= clip_dbfs;
    return m;
}
}  // namespace

IqMeasurement measureSc16(const std::int16_t* iq, std::size_t n, double clip_dbfs) {
    if (!iq) n = 0;
    long double sum = 0;                                   // each term <= 2^30: exact
    int peak = 0;
    for (std::size_t k = 0; k < 2 * n; ++k) {
        const long long v = iq[k];
        sum += static_cast<long double>(v * v);
        peak = std::max(peak, std::abs(static_cast<int>(iq[k])));
    }
    return finish(static_cast<double>(sum), peak, n, clip_dbfs);
}

IqMeasurement measureFc32(const std::complex<float>* iq, std::size_t n, double clip_dbfs) {
    if (!iq) n = 0;
    double sum = 0, peak = 0;
    for (std::size_t k = 0; k < n; ++k) {
        const double i = iq[k].real() * kFullScale, q = iq[k].imag() * kFullScale;   // int16 counts
        sum += i * i + q * q;
        peak = std::max(peak, std::max(std::fabs(i), std::fabs(q)));
    }
    return finish(sum, peak, n, clip_dbfs);
}

Command updateWithIq(RffeAgc& agc, double freq_hz, const IqMeasurement& m) {
    if (m.dbfs) return agc.update(freq_hz, *m.dbfs);
    if (const auto last = agc.lastCommand(freq_hz)) {      // nothing measured: keep what is in use
        Command k = *last;
        k.action = Action::Keep;
        k.input_power_dbm.reset();
        return k;
    }
    return agc.firstFrame(freq_hz);
}

}  // namespace agc
