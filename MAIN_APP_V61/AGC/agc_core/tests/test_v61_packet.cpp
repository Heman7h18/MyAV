// FPGA -> scheduler v6.1 packet (v61_mon_df_packet_explorer.html) -> AGC input.
#include "agc/v61_packet.hpp"
#include "test_framework.hpp"

#include <cmath>
#include <vector>

using namespace agc;

namespace {
CompTable comp() { return CompTable::loadCsv(std::string(AGC_PROJECT_ROOT) + "/config/gain_compensation.csv"); }

// int16 complex tone reading `dbfs` with 10 log10(mean(I^2+Q^2)/2^31), n samples
std::vector<std::int16_t> tone16(double dbfs, std::size_t n = 347) {
    const double amp = 32768.0 * std::pow(10.0, (dbfs + 10 * std::log10(2.0)) / 20.0);
    std::vector<std::int16_t> x(2 * n);
    for (std::size_t m = 0; m < n; ++m) {
        const double a = 2 * 3.14159265358979323846 * 0.0195 * double(m);
        x[2 * m] = std::int16_t(std::lround(amp * std::cos(a)));
        x[2 * m + 1] = std::int16_t(std::lround(amp * std::sin(a)));
    }
    return x;
}
const std::array<std::optional<double>, 4> kNoW4{};
}  // namespace

AGC_TEST(v61_header_words_match_explorer) {
    // explorer defaults: A6, lane 0, LO 2437 MHz, ch0 + ch1 open, frame 104, W4 -32.5 dBFS (code 65)
    const auto w = buildV61(kMagicDf, 0, 2437e6, {0, 1}, 104, {-32.5, -32.5, std::nullopt, std::nullopt},
                            {tone16(-30, 4), tone16(-40, 4)});
    EXPECT_EQ(w[0], 0xA6000000u);
    EXPECT_EQ(w[1], 1218500000u);                        // 2437 MHz / 2
    EXPECT_EQ(w[2], 0x0001FFFFu);
    EXPECT_EQ(w[3], 104u);
    EXPECT_EQ(w[4], 0x4141FFFFu);
    EXPECT_EQ(w.size(), 5u + 2 * 4);                     // 5 header + 4 frames x 2 channels

    const V61Parse r = parseV61(w.data(), w.size());
    EXPECT_TRUE(r.packet.has_value());
    if (!r.packet) return;
    const V61Packet& p = *r.packet;
    EXPECT_EQ(p.magic, kMagicDf);
    EXPECT_EQ(p.lane, 0);
    EXPECT_NEAR(p.loHz(), 2437e6, 0);
    EXPECT_EQ(p.k, 2);
    EXPECT_EQ(*p.index, 104u);
    EXPECT_NEAR(*p.w4_dbfs[0], -32.5, 0);
    EXPECT_FALSE(p.w4_dbfs[2].has_value());
}

AGC_TEST(v61_iq_deinterleave_by_slot) {
    // slot 0 samples (I,Q) = (10+m, 20+m), slot 1 = (-10-m, -20-m); IQ word m*k + s
    std::vector<std::int16_t> s0, s1;
    for (int m = 0; m < 5; ++m) {
        s0.push_back(std::int16_t(10 + m)); s0.push_back(std::int16_t(20 + m));
        s1.push_back(std::int16_t(-10 - m)); s1.push_back(std::int16_t(-20 - m));
    }
    const auto w = buildV61(kMagicDf, 2, 446e6, {1, 3}, 7, kNoW4, {s0, s1});
    EXPECT_EQ(w[5], (std::uint32_t(10) << 16) | 20u);                 // frame 0 slot 0
    EXPECT_EQ(w[6], (std::uint32_t(std::uint16_t(-10)) << 16) | std::uint16_t(-20));   // frame 0 slot 1
    const auto p = parseV61(w.data(), w.size()).packet;
    EXPECT_TRUE(p.has_value());
    if (!p) return;
    EXPECT_EQ(p->lane, 2);
    EXPECT_TRUE(p->iq[0] == s0);
    EXPECT_TRUE(p->iq[1] == s1);
}

