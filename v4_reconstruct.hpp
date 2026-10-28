// v4_reconstruct.hpp -- host v4 core for the v4.5 activity-gated channelizer. Local only.
// Pure C++14 (no UHD, no ZMQ) so it is tested offline: host_v4/test_v4_reconstruct.cpp.
// Used by rx_channelize_multi.cpp --v4. Rules: FROZEN_DESIGN_v4.md sections C and E.
//
// Packet (chan_pkt_gate.v): W0 = {A5, ant[3:0], mode 00, ver 01, mask[15:0]}, W1 = gate frame
// number of the first frame, W2 = {seq, epoch, flags, 00}, then F frames x k words (mask channels
// ascending), k = popcount(mask). mask, k and F = min(clamp(fcap,1,22), 349/k) are latched when a
// packet opens (FROZEN_DESIGN_v4.md:59,106): a mask change does NOT close it. The only early close
// is a channel-order error, possibly mid-frame; flag [1] then appears in the NEXT packet's W2. So
// with fcap fixed for the session (the host writes it once, before streaming), any packet with
// fewer than F frames is an order-error close (strict mode). A simulation that changed fcap
// mid-run is replayed with strict_short = false (only a remainder counts as short).
//
// Rebuild: every gate frame becomes 16 words (channel c = its payload word if mask bit c, else 0),
// the exact v3 stream. Frames the gate did not send are emitted as zero frames, either when the
// next packet shows the gap or, in silence (no packets at all), by tick(FRAME_COUNT): zero frames
// up to FRAME_COUNT - lag, so a packet still in flight is never overtaken. Gaps longer than
// max_gap are skipped (counted), never emitted in one burst. Gate frame numbers are unwrapped
// to 64 bits (the 32-bit counter wraps after 47.7 h at 25,000 frames/s).
#pragma once
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <sstream>
#include <string>
#include <vector>

namespace v4 {

inline int popc16(uint32_t m) { int n = 0; for (int b = 0; b < 16; ++b) n += (m >> b) & 1; return n; }

// The top 16 bits of W0 are fixed for a given antenna: A5, ant, mode 0, ver 1.
inline bool w0_ok(uint32_t w0, int ant) {
    return (w0 >> 16) == ((0xA5u << 8) | (uint32_t(ant & 15) << 4) | 0x1u) && (w0 & 0xFFFFu) != 0;
}

// UHD delivers each 32-bit word as an sc16 pair (re, im). mapping 1: re = bits[31:16];
// mapping 2: re = bits[15:0].
inline uint32_t word(uint16_t re, uint16_t im, int mapping) {
    return mapping == 2 ? (uint32_t(im) << 16) | re : (uint32_t(re) << 16) | im;
}
inline void sample(uint32_t w, int mapping, int16_t& re, int16_t& im) {   // inverse of word()
    if (mapping == 2) { re = int16_t(w & 0xFFFFu); im = int16_t(w >> 16); }
    else              { re = int16_t(w >> 16);     im = int16_t(w & 0xFFFFu); }
}
// From the first packet's W0 and W2 pairs: 1 or 2 = the one mapping that gives a valid W0 and a
// W2 with a zero low byte and zero flag high nibble; 0 = neither; 3 = both (decide later).
inline int detect_mapping(uint16_t re0, uint16_t im0, uint16_t re2, uint16_t im2, int ant) {
    auto ok = [&](int m) {
        const uint32_t w2 = word(re2, im2, m);
        return w0_ok(word(re0, im0, m), ant) && (w2 & 0xFFu) == 0 && ((w2 >> 8) & 0xF0u) == 0;
    };
    const bool a = ok(1), b = ok(2);
    return (a && b) ? 3 : a ? 1 : b ? 2 : 0;
}

inline uint32_t fmax_frames(int k, int fcap) {          // largest F the gate can send
    if (k < 1 || k > 16) return 0;
    const int c = fcap < 1 ? 1 : (fcap > 22 ? 22 : fcap), lim = 349 / k;
    return uint32_t(c < lim ? c : lim);
}

// SR 137 THRESH_T is an 8.8 linear power ratio; the RTL clamps it to >= 6 dB.
inline uint32_t thr_raw(double db) {
    const double r = std::round(std::pow(10.0, db / 10.0) * 256.0);
    return r > 65535.0 ? 65535u : (r < 0.0 ? 0u : uint32_t(r));
}

struct Stats {
    uint64_t pkts = 0, words = 0, rejected = 0,
             hdr_err = 0, len_err = 0, seq_err = 0, w1_err = 0, unflagged_gap = 0,
             short_pkts = 0, unflagged_short = 0,
             flag_cap = 0, flag_order = 0, flag_drop = 0, flag_disc = 0,
             data_frames = 0, zero_frames = 0, late_frames = 0, gap_resync = 0,
             epoch_change = 0, fc_backwards = 0, restarts = 0, stale = 0;
    // anything that means a malformed packet, lost data, a fault upstream of the gate (a
    // channel-order error = records lost or repeated before it) or an unexpected reset.
    // stale = packets of an older epoch delivered after a host Start: counted, not an error.
    bool hard_errors() const {
        return hdr_err || len_err || seq_err || w1_err || unflagged_gap || short_pkts || unflagged_short ||
               flag_cap || flag_order || flag_disc || late_frames || gap_resync || epoch_change || fc_backwards;
    }
};

class Recon {
public:
    Recon(int ant, double frame_rate, double lag_s = 0.1, double max_gap_s = 2.0, int fcap = 22)
        : ant_(ant), lag_s_(lag_s), max_gap_s_(max_gap_s), fcap_(fcap) {
        set_frame_rate(frame_rate);
        resync_(); expect_seq0_ = false;                  // capture may start mid-epoch
    }
    void set_frame_rate(double fps) {
        fps_ = fps;
        lag_f_ = uint64_t(std::ceil(lag_s_ * fps));
        max_gap_f_ = uint64_t(std::ceil(max_gap_s_ * fps));
    }
    void set_fcap(int f) { fcap_ = f; }
    void set_lag_s(double s) { lag_s_ = s; set_frame_rate(fps_); }   // v5 host 2026-10-28: lag follows the DDC rate
    void set_max_gap_s(double s) { max_gap_s_ = s; set_frame_rate(fps_); }   // v5 host 2026-10-28: bounded in frames
    void set_strict_short(bool s) { strict_short_ = s; }
    double frame_rate() const { return fps_; }
    uint64_t lag_frames() const { return lag_f_; }

