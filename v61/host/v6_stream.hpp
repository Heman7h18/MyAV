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
    // v6.1 (2026-12-14): raw (A7) packets / samples, W3 index checks, W4 dBFS code == the host's own code of the same frames
    std::atomic<uint64_t> raw_pkts{0}, raw_samples{0};            // raw samples are also counted in ch_frames[0] / ch_pow[0]
    std::atomic<uint64_t> idx_back{0};                            // a packet whose index is below the previous packet's end
    std::atomic<uint64_t> raw_gap{0};                             // raw: index above the previous end (a raw packet discarded)
    std::atomic<uint64_t> dbfs_checked{0}, dbfs_bad{0};           // channels compared / codes that differ
    std::atomic<uint32_t> last_idx{0}, last_raw{0};               // index of the last packet; 1 = it was raw
    // (raw samples are added to ch_frames[0] / ch_pow[0] like a --raw-lanes lane: a look spanning a switch mixes the raw
    // and channelizer scales in pwr / look dBFS -- accepted, review 2026-12-14 #13; the W4 codes in the S line are per path)
    std::atomic<uint32_t> last_code{0xFFFFFFFFu};                 // per channel c the last code, byte c (FF = not open in it)
    LaneStats() { for (auto& r : rejected) r = 0; for (int c = 0; c < 4; ++c) { ch_frames[c] = 0; ch_pow[c] = 0; } }
};

enum ZFmt { Z_FC32 = 0, Z_SC16 = 1 };

// v6.1 indexed IQ stream (2026-12-14, MAIN_APP_V61): per (lane, channel) a second XPUB (zbase + 16 + 4 lane + ch). Every
// message = this header + n samples (the --zfmt format) that are CONTIGUOUS in index: a new message starts at every
// index gap, kind change (channelizer <-> raw) or new start. kind 0: index = channelizer frame index (one sample of the
// channel per frame, rate = lane BW / 2); kind 1: index = raw sample index (whole band on channel 0, rate = lane BW). The
// index restarts at 0 on every arm (run changes). Old consumers keep the header-less ports zbase + 4 lane + ch.
// Version 2 (2026-12-17, radio time): + flags and t_first_ns = the X310 timekeeper time of sample 0 of this message in ns
// (IX_TIME_VALID). Raw only for now (kind 1 at resampler r = 1): tick(i) = vita_first + (i - 16) x N (DESIGN 2: raw index 16
// = x[0], whose radio time is vita_first = T + FIRST_OFS; N = DDC decimation = radio ticks per sample). Not valid when the
// run's start proof failed, at r < 1 or for the channelizer (frame index -> sample time not wired yet).
struct IxHdr {                                  // little-endian, 40 bytes
    uint32_t magic;                             // 0x58493656 = "V6IX"
    uint32_t version;                           // 2
    uint32_t kind;                              // 0 channelizer frame index, 1 raw sample index
    uint32_t first;                             // index of sample 0 of this message (32-bit W3)
    uint32_t run;                               // host start number of the lane (changes at every arm)
    uint32_t n;                                 // samples that follow
    uint32_t flags;                             // IX_TIME_VALID
    uint32_t pad;                               // 0 (keeps t_first_ns and the samples 8-byte aligned)
    int64_t t_first_ns;                         // radio time of sample 0 (valid only with IX_TIME_VALID)
};
static_assert(sizeof(IxHdr) == 40, "indexed header is 40 bytes");
static const uint32_t IX_VERSION = 2u, IX_TIME_VALID = 1u;
// A lane's radio time base for one run (set by the host at the timed start, cleared if that run's start proof fails)
struct TimeBase {
    uint32_t run = 0; bool ok = false;
    int64_t x0_ticks = 0;                       // radio tick of x[0] (= vita_first)
    uint32_t n_ticks = 0;                       // radio ticks per raw sample (DDC N; raw at r = 1)
    double tick_hz = 0;                         // the radio timekeeper rate (TICK_HZ)
    uint64_t host_start_ns = 0;                 // host time of the start (to unwrap the 32-bit index)
};
// Radio time in ns of raw sample ext (64-bit index) of a valid time base
inline int64_t raw_time_ns(const TimeBase& tb, uint64_t ext) {
    const long double ticks = (long double)tb.x0_ticks + ((long double)ext - 16.0L) * (long double)tb.n_ticks;
    return (int64_t)llroundl(ticks * 1e9L / (long double)tb.tick_hz);
}
// 64-bit raw index from the 32-bit W3: the number of 2^32 wraps since the anchor (ext_prev at host time t_prev) is taken
// from the host clock (wrap = 2^32 / rate, >= 42.9 s at 100 MS/s; host clock error << that)
inline uint64_t unwrap_index(uint32_t idx, uint64_t ext_prev, uint64_t t_prev_ns, uint64_t t_ns, double rate) {
    const long double expect = (long double)ext_prev + (t_ns > t_prev_ns ? (long double)(t_ns - t_prev_ns) * 1e-9L * rate : 0.0L);
    const long long w = llroundl((expect - (long double)idx) / 4294967296.0L);
    uint64_t best = 0; long double best_d = -1;
    for (long long k = w - 1; k <= w + 1; ++k) {    // the candidate nearest the expected index, never before the anchor
        if (k < 0) continue;
        const uint64_t c = (uint64_t(k) << 32) | idx;
        if (c < ext_prev) continue;
        const long double d = (long double)c > expect ? (long double)c - expect : expect - (long double)c;
        if (best_d < 0 || d < best_d) { best_d = d; best = c; }
    }
    if (best_d >= 0) return best;
    const uint64_t c = (ext_prev & ~0xFFFFFFFFull) | idx;   // all three behind the anchor: the next one at or after it
    return c >= ext_prev ? c : c + 0x100000000ull;
}
static const uint32_t IX_MAGIC = 0x58493656u;

