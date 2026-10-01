// test_v4_reconstruct -- offline tests of ../v4_reconstruct.hpp (host v4). Local only.
//   (no args)  synthetic unit tests: gaps, silence pacing, late packets, short packets, epoch
//              change, 32-bit wrap, frame counter backwards, rate change, header/length errors,
//              seq, oversize gap, stop flush, word mapping, control commands. Exit 0 = all pass.
//   --replay OUT.txt --ant A --epochs "e0:N0,e1:N1,..." --recon FILE
//              rebuild a simulation's gated output (lines "<hex> <last>", "H" at a ce_rst) the way
//              the host does, one epoch per host Start (restart) and a stop flush to the epoch's
//              final frame count; write one line of 16 hex words per output frame. chk_host_v4.py
//              then compares every frame with the ungated downselect records of the same run.
// Build: g++ -std=c++14 -O2 -Wall -Wextra test_v4_reconstruct.cpp -o test_v4_reconstruct
#include "../v4_reconstruct.hpp"
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <map>
#include <string>
#include <vector>

using v4::Recon;
static int g_fail = 0, g_n = 0;
#define CHECK(cond) do { ++g_n; if (!(cond)) { ++g_fail; std::printf("  FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); } } while (0)

static uint32_t val(uint64_t frame, int ch) { return 0xD0000000u | uint32_t((frame & 0xFFFFFu) << 4) | uint32_t(ch); }
// A packet as the gate builds it. nwords < 0: full F*k payload; else exactly nwords payload words.
static std::vector<uint32_t> pkt(int ant, uint32_t mask, uint32_t w1, uint32_t seq, uint32_t ep,
                                 uint32_t fl, uint32_t F, int nwords = -1) {
    std::vector<uint32_t> p{ (0xA5u << 24) | (uint32_t(ant) << 20) | (1u << 16) | mask, w1,
                             (seq << 24) | (ep << 16) | (fl << 8) };
    std::vector<int> ch; for (int c = 0; c < 16; ++c) if (mask >> c & 1u) ch.push_back(c);
    const size_t n = nwords < 0 ? size_t(F) * ch.size() : size_t(nwords);
    for (size_t j = 0; j < n; ++j) p.push_back(val(uint64_t(w1) + j / ch.size(), ch[j % ch.size()]));
    return p;
}
static bool feed(Recon& r, const std::vector<uint32_t>& p, std::vector<uint32_t>& out) {
    return r.packet(p.data(), p.size(), out);
}
static size_t frames(const std::vector<uint32_t>& o) { return o.size() / 16; }
static bool all_zero(const std::vector<uint32_t>& o, size_t f0, size_t f1) {
    for (size_t i = f0 * 16; i < f1 * 16; ++i)
        if (o[i]) return false;
    return true;
}
static void T(const char* name) { std::printf("-- %s\n", name); }

