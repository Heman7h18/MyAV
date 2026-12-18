// v6_stream.hpp -- v6 host receive pipeline pieces that need no UHD (DESIGN 5-7):
//   PktRing  bounded single-producer / single-consumer ring of whole packets (rx thread -> work thread); a full ring
//            refuses the packet (the caller counts host_drop), it never blocks the rx thread.
//   LaneOut  per lane: packet -> per-channel statistics and, for every channel with a subscriber, its samples
//            (fc32 or sc16) in whole messages; closed channels advance by the packet's frame count as zeros (exact
//            while the lane has any channel open, DESIGN 6).
//   RecFile  record file writer (DESIGN 7), large buffered writes.
// Pure C++14 + POSIX; the publish step is a callback so the unit test and the bench run without ZMQ or a device.
// Local only (HemP / Avgarde Systems), 2026-11-16.
#pragma once
#include "v6_packet.hpp"
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <functional>
#include <memory>
#include <string>
#include <vector>

namespace v6 {

static const size_t PKT_MAX_WORDS = 352;        // largest CHDR payload of the gate (BUILD_PLAN B)

struct Slot {
    uint32_t n = 0;                             // payload words (W0 .. last IQ)
    uint32_t flags = 0;                         // F_* below
    uint64_t t_ns = 0;                          // host receive time (steady clock)
    uint32_t w[PKT_MAX_WORDS + 4];              // a few spare words: an over-long packet is still taken and rejected
};
enum : uint32_t { F_SEQ_GAP = 1u };             // UHD reported out_of_sequence before this packet (packets were lost)

class PktRing {
public:
    explicit PktRing(size_t log2_slots) : mask_((size_t(1) << log2_slots) - 1), s_(mask_ + 1) {}
    Slot* producer_slot() {                     // nullptr = full
        const size_t h = head_.load(std::memory_order_relaxed);
        if (h - tail_.load(std::memory_order_acquire) > mask_) return nullptr;
        return &s_[h & mask_];
    }
    void produce() { head_.store(head_.load(std::memory_order_relaxed) + 1, std::memory_order_release); }
    const Slot* consumer_slot() {               // nullptr = empty
        const size_t t = tail_.load(std::memory_order_relaxed);
        if (t == head_.load(std::memory_order_acquire)) return nullptr;
        return &s_[t & mask_];
    }
    void consume() { tail_.store(tail_.load(std::memory_order_relaxed) + 1, std::memory_order_release); }
    size_t level() const { return head_.load(std::memory_order_acquire) - tail_.load(std::memory_order_acquire); }
    size_t capacity() const { return mask_ + 1; }
private:
    const size_t mask_;
    std::vector<Slot> s_;
    char pad0_[64];                             // head and tail on separate cache lines (padding, not alignas:
    std::atomic<size_t> head_{0};               // C++14 operator new does not honour over-alignment)
    char pad1_[64];
    std::atomic<size_t> tail_{0};
    char pad2_[64];
};

struct LaneStats {                              // written by the work thread only; read (racy but word-sized) by the reporter
    std::atomic<uint64_t> pkts{0}, iq_words{0}, wire_bytes{0}, frames{0}, partial_words{0}, seq_gaps{0}, lo_mismatch{0};
    std::atomic<uint64_t> rejected[REJ_NUM];
    std::atomic<uint64_t> ch_frames[4];         // frames in which channel c was open
    std::atomic<uint64_t> ch_pow[4];            // sum of I^2 + Q^2 over channel c's samples (wraps after ~2^63)
    std::atomic<uint32_t> last_mask{0};
    LaneStats() { for (auto& r : rejected) r = 0; for (int c = 0; c < 4; ++c) { ch_frames[c] = 0; ch_pow[c] = 0; } }
};

enum ZFmt { Z_FC32 = 0, Z_SC16 = 1 };

// Per-channel output buffer: samples accumulate until msg_samples, then publish(ch, bytes, len).
class LaneOut {
public:
    using Publish = std::function<void(int ch, const void* p, size_t len)>;
    LaneOut(int ant, int fcap, ZFmt fmt, size_t msg_samples, Publish pub)
        : ant_(ant), fcap_(fcap), fmt_(fmt), msg_(msg_samples), pub_(std::move(pub)) {
        for (int c = 0; c < 4; ++c) { sub_[c] = false; f_[c].reserve(2 * msg_); s_[c].reserve(2 * msg_); }
    }
    void set_subscribed(int c, bool on) { if (!on) { f_[c].clear(); s_[c].clear(); } sub_[c] = on; }
    bool subscribed(int c) const { return sub_[c]; }
    void set_lo_half(uint32_t v) { lo_half_ = v; }
    void set_fcap(int f) { fcap_ = f; }
    // one packet of n words; returns REJ_OK or the reject reason (counted in st)
    int packet(const uint32_t* w, size_t n, uint32_t flags, LaneStats& st) {
        if (flags & F_SEQ_GAP) ++st.seq_gaps;
        Pkt p;
        const int r = parse_packet(w, n, ant_, fcap_, p);
        if (r != REJ_OK) { ++st.rejected[r]; return r; }
        ++st.pkts; st.iq_words += uint64_t(n - 3); st.wire_bytes += uint64_t(4 * (n - 3)) + 86u;
        st.frames += uint64_t(p.frames); st.partial_words += uint64_t(p.partial);
        if (p.lo_half != lo_half_) ++st.lo_mismatch;
        st.last_mask = p.mask;
        for (int c = 0; c < 4; ++c) {
            const int s = (p.mask >> c & 1) ? slot_of(p, c) : -1;
            if (s >= 0) {
                st.ch_frames[c] += uint64_t(p.frames);
                uint64_t pw = 0;
                for (int f = 0; f < p.frames; ++f) {
                    const uint32_t x = p.iq[size_t(f * p.k + s)];
                    const int32_t i = int16_t(x >> 16), q = int16_t(x & 0xFFFFu);
                    pw += uint64_t(i * i) + uint64_t(q * q);
                }
                st.ch_pow[c] += pw;
            }
            if (!sub_[c]) continue;
            append(c, p, s);
        }
        return REJ_OK;
    }
    void flush_all() { for (int c = 0; c < 4; ++c) if (sub_[c]) flush(c); }
private:
    // whole packet at once (resize once, write through a pointer); a message may exceed msg_ by up to one packet
    void append(int c, const Pkt& p, int s) {
        const size_t nf = size_t(p.frames), k = size_t(p.k);
        if (fmt_ == Z_FC32) {
            std::vector<float>& b = f_[c];
            const size_t o = b.size(); b.resize(o + 2 * nf);
            float* d = b.data() + o;
            if (s < 0) std::memset(d, 0, 2 * nf * sizeof(float));
            else for (size_t f = 0; f < nf; ++f) {
                const uint32_t x = p.iq[f * k + size_t(s)];
                d[2 * f] = float(int16_t(x >> 16)) * (1.f / 32768.f); d[2 * f + 1] = float(int16_t(x & 0xFFFFu)) * (1.f / 32768.f);
            }
            if (b.size() >= 2 * msg_) flush(c);
        } else {
            std::vector<int16_t>& b = s_[c];
            const size_t o = b.size(); b.resize(o + 2 * nf);
            int16_t* d = b.data() + o;
            if (s < 0) std::memset(d, 0, 2 * nf * sizeof(int16_t));
            else for (size_t f = 0; f < nf; ++f) {
                const uint32_t x = p.iq[f * k + size_t(s)];
                d[2 * f] = int16_t(x >> 16); d[2 * f + 1] = int16_t(x & 0xFFFFu);
            }
            if (b.size() >= 2 * msg_) flush(c);
        }
    }
    void flush(int c) {
        if (fmt_ == Z_FC32) { if (!f_[c].empty()) { pub_(c, f_[c].data(), f_[c].size() * sizeof(float)); f_[c].clear(); } }
        else                { if (!s_[c].empty()) { pub_(c, s_[c].data(), s_[c].size() * sizeof(int16_t)); s_[c].clear(); } }
    }
    int ant_, fcap_; ZFmt fmt_; size_t msg_; Publish pub_;
    uint32_t lo_half_ = 0;
    bool sub_[4];
    std::vector<float> f_[4];
    std::vector<int16_t> s_[4];
};

// Messages of about 2 ms of one channel's samples (channel rate = bw / 2), clamped 256 .. 65536 samples.
inline size_t msg_samples_for(double bw) {
    const double n = bw / 2.0 * 0.002;
    return n < 256.0 ? 256u : (n > 65536.0 ? 65536u : size_t(n));
}

// ---- record file (DESIGN 7)
struct RecHeader {                              // 64 bytes, little-endian
    char magic[8];                              // "V6PK0001"
    uint32_t lane, fcap;
    double lo_hz, bw;
    uint32_t n, step;
    int64_t start_unix_ms;
    uint8_t pad[16];
};
static_assert(sizeof(RecHeader) == 64, "record header is 64 bytes");
static const uint32_t REC_PKT_MAGIC = 0x56365050u;   // "V6PP"

class RecFile {
public:
    bool open(const std::string& path, const RecHeader& h) {
        f_ = std::fopen(path.c_str(), "wbx");    // never overwrite an existing recording
        if (!f_) return false;
        std::setvbuf(f_, nullptr, _IOFBF, 8u << 20);
        return std::fwrite(&h, sizeof h, 1, f_) == 1;
    }
    bool write(const Slot& s) {
        if (!f_) return false;
        const uint32_t hdr[6] = { REC_PKT_MAGIC, s.n, uint32_t(s.t_ns), uint32_t(s.t_ns >> 32), 0u, s.flags };
        return std::fwrite(hdr, sizeof hdr, 1, f_) == 1 && std::fwrite(s.w, 4, s.n, f_) == s.n;
    }
    void close() { if (f_) { std::fclose(f_); f_ = nullptr; } }
    ~RecFile() { close(); }
private:
    std::FILE* f_ = nullptr;
};

}  // namespace v6
