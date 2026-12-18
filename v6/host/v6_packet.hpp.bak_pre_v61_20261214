// v6_packet.hpp -- v6 host: gate packet parser / validator and the per-channel frame demux.
// Packet (BUILD_PLAN B; v6_chan_pkt_gate.v:16-32, 89-95, 310-314; gate_model.py):
//   W0 = {A5, ant[7:0], 16'h0000}; W1 = LO / 2 in Hz (latched at the release); W2 = the packet's channel numbers
//   ascending in [31:24], [23:16], [15:8], [7:0], 8'hFF in the empty slots; then F frames x k words (channels in slot
//   order), F = min(clamp(fcap, 1, 349), floor(349 / k)). A packet closed early by a channel-order error ends where
//   its last stored word was (gate_model.py:9-10): fewer frames, and possibly a partial last frame -- whole frames
//   are kept, the partial words counted (RB_FAULT[4] shows the order error).
// Words are 32 bit: [31:16] I, [15:0] Q. Pure C++14. Local only, 2026-11-16.
#pragma once
#include <cstddef>
#include <cstdint>

namespace v6 {

enum Reject {
    REJ_OK = 0, REJ_SHORT, REJ_MARKER, REJ_ANT, REJ_W0LOW, REJ_SLOTS, REJ_TOO_LONG, REJ_NO_FRAME,
    REJ_NUM
};
inline const char* reject_name(int r) {
    static const char* n[REJ_NUM] = { "ok", "short", "marker", "ant", "w0low", "slots", "too_long", "no_frame" };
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
};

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
inline int parse_packet(const uint32_t* w, size_t n, int ant, int fcap, Pkt& p) {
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

// Channel c's sample in frame f (c must be in the packet): its slot index is its rank in the ascending list.
inline int slot_of(const Pkt& p, int c) {
    for (int s = 0; s < p.k; ++s) if (p.ch[s] == c) return s;
    return -1;
}

}  // namespace v6