    // After the host's soft reset (Start = stop, drain, reset, start): the gate frame counter
    // and seq restart at 0 and a new epoch begins. The output stream continues where it was.
    // expect_epoch = the epoch read back after the reset (RB 131): until a packet of that epoch
    // arrives, packets of any other epoch are leftovers of the previous session (a soft reset
    // does not clear committed packets, the output FIFO or the framer) and are dropped.
    void restart(int expect_epoch = -1) {
        resync_(); have_ep_ = false; expect_new_ep_ = false; expect_ep_ = expect_epoch; ++st.restarts;
    }

    // One CHDR payload (L words). Appends 16 words per rebuilt frame to out.
    // Returns false if the packet was rejected (nothing appended for it).
    bool packet(const uint32_t* p, size_t L, std::vector<uint32_t>& out) {
        ++st.pkts; st.words += L;
        if (L < 4) { ++st.len_err; ++st.rejected; return false; }
        const uint32_t w0 = p[0], w1 = p[1], w2 = p[2];
        const uint32_t m = w0 & 0xFFFFu, seq = w2 >> 24, ep = (w2 >> 16) & 255u, fl = (w2 >> 8) & 255u;
        if (!w0_ok(w0, ant_) || (w2 & 0xFFu) || (fl & 0xF0u)) { ++st.hdr_err; ++st.rejected; return false; }
        const int k = popc16(m);
        const size_t P = L - 3;
        const uint32_t Ff = uint32_t(P / size_t(k)), rem = uint32_t(P % size_t(k));
        if (Ff > fmax_frames(k, fcap_) || (Ff == fmax_frames(k, fcap_) && rem)) {
            ++st.len_err; ++st.rejected; return false;
        }
        if (!have_ep_ && expect_ep_ >= 0 && int(ep) != expect_ep_) { ++st.stale; return false; }
        if (fl & 1u) ++st.flag_cap;
        if (fl & 2u) ++st.flag_order;
        if (fl & 4u) ++st.flag_drop;
        if (fl & 8u) ++st.flag_disc;

        // epoch: a change the host did not cause means the core was reset behind its back
        if (have_ep_ && ep != ep_) { if (!expect_new_ep_) { ++st.epoch_change; resync_(); } }
        ep_ = ep; have_ep_ = true; expect_new_ep_ = false;

        uint64_t g1 = unwrap_(w1, have_prev_ ? pend_ : g_emit_);
        // far backwards inside one epoch (e.g. a ce_rst that left epoch at 0): treat as a reset
        if (have_prev_ && g1 + max_gap_f_ < pend_) { ++st.w1_err; resync_(); g1 = unwrap_(w1, 0); }

        if (have_prev_) {
            if (seq != ((pseq_ + 1u) & 255u)) ++st.seq_err;
            if (g1 > pend_)      { if (!(fl & 6u)) ++st.unflagged_gap; }
            else if (g1 < pend_) ++st.w1_err;              // the gate never repeats a frame
            if (pend_short_ && !(fl & 2u)) ++st.unflagged_short;
        } else if (expect_seq0_ && seq != 0) ++st.seq_err;

        if (g1 > g_emit_) {                                // frames the gate skipped (mask 0)
            const uint64_t gap = g1 - g_emit_;
            if (gap > max_gap_f_) { ++st.gap_resync; skip_to_(g1); }
            else zeros_(gap, out);
        }
        int ch[16]; int n = 0;
        for (int c = 0; c < 16; ++c) if (m >> c & 1u) ch[n++] = c;
        const uint32_t nfr = Ff + (rem ? 1u : 0u);
        const bool is_short = rem != 0 || (strict_short_ && Ff < fmax_frames(k, fcap_));
        if (is_short) ++st.short_pkts;
        for (uint32_t f = 0; f < nfr; ++f) {
            if (g1 + f < g_emit_) { ++st.late_frames; continue; }   // already zero-filled
            const size_t base = out.size();
            out.resize(base + 16, 0u);
            const uint32_t nw = (f < Ff) ? uint32_t(k) : rem;
            for (uint32_t j = 0; j < nw; ++j) out[base + size_t(ch[j])] = p[3 + size_t(f) * size_t(k) + j];
            ++st.data_frames; ++g_emit_;
        }
        pend_ = g1 + nfr; pend_short_ = is_short; pseq_ = seq; have_prev_ = true; expect_seq0_ = false;
        return true;
    }

