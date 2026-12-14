// v6_packet.hpp -- v6 host: gate packet parser / validator and the per-channel frame demux.
// Packet (BUILD_PLAN B; v6_chan_pkt_gate.v:16-32, 89-95, 310-314; gate_model.py):
//   W0 = {A5, ant[7:0], 16'h0000}; W1 = LO / 2 in Hz (latched at the release); W2 = the packet's channel numbers
//   ascending in [31:24], [23:16], [15:8], [7:0], 8'hFF in the empty slots; then F frames x k words (channels in slot
//   order), F = min(clamp(fcap, 1, 349), floor(349 / k)). A packet closed early by a channel-order error ends where
//   its last stored word was (gate_model.py:9-10): fewer frames, and possibly a partial last frame -- whole frames
//   are kept, the partial words counted (RB_FAULT[4] shows the order error).
// Words are 32 bit: [31:16] I, [15:0] Q. Pure C++14. Local only, 2026-11-16.
// v6.1 image (2026-12-14, v6/rtl/v61/DESIGN.md section 1): 5 header words, cap 347 (fmax k = 347 / 173 / 115 / 86):
//   channelizer W0 = {A6, ant, 0}, W1 LO / 2, W2 slots as v6, W3 = FRAME index of the packet's first frame (ch0s since the
//   arm's core reset), W4 = dBFS code per slot (byte i <-> slot i, FF = empty slot), then F frames x k words;
//   raw W0 = {A7, ant, 0}, W1 LO / 2, W2 = FEFFFFFF, W3 = SAMPLE index of the first sample, W4 = {band code, FF, FF, FF},
//   then 1..347 samples (whole band; the host publishes them on channel 0). dBFS code: dbfs_code() below.
#pragma once
#include <cstddef>
#include <cstdint>
#include <cmath>