static void unit() {
    const double FPS = 25000.0;   // 200 kS/s -> 25,000 frames/s
    { T("contiguous packets, one channel");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      for (uint32_t i = 0; i < 3; ++i) CHECK(feed(r, pkt(0, 0x0004, 22 * i, i, 0, 0, 22), o));
      CHECK(frames(o) == 66);
      bool ok = true;
      for (size_t f = 0; f < 66; ++f) for (int c = 0; c < 16; ++c)
          if (o[f * 16 + c] != (c == 2 ? val(f, 2) : 0u)) ok = false;
      CHECK(ok); CHECK(!r.st.hard_errors()); CHECK(r.st.data_frames == 66 && r.st.zero_frames == 0); }
    { T("four channels, ascending order inside each frame");
      Recon r(2, FPS); r.restart(); std::vector<uint32_t> o;
      CHECK(feed(r, pkt(2, 0x8421, 0, 0, 0, 0, 22), o));
      CHECK(frames(o) == 22);
      bool ok = true;
      for (size_t f = 0; f < 22; ++f) for (int c = 0; c < 16; ++c) {
          const bool on = (c == 0 || c == 5 || c == 10 || c == 15);
          if (o[f * 16 + c] != (on ? val(f, c) : 0u)) ok = false; }
      CHECK(ok); CHECK(!r.st.hard_errors()); }
    { T("16 channels: F is capped at floor(349/16) = 21");
      Recon r(1, FPS); r.restart(); std::vector<uint32_t> o;
      CHECK(!feed(r, pkt(1, 0xFFFF, 0, 0, 0, 0, 22), o)); CHECK(r.st.len_err == 1); CHECK(o.empty());
      Recon r2(1, FPS); r2.restart(); std::vector<uint32_t> o2;
      CHECK(feed(r2, pkt(1, 0xFFFF, 0, 0, 0, 0, 21), o2)); CHECK(frames(o2) == 21); CHECK(!r2.st.hard_errors()); }
    { T("fcap 8: a 9-frame packet is rejected");
      Recon r(0, FPS, 0.1, 2.0, 8); r.restart(); std::vector<uint32_t> o;
      CHECK(!feed(r, pkt(0, 0x0001, 0, 0, 0, 0, 9), o)); CHECK(feed(r, pkt(0, 0x0001, 0, 0, 0, 0, 8), o)); }
    { T("flagged gap (mask was 0) is zero-filled; unflagged gap is an error");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 0, 0, 22), o);
      feed(r, pkt(0, 0x0004, 100, 1, 0, 4, 22), o);
      CHECK(frames(o) == 122); CHECK(all_zero(o, 22, 100)); CHECK(o[100 * 16 + 2] == val(100, 2));
      CHECK(r.st.zero_frames == 78); CHECK(!r.st.hard_errors());
      Recon q(0, FPS); q.restart(); std::vector<uint32_t> o2;
      feed(q, pkt(0, 0x0004, 0, 0, 0, 0, 22), o2); feed(q, pkt(0, 0x0004, 100, 1, 0, 0, 22), o2);
      CHECK(q.st.unflagged_gap == 1); CHECK(frames(o2) == 122); }
    { T("first packet after Start: frames before it are zeros (warm-up / no signal)");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0010, 300, 0, 1, 4, 22), o);
      CHECK(frames(o) == 322); CHECK(all_zero(o, 0, 300)); CHECK(!r.st.hard_errors()); }
    { T("silence pacing: zero frames up to FRAME_COUNT - lag (100 ms = 2500 frames)");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      CHECK(r.lag_frames() == 2500);
      r.tick(1000, o);  CHECK(frames(o) == 0);
      r.tick(10000, o); CHECK(frames(o) == 7500);
      feed(r, pkt(0, 0x0004, 8000, 0, 0, 4, 22), o);
      CHECK(frames(o) == 8022); CHECK(all_zero(o, 0, 8000)); CHECK(o[8000 * 16 + 2] == val(8000, 2));
      r.tick(20000, o); CHECK(frames(o) == 17500); CHECK(!r.st.hard_errors());
      r.tick(20000, o); CHECK(frames(o) == 17500);        // same count again: nothing new
      // a LOWER count can only mean a reset: resync, then 17,600 - 2,500 zero frames of the new epoch
      std::vector<uint32_t> o2; r.tick(17600, o2); CHECK(r.st.fc_backwards == 1); CHECK(frames(o2) == 15100); }
    { T("late packet: frames already zero-filled are dropped and counted");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      r.tick(10000, o);                                   // emitted 0..7499
      feed(r, pkt(0, 0x0004, 7490, 0, 0, 4, 22), o);      // 7490..7511
      CHECK(r.st.late_frames == 10); CHECK(r.st.data_frames == 12); CHECK(frames(o) == 7512);
      CHECK(o[7500 * 16 + 2] == val(7500, 2)); CHECK(r.st.hard_errors()); }
    { T("short packet (order-error close, ends mid-frame) + flag [1] in the next packet");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      CHECK(feed(r, pkt(0, 0x0003, 0, 0, 0, 0, 0, 5), o));   // k=2, 5 words: 2 frames + ch0 only
      CHECK(frames(o) == 3); CHECK(o[2 * 16 + 0] == val(2, 0)); CHECK(o[2 * 16 + 1] == 0);
      CHECK(r.st.short_pkts == 1);
      feed(r, pkt(0, 0x0003, 10, 1, 0, 2, 22), o);
      CHECK(r.st.unflagged_short == 0 && r.st.unflagged_gap == 0); CHECK(frames(o) == 32);
      Recon q(0, FPS); q.restart(); std::vector<uint32_t> o2;
      feed(q, pkt(0, 0x0003, 0, 0, 0, 0, 0, 5), o2); feed(q, pkt(0, 0x0003, 3, 1, 0, 0, 22), o2);
      CHECK(q.st.unflagged_short == 1); }
    { T("strict: fewer than F whole frames = order-error close; needs flag [1] next; all hard errors");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0001, 0, 0, 0, 0, 5), o);                 // k=1, F would be 22
      CHECK(r.st.short_pkts == 1); CHECK(frames(o) == 5);
      feed(r, pkt(0, 0x0001, 9, 1, 0, 0, 22), o);                // no flag [1]
      CHECK(r.st.unflagged_short == 1); CHECK(r.st.hard_errors());
      Recon q(0, FPS); q.restart(); std::vector<uint32_t> o2;
      feed(q, pkt(0, 0x0001, 0, 0, 0, 0, 5), o2); feed(q, pkt(0, 0x0001, 9, 1, 0, 2, 22), o2);
      CHECK(q.st.unflagged_short == 0 && q.st.flag_order == 1); CHECK(q.st.hard_errors());   // still a fault
      Recon l(0, FPS); l.set_strict_short(false); l.restart(); std::vector<uint32_t> o3;  // fcap changed mid-run
      feed(l, pkt(0, 0x0001, 0, 0, 0, 0, 1), o3); feed(l, pkt(0, 0x0001, 1, 1, 0, 0, 22), o3);
      CHECK(l.st.short_pkts == 0); CHECK(!l.st.hard_errors()); }
    { T("host Start with the read-back epoch: leftovers of the previous session are dropped");
      Recon r(0, FPS); r.restart(7); std::vector<uint32_t> o;
      CHECK(!feed(r, pkt(0, 0x0004, 3000000, 41, 6, 0, 22), o));  // previous session (epoch 6)
      CHECK(!feed(r, pkt(0, 0x0004, 3000022, 42, 6, 0, 22), o));
      CHECK(r.st.stale == 2); CHECK(o.empty());
      CHECK(feed(r, pkt(0, 0x0004, 300, 0, 7, 4, 22), o));        // first packet of the new epoch
      CHECK(frames(o) == 322); CHECK(!r.st.hard_errors());
      CHECK(feed(r, pkt(0, 0x0004, 322, 1, 7, 0, 22), o)); CHECK(r.st.stale == 2); }
    { T("partial first frame only (fewer words than k)");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      CHECK(feed(r, pkt(0, 0x0007, 0, 0, 0, 0, 0, 2), o)); CHECK(frames(o) == 1);
      CHECK(o[0] == val(0, 0) && o[1] == val(0, 1) && o[2] == 0); }
    { T("epoch change without a host Start: counted, output continues at the current position");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 0, 0, 22), o);
      feed(r, pkt(0, 0x0004, 0, 0, 1, 0, 22), o);
      CHECK(r.st.epoch_change == 1); CHECK(frames(o) == 44); CHECK(o[22 * 16 + 2] == val(0, 2));
      CHECK(r.st.seq_err == 0); }
    { T("host Start (restart) between epochs: no error, seq restarts at 0");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 5, 0, 22), o); r.flush_to(30, o); r.restart();
      feed(r, pkt(0, 0x0004, 0, 0, 6, 0, 22), o);
      CHECK(frames(o) == 52); CHECK(!r.st.hard_errors()); CHECK(r.st.restarts == 2);
      Recon q(0, FPS); q.restart(); std::vector<uint32_t> o2;
      feed(q, pkt(0, 0x0004, 0, 3, 5, 0, 22), o2); CHECK(q.st.seq_err == 1); }  // first seq must be 0
    { T("32-bit wrap of W1 and FRAME_COUNT (47.7 h at 25,000 frames/s)");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      r.debug_seek(0xFFFFFFF0ull);
      feed(r, pkt(0, 0x0004, 0xFFFFFFF0u, 0, 0, 0, 22), o);
      feed(r, pkt(0, 0x0004, 6u, 1, 0, 0, 22), o);        // 0xFFFFFFF0 + 22 = 2^32 + 6
      r.tick(5000u, o);
      CHECK(frames(o) == 44 + (5000 - 2500 - 28)); CHECK(!r.st.hard_errors());
      CHECK(r.gate_pos() == 0x100000000ull + 2500); }
    { T("FRAME_COUNT backwards (core reset behind the host): counted, resynchronised");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      r.tick(50000, o); CHECK(frames(o) == 47500);
      r.tick(100, o);   CHECK(r.st.fc_backwards == 1);
      feed(r, pkt(0, 0x0004, 0, 0, 1, 0, 22), o);         // new epoch, frame 0
      CHECK(r.st.epoch_change == 0); CHECK(frames(o) == 47522); CHECK(o[47500 * 16 + 2] == val(0, 2)); }
    { T("W1 far backwards inside one epoch (ce_rst, epoch stays 0): counted, resynchronised");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      r.debug_seek(200000); feed(r, pkt(0, 0x0004, 200000, 0, 0, 0, 22), o);
      feed(r, pkt(0, 0x0004, 0, 0, 0, 0, 22), o);
      CHECK(r.st.w1_err == 1); CHECK(r.st.late_frames == 0); CHECK(frames(o) == 44); }
    { T("rate change: lag stays 100 ms in time");
      Recon r(0, FPS); r.set_frame_rate(250000.0); CHECK(r.lag_frames() == 25000);
      r.set_frame_rate(12500.0); CHECK(r.lag_frames() == 1250); }
    { T("gap longer than max_gap (2 s) is skipped, not emitted");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 0, 0, 22), o);
      feed(r, pkt(0, 0x0004, 60022, 1, 0, 4, 22), o);
      CHECK(r.st.gap_resync == 1); CHECK(frames(o) == 44);
      std::vector<uint32_t> o2; Recon q(0, FPS); q.restart(); q.tick(200000, o2);
      CHECK(q.st.gap_resync == 1); CHECK(o2.empty()); }
    { T("header errors are rejected and emit nothing");
      std::vector<std::vector<uint32_t>> bad;
      auto g = pkt(0, 0x0004, 0, 0, 0, 0, 22);
      auto b = g; b[0] = (b[0] & 0x00FFFFFFu) | 0xA4000000u; bad.push_back(b);   // marker
      b = g; b[0] = (b[0] & 0xFF0FFFFFu) | (3u << 20);       bad.push_back(b);   // other antenna
      b = g; b[0] = (b[0] & 0xFFF0FFFFu) | (2u << 16);       bad.push_back(b);   // ver 2
      b = g; b[0] &= 0xFFFF0000u;                            bad.push_back(b);   // mask 0
      b = g; b[2] |= 0x01u;                                  bad.push_back(b);   // W2 low byte
      b = g; b[2] |= 0x10u << 8;                             bad.push_back(b);   // flags [7:4]
      for (auto& p : bad) { Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
          CHECK(!feed(r, p, o)); CHECK(o.empty()); CHECK(r.st.hdr_err == 1); }
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o; std::vector<uint32_t> runt(g.begin(), g.begin() + 3);
      CHECK(!feed(r, runt, o)); CHECK(r.st.len_err == 1); }
    { T("seq must step by 1 (mod 256)");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 0, 0, 22), o); feed(r, pkt(0, 0x0004, 22, 2, 0, 0, 22), o);
      CHECK(r.st.seq_err == 1);
      Recon q(0, FPS); q.restart(); std::vector<uint32_t> o2; uint32_t w = 0;
      for (uint32_t s = 0; s < 300; ++s) { feed(q, pkt(0, 0x0004, w, s & 255u, 0, 0, 22), o2); w += 22; }
      CHECK(q.st.seq_err == 0); }
    { T("flags [0] cap and [3] discard are hard errors");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 0, 8, 22), o); CHECK(r.st.flag_disc == 1); CHECK(r.st.hard_errors());
      Recon q(0, FPS); q.restart(); feed(q, pkt(0, 0x0004, 0, 0, 0, 1, 22), o); CHECK(q.st.hard_errors()); }
    { T("stop flush fills up to FRAME_COUNT exactly (no lag)");
      Recon r(0, FPS); r.restart(); std::vector<uint32_t> o;
      feed(r, pkt(0, 0x0004, 0, 0, 0, 0, 22), o); r.flush_to(1000, o);
      CHECK(frames(o) == 1000); CHECK(all_zero(o, 22, 1000)); }
    { T("word mapping from the first packet (W0, W2)");
      const uint32_t w0 = (0xA5u << 24) | (2u << 20) | (1u << 16) | 0x0004u, w2 = 0x00010400u;
      CHECK(v4::detect_mapping(uint16_t(w0 >> 16), uint16_t(w0), uint16_t(w2 >> 16), uint16_t(w2), 2) == 1);
      CHECK(v4::detect_mapping(uint16_t(w0), uint16_t(w0 >> 16), uint16_t(w2), uint16_t(w2 >> 16), 2) == 2);
      CHECK(v4::detect_mapping(0x1234, 0x5678, 0, 0, 2) == 0);
      CHECK(v4::detect_mapping(uint16_t(w0 >> 16), uint16_t(w0), uint16_t(w2 >> 16), uint16_t(w2), 0) == 0); // wrong ant
      // pathological: mask 0xA521 and epoch 0 make both mappings look valid -> 3, decide later
      const uint32_t a0 = 0xA521A521u, a2 = 0x00000000u;
      CHECK(v4::detect_mapping(uint16_t(a0 >> 16), uint16_t(a0), uint16_t(a2 >> 16), uint16_t(a2), 2) == 3);
      for (int m = 1; m <= 2; ++m) { int16_t re, im; v4::sample(v4::word(0x8001, 0x7FFE, m), m, re, im);
          CHECK(re == int16_t(0x8001) && im == int16_t(0x7FFE)); } }
    { T("SR 137 threshold encoding");
      CHECK(v4::thr_raw(9.0) == 2033); CHECK(v4::thr_raw(6.0) == 1019); CHECK(v4::thr_raw(24.0) == 64304); }
    { T("control commands");
      using v4::Cmd; using v4::parse_cmd;
      CHECK(parse_cmd("ping").t == Cmd::PING); CHECK(parse_cmd("status").t == Cmd::STATUS);
      auto c = parse_cmd("thr 2 9.5"); CHECK(c.t == Cmd::THR && c.ant == 2 && c.val == 9.5);
      c = parse_cmd("bw 0 400e3"); CHECK(c.t == Cmd::BW && c.ant == 0 && c.val == 400e3);
      c = parse_cmd("start all"); CHECK(c.t == Cmd::START && c.ant == -1);
      c = parse_cmd("stop 2");    CHECK(c.t == Cmd::STOP && c.ant == 2);
      c = parse_cmd("reset 0");   CHECK(c.t == Cmd::RESET && c.ant == 0);
      CHECK(c.until_ms == 0);
      c = parse_cmd("thr 2 9.5 until=1790000000123"); CHECK(c.t == Cmd::THR && c.val == 9.5 && c.until_ms == 1790000000123LL);
      c = parse_cmd("ping until=42"); CHECK(c.t == Cmd::PING && c.until_ms == 42);
      for (const char* s : { "start 0 until=", "start 0 until=abc", "start 0 until=0", "start 0 until=-5",
                             "start 0 until=12 x", "start 0 till=12", "start 0 until=12 until=13" })
          { auto b = parse_cmd(s); if (b.t != Cmd::BAD) std::printf("  not rejected: '%s'\n", s); CHECK(b.t == Cmd::BAD); }
      for (const char* s : { "thr 2 5.9", "thr 2 24.1", "thr 4 9", "thr x 9", "thr 2", "thr 2 9dB",
                             "bw 0 99e3", "bw 0 6e6", "bw 0 nan", "start", "start 5", "stop 0 1",
                             "foo", "", "thr all 9", "bw 0 inf" })
          { auto b = parse_cmd(s); if (b.t != Cmd::BAD) std::printf("  not rejected: '%s'\n", s); CHECK(b.t == Cmd::BAD); } }
}

