#include "agc/packet.hpp"

#include <cmath>
#include <cstdio>
#include <stdexcept>

namespace agc {

const char* toString(PacketType t) {
    switch (t) {
        case PacketType::Lna: return "LNA";
        case PacketType::Dca: return "DCA";
        case PacketType::Gain: return "GAIN";
    }
    return "?";
}

std::uint32_t loHalfFromHz(double lo_hz) {
    const double r = std::round(lo_hz);
    if (std::fabs(lo_hz - r) > 1e-3 || r < 0 || r > 2.0 * 4294967295.0)
        throw std::invalid_argument("LO out of range for the packet: " + std::to_string(lo_hz) + " Hz");
    const auto hz = static_cast<std::uint64_t>(r);
    if (hz % 2 != 0) throw std::invalid_argument("LO must be an even number of Hz: " + std::to_string(hz));
    return static_cast<std::uint32_t>(hz / 2);
}

PacketBytes encode(const Packet& p) {
    PacketBytes b{};
    b[0] = static_cast<std::uint8_t>((static_cast<std::uint8_t>(p.type) << 6) | (p.seq & 0x3F));
    for (int i = 0; i < 4; ++i) b[1 + i] = static_cast<std::uint8_t>(p.lo_half >> (8 * i));   // little-endian
    b[5] = p.payload;
    return b;
}

std::optional<Packet> decode(const PacketBytes& b) {
    const std::uint8_t t = b[0] >> 6;
    if (t == 0) return std::nullopt;
    Packet p;
    p.type = static_cast<PacketType>(t);
    p.seq = b[0] & 0x3F;
    p.lo_half = 0;
    for (int i = 0; i < 4; ++i) p.lo_half |= static_cast<std::uint32_t>(b[1 + i]) << (8 * i);
    p.payload = b[5];
    switch (p.type) {
        case PacketType::Lna:
            if (p.payload != 0x0 && p.payload != 0x4 && p.payload != 0x6 && p.payload != 0x7 && p.payload != 0xF)
                return std::nullopt;
            break;
        case PacketType::Dca:
            if (p.payload > 63) return std::nullopt;
            break;
        case PacketType::Gain:
            if (p.payload > 198) return std::nullopt;
            break;
    }
    return p;
}

DecisionPackets encodeDecision(const Command& cmd, std::uint8_t seq, double lo_hz) {
    const std::uint32_t lo_half = loHalfFromHz(lo_hz);
    const long gain_x2 = std::lround(cmd.usrp_gain_setting * 2.0);
    if (gain_x2 < 0 || gain_x2 > 198)
        throw std::invalid_argument("2945 gain setting out of packet range: " + std::to_string(cmd.usrp_gain_setting));
    if (cmd.dca_code > 63) throw std::invalid_argument("DCA code out of range");

    DecisionPackets d;
    d.packets = {Packet{PacketType::Lna, static_cast<std::uint8_t>(seq & 0x3F), lo_half, cmd.lna_bits},
                 Packet{PacketType::Dca, static_cast<std::uint8_t>(seq & 0x3F), lo_half, cmd.dca_code},
                 Packet{PacketType::Gain, static_cast<std::uint8_t>(seq & 0x3F), lo_half,
                        static_cast<std::uint8_t>(gain_x2)}};
    for (int i = 0; i < 3; ++i) d.bytes[i] = encode(d.packets[i]);
    return d;
}

std::string toHex(const PacketBytes& b) {
    char s[3 * 6];
    std::snprintf(s, sizeof s, "%02X %02X %02X %02X %02X %02X", b[0], b[1], b[2], b[3], b[4], b[5]);
    return s;
}

}  // namespace agc