namespace v6 {

enum Reject {
    REJ_OK = 0, REJ_SHORT, REJ_MARKER, REJ_ANT, REJ_W0LOW, REJ_SLOTS, REJ_TOO_LONG, REJ_NO_FRAME, REJ_W4,
    REJ_NUM
};
inline const char* reject_name(int r) {
    static const char* n[REJ_NUM] = { "ok", "short", "marker", "ant", "w0low", "slots", "too_long", "no_frame", "w4" };
    return (r >= 0 && r < REJ_NUM) ? n[r] : "?";
}

struct Pkt {                                    // a validated packet (points into the caller's words)
    int k = 0;                                  // open channels in this packet
    uint8_t ch[4] = { 0xFF, 0xFF, 0xFF, 0xFF }; // their numbers, ascending
    uint8_t mask = 0;                           // bit c = channel c present
    int frames = 0;                             // whole frames
    int partial = 0;                            // words of an incomplete last frame (order-error early close)
    uint32_t lo_half = 0;                       // W1
    const uint32_t* iq = nullptr;               // first IQ word (frame 0, slot 0)
    // v6.1 only
    bool raw = false;                           // A7: k 1, ch {0}, frames = samples (whole band on channel 0)
    uint32_t idx = 0;                           // W3: frame index (A6) / sample index (A7)
    uint8_t code[4] = { 0xFF, 0xFF, 0xFF, 0xFF };   // W4 dBFS code per slot (FF = empty)
};

enum PktFmt { FMT_V60 = 0, FMT_V61 = 1 };       // the image's packet format (RB_VERSION register map 1 / 2)

// v6.1 dBFS code, bit-exact port of v6/rtl/v61/model/dbfs_model.py (the RTL's definition): S = sum I^2 + Q^2 over F
// whole frames (raw: samples). L(x) = 256 e + T[m] (e = leading-one position, m = the 8 bits below it), z = 7680 -
// (L(S) - L(F)), code = (24660 z + 2^19) >> 20 clamped 0..254; S = 0 or F = 0 -> 254. 0.5 dB units of -dBFS.
inline int dbfs_lg(uint64_t x) {
    struct Tab { int t[256]; Tab() { for (int m = 0; m < 256; ++m) t[m] = int(std::lround(256.0 * std::log2(1.0 + m / 256.0))); } };
    static const Tab T;                                           // thread-safe one-time init (C++11 static)
    if (x == 0) return 0;
    const int e = 63 - __builtin_clzll(x);
    const uint64_t m = (e >= 8 ? x >> (e - 8) : x << (8 - e)) & 0xFFu;   // the 8 bits below the leading one (== the model's
    return 256 * e + T.t[m];                                             // 40-bit window for every x < 2^40)
}
inline int dbfs_code(uint64_t s, uint64_t f) {
    if (s == 0 || f == 0) return 254;
    const int64_t z = 7680 - (int64_t(dbfs_lg(s)) - int64_t(dbfs_lg(f)));
    const int64_t c = (24660 * z + (int64_t(1) << 19)) >> 20;   // arithmetic shift (the model's >>)
    return c < 0 ? 0 : (c > 254 ? 254 : int(c));
}
inline double dbfs_of_code(int c) { return -0.5 * c; }

// W2 -> channel list. Valid: k >= 1 channel numbers 0..3 strictly ascending, then only 0xFF. Returns k or 0.
inline int parse_slots(uint32_t w2, uint8_t ch[4]) {
    int k = 0; bool tail = false; int prev = -1;
    for (int s = 0; s < 4; ++s) {
        const uint32_t b = (w2 >> (24 - 8 * s)) & 0xFFu;
        if (b == 0xFFu) { tail = true; ch[s] = 0xFF; continue; }
        if (tail || b > 3u || int(b) <= prev) return 0;
        ch[s] = uint8_t(b); prev = int(b); ++k;
    }
    return k;
}

// Validate packet w[0..n) of lane `ant` with the gate's fcap. Returns REJ_OK and fills p, or a Reject reason.
inline int parse_packet_v61(const uint32_t* w, size_t n, int ant, int fcap, Pkt& p);
inline int parse_packet(const uint32_t* w, size_t n, int ant, int fcap, Pkt& p, int fmt = FMT_V60) {
    if (fmt == FMT_V61) return parse_packet_v61(w, n, ant, fcap, p);
    if (n < 4) return REJ_SHORT;                                  // a sent packet holds at least one word (gate_model.py:10)
    if ((w[0] >> 24) != 0xA5u) return REJ_MARKER;
    if (((w[0] >> 16) & 0xFFu) != uint32_t(ant)) return REJ_ANT;
    if ((w[0] & 0xFFFFu) != 0u) return REJ_W0LOW;
    p.k = parse_slots(w[2], p.ch);
    if (p.k == 0) return REJ_SLOTS;
    p.mask = 0;
    for (int s = 0; s < p.k; ++s) p.mask = uint8_t(p.mask | (1u << p.ch[s]));
    const size_t words = n - 3;
    const int fmax = [&] { const int c = fcap < 1 ? 1 : (fcap > 349 ? 349 : fcap); const int m = 349 / p.k; return c < m ? c : m; }();
    if (words > size_t(fmax) * size_t(p.k)) return REJ_TOO_LONG;
    p.frames = int(words / size_t(p.k));
    p.partial = int(words % size_t(p.k));
    if (p.frames == 0) return REJ_NO_FRAME;                       // only a partial frame: nothing whole to deliver
    p.lo_half = w[1];
    p.iq = w + 3;
    return REJ_OK;
}

inline int parse_packet_v61(const uint32_t* w, size_t n, int ant, int fcap, Pkt& p) {
    if (n < 6) return REJ_SHORT;                                  // 5 header words + at least one IQ word (gate_model.py:124)
    const uint32_t mk = w[0] >> 24;
    if (mk != 0xA6u && mk != 0xA7u) return REJ_MARKER;
    if (((w[0] >> 16) & 0xFFu) != uint32_t(ant)) return REJ_ANT;
    if ((w[0] & 0xFFFFu) != 0u) return REJ_W0LOW;
    const size_t words = n - 5;
    p.raw = mk == 0xA7u;
    if (p.raw) {
        if (w[2] != 0xFEFFFFFFu) return REJ_SLOTS;
        if ((w[4] & 0x00FFFFFFu) != 0x00FFFFFFu || (w[4] >> 24) > 254u) return REJ_W4;
        if (words > 347) return REJ_TOO_LONG;
        p.k = 1; p.ch[0] = 0; p.ch[1] = p.ch[2] = p.ch[3] = 0xFF; p.mask = 1;
        p.frames = int(words); p.partial = 0;
        p.code[0] = uint8_t(w[4] >> 24); p.code[1] = p.code[2] = p.code[3] = 0xFF;
    } else {
        p.k = parse_slots(w[2], p.ch);
        if (p.k == 0) return REJ_SLOTS;
        p.mask = 0;
        for (int s = 0; s < p.k; ++s) p.mask = uint8_t(p.mask | (1u << p.ch[s]));
        for (int s = 0; s < 4; ++s) {                             // a code in every open slot (0..254), FF in every empty one
            const uint32_t b = (w[4] >> (24 - 8 * s)) & 0xFFu;
            if ((s < p.k) == (b == 0xFFu)) return REJ_W4;
            p.code[s] = uint8_t(b);
        }
        const int fmax = [&] { const int c = fcap < 1 ? 1 : (fcap > 347 ? 347 : fcap); const int m = 347 / p.k; return c < m ? c : m; }();
        if (words > size_t(fmax) * size_t(p.k)) return REJ_TOO_LONG;
        p.frames = int(words / size_t(p.k));
        p.partial = int(words % size_t(p.k));
        if (p.frames == 0) return REJ_NO_FRAME;
    }
    p.lo_half = w[1];
    p.idx = w[3];
    p.iq = w + 5;
    return REJ_OK;
}

// Channel c's sample in frame f (c must be in the packet): its slot index is its rank in the ascending list.
inline int slot_of(const Pkt& p, int c) {
    for (int s = 0; s < p.k; ++s) if (p.ch[s] == c) return s;
    return -1;
}

}  // namespace v6