// ---------------------------------------------------------------- replay of simulation output
// Unpaced: packets in order, gaps filled from W1, a stop flush to the epoch's final count.
// Paced (--paced SEED): each packet becomes available at the end of its last frame plus a random
// network/host latency in [0, lat_max_ms] (order kept); the host loop takes a packet as soon as one
// is available, otherwise recv times out after recv_ms and the host ticks with FRAME_COUNT =
// frames elapsed (capped at the epoch's final count). With lat_max < lag the output must be
// IDENTICAL to the unpaced one; with lat_max > lag, data is overtaken (late) -- a negative control.
static uint64_t g_rng = 1;
static double urand() { g_rng = g_rng * 6364136223846793005ull + 1442695040888963407ull; return double(g_rng >> 11) / double(1ull << 53); }

static int replay(const std::string& fn, int ant, const std::string& epochs, const std::string& recon,
                  bool strict, long seed, double lag_ms, double lat_max_ms, double recv_ms) {
    std::vector<std::pair<uint32_t, uint32_t>> ep;            // (epoch, final frame count)
    { std::string s = epochs + ","; std::string t;
      for (char c : s) { if (c != ',') { t += c; continue; } if (t.empty()) continue;
          const size_t k = t.find(':'); ep.push_back({ uint32_t(std::stoul(t.substr(0, k))), uint32_t(std::stoul(t.substr(k + 1))) }); t.clear(); } }
    std::ifstream f(fn); if (!f) { std::printf("cannot open %s\n", fn.c_str()); return 2; }
    std::vector<std::vector<std::vector<uint32_t>>> byep(ep.size());   // packets per epoch, in order
    { std::vector<uint32_t> cur; std::string line; size_t ei = 0;
      while (std::getline(f, line)) {
          if (line.empty()) continue;
          if (line[0] == 'H') { cur.clear(); continue; }      // FIFO/framer drop a cut packet
          const size_t sp = line.find(' ');
          cur.push_back(uint32_t(std::stoul(line.substr(0, sp), nullptr, 16)));
          if (line.substr(sp + 1, 1) != "1") continue;
          const uint32_t e = (cur.size() > 2) ? ((cur[2] >> 16) & 255u) : 0;
          while (ei < ep.size() && ep[ei].first != e) ++ei;
          if (ei == ep.size()) { std::printf("packet in epoch %u not in --epochs (or out of order)\n", e); return 2; }
          byep[ei].push_back(cur); cur.clear();
      } }
    const double FPS = 25000.0;
    const bool paced = seed >= 0; g_rng = uint64_t(seed) * 2654435761ull + 12345u;
    Recon r(ant, FPS, paced ? lag_ms / 1000.0 : 0.1, paced ? 2.0 : 1e9);
    r.set_strict_short(strict);
    std::vector<uint32_t> out; uint64_t ticks = 0;
    for (size_t ei = 0; ei < ep.size(); ++ei) {
        r.restart(int(ep[ei].first));
        const uint32_t N = ep[ei].second;
        if (!paced) { for (auto& p : byep[ei]) r.packet(p.data(), p.size(), out); r.flush_to(N, out); continue; }
        auto fc_at = [&](double t) { const double x = std::floor(t * FPS); return uint32_t(x < 0 ? 0 : (x > N ? N : x)); };
        double t = 0, t_prev = 0;
        std::vector<double> avail;
        for (auto& p : byep[ei]) {                            // available after its last frame + latency
            const int k = v4::popc16(p[0] & 0xFFFFu); const double nfr = k ? double((p.size() - 3 + k - 1) / k) : 0;
            t_prev = std::max(t_prev, (double(p[1]) + nfr) / FPS + urand() * lat_max_ms / 1000.0);
            avail.push_back(t_prev);
        }
        for (size_t i = 0; i < byep[ei].size(); ) {
            if (avail[i] <= t) { r.packet(byep[ei][i].data(), byep[ei][i].size(), out); ++i; continue; }
            if (avail[i] - t < recv_ms / 1000.0) { t = avail[i]; continue; }
            t += recv_ms / 1000.0; r.tick(fc_at(t), out); ++ticks;   // recv timed out: silence pacing
        }
        const double t_end = double(N) / FPS + lag_ms / 1000.0;     // silence after the last packet
        while (t < t_end) { t += recv_ms / 1000.0; r.tick(fc_at(t), out); ++ticks; }
        r.flush_to(N, out);                                         // host stop
    }
    std::ofstream o(recon);
    for (size_t i = 0; i < out.size(); i += 16) {
        char b[16 * 9 + 2]; int n = 0;
        for (int c = 0; c < 16; ++c) n += std::snprintf(b + n, sizeof b - size_t(n), c ? " %08x" : "%08x", out[i + size_t(c)]);
        o << b << '\n';
    }
    const auto& s = r.st;
    std::printf("replay%s %s ant %d: packets %llu, frames out %zu (data %llu, zero %llu), ticks %llu, "
                "restarts %llu, stale %llu, hard errors %s [hdr %llu len %llu seq %llu w1 %llu gap %llu short %llu/%llu "
                "late %llu resync %llu epoch %llu fcback %llu cap %llu disc %llu]\n",
        paced ? " (paced)" : "", fn.c_str(), ant, (unsigned long long)s.pkts, out.size() / 16, (unsigned long long)s.data_frames,
        (unsigned long long)s.zero_frames, (unsigned long long)ticks, (unsigned long long)s.restarts,
        (unsigned long long)s.stale, s.hard_errors() ? "YES" : "none",
        (unsigned long long)s.hdr_err, (unsigned long long)s.len_err, (unsigned long long)s.seq_err,
        (unsigned long long)s.w1_err, (unsigned long long)s.unflagged_gap, (unsigned long long)s.short_pkts,
        (unsigned long long)s.unflagged_short, (unsigned long long)s.late_frames, (unsigned long long)s.gap_resync,
        (unsigned long long)s.epoch_change, (unsigned long long)s.fc_backwards, (unsigned long long)s.flag_cap,
        (unsigned long long)s.flag_disc);
    return s.hard_errors() ? 1 : 0;
}

int main(int argc, char** argv) {
    std::map<std::string, std::string> a;                  // "--flag value", except value-less flags
    for (int i = 1; i < argc; ++i) {
        const std::string k = argv[i];
        if (k == "--lenient-short") { a[k] = "1"; continue; }
        if (k.compare(0, 2, "--") != 0 || i + 1 >= argc) { std::printf("bad argument '%s'\n", k.c_str()); return 2; }
        a[k] = argv[++i];
    }
    if (a.count("--replay"))
        return replay(a["--replay"], std::stoi(a["--ant"]), a["--epochs"], a["--recon"],
                      !a.count("--lenient-short"), a.count("--paced") ? std::stol(a["--paced"]) : -1,
                      a.count("--lag-ms") ? std::stod(a["--lag-ms"]) : 100.0,
                      a.count("--lat-max-ms") ? std::stod(a["--lat-max-ms"]) : 0.0,
                      a.count("--recv-ms") ? std::stod(a["--recv-ms"]) : 20.0);
    unit();
    std::printf("UNIT TESTS: %d checks, %d failed -> %s\n", g_n, g_fail, g_fail ? "FAIL" : "PASS");
    return g_fail ? 1 : 0;
}