// Per-channel output buffer: samples accumulate until msg_samples, then publish(ch, bytes, len).
class LaneOut {
public:
    using Publish = std::function<void(int ch, const void* p, size_t len)>;
    LaneOut(int ant, int fcap, ZFmt fmt, size_t msg_samples, Publish pub, int pfmt = FMT_V60)
        : ant_(ant), fcap_(fcap), fmt_(fmt), msg_(msg_samples), pub_(std::move(pub)), pfmt_(pfmt) {
        for (int c = 0; c < 4; ++c) { sub_[c] = false; f_[c].reserve(2 * msg_); s_[c].reserve(2 * msg_); }
    }
    void set_subscribed(int c, bool on) { if (!on) { f_[c].clear(); s_[c].clear(); } sub_[c] = on; }
    bool subscribed(int c) const { return sub_[c]; }
    // v6.1 indexed stream: its own publisher (header + samples in one message) and subscriptions
    void set_ix_publish(Publish p) { pubx_ = std::move(p); }
    // v6.1 indexed stream v2: the lane's radio time base of a run (false = none for that run); called once per message start
    using TbGet = std::function<bool(uint32_t run, TimeBase& tb)>;
    void set_time_base(TbGet g) { tbget_ = std::move(g); }
    void set_subscribed_ix(int c, bool on) { if (!on) { ix_[c].f.clear(); ix_[c].s.clear(); ix_[c].n = 0; } subx_[c] = on; }
    bool subscribed_ix(int c) const { return subx_[c]; }
    void set_lo_half(uint32_t v) { lo_half_ = v; }
    void set_fcap(int f) { fcap_ = f; }
    // one packet of n words; returns REJ_OK or the reject reason (counted in st)
    // t_ns: host receive time (0 = unknown, replay): lets the W3 check re-base after a long closed / unselected time
    void set_index_rate(double frames_per_s) { idx_rate_ = frames_per_s; }   // channelizer frame rate = lane rate / 2
    int packet(const uint32_t* w, size_t n, uint32_t flags, LaneStats& st, uint64_t t_ns = 0) {
        if (flags & F_SEQ_GAP) ++st.seq_gaps;
        Pkt p;
        const int r = parse_packet(w, n, ant_, fcap_, p, pfmt_);
        if (r != REJ_OK) { ++st.rejected[r]; return r; }
        const int hw = pfmt_ == FMT_V61 ? 5 : 3;                  // header words
        ++st.pkts; st.iq_words += uint64_t(n - size_t(hw)); st.wire_bytes += uint64_t(4 * (n - size_t(hw))) + 86u + 4u * uint64_t(hw - 3);
        st.frames += uint64_t(p.frames); st.partial_words += uint64_t(p.partial);
        if (p.lo_half != lo_half_) ++st.lo_mismatch;
        st.last_mask = p.mask;
        if (pfmt_ == FMT_V61) index_check(p, flags >> 8, t_ns, st);
        uint32_t codes = 0xFFFFFFFFu;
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
                if (pfmt_ == FMT_V61) {                           // W4 (RTL) == the host's code of the same whole frames
                    ++st.dbfs_checked;
                    if (dbfs_code(pw, uint64_t(p.frames)) != int(p.code[s])) ++st.dbfs_bad;
                    codes = (codes & ~(0xFFu << (8 * c))) | (uint32_t(p.code[s]) << (8 * c));
                }
            }
            if (pfmt_ == FMT_V61 && subx_[c] && !(p.raw && c > 0)) ix_append(c, p, s, flags >> 8, t_ns);
            if (!sub_[c]) continue;
            if (p.raw && c > 0) continue;                         // raw: the whole band on channel 0 only, nothing on 1..3
            append(c, p, s);
        }
        if (pfmt_ == FMT_V61) {                                   // reporter reads these once a second: relaxed is enough
            st.last_code.store(codes, std::memory_order_relaxed); st.last_idx.store(p.idx, std::memory_order_relaxed);
            st.last_raw.store(p.raw ? 1u : 0u, std::memory_order_relaxed);
            if (p.raw) { ++st.raw_pkts; st.raw_samples += uint64_t(p.frames); }
        }
        return REJ_OK;
    }
    void flush_all() { for (int c = 0; c < 4; ++c) { if (sub_[c]) flush(c); if (subx_[c]) ix_flush(c); } }
