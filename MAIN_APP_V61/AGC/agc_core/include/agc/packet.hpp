#pragma once

// AGC output packets: one 6-byte packet per output (LNA word, DCA word, 2945 gain).
//
//   byte 0      type_seq   [7:6] type (01 LNA, 10 DCA, 11 2945 gain; 00 never used)
//                          [5:0] seq  0..63, one counter for all frequencies, +1 per AGC decision,
//                                     the same in the 3 packets of one decision
//   bytes 1..4  lo_half    [31:0] LO / 2 Hz, little-endian (0 .. 8.59 GHz, 2 Hz resolution)
//   byte 5      payload    LNA: bits 3..0 = LNA1..LNA4, 1 = on
//                          DCA: attenuation code 0..63, x 0.5 dB
//                          2945 gain: setting x 2, 0..198 (0 .. 99 dB in 0.5 dB steps)
//
// Example (seq 1, LO 446,105,006 Hz, LNA 1111, DCA 5 dB, 2945 gain 26 dB):
//   LNA   41 D7 82 4B 0D 0F
//   DCA   81 D7 82 4B 0D 0A
//   GAIN  C1 D7 82 4B 0D 34

#include "agc/agc.hpp"

#include <array>
#include <cstdint>
#include <optional>
#include <string>

namespace agc {

enum class PacketType : std::uint8_t { Lna = 1, Dca = 2, Gain = 3 };
const char* toString(PacketType t);

using PacketBytes = std::array<std::uint8_t, 6>;

struct Packet {
    PacketType type = PacketType::Lna;
    std::uint8_t seq = 0;          // 0..63
    std::uint32_t lo_half = 0;     // LO / 2 Hz
    std::uint8_t payload = 0;

    double loHz() const { return 2.0 * lo_half; }
};

// The three packets of one AGC decision, in the order LNA, DCA, GAIN.
struct DecisionPackets {
    std::array<PacketBytes, 3> bytes;
    std::array<Packet, 3> packets;
};

// lo_hz must be even and within 0 .. 8,589,934,590 Hz (throws std::invalid_argument otherwise).
std::uint32_t loHalfFromHz(double lo_hz);

PacketBytes encode(const Packet& p);
// Empty if the bytes are not a valid AGC packet (type 00, LNA word not one of the 5 allowed,
// DCA code > 63, gain > 198).
std::optional<Packet> decode(const PacketBytes& b);

// The 3 packets for a command. lo_hz = the LO the command is for (normally cmd.freq_hz).
DecisionPackets encodeDecision(const Command& cmd, std::uint8_t seq, double lo_hz);
inline DecisionPackets encodeDecision(const Command& cmd, std::uint8_t seq) {
    return encodeDecision(cmd, seq, cmd.freq_hz);
}

// 6-bit seq helpers (wrap 63 -> 0).
inline std::uint8_t nextSeq(std::uint8_t seq) { return static_cast<std::uint8_t>((seq + 1) & 0x3F); }
// 1..31 = a is newer than b, 0 = same decision, 32..63 = a is older (stale) - valid while packets are
// never more than 32 decisions apart.
inline int seqDistance(std::uint8_t a, std::uint8_t b) { return (a - b) & 0x3F; }
inline bool seqNewer(std::uint8_t a, std::uint8_t b) { const int d = seqDistance(a, b); return d >= 1 && d <= 31; }

std::string toHex(const PacketBytes& b);   // "41 D7 82 4B 0D 0F"

}  // namespace agc