AGC_TEST(v61_mon_and_legacy) {
    const auto mon = buildV61(kMagicMon, 1, 446e6, {}, 123456, {-20.0, std::nullopt, std::nullopt, std::nullopt},
                              {tone16(-20, 10)});
    EXPECT_EQ(mon[2], 0xFEFFFFFFu);
    auto p = parseV61(mon.data(), mon.size()).packet;
    EXPECT_TRUE(p && p->k == 1 && *p->index == 123456u && p->iq[0].size() == 20);

    const auto leg = buildV61(kMagicLegacy, 0, 446e6, {0}, 0, kNoW4, {tone16(-20, 10)});
    EXPECT_EQ(leg.size(), 3u + 10);                       // 3 header words, no W3 / W4
    p = parseV61(leg.data(), leg.size()).packet;
    EXPECT_TRUE(p && p->k == 1 && !p->index && !p->w4_dbfs[0]);
}

AGC_TEST(v61_rejects_bad_packets) {
    auto w = buildV61(kMagicDf, 0, 446e6, {0, 1}, 1, kNoW4, {tone16(-20, 4), tone16(-20, 4)});
    std::vector<std::uint32_t> bad = w;
    bad[0] = 0xB6000000u;                                   // unknown magic
    EXPECT_FALSE(parseV61(bad.data(), bad.size()).packet.has_value());
    bad = w;
    bad[2] = 0x0100FFFFu;                                   // channels not ascending
    EXPECT_FALSE(parseV61(bad.data(), bad.size()).packet.has_value());
    bad = w;
    bad[2] = 0x00FF01FFu;                                   // active slot after an empty one
    EXPECT_FALSE(parseV61(bad.data(), bad.size()).packet.has_value());
    bad = w;
    bad.push_back(0);                                       // 9 IQ words with k = 2
    EXPECT_FALSE(parseV61(bad.data(), bad.size()).packet.has_value());
    EXPECT_FALSE(parseV61(w.data(), 4).packet.has_value()); // shorter than the header
}

AGC_TEST(v61_bytes_both_orders) {
    const auto w = buildV61(kMagicDf, 0, 446e6, {0}, 5, kNoW4, {tone16(-20, 3)});
    std::vector<std::uint8_t> be, le;
    for (const std::uint32_t x : w)
        for (int i = 0; i < 4; ++i) {
            be.push_back(std::uint8_t(x >> (24 - 8 * i)));
            le.push_back(std::uint8_t(x >> (8 * i)));
        }
    const auto a = parseV61Bytes(be.data(), be.size(), true).packet, b = parseV61Bytes(le.data(), le.size(), false).packet;
    EXPECT_TRUE(a && b && a->iq[0] == b->iq[0] && a->loHz() == 446e6);
}

AGC_TEST(v61_slot_policy) {
    const auto w = buildV61(kMagicDf, 0, 446e6, {0, 1}, 1, kNoW4, {tone16(-40), tone16(-30)});
    const V61Packet p = *parseV61(w.data(), w.size()).packet;
    const AgcInput s = agcInputFromV61(p, SlotPolicy::Strongest);
    EXPECT_EQ(s.slot_used, 1);
    EXPECT_NEAR(*s.level.dbfs, -30, 0.02);
    const AgcInput t = agcInputFromV61(p, SlotPolicy::Total);
    EXPECT_NEAR(*t.level.dbfs, 10 * std::log10(1e-4 + 1e-3), 0.02);   // -29.59
    EXPECT_EQ(t.slot_used, -1);
}

AGC_TEST(v61_packet_drives_agc) {
    RffeAgc a(comp());
    a.firstFrame(446e6);                                   // lookup G 26.5 in use
    // -60 dBm at the antenna with G 26.5: ADC -36.5 dBm = -46.5 dBFS
    const auto w = buildV61(kMagicDf, 0, 446e6, {0}, 42, {-10.0, std::nullopt, std::nullopt, std::nullopt},
                            {tone16(-46.5)});
    AgcInput in;
    const Command c = updateFromV61(a, *parseV61(w.data(), w.size()).packet, SlotPolicy::Strongest, &in);
    EXPECT_NEAR(*in.level.dbfs, -46.5, 0.02);              // from the IQ; W4 (-10) ignored
    EXPECT_EQ(*in.index, 42u);
    EXPECT_NEAR(*c.input_power_dbm, -60, 0.05);
    EXPECT_NEAR(c.rffe_gain_db, 53, 0);                    // T = -10 + 60 + 3
    EXPECT_EQ(c.lna_word, std::string("0111"));
    EXPECT_NEAR(c.dca_db, 13, 0);
    EXPECT_NEAR(c.usrp_gain_setting, 26, 0);
}