private:
    struct Ix {                                 // one channel's indexed message being built (header space first)
        std::vector<float> f; std::vector<int16_t> s;
        uint32_t kind = 0, first = 0, run = 0, next = 0; size_t n = 0;
        uint32_t flags = 0; int64_t t_first_ns = 0;
    };
    static const size_t IXF = sizeof(IxHdr) / sizeof(float), IXS = sizeof(IxHdr) / sizeof(int16_t);
    void ix_append(int c, const Pkt& p, int s, uint32_t run, uint64_t t_ns) {
        Ix& x = ix_[c];
        const uint32_t kind = p.raw ? 1u : 0u;
        if (x.n && (kind != x.kind || run != x.run || p.idx != x.next)) ix_flush(c);   // contiguous messages only
        if (!x.n) { x.kind = kind; x.run = run; x.first = p.idx; ix_time(x, p.idx, t_ns); }
        const size_t nf = size_t(p.frames), k = size_t(p.k);
        if (fmt_ == Z_FC32) {
            if (x.f.empty()) x.f.resize(IXF);
            const size_t o = x.f.size(); x.f.resize(o + 2 * nf); float* d = x.f.data() + o;
            if (s < 0) std::memset(d, 0, 2 * nf * sizeof(float));
            else for (size_t f = 0; f < nf; ++f) { const uint32_t v = p.iq[f * k + size_t(s)];
                d[2 * f] = float(int16_t(v >> 16)) * (1.f / 32768.f); d[2 * f + 1] = float(int16_t(v & 0xFFFFu)) * (1.f / 32768.f); }
        } else {
            if (x.s.empty()) x.s.resize(IXS);
            const size_t o = x.s.size(); x.s.resize(o + 2 * nf); int16_t* d = x.s.data() + o;
            if (s < 0) std::memset(d, 0, 2 * nf * sizeof(int16_t));
            else for (size_t f = 0; f < nf; ++f) { const uint32_t v = p.iq[f * k + size_t(s)]; d[2 * f] = int16_t(v >> 16); d[2 * f + 1] = int16_t(v & 0xFFFFu); }
        }
        x.n += nf; x.next = p.idx + uint32_t(p.frames);
        if (x.n >= msg_) ix_flush(c);
    }
    // radio time of a message's first sample (raw only: kind 1 on channel 0, the time base of its run valid, r = 1)
    void ix_time(Ix& x, uint32_t idx, uint64_t t_ns) {
        x.flags = 0; x.t_first_ns = 0;
        if (x.kind != 1 || !tbget_) return;
        if (u_run_ != x.run) { u_run_ = x.run; u_have_ = false; }   // a new arm: the raw counter starts again at 0
        TimeBase tb;                                               // asked at every message: a failed start proof clears it
        if (!tbget_(x.run, tb) || tb.run != x.run || !tb.ok || !(tb.tick_hz > 0) || tb.n_ticks == 0) return;
        const double rate = tb.tick_hz / double(tb.n_ticks);
        if (!u_have_) { u_ext_ = 0; u_t_ = tb.host_start_ns; u_have_ = true; }  // the raw counter is 0 at the arm
        u_ext_ = unwrap_index(idx, u_ext_, u_t_, t_ns ? t_ns : u_t_, rate);
        if (t_ns) u_t_ = t_ns;
        x.t_first_ns = raw_time_ns(tb, u_ext_);
        x.flags = IX_TIME_VALID;
    }
    void ix_flush(int c) {
        Ix& x = ix_[c];
        if (!x.n || !pubx_) { x.n = 0; x.f.clear(); x.s.clear(); return; }
        const IxHdr h{ IX_MAGIC, IX_VERSION, x.kind, x.first, x.run, uint32_t(x.n), x.flags, 0u, x.t_first_ns };
        if (fmt_ == Z_FC32) { std::memcpy(x.f.data(), &h, sizeof h); pubx_(c, x.f.data(), x.f.size() * sizeof(float)); }
        else                { std::memcpy(x.s.data(), &h, sizeof h); pubx_(c, x.s.data(), x.s.size() * sizeof(int16_t)); }
        x.f.clear(); x.s.clear(); x.n = 0;
    }
    // W3 (v6.1): per start (run id = flags [31:8]) and per kind, packets never overlap: index >= the previous packet's
    // index + its frames (channelizer: the gate counts every ch0, sent or not, so a larger index = closed time, normal)
    // / + its samples (raw: the packer counts every sample after
    // the flush, so a larger index = a raw packet discarded -> raw_gap). Both counters run in both modes (DESIGN 4), so a
    // channelizer <-> raw switch keeps each counter running. Compared as a signed 32-bit difference, so a comparison is
    // only made while the time since the previous packet of that kind is well inside 2^31 indexes (review 2026-12-14 B1:
    // a quiet lane at BW 80 passes 2^31 frames in 54 s): otherwise, and for raw after any channelizer packet (the raw
    // counter ran on while raw was not selected, review S2), the sequence re-bases without a verdict.
    void index_check(const Pkt& p, uint32_t run, uint64_t t_ns, LaneStats& st) {
        const int kd = p.raw ? 1 : 0;
        if (run != run_) { have_[0] = have_[1] = false; run_ = run; }
        if (kd == 1 && last_kind_ == 0) have_[1] = false;
        last_kind_ = kd;
        if (have_[kd] && t_ns && t_[kd] && idx_rate_ > 0) {
            const double rate = kd ? 2.0 * idx_rate_ : idx_rate_;   // raw counts samples = 2 x frames
            if (double(t_ns > t_[kd] ? t_ns - t_[kd] : 0) * 1e-9 * rate > 1073741824.0) have_[kd] = false;   // 2^30: half the range
        }
        t_[kd] = t_ns;
        if (have_[kd]) {
            const int32_t d = int32_t(p.idx - next_[kd]);
            if (d < 0) ++st.idx_back;
            else if (kd == 1 && d > 0) ++st.raw_gap;
        }
        next_[kd] = p.idx + uint32_t(p.frames);                 // the lowest index the next packet of this kind may carry
        have_[kd] = true;
    }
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
    int pfmt_;                                  // FMT_V60 / FMT_V61
    Publish pubx_; bool subx_[4] = { false, false, false, false }; Ix ix_[4];
    TbGet tbget_;
    uint64_t u_ext_ = 0, u_t_ = 0; uint32_t u_run_ = 0xFFFFFFFFu; bool u_have_ = false;   // raw index unwrap anchor (run, 64-bit index, host time)
    uint32_t run_ = 0xFFFFFFFFu, next_[2] = { 0, 0 }; bool have_[2] = { false, false };
    uint64_t t_[2] = { 0, 0 }; int last_kind_ = -1; double idx_rate_ = 0;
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
    char magic[8];                              // "V6PK0001" (v6.0 packets) / "V6PK0002" (v6.1 packets A6 / A7, 2026-12-14)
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
