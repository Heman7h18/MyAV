// df_packets.hpp - DF packet library, structure v0 (see DF_design/packets_v0.md)
//
// Header-only, C++17, no dependencies. Every packet on the wire is
//   32-byte common header + payload
// little-endian, packed, no padding. Frequencies f64 Hz, gain/threshold f32 dB,
// IQ complex float32 (I then Q), antenna by antenna. "Null" AZ/EL/velocity = NaN.
//
// Packets:
//   0x01 Module request  module -> Freq Scheduler      (CF, SRC, target velocity)
//   0x11 P1              Freq Scheduler -> USRP ctrl   (CF, BW, gain, cycles, threshold)
//   0x12 P2              Freq Scheduler -> AoA         (scanning data + target velocity)
//   0x13 P3              AoA -> Freq Scheduler         (CF, sources found)
//   0x14 P4              Freq Scheduler <-> AoA -> modules/UI (tracking data, AZ/EL)
//   0x15 CycleStart      Freq Scheduler -> AoA         (a new scan/track cycle starts: AoA clears its IDs)
//
// Usage:
//   std::vector<uint8_t> bytes = df::encode(p1, {req_id, seq, time_ns});
//   df::Packet pkt = df::decode(bytes.data(), bytes.size());   // throws df::PacketError
//   if (auto* p = std::get_if<df::P1>(&pkt.body)) { ... }
//   df::Framer f; f.push(chunk, n); while (auto pkt = f.next()) { ... }  // for TCP streams
#pragma once

#include <cmath>
#include <complex>
#include <cstdint>
#include <cstring>
#include <optional>
#include <stdexcept>
#include <string>
#include <variant>
#include <vector>