    // Silence pacing: FRAME_COUNT just read (RB 134); emit zero frames up to it minus the lag.
    // max_frames (v5 host, 2026-10-28): emit at most this many zero frames per call and return how many are still
    // owed; call again with the SAME fc32 for the rest (d = 0, so nothing else changes). At 40 MS/s one call could
    // otherwise append 2 s = 10 M frames (640 MB). Default = unlimited = the old behaviour, return 0.
    uint64_t tick(uint32_t fc32, std::vector<uint32_t>& out, uint64_t max_frames = UINT64_MAX) {
        return pace_(fc32, lag_f_, out, max_frames);
    }
    // At a stop, after the drain: nothing more is in flight, fill up to FRAME_COUNT itself.
    uint64_t flush_to(uint32_t fc32, std::vector<uint32_t>& out, uint64_t max_frames = UINT64_MAX) {
        return pace_(fc32, 0, out, max_frames);
    }

    int64_t emitted() const { return base_ + int64_t(g_emit_); }   // frames output so far
    uint64_t gate_pos() const { return g_emit_; }                  // next gate frame to emit
    void debug_seek(uint64_t g) { base_ -= int64_t(g) - int64_t(g_emit_); g_emit_ = fc_ = pend_ = g; }  // tests only

    Stats st;

private:
    static uint64_t unwrap_(uint32_t x, uint64_t ref) {
        return uint64_t(int64_t(ref) + int64_t(int32_t(x - uint32_t(ref))));
    }
    void zeros_(uint64_t n, std::vector<uint32_t>& out) {
        out.resize(out.size() + size_t(n) * 16u, 0u);
        st.zero_frames += n; g_emit_ += n;
    }
    void skip_to_(uint64_t g) { base_ -= int64_t(g) - int64_t(g_emit_); g_emit_ = g; }
    void resync_() {
        base_ += int64_t(g_emit_); g_emit_ = 0; fc_ = 0; pend_ = 0;
        have_prev_ = false; pend_short_ = false; expect_seq0_ = true;
    }
    uint64_t pace_(uint32_t fc32, uint64_t lag, std::vector<uint32_t>& out, uint64_t cap) {
        const int32_t d = int32_t(fc32 - uint32_t(fc_));
        if (d < 0) {                                       // frame counter went backwards: reset
            ++st.fc_backwards; resync_(); expect_new_ep_ = true; fc_ = fc32;
        } else fc_ += uint64_t(d);
        if (fc_ <= lag) return 0;
        const uint64_t target = fc_ - lag;
        if (target <= g_emit_) return 0;
        const uint64_t n = target - g_emit_;
        if (n > max_gap_f_) { ++st.gap_resync; skip_to_(target); return 0; }
        if (cap == 0) cap = 1;                             // 0 would owe the same n forever (review 2026-10-28)
        const uint64_t k = n < cap ? n : cap;
        zeros_(k, out);
        return n - k;
    }

