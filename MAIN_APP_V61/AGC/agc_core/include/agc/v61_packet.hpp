#pragma once

// FPGA -> scheduler packet (v6.1 MON & DF, 32-bit CHDR payload words), as described in
// v61_mon_df_packet_explorer.html (v6/rtl/v61/DESIGN.md, v61/host/v6_packet.hpp), and how it becomes the
// AGC's input.
//
//   W0  [31:24] magic  0xA6 = v6.1 DF / channel, 0xA7 = v6.1 MON raw band, 0xA5 = legacy v6.0
//       [23:16] lane   antenna 0..3 (one RFFE chain = one RffeAgc per lane)
//       [15:0]  0
//   W1  [31:0]  LO / 2 Hz                              -> AGC frequency key = 2 x W1
//   W2  4 x 8 bit slots [31:24] slot 0 .. [7:0] slot 3: active channel numbers 0..3 ascending, 0xFF empty;
//       A7: FE FF FF FF (slot 0 = whole lane band)
//   W3  [31:0]  frame counter (A6) / sample counter (A7)         (not in A5)
//   W4  4 x 8 bit dBFS code per slot, dBFS = -0.5 x code, 0xFF empty  (not in A5)
//       -> decoded for logging only, NOT used by the AGC
//   IQ  words I[31:16] Q[15:0], int16; k active slots interleaved: sample m of slot s = IQ word m*k + s
//       (confirmed: s1 ch_a, s1 ch_b, ..., s2 ch_a, s2 ch_b, ... in slot order)
//       (A6/A7 at most 347 words, A5 349)
//
// AGC input: dBFS = 10 log10(mean(I^2+Q^2) / 2^31) on the IQ of each active slot (iq_power.hpp); one value
// per lane drives the AGC: the strongest slot (decided, default) - Total is kept as an option only.

#include "agc/agc.hpp"
#include "agc/iq_power.hpp"

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace agc {

constexpr std::uint8_t kMagicDf = 0xA6;
constexpr std::uint8_t kMagicMon = 0xA7;
constexpr std::uint8_t kMagicLegacy = 0xA5;

struct V61Packet {
    std::uint8_t magic = 0;
    std::uint8_t lane = 0;
    std::uint32_t lo_half = 0;                      // W1
    std::array<std::uint8_t, 4> slots{};            // W2 bytes, slot 0 first
    int k = 0;                                      // number of active slots
    std::optional<std::uint32_t> index;             // W3 (empty for A5)
    std::array<std::optional<double>, 4> w4_dbfs;   // W4 decoded per slot (empty = 0xFF or A5) - not used by the AGC
    std::vector<std::vector<std::int16_t>> iq;      // per active slot: I0 Q0 I1 Q1 ...

    double loHz() const { return 2.0 * static_cast<double>(lo_half); }
    int headerWords() const { return magic == kMagicLegacy ? 3 : 5; }
};

struct V61Parse {
    std::optional<V61Packet> packet;   // empty = rejected, see error
    std::string error;
};

// words: the CHDR payload as 32-bit words in host order (W0 first).
V61Parse parseV61(const std::uint32_t* words, std::size_t n_words);
// bytes: the same payload as raw bytes. Confirmed: each 32-bit word is sent MSB first (big-endian),
// e.g. W0 = 0xA6020000 arrives as A6 02 00 00. big_endian = false only for tests / other sources.
V61Parse parseV61Bytes(const std::uint8_t* bytes, std::size_t n_bytes, bool big_endian = true);

// Build a packet (for tests, demos and simulators). iq_per_slot[s] = I0 Q0 I1 Q1 ... of active slot s, all
// the same length. w4 codes are written from w4_dbfs (0xFF where empty); A5 has no W3 / W4.
std::vector<std::uint32_t> buildV61(std::uint8_t magic, std::uint8_t lane, double lo_hz,
                                    const std::vector<std::uint8_t>& channels, std::uint32_t index,
                                    const std::array<std::optional<double>, 4>& w4_dbfs,
                                    const std::vector<std::vector<std::int16_t>>& iq_per_slot);

enum class SlotPolicy { Strongest, Total };
const char* toString(SlotPolicy p);

struct AgcInput {
    std::uint8_t lane = 0;
    double lo_hz = 0;                          // AGC frequency key
    std::optional<std::uint32_t> index;        // W3, to tie the AGC decision to the capture
    std::array<IqMeasurement, 4> per_slot;     // formula on each active slot's IQ
    IqMeasurement level;                       // the value given to the AGC
    int slot_used = -1;                        // Strongest: the slot used; Total: -1
};

AgcInput agcInputFromV61(const V61Packet& p, SlotPolicy policy = SlotPolicy::Strongest);

// Parse result -> AGC. The scheduler keeps one RffeAgc per lane and passes the one for p.lane.
Command updateFromV61(RffeAgc& agc, const V61Packet& p, SlotPolicy policy = SlotPolicy::Strongest,
                      AgcInput* input_out = nullptr);

}  // namespace agc