namespace df {

// ---------------------------------------------------------------- constants
constexpr char     kMagic[4]     = {'D', 'F', 'P', 'K'};
constexpr uint16_t kVersion      = 0;
constexpr size_t   kHeaderSize   = 32;
// Upper bound for one payload: guards against a corrupt length allocating
// gigabytes. 256 MiB = 4 antennas x 8 M samples x 8 bytes.
constexpr uint32_t kMaxPayload   = 256u * 1024u * 1024u;
constexpr uint8_t  kMaxAntennas  = 4;   // ant_mask bits 0..3 = antenna 1..4

enum class Type : uint16_t {
    ModuleRequest = 0x01,
    P1            = 0x11,
    P2            = 0x12,
    P3            = 0x13,
    P4            = 0x14,
    CycleStart    = 0x15,
};

// Source IDs (src). Decoders accept any value so new modules do not break
// old readers; src_name() returns "unknown" for values not listed here.
enum Src : uint8_t {
    SRC_SCHEDULER   = 0,
    SRC_GNSS        = 1,
    SRC_TERRESTRIAL = 2,
    SRC_AIRMARIN    = 3,
    SRC_DRONE       = 4,
    SRC_RA          = 5,
    SRC_RADAR       = 6,
    SRC_IMSI        = 7,
    SRC_SATCOM      = 8,
};

inline const char* src_name(uint8_t s) {
    static const char* names[] = {"scheduler", "gnss", "terrestrial", "AIRMARIN",
                                  "DRONE", "RA", "RADAR", "IMSI", "SATCOM"};
    return s < sizeof(names) / sizeof(names[0]) ? names[s] : "unknown";
}

inline const char* type_name(Type t) {
    switch (t) {
        case Type::ModuleRequest: return "ModuleRequest";
        case Type::P1: return "P1";
        case Type::P2: return "P2";
        case Type::P3: return "P3";
        case Type::P4: return "P4";
        case Type::CycleStart: return "CycleStart";
    }
    return "unknown";
}

using cf32 = std::complex<float>;

struct PacketError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// ---------------------------------------------------------------- packets
struct Header {
    uint16_t version     = kVersion;
    Type     type        = Type::ModuleRequest;
    uint32_t req_id      = 0;   // set by the Freq Scheduler, copied into every packet of a job
    uint32_t seq         = 0;   // counter per sender
    uint64_t time_ns     = 0;   // radio time for IQ, host time otherwise
    uint32_t payload_len = 0;
    uint32_t reserved    = 0;
};

// What the caller sets per packet; version/type/payload_len are filled by encode().
struct HeaderInfo {
    uint32_t req_id  = 0;
    uint32_t seq     = 0;
    uint64_t time_ns = 0;
};

// 0x01 module -> Freq Scheduler. req_id in the header is 0; the scheduler assigns it.
// velocity: target velocity in m/s, given by the module; NaN (null) when the module does not know it.
struct ModuleRequest {
    double  cf_hz    = 0;
    uint8_t src      = 0;
    float   velocity = std::nanf("");
};

// 0x11 Freq Scheduler -> radio control (turned into UHD calls; the X310 never sees this).
struct P1 {
    double   cf_hz        = 0;
    double   bw_hz        = 0;
    float    gain_db      = 0;
    uint16_t cycles       = 0;
    float    threshold_db = 0;
};

// 0x12 Freq Scheduler -> AoA, scanning period, one per cycle.
// iq holds n_ant * n_samples values: all of the 1st active antenna, then the 2nd, ...
struct P2 {
    double            cf_hz        = 0;
    uint8_t           src          = 0;
    uint8_t           cycle        = 0;
    uint8_t           ant_mask     = 0;
    uint8_t           n_ant        = 0;
    double            samp_rate_hz = 0;
    uint32_t          n_samples    = 0;   // per antenna
    float             velocity     = std::nanf("");   // target m/s from the module request; NaN = null
    std::vector<cf32> iq;
};

// 0x13 AoA -> Freq Scheduler, end of the scanning period. n_sources = source_no.size().
struct P3 {
    double                cf_hz = 0;
    std::vector<uint16_t> source_no;
};

// 0x14 tracking period. From the scheduler AZ/EL are NaN (null); AoA fills them.
struct P4 {
    double            cf_hz        = 0;
    uint8_t           src          = 0;
    uint16_t          source_no    = 0;
    uint8_t           ant_mask     = 0;
    uint8_t           n_ant        = 0;
    double            samp_rate_hz = 0;
    uint32_t          n_samples    = 0;   // per antenna; 0 when the packet carries no IQ
    float             velocity     = std::nanf("");   // target m/s from the module request; NaN = null
    float             az_deg       = std::nanf("");
    float             el_deg       = std::nanf("");
    std::vector<cf32> iq;
};

// 0x15 Freq Scheduler -> AoA, before the first P2 of every cycle (AoA guide rule 1: "mark the start of
// every scan cycle"). The AoA starts fresh: IDs and frame counters are cleared. cf_hz lists the
// frequencies scanned in this cycle, in scan order.
struct CycleStart {
    uint32_t            cycle_no = 0;
    std::vector<double> cf_hz;
};

using Body = std::variant<ModuleRequest, P1, P2, P3, P4, CycleStart>;

struct Packet {
    Header hdr;
    Body   body;
};

// Fixed payload bytes of each packet (before any variable part).
constexpr size_t kFixedModuleRequest = 8 + 1 + 4;                          // 13
constexpr size_t kFixedP1 = 8 + 8 + 4 + 2 + 4;                            // 26
constexpr size_t kFixedP2 = 8 + 1 + 1 + 1 + 1 + 8 + 4 + 4;                // 28 (+ IQ)
constexpr size_t kFixedP3 = 8 + 2;                                         // 10 (+ 2 per source)
constexpr size_t kFixedP4 = 8 + 1 + 2 + 1 + 1 + 8 + 4 + 4 + 4 + 4;        // 37 (+ IQ)
constexpr size_t kFixedCycleStart = 4 + 2;                                  // 6 (+ 8 per frequency)

inline bool is_null(float v) { return std::isnan(v); }

inline unsigned ant_count(uint8_t m) {
    unsigned n = 0;
    for (int b = 0; b < 8; ++b) n += (m >> b) & 1u;
    return n;
}

// ---------------------------------------------------------------- byte writer
namespace detail {

class Writer {
public:
    explicit Writer(size_t reserve) { buf_.reserve(reserve); }
    void u8(uint8_t v) { buf_.push_back(v); }
    void u16(uint16_t v) { for (int i = 0; i < 2; ++i) buf_.push_back(uint8_t(v >> (8 * i))); }
    void u32(uint32_t v) { for (int i = 0; i < 4; ++i) buf_.push_back(uint8_t(v >> (8 * i))); }
    void u64(uint64_t v) { for (int i = 0; i < 8; ++i) buf_.push_back(uint8_t(v >> (8 * i))); }
    void f32(float v) { uint32_t u; std::memcpy(&u, &v, 4); u32(u); }
    void f64(double v) { uint64_t u; std::memcpy(&u, &v, 8); u64(u); }
    void raw(const char* p, size_t n) { buf_.insert(buf_.end(), p, p + n); }
    void iq(const std::vector<cf32>& v) {
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
        // complex<float> is two packed floats (I, Q): on a little-endian host
        // the memory already has the wire layout.
        const char* p = reinterpret_cast<const char*>(v.data());
        buf_.insert(buf_.end(), p, p + v.size() * 8);
#else
        for (const cf32& c : v) { f32(c.real()); f32(c.imag()); }
#endif
    }
    size_t size() const { return buf_.size(); }
    std::vector<uint8_t>& bytes() { return buf_; }
    void patch_u32(size_t off, uint32_t v) {
        for (int i = 0; i < 4; ++i) buf_[off + i] = uint8_t(v >> (8 * i));
    }

private:
    std::vector<uint8_t> buf_;
};

class Reader {
public:
    Reader(const uint8_t* p, size_t n) : p_(p), n_(n) {}
    size_t left() const { return n_ - pos_; }
    size_t pos() const { return pos_; }
    void need(size_t k, const char* what) const {
        if (left() < k)
            throw PacketError(std::string("truncated packet while reading ") + what);
    }
    uint8_t u8() { need(1, "u8"); return p_[pos_++]; }
    uint16_t u16() { need(2, "u16"); uint16_t v = 0; for (int i = 0; i < 2; ++i) v |= uint16_t(p_[pos_++]) << (8 * i); return v; }
    uint32_t u32() { need(4, "u32"); uint32_t v = 0; for (int i = 0; i < 4; ++i) v |= uint32_t(p_[pos_++]) << (8 * i); return v; }
    uint64_t u64() { need(8, "u64"); uint64_t v = 0; for (int i = 0; i < 8; ++i) v |= uint64_t(p_[pos_++]) << (8 * i); return v; }
    float f32() { uint32_t u = u32(); float v; std::memcpy(&v, &u, 4); return v; }
    double f64() { uint64_t u = u64(); double v; std::memcpy(&v, &u, 8); return v; }
    std::vector<cf32> iq(size_t count) {
        need(count * 8, "IQ samples");
        std::vector<cf32> v(count);
#if defined(__BYTE_ORDER__) && __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
        std::memcpy(v.data(), p_ + pos_, count * 8);
        pos_ += count * 8;
#else
        for (size_t i = 0; i < count; ++i) { float re = f32(); float im = f32(); v[i] = {re, im}; }
#endif
        return v;
    }

private:
    const uint8_t* p_;
    size_t n_;
    size_t pos_ = 0;
};

inline void check_antennas(uint8_t ant_mask, uint8_t n_ant, const char* pkt) {
    if (ant_mask >> kMaxAntennas)
        throw PacketError(std::string(pkt) + ": ant_mask uses bits above antenna 4");
    if (ant_count(ant_mask) != n_ant)
        throw PacketError(std::string(pkt) + ": n_ant does not match the bits set in ant_mask");
}

inline size_t iq_count(uint8_t n_ant, uint32_t n_samples, const char* pkt) {
    uint64_t c = uint64_t(n_ant) * n_samples;
    if (c * 8 > kMaxPayload)
        throw PacketError(std::string(pkt) + ": IQ larger than kMaxPayload");
    return size_t(c);
}

inline void write_header(Writer& w, Type t, const HeaderInfo& h) {
    w.raw(kMagic, 4);
    w.u16(kVersion);
    w.u16(uint16_t(t));
    w.u32(h.req_id);
    w.u32(h.seq);
    w.u64(h.time_ns);
    w.u32(0);   // payload_len, patched once the payload is written
    w.u32(0);   // reserved
}

inline std::vector<uint8_t> finish(Writer& w) {
    size_t payload = w.size() - kHeaderSize;
    if (payload > kMaxPayload) throw PacketError("payload larger than kMaxPayload");
    w.patch_u32(24, uint32_t(payload));
    return std::move(w.bytes());
}

}  // namespace detail

// ---------------------------------------------------------------- encode
// Each encode() checks the packet is self-consistent and throws PacketError if not,
// so a bad packet is caught at the sender, not at the receiver.

inline std::vector<uint8_t> encode(const ModuleRequest& p, const HeaderInfo& h = {}) {
    detail::Writer w(kHeaderSize + kFixedModuleRequest);
    detail::write_header(w, Type::ModuleRequest, h);
    w.f64(p.cf_hz);
    w.u8(p.src);
    w.f32(p.velocity);
    return detail::finish(w);
}

inline std::vector<uint8_t> encode(const P1& p, const HeaderInfo& h = {}) {
    detail::Writer w(kHeaderSize + kFixedP1);
    detail::write_header(w, Type::P1, h);
    w.f64(p.cf_hz);
    w.f64(p.bw_hz);
    w.f32(p.gain_db);
    w.u16(p.cycles);
    w.f32(p.threshold_db);
    return detail::finish(w);
}

inline std::vector<uint8_t> encode(const P2& p, const HeaderInfo& h = {}) {
    detail::check_antennas(p.ant_mask, p.n_ant, "P2");
    if (p.iq.size() != detail::iq_count(p.n_ant, p.n_samples, "P2"))
        throw PacketError("P2: iq.size() must equal n_ant * n_samples");
    detail::Writer w(kHeaderSize + kFixedP2 + p.iq.size() * 8);
    detail::write_header(w, Type::P2, h);
    w.f64(p.cf_hz);
    w.u8(p.src);
    w.u8(p.cycle);
    w.u8(p.ant_mask);
    w.u8(p.n_ant);
    w.f64(p.samp_rate_hz);
    w.u32(p.n_samples);
    w.f32(p.velocity);
    w.iq(p.iq);
    return detail::finish(w);
}

inline std::vector<uint8_t> encode(const P3& p, const HeaderInfo& h = {}) {
    if (p.source_no.size() > 0xFFFF) throw PacketError("P3: more than 65535 sources");
    detail::Writer w(kHeaderSize + kFixedP3 + p.source_no.size() * 2);
    detail::write_header(w, Type::P3, h);
    w.f64(p.cf_hz);
    w.u16(uint16_t(p.source_no.size()));
    for (uint16_t s : p.source_no) w.u16(s);
    return detail::finish(w);
}

inline std::vector<uint8_t> encode(const P4& p, const HeaderInfo& h = {}) {
    detail::check_antennas(p.ant_mask, p.n_ant, "P4");
    if (p.iq.size() != detail::iq_count(p.n_ant, p.n_samples, "P4"))
        throw PacketError("P4: iq.size() must equal n_ant * n_samples");
    detail::Writer w(kHeaderSize + kFixedP4 + p.iq.size() * 8);
    detail::write_header(w, Type::P4, h);
    w.f64(p.cf_hz);
    w.u8(p.src);
    w.u16(p.source_no);
    w.u8(p.ant_mask);
    w.u8(p.n_ant);
    w.f64(p.samp_rate_hz);
    w.u32(p.n_samples);
    w.f32(p.velocity);
    w.f32(p.az_deg);
    w.f32(p.el_deg);
    w.iq(p.iq);
    return detail::finish(w);
}

inline std::vector<uint8_t> encode(const CycleStart& p, const HeaderInfo& h = {}) {
    if (p.cf_hz.size() > 0xFFFF) throw PacketError("CycleStart: more than 65535 frequencies");
    detail::Writer w(kHeaderSize + kFixedCycleStart + p.cf_hz.size() * 8);
    detail::write_header(w, Type::CycleStart, h);
    w.u32(p.cycle_no);
    w.u16(uint16_t(p.cf_hz.size()));
    for (double f : p.cf_hz) w.f64(f);
    return detail::finish(w);
}

inline std::vector<uint8_t> encode(const Body& b, const HeaderInfo& h = {}) {
    return std::visit([&](const auto& p) { return encode(p, h); }, b);
}

// ---------------------------------------------------------------- decode
// Reads the 32-byte header only. Throws on bad magic/version/type or an oversized length.
inline Header decode_header(const uint8_t* p, size_t n) {
    if (n < kHeaderSize) throw PacketError("buffer shorter than the 32-byte header");
    if (std::memcmp(p, kMagic, 4) != 0) throw PacketError("bad magic (expected \"DFPK\")");
    detail::Reader r(p + 4, kHeaderSize - 4);
    Header h;
    h.version = r.u16();
    if (h.version != kVersion)
        throw PacketError("unsupported version " + std::to_string(h.version) +
                          " (this library reads version " + std::to_string(kVersion) + ")");
    uint16_t t = r.u16();
    switch (t) {
        case 0x01: case 0x11: case 0x12: case 0x13: case 0x14: case 0x15: break;
        default: throw PacketError("unknown packet type " + std::to_string(t));
    }
    h.type        = Type(t);
    h.req_id      = r.u32();
    h.seq         = r.u32();
    h.time_ns     = r.u64();
    h.payload_len = r.u32();
    h.reserved    = r.u32();
    if (h.payload_len > kMaxPayload) throw PacketError("payload_len larger than kMaxPayload");
    return h;
}

// Decodes one complete packet. n must be exactly 32 + payload_len.
// Bytes after the known fields (added by a newer v0 sender) are skipped.
inline Packet decode(const uint8_t* p, size_t n) {
    Header h = decode_header(p, n);
    if (n != kHeaderSize + h.payload_len)
        throw PacketError("buffer size " + std::to_string(n) + " != 32 + payload_len " +
                          std::to_string(h.payload_len));
    detail::Reader r(p + kHeaderSize, h.payload_len);
    Packet out;
    out.hdr = h;
    switch (h.type) {
        case Type::ModuleRequest: {
            ModuleRequest m;
            m.cf_hz    = r.f64();
            m.src      = r.u8();
            m.velocity = r.f32();
            out.body = m;
            break;
        }
        case Type::P1: {
            P1 m;
            m.cf_hz        = r.f64();
            m.bw_hz        = r.f64();
            m.gain_db      = r.f32();
            m.cycles       = r.u16();
            m.threshold_db = r.f32();
            out.body = m;
            break;
        }
        case Type::P2: {
            P2 m;
            m.cf_hz        = r.f64();
            m.src          = r.u8();
            m.cycle        = r.u8();
            m.ant_mask     = r.u8();
            m.n_ant        = r.u8();
            m.samp_rate_hz = r.f64();
            m.n_samples    = r.u32();
            m.velocity     = r.f32();
            detail::check_antennas(m.ant_mask, m.n_ant, "P2");
            m.iq = r.iq(detail::iq_count(m.n_ant, m.n_samples, "P2"));
            out.body = std::move(m);
            break;
        }
        case Type::P3: {
            P3 m;
            m.cf_hz = r.f64();
            uint16_t ns = r.u16();
            r.need(size_t(ns) * 2, "P3 source numbers");
            m.source_no.resize(ns);
            for (auto& s : m.source_no) s = r.u16();
            out.body = std::move(m);
            break;
        }
        case Type::P4: {
            P4 m;
            m.cf_hz        = r.f64();
            m.src          = r.u8();
            m.source_no    = r.u16();
            m.ant_mask     = r.u8();
            m.n_ant        = r.u8();
            m.samp_rate_hz = r.f64();
            m.n_samples    = r.u32();
            m.velocity     = r.f32();
            m.az_deg       = r.f32();
            m.el_deg       = r.f32();
            detail::check_antennas(m.ant_mask, m.n_ant, "P4");
            m.iq = r.iq(detail::iq_count(m.n_ant, m.n_samples, "P4"));
            out.body = std::move(m);
            break;
        }
        case Type::CycleStart: {
            CycleStart m;
            m.cycle_no = r.u32();
            uint16_t nf = r.u16();
            r.need(size_t(nf) * 8, "CycleStart frequencies");
            m.cf_hz.resize(nf);
            for (auto& f : m.cf_hz) f = r.f64();
            out.body = std::move(m);
            break;
        }
    }
    return out;
}

inline Packet decode(const std::vector<uint8_t>& b) { return decode(b.data(), b.size()); }

// ---------------------------------------------------------------- stream framing
// TCP delivers a byte stream, not packets. Push whatever recv() returned;
// next() returns each complete packet once all its bytes are in.
// A corrupt header throws PacketError: the stream is out of sync and the
// connection should be closed (there is no safe way to resync mid-stream).
class Framer {
public:
    void push(const uint8_t* p, size_t n) { buf_.insert(buf_.end(), p, p + n); }

    std::optional<Packet> next() {
        if (buf_.size() - start_ < kHeaderSize) { compact(); return std::nullopt; }
        Header h = decode_header(buf_.data() + start_, buf_.size() - start_);
        size_t total = kHeaderSize + h.payload_len;
        if (buf_.size() - start_ < total) { compact(); return std::nullopt; }
        Packet pkt = decode(buf_.data() + start_, total);
        start_ += total;
        return pkt;
    }

    size_t buffered() const { return buf_.size() - start_; }

private:
    void compact() {
        if (start_ > 0) { buf_.erase(buf_.begin(), buf_.begin() + long(start_)); start_ = 0; }
    }
    std::vector<uint8_t> buf_;
    size_t start_ = 0;
};

}  // namespace df
