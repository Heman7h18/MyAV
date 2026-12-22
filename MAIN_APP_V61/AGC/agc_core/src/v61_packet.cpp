#include "agc/v61_packet.hpp"

#include "agc/packet.hpp"   // loHalfFromHz

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace agc {

namespace {
V61Parse fail(const std::string& e) { return V61Parse{std::nullopt, e}; }
std::uint8_t byteOf(std::uint32_t w, int slot) { return static_cast<std::uint8_t>(w >> (24 - 8 * slot)); }
}  // namespace

const char* toString(SlotPolicy p) { return p == SlotPolicy::Strongest ? "strongest" : "total"; }

V61Parse parseV61(const std::uint32_t* w, std::size_t n) {
    if (!w || n < 3) return fail("packet shorter than the header");
    V61Packet p;
    p.magic = static_cast<std::uint8_t>(w[0] >> 24);
    if (p.magic != kMagicDf && p.magic != kMagicMon && p.magic != kMagicLegacy)
        { char m[48]; std::snprintf(m, sizeof m, "unknown magic 0x%02X", p.magic); return fail(m); }
    p.lane = static_cast<std::uint8_t>(w[0] >> 16);
    if (p.lane > 3) return fail("lane > 3");
    const std::size_t hdr = static_cast<std::size_t>(p.headerWords());
    if (n < hdr) return fail("packet shorter than the header");
    p.lo_half = w[1];

    for (int s = 0; s < 4; ++s) p.slots[s] = byteOf(w[2], s);
    if (p.magic == kMagicMon) {
        if (w[2] != 0xFEFFFFFFu) return fail("A7 packet without the FE FF FF FF raw marker in W2");
        p.k = 1;
    } else {
        int prev = -1;
        bool ended = false;
        for (int s = 0; s < 4; ++s) {
            const std::uint8_t c = p.slots[s];
            if (c == 0xFF) { ended = true; continue; }
            if (ended) return fail("W2: active slot after an empty slot");
            if (c > 3 || static_cast<int>(c) <= prev) return fail("W2: channels must be 0..3 in ascending order");
            prev = c;
            ++p.k;
        }
        if (p.k == 0) return fail("W2: no active channel");
    }

    if (p.magic != kMagicLegacy) {
        p.index = w[3];
        for (int s = 0; s < 4; ++s) {
            const std::uint8_t code = byteOf(w[4], s);
            if (code != 0xFF) p.w4_dbfs[s] = -0.5 * code;
        }
    }

    const std::size_t n_iq = n - hdr;
    if (n_iq % static_cast<std::size_t>(p.k) != 0)
        return fail("IQ word count " + std::to_string(n_iq) + " is not a multiple of k = " + std::to_string(p.k));
    const std::size_t frames = n_iq / static_cast<std::size_t>(p.k);
    p.iq.assign(static_cast<std::size_t>(p.k), std::vector<std::int16_t>(2 * frames));
    for (std::size_t m = 0; m < frames; ++m)
        for (int s = 0; s < p.k; ++s) {
            const std::uint32_t word = w[hdr + m * static_cast<std::size_t>(p.k) + static_cast<std::size_t>(s)];
            p.iq[s][2 * m] = static_cast<std::int16_t>(word >> 16);          // I [31:16]
            p.iq[s][2 * m + 1] = static_cast<std::int16_t>(word & 0xFFFF);   // Q [15:0]
        }
    return V61Parse{p, ""};
}

V61Parse parseV61Bytes(const std::uint8_t* b, std::size_t n_bytes, bool big_endian) {
    if (!b || n_bytes % 4 != 0) return fail("byte count is not a multiple of 4");
    std::vector<std::uint32_t> w(n_bytes / 4);
    for (std::size_t i = 0; i < w.size(); ++i) {
        const std::uint8_t* q = b + 4 * i;
        w[i] = big_endian ? (std::uint32_t(q[0]) << 24 | std::uint32_t(q[1]) << 16 | std::uint32_t(q[2]) << 8 | q[3])
                          : (std::uint32_t(q[3]) << 24 | std::uint32_t(q[2]) << 16 | std::uint32_t(q[1]) << 8 | q[0]);
    }
    return parseV61(w.data(), w.size());
}

std::vector<std::uint32_t> buildV61(std::uint8_t magic, std::uint8_t lane, double lo_hz,
                                    const std::vector<std::uint8_t>& channels, std::uint32_t index,
                                    const std::array<std::optional<double>, 4>& w4_dbfs,
                                    const std::vector<std::vector<std::int16_t>>& iq_per_slot) {
    std::vector<std::uint32_t> w;
    w.push_back(std::uint32_t(magic) << 24 | std::uint32_t(lane) << 16);
    w.push_back(loHalfFromHz(lo_hz));
    std::uint32_t w2 = 0;
    for (int s = 0; s < 4; ++s) {
        const std::uint8_t c = magic == kMagicMon ? (s == 0 ? 0xFE : 0xFF)
                                                  : (s < int(channels.size()) ? channels[s] : 0xFF);
        w2 |= std::uint32_t(c) << (24 - 8 * s);
    }
    w.push_back(w2);
    if (magic != kMagicLegacy) {
        w.push_back(index);
        std::uint32_t w4 = 0;
        for (int s = 0; s < 4; ++s) {
            std::uint8_t code = 0xFF;
            if (w4_dbfs[s]) code = static_cast<std::uint8_t>(std::clamp(std::lround(-2.0 * *w4_dbfs[s]), 0L, 254L));
            w4 |= std::uint32_t(code) << (24 - 8 * s);
        }
        w.push_back(w4);
    }
    const std::size_t k = iq_per_slot.size();
    const std::size_t frames = k ? iq_per_slot[0].size() / 2 : 0;
    for (std::size_t m = 0; m < frames; ++m)
        for (std::size_t s = 0; s < k; ++s)
            w.push_back(std::uint32_t(std::uint16_t(iq_per_slot[s][2 * m])) << 16 |
                        std::uint16_t(iq_per_slot[s][2 * m + 1]));
    return w;
}

AgcInput agcInputFromV61(const V61Packet& p, SlotPolicy policy) {
    AgcInput in;
    in.lane = p.lane;
    in.lo_hz = p.loHz();
    in.index = p.index;
    for (int s = 0; s < p.k; ++s) in.per_slot[s] = measureSc16(p.iq[s].data(), p.iq[s].size() / 2);

    if (policy == SlotPolicy::Strongest) {
        for (int s = 0; s < p.k; ++s)
            if (in.per_slot[s].dbfs && (in.slot_used < 0 || *in.per_slot[s].dbfs > *in.per_slot[in.slot_used].dbfs))
                in.slot_used = s;
        if (in.slot_used >= 0) in.level = in.per_slot[in.slot_used];
    } else {                                                   // total: sum of the slot powers
        double lin = 0;
        for (int s = 0; s < p.k; ++s) {
            const IqMeasurement& m = in.per_slot[s];
            in.level.n += m.n;
            if (!m.dbfs) continue;
            lin += std::pow(10.0, *m.dbfs / 10.0);
            in.level.peak_dbfs = std::max(in.level.peak_dbfs, m.peak_dbfs);
            in.level.clipped = in.level.clipped || m.clipped;
        }
        if (lin > 0) in.level.dbfs = 10.0 * std::log10(lin);
    }
    return in;
}

Command updateFromV61(RffeAgc& agc, const V61Packet& p, SlotPolicy policy, AgcInput* input_out) {
    const AgcInput in = agcInputFromV61(p, policy);
    if (input_out) *input_out = in;
    return updateWithIq(agc, in.lo_hz, in.level);
}

}  // namespace agc