    int ant_; double lag_s_, max_gap_s_; int fcap_;
    double fps_ = 0; uint64_t lag_f_ = 0, max_gap_f_ = 0;
    int64_t base_ = 0;            // output frame = base_ + gate frame (per epoch)
    uint64_t g_emit_ = 0;         // next gate frame to emit
    uint64_t fc_ = 0;             // last FRAME_COUNT, unwrapped
    uint64_t pend_ = 0;           // gate frame after the previous packet
    uint32_t ep_ = 0, pseq_ = 0;
    int expect_ep_ = -1;
    bool have_ep_ = false, have_prev_ = false, pend_short_ = false, expect_seq0_ = false,
         expect_new_ep_ = false, strict_short_ = true;
};

// ---------------------------------------------------------------- control commands (:5560)
// ping | status | thr <ant> <dB> | bw <ant> <Hz> | start <ant|all> | stop <ant|all> | reset <ant|all>
// Any command may end with "until=<unix ms>": the sender's deadline. A command read after it (the
// host was stalled, e.g. Ctrl-Z, while the sender gave up) is refused instead of run late.
struct Cmd {
    enum Type { PING, STATUS, THR, BW, START, STOP, RESET, BAD } t = BAD;
    int ant = -1;                 // -1 = all
    double val = 0;
    long long until_ms = 0;       // 0 = no deadline
    std::string err;
};
static const double THR_DB_MIN = 6.0, THR_DB_MAX = 24.0;     // RTL clamp / 8.8 maximum
static const double BW_MIN = 100e3, BW_MAX = 5e6;            // DDC output rate per antenna

inline Cmd parse_cmd(const std::string& line) {
    Cmd c; std::istringstream is(line); std::string w, a, extra; is >> w;
    auto bad = [&](const std::string& e) { c.t = Cmd::BAD; c.err = e; return c; };
    auto get_ant = [&](bool allow_all) -> bool {
        if (!(is >> a)) return false;
        if (allow_all && a == "all") { c.ant = -1; return true; }
        if (a.size() != 1 || a[0] < '0' || a[0] > '3') return false;
        c.ant = a[0] - '0'; return true;
    };
    if (w == "ping")   { c.t = Cmd::PING; }
    else if (w == "status") { c.t = Cmd::STATUS; }
    else if (w == "thr" || w == "bw") {
        if (!get_ant(false)) return bad(w + ": antenna must be 0..3");
        std::string v; if (!(is >> v)) return bad(w + ": value missing");
        char* e = nullptr; c.val = std::strtod(v.c_str(), &e);
        if (!e || *e || !std::isfinite(c.val)) return bad(w + ": value is not a number");
        if (w == "thr") {
            c.t = Cmd::THR;
            if (c.val < THR_DB_MIN || c.val > THR_DB_MAX) return bad("thr: dB must be 6..24");
        } else {
            c.t = Cmd::BW;
            if (c.val < BW_MIN || c.val > BW_MAX) return bad("bw: Hz must be 100e3..5e6");
        }
    } else if (w == "start" || w == "stop" || w == "reset") {
        if (!get_ant(true)) return bad(w + ": antenna must be 0..3 or all");
        c.t = (w == "start") ? Cmd::START : (w == "stop") ? Cmd::STOP : Cmd::RESET;
    } else return bad("unknown command '" + w + "'");
    if (is >> extra) {
        if (extra.compare(0, 6, "until=") != 0) return bad("unexpected '" + extra + "'");
        const std::string v = extra.substr(6); char* e = nullptr;
        c.until_ms = std::strtoll(v.c_str(), &e, 10);
        if (v.empty() || !e || *e || c.until_ms <= 0) return bad("until= needs unix milliseconds");
        if (is >> extra) return bad("unexpected '" + extra + "'");
    }
    return c;
}

} // namespace v4