// Confirmed order: sample 1 of every active channel (in slot order), then sample 2 of every channel, ...
AGC_TEST(v61_iq_order_confirmed_4_channels_and_two) {
    // 4 channels: channel c, sample m -> I = 100*c + m, Q = -(100*c + m)
    std::vector<std::vector<std::int16_t>> four(4);
    for (int c = 0; c < 4; ++c)
        for (int m = 0; m < 3; ++m) {
            four[c].push_back(std::int16_t(100 * c + m));
            four[c].push_back(std::int16_t(-(100 * c + m)));
        }
    const auto w4 = buildV61(kMagicDf, 0, 446e6, {0, 1, 2, 3}, 1, kNoW4, four);
    EXPECT_EQ(w4[2], 0x00010203u);
    // words after the header: s1c0 s1c1 s1c2 s1c3 s2c0 s2c1 ...
    const int expect_I[] = {0, 100, 200, 300, 1, 101, 201, 301, 2, 102, 202, 302};
    for (int i = 0; i < 12; ++i) EXPECT_EQ(std::int16_t(w4[5 + i] >> 16), expect_I[i]);
    const auto p4 = parseV61(w4.data(), w4.size()).packet;
    EXPECT_TRUE(p4 && p4->k == 4);
    if (p4) for (int c = 0; c < 4; ++c) EXPECT_TRUE(p4->iq[c] == four[c]);

    // only channels 2 and 3 active: W2 = 02 03 FF FF, words ch2 ch3 ch2 ch3 ...
    const auto w2 = buildV61(kMagicDf, 0, 446e6, {2, 3}, 1, kNoW4, {four[2], four[3]});
    EXPECT_EQ(w2[2], 0x0203FFFFu);
    const int expect2[] = {200, 300, 201, 301, 202, 302};
    for (int i = 0; i < 6; ++i) EXPECT_EQ(std::int16_t(w2[5 + i] >> 16), expect2[i]);
    const auto p2 = parseV61(w2.data(), w2.size()).packet;
    EXPECT_TRUE(p2 && p2->k == 2 && p2->slots[0] == 2 && p2->slots[1] == 3);
    if (p2) {
        EXPECT_TRUE(p2->iq[0] == four[2]);   // slot 0 = channel 2
        EXPECT_TRUE(p2->iq[1] == four[3]);   // slot 1 = channel 3
    }
}

AGC_TEST(v61_bytes_msb_first_default) {
    // W0 = A6 lane 2, W1 = 446 MHz / 2, W2 = 00 FF FF FF, W3 = 9, W4 = FF.., one IQ word I 0x1234 Q 0xFFF0
    const std::uint8_t b[] = {0xA6, 0x02, 0x00, 0x00, 0x0D, 0x4A, 0xB5, 0xC0, 0x00, 0xFF, 0xFF, 0xFF,
                              0x00, 0x00, 0x00, 0x09, 0xFF, 0xFF, 0xFF, 0xFF, 0x12, 0x34, 0xFF, 0xF0};
    const auto p = parseV61Bytes(b, sizeof b).packet;          // default = MSB first
    EXPECT_TRUE(p.has_value());
    if (!p) return;
    EXPECT_EQ(p->lane, 2);
    EXPECT_NEAR(p->loHz(), 446e6, 0);
    EXPECT_EQ(*p->index, 9u);
    EXPECT_EQ(p->iq[0][0], 0x1234);
    EXPECT_EQ(p->iq[0][1], std::int16_t(-16));
    EXPECT_FALSE(parseV61Bytes(b, sizeof b, false).packet.has_value());   // wrong order -> rejected
}
