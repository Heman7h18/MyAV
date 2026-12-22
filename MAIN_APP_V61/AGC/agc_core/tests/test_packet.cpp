// The agreed 6-byte packet format (include/agc/packet.hpp).
#include "agc/packet.hpp"
#include "test_framework.hpp"

#include <stdexcept>

using namespace agc;

namespace {
CompTable comp() { return CompTable::loadCsv(std::string(AGC_PROJECT_ROOT) + "/config/gain_compensation.csv"); }
}  // namespace

AGC_TEST(lo_half_matches_agreed_example) {
    EXPECT_EQ(loHalfFromHz(446105006.0), 0x0D4B82D7u);       // 446,105,006 / 2 = 223,052,503
    EXPECT_EQ(loHalfFromHz(8589934590.0), 0xFFFFFFFFu);      // top of the range, 8.59 GHz
    EXPECT_EQ(loHalfFromHz(5795e6), 2897500000u);
    bool odd = false, big = false;
    try { loHalfFromHz(446105007.0); } catch (const std::invalid_argument&) { odd = true; }
    try { loHalfFromHz(8589934592.0); } catch (const std::invalid_argument&) { big = true; }
    EXPECT_TRUE(odd);
    EXPECT_TRUE(big);
}

AGC_TEST(decision_packets_match_agreed_bytes) {
    RffeAgc a(comp());
    a.firstFrame(446e6);
    const Command c = a.update(446e6, -66.5 - 10.0);                 // ADC -66.5 dBm (-90 dBm in): LNA 1111, DCA 5, 2945 26
    const DecisionPackets d = encodeDecision(c, 1, 446105006.0);
    EXPECT_EQ(toHex(d.bytes[0]), std::string("41 D7 82 4B 0D 0F"));
    EXPECT_EQ(toHex(d.bytes[1]), std::string("81 D7 82 4B 0D 0A"));
    EXPECT_EQ(toHex(d.bytes[2]), std::string("C1 D7 82 4B 0D 34"));
}

AGC_TEST(decode_round_trip_and_rejects) {
    RffeAgc a(comp());
    const Command c = a.firstFrame(5.795e9);
    const DecisionPackets d = encodeDecision(c, 63);
    for (int i = 0; i < 3; ++i) {
        const auto p = decode(d.bytes[i]);
        EXPECT_TRUE(p.has_value());
        if (!p) continue;
        EXPECT_TRUE(p->type == d.packets[i].type);
        EXPECT_EQ(p->seq, 63);
        EXPECT_NEAR(p->loHz(), 5.795e9, 0);
        EXPECT_EQ(p->payload, d.packets[i].payload);
    }
    EXPECT_FALSE(decode(PacketBytes{0x01, 0, 0, 0, 0, 0}).has_value());         // type 00
    EXPECT_FALSE(decode(PacketBytes{0x41, 0, 0, 0, 0, 0x05}).has_value());      // LNA 0101 not allowed
    EXPECT_FALSE(decode(PacketBytes{0x81, 0, 0, 0, 0, 64}).has_value());        // DCA > 63
    EXPECT_FALSE(decode(PacketBytes{0xC1, 0, 0, 0, 0, 199}).has_value());       // gain > 198
    EXPECT_TRUE(decode(PacketBytes{0xC1, 0, 0, 0, 0, 198}).has_value());        // 99 dB ok
}

AGC_TEST(seq_wraps_at_64) {
    EXPECT_EQ(nextSeq(63), 0);
    EXPECT_TRUE(seqNewer(0, 63));        // 63 -> 0 is newer
    EXPECT_TRUE(seqNewer(9, 7));         // gap: 8 lost, 9 still newer
    EXPECT_FALSE(seqNewer(8, 9));        // stale
    EXPECT_FALSE(seqNewer(5, 5));        // same decision
    EXPECT_EQ(seqDistance(5, 5), 0);
}
