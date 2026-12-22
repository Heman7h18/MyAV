// agc_wire.hpp - the link between the core (mon_scheduler: MON + DF schedulers) and the AGC program (agc_service),
// 2026-12-21. Built like the AoA link: the core listens (AGC port, default 5806, 127.0.0.1), the AGC program
// connects as a client; one AGC program at a time. Header only, no dependencies: the core and agc_service both use it.
//
// What travels inside is the AGC team's agreed format (AGC/agc_core, SCHEDULER_INTEGRATION.md):
//   core -> AGC   per dwell: the v6.1 packet (W0..W4 + IQ, 32-bit words MSB first) of the capture   (section 3.4)
//   AGC -> core   per decision: the three 6-byte packets LNA, DCA, GAIN with one seq               (section 4a)
// This envelope only adds what TCP and the scheduler need around them: a frame length, MON or DF, the lane the decision
// is for (the 6-byte packets carry no lane) and the core's look / capture number, echoed in the answer.
//
// Frame (little-endian, 16-byte header + payload):
//   0   4  magic "AGCW"
//   4   1  version 1
//   5   1  type   1 HELLO     AGC -> core   payload: JSON text (name, tables, policy)
//                 2 INPUT     core -> AGC   payload: see below
//                 3 DECISION  AGC -> core   payload: 18 bytes = LNA, DCA, GAIN packets (in that order), then JSON text
//                                           (diagnostics: action, dbfs, p_dbm, lane_used, clipped, ...; may be empty)
//                 4 RESET     core -> AGC   no payload: forget every frequency of this scope (lane 0xFF) or lane
//   6   1  scope  0 MON (monitoring), 1 DF (the four lanes on one LO, on the DF antennas): separate AGC memories
//   7   1  lane   0..3: the lane = antenna = RFFE chain (MON: one AGC per lane, guide 3.4 / rule 4; DF: agc_service answers the
//                 four lanes with one common decision by default); 0xFF only in RESET (all lanes)
//   8   4  tag    the core's look / capture number (u32), echoed in the DECISION
//   12  4  payload length (<= MAX_PAYLOAD)
// INPUT payload:
//   0   1  flags  bit 0: usrp_applied valid, bit 1: rffe_applied valid (the gains really in effect during the capture)
//   1   1  n      number of v6.1 packets: 1 (MON: A7; DF: A6, one INPUT per lane, the four of a capture back to back)
//   2   2  reserved (0)
//   4   4  f32 usrp_applied   2945 gain setting in effect (dB)
//   8   4  f32 rffe_applied   RFFE gain in effect: 22 dB x LNAs on - DCA (dB)
//   12  n x { u16 byte count, the v6.1 packet bytes }    a packet with no IQ word = nothing measured (first visit: lookup)
#pragma once
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace agcw {

constexpr char MAGIC[4] = {'A', 'G', 'C', 'W'};
constexpr uint8_t VERSION = 1;
constexpr size_t HEADER = 16;
constexpr uint32_t MAX_PAYLOAD = 65536;
constexpr int DEFAULT_PORT = 5806;            // 5801..5804 DF scheduler, 5805 aoa_bridge calibration

enum Type : uint8_t { HELLO = 1, INPUT = 2, DECISION = 3, RESET = 4 };
enum Scope : uint8_t { MON = 0, DF = 1 };
constexpr uint8_t LANE_ALL = 0xFF;            // RESET: every lane of the scope
constexpr uint8_t APPLIED_USRP = 1, APPLIED_RFFE = 2;
constexpr size_t DECISION_BYTES = 18;         // 3 x 6-byte AGC packets
constexpr size_t V61_MAX_IQ_WORDS = 347;      // as one FPGA packet (A6 / A7)

struct Frame {
    uint8_t type = 0, scope = 0, lane = 0;
    uint32_t tag = 0;
    std::vector<uint8_t> payload;
};

inline void put_u16(std::vector<uint8_t>& b, uint16_t v) { b.push_back(uint8_t(v)); b.push_back(uint8_t(v >> 8)); }
inline void put_u32(std::vector<uint8_t>& b, uint32_t v) { for (int i = 0; i < 4; i++) b.push_back(uint8_t(v >> (8 * i))); }
inline void put_f32(std::vector<uint8_t>& b, float f) { uint32_t v; std::memcpy(&v, &f, 4); put_u32(b, v); }
inline uint16_t get_u16(const uint8_t* p) { return uint16_t(p[0] | p[1] << 8); }
inline uint32_t get_u32(const uint8_t* p) { return uint32_t(p[0]) | uint32_t(p[1]) << 8 | uint32_t(p[2]) << 16 | uint32_t(p[3]) << 24; }
inline float get_f32(const uint8_t* p) { uint32_t v = get_u32(p); float f; std::memcpy(&f, &v, 4); return f; }

inline std::vector<uint8_t> encode(const Frame& f) {
    std::vector<uint8_t> b(MAGIC, MAGIC + 4);
    b.push_back(VERSION);
    b.push_back(f.type);
    b.push_back(f.scope);
    b.push_back(f.lane);
    put_u32(b, f.tag);
    put_u32(b, uint32_t(f.payload.size()));
    b.insert(b.end(), f.payload.begin(), f.payload.end());
    return b;
}

// Stream reassembly. push() bytes as they arrive; next() gives complete frames. A bad magic / version / length is a
// broken stream: error() is set and nothing more is returned (the caller closes the connection).
class Framer {
public:
    void push(const uint8_t* p, size_t n) { buf_.insert(buf_.end(), p, p + n); }
    bool next(Frame* out) {
        if (!err_.empty() || buf_.size() - off_ < HEADER) return false;
        const uint8_t* h = buf_.data() + off_;
        if (std::memcmp(h, MAGIC, 4) != 0) { err_ = "bad magic"; return false; }
        if (h[4] != VERSION) { err_ = "version " + std::to_string(h[4]) + " (expected 1)"; return false; }
        const uint32_t len = get_u32(h + 12);
        if (len > MAX_PAYLOAD) { err_ = "payload " + std::to_string(len) + " bytes > " + std::to_string(MAX_PAYLOAD); return false; }
        if (buf_.size() - off_ < HEADER + len) return false;
        out->type = h[5];
        out->scope = h[6];
        out->lane = h[7];
        out->tag = get_u32(h + 8);
        out->payload.assign(h + HEADER, h + HEADER + len);
        off_ += HEADER + len;
        if (off_ > 65536 && off_ * 2 > buf_.size()) { buf_.erase(buf_.begin(), buf_.begin() + long(off_)); off_ = 0; }
        return true;
    }
    const std::string& error() const { return err_; }

private:
    std::vector<uint8_t> buf_;
    size_t off_ = 0;
    std::string err_;
};

// INPUT payload
struct Input {
    bool usrp_valid = false, rffe_valid = false;
    float usrp_applied = 0, rffe_applied = 0;
    std::vector<std::vector<uint8_t>> packets;   // v6.1 packets, bytes as on the wire (MSB first per word)
};

inline std::vector<uint8_t> encode_input(const Input& in) {
    std::vector<uint8_t> b;
    b.push_back(uint8_t((in.usrp_valid ? APPLIED_USRP : 0) | (in.rffe_valid ? APPLIED_RFFE : 0)));
    b.push_back(uint8_t(in.packets.size()));
    put_u16(b, 0);
    put_f32(b, in.usrp_applied);
    put_f32(b, in.rffe_applied);
    for (const auto& p : in.packets) {
        put_u16(b, uint16_t(p.size()));
        b.insert(b.end(), p.begin(), p.end());
    }
    return b;
}

inline bool decode_input(const std::vector<uint8_t>& b, Input* out, std::string* err) {
    if (b.size() < 12) { *err = "INPUT shorter than 12 bytes"; return false; }
    out->usrp_valid = b[0] & APPLIED_USRP;
    out->rffe_valid = b[0] & APPLIED_RFFE;
    const int n = b[1];
    out->usrp_applied = get_f32(&b[4]);
    out->rffe_applied = get_f32(&b[8]);
    out->packets.clear();
    size_t off = 12;
    for (int i = 0; i < n; i++) {
        if (off + 2 > b.size()) { *err = "INPUT: packet " + std::to_string(i) + " cut off"; return false; }
        const size_t len = get_u16(&b[off]);
        off += 2;
        if (off + len > b.size()) { *err = "INPUT: packet " + std::to_string(i) + " cut off"; return false; }
        out->packets.emplace_back(b.begin() + long(off), b.begin() + long(off + len));
        off += len;
    }
    if (off != b.size()) { *err = "INPUT: " + std::to_string(b.size() - off) + " bytes after the last packet"; return false; }
    return true;
}

// v6.1 words (host order) -> bytes MSB first, as the FPGA sends them
inline std::vector<uint8_t> words_to_bytes(const std::vector<uint32_t>& w) {
    std::vector<uint8_t> b;
    b.reserve(4 * w.size());
    for (uint32_t v : w) { b.push_back(uint8_t(v >> 24)); b.push_back(uint8_t(v >> 16)); b.push_back(uint8_t(v >> 8)); b.push_back(uint8_t(v)); }
    return b;
}

// The frequency key both sides use: the LO as the v6.1 packet (W1) and the AGC packets carry it, LO / 2 in 2 Hz steps.
inline uint32_t lo_half(double cf_hz) { return uint32_t(int64_t(cf_hz / 2.0 + 0.5)); }

}  // namespace agcw
