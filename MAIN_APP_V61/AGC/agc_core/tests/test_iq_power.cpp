// dBFS = 10 log10(mean(I^2+Q^2) / 2^31) from the IQ - the AGC's only level input.
#include "agc/iq_power.hpp"
#include "test_framework.hpp"

#include <cmath>
#include <vector>

using namespace agc;

namespace {
constexpr double kPi = 3.14159265358979323846;
CompTable comp() { return CompTable::loadCsv(std::string(AGC_PROJECT_ROOT) + "/config/gain_compensation.csv"); }

std::vector<std::int16_t> constIq(std::int16_t i, std::int16_t q, std::size_t n) {
    std::vector<std::int16_t> v(2 * n);
    for (std::size_t m = 0; m < n; ++m) { v[2 * m] = i; v[2 * m + 1] = q; }
    return v;
}
// complex tone, amplitude a (1.0 = 32768 counts)
std::vector<std::complex<float>> toneFc32(double a, std::size_t n = 2048) {
    std::vector<std::complex<float>> x(n);
    for (std::size_t m = 0; m < n; ++m) {
        const double ph = 2 * kPi * 0.0195 * double(m);
        x[m] = {float(a * std::cos(ph)), float(a * std::sin(ph))};
    }
    return x;
}
}  // namespace

AGC_TEST(formula_reference_values) {
    auto v = constIq(16384, 16384, 100);                 // mean(I^2+Q^2) = 2^29 -> -6.0206
    EXPECT_NEAR(*measureSc16(v.data(), 100).dbfs, 10 * std::log10(0.25), 1e-12);
    v = constIq(16384, 0, 100);                          // 2^28 -> -9.0309
    EXPECT_NEAR(*measureSc16(v.data(), 100).dbfs, 10 * std::log10(0.125), 1e-12);
    v = constIq(-32768, -32768, 10);                     // both at full scale -> 0 dBFS, clipped
    const IqMeasurement fs = measureSc16(v.data(), 10);
    EXPECT_NEAR(*fs.dbfs, 0.0, 1e-12);
    EXPECT_NEAR(fs.peak_dbfs, 0.0, 1e-12);
    EXPECT_TRUE(fs.clipped);
    const auto x = toneFc32(1.0);                        // full-scale complex sine -> -3.01 dBFS
    EXPECT_NEAR(*measureFc32(x.data(), x.size()).dbfs, -10 * std::log10(2.0), 1e-5);
    const auto y = toneFc32(0.1);
    EXPECT_FALSE(measureFc32(y.data(), y.size()).clipped);
}

AGC_TEST(no_iq_gives_no_value) {
    EXPECT_FALSE(measureSc16(nullptr, 0).dbfs.has_value());
    const auto z = constIq(0, 0, 50);
    EXPECT_FALSE(measureSc16(z.data(), 50).dbfs.has_value());
}

AGC_TEST(sc16_and_fc32_agree) {
    const auto x = toneFc32(0.3);
    std::vector<std::int16_t> s(2 * x.size());
    std::vector<std::complex<float>> back(x.size());
    for (std::size_t m = 0; m < x.size(); ++m) {
        s[2 * m] = std::int16_t(std::lround(x[m].real() * 32768.0));
        s[2 * m + 1] = std::int16_t(std::lround(x[m].imag() * 32768.0));
        back[m] = {s[2 * m] / 32768.0f, s[2 * m + 1] / 32768.0f};
    }
    EXPECT_NEAR(*measureSc16(s.data(), x.size()).dbfs, *measureFc32(back.data(), back.size()).dbfs, 1e-9);
}

AGC_TEST(update_with_iq_minus90_example) {
    RffeAgc a(comp());                                                 // fs_dbm = 10
    a.firstFrame(446e6);                                               // lookup G 26.5
    const auto x = toneFc32(std::pow(10.0, (-76.5 + 10 * std::log10(2.0)) / 20));   // reads -76.5 dBFS
    IqMeasurement m;
    const Command c1 = updateWithIqFc32(a, 446e6, x.data(), x.size(), &m);
    EXPECT_NEAR(*m.dbfs, -76.5, 1e-3);                                 // + 10 -> ADC -66.5 dBm
    EXPECT_NEAR(*c1.input_power_dbm, -90, 1e-3);
    EXPECT_NEAR(c1.rffe_gain_db, 83, 0);
    EXPECT_EQ(c1.lna_word, std::string("1111"));

    const Command c2 = updateWithIqSc16(a, 446e6, nullptr, 0, &m);     // no IQ: AGC not run
    EXPECT_TRUE(c2.action == Action::Keep);
    EXPECT_NEAR(c2.rffe_gain_db, 83, 0);
}
