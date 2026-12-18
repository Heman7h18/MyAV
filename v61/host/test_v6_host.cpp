// test_v6_host.cpp -- offline unit tests of the v6 host's pure parts (v6_plan.hpp, v6_taps.hpp, v6_packet.hpp).
// No UHD, no device. Usage: test_v6_host <taps file from tools/dump_taps.py>. Prints PASS / FAIL per check and
// "UNIT RESULT: n PASS m FAIL"; exit 0 only with 0 FAIL. Local only, 2026-11-16.
#include "v6_plan.hpp"
#include "v6_taps.hpp"
#include "v6_packet.hpp"
#include "v6_stream.hpp"
#include "v6_sys.hpp"
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <vector>

static int npass = 0, nfail = 0;
static void check(bool ok, const std::string& what) {
    if (ok) ++npass; else ++nfail;
    std::printf("  %s  %s\n", ok ? "PASS" : "FAIL", what.c_str());
}

// ------------------------------------------------------------------ plan
static void test_plan() {
    std::set<int> a;                                            // {c x 2^h : c 1..255, h 0..3}
    for (int c = 1; c <= 255; ++c) for (int h = 0; h <= 3; ++h) a.insert(c << h);
    int bad = 0;
    for (int n = 1; n <= 4096; ++n) if (v6::ddc_representable(n) != (a.count(n) == 1)) ++bad;
    check(bad == 0, "ddc_representable == {c x 2^h, c 1..255, h 0..3} for N 1..4096 (" + std::to_string(bad) + " differ)");

    std::vector<double> bws;
    for (int i = 0; i <= 4000; ++i) bws.push_back(100e3 * std::pow(1000.0, i / 4000.0));   // 100e3 .. 100e6 log grid
    for (int n = 2; n <= v6::N_MAX; ++n) if (v6::ddc_representable(n)) {                  // every DDC rate and its neighbours
        const double d = v6::MASTER_CLOCK / n;
        for (double b : { d, std::nextafter(d, 0.0), std::nextafter(d, 1e12), d * 0.6667, d * 0.66668 })
            if (b >= v6::BW_MIN && b <= v6::BW_MAX) bws.push_back(b);
    }
    std::mt19937_64 g(20261116);
    for (int i = 0; i < 20000; ++i) bws.push_back(std::uniform_real_distribution<double>(v6::BW_MIN, v6::BW_MAX)(g));
    int nok = 0, nrep = 0, nlarge = 0, nr = 0, nstep = 0;
    for (double b : bws) {
        const v6::Plan p = v6::plan_bw(b);
        if (!p.ok) { ++nok; continue; }
        if (!v6::ddc_representable(p.n) || p.ddc_rate != v6::MASTER_CLOCK / p.n || p.ddc_rate < b) ++nrep;
        for (int m = p.n + 1; m <= v6::N_MAX; ++m)                // the largest: every larger representable N is too slow
            if (v6::ddc_representable(m) && v6::MASTER_CLOCK / m >= b) { ++nlarge; break; }
        if (!(p.r > 2.0 / 3.0 && p.r <= 1.0)) ++nr;
        const uint32_t s = p.r >= 1.0 ? 0u : uint32_t(std::nearbyint((1.0 / p.r - 1.0) * 4294967296.0));   // 200 MS/s: r > 2/3, s < 2^31 + 1
        if (p.step != s || p.step > 0x80000000u || std::fabs(p.bw_actual - b) > 0.05 + 1e-9 * b) ++nstep;
    }
    check(nok == 0, "plan_bw accepts every bandwidth in 100e3 .. 100e6 (" + std::to_string(bws.size()) + " values, " + std::to_string(nok) + " refused)");
    check(nrep == 0, "plan: N representable, ddc_rate = 200e6 / N >= bw (" + std::to_string(nrep) + " bad)");
    check(nlarge == 0, "plan: N is the LARGEST such decimation (" + std::to_string(nlarge) + " bad)");
    check(nr == 0, "plan: r in (2/3, 1] (" + std::to_string(nr) + " bad)");
    check(nstep == 0, "plan: step = round(2^32 (1/r - 1)) <= 2^31, 0 at r 1, bw_actual within 0.05 S/s + 1e-9 (" + std::to_string(nstep) + " bad)");
    const v6::Plan p80 = v6::plan_bw(80e6), p100 = v6::plan_bw(100e6), p01 = v6::plan_bw(100e3);
    {   // TwinRX (NI 2945): radio rate 100 MS/s (2026-11-25); N from 100 MS/s, N = 1 above 50 MS/s
        const v6::Plan t72 = v6::plan_bw(72e6, 100e6), t50 = v6::plan_bw(50e6, 100e6), t100 = v6::plan_bw(100e6, 100e6), t1 = v6::plan_bw(1e6, 100e6);
        check(t72.ok && t72.n == 1 && std::fabs(t72.r - 0.72) < 1e-12 && t50.ok && t50.n == 2 && t50.r == 1.0
              && t100.ok && t100.n == 1 && t100.step == 0 && t1.ok && t1.n == 100 && t1.ddc_rate == 1e6,
              "plan at a 100 MS/s radio: 72 -> N 1 r 0.72, 50 -> N 2, 100 -> N 1, 1 -> N 100");
        check(v6::plan_bw(72e6).n == 2 && v6::plan_bw(72e6, 200e6).n == 2, "plan at the default 200 MS/s radio unchanged (72 -> N 2)");
        // 2026-11-26 (HemP: BW 51 refused): the gap 50 .. 66.67 MS/s at a 100 MS/s radio is closed with r in (1/2, 2/3]
        const v6::Plan t51 = v6::plan_bw(51e6, 100e6), t505 = v6::plan_bw(50.5e6, 100e6), t60 = v6::plan_bw(60e6, 100e6), t667 = v6::plan_bw(66.67e6, 100e6);
        check(t51.ok && t51.n == 1 && std::fabs(t51.r - 0.51) < 1e-12 && t51.step == v6::step_of(0.51) && t51.step > 0x80000000u
              && std::fabs(t51.bw_actual - 51e6) < 1.0, "plan at 100 MS/s: 51 -> N 1, r 0.51, step " + std::to_string(t51.step) + " (> 2^31), bw_actual 51 MS/s");
        check(t505.ok && t505.n == 1 && t60.ok && t60.n == 1 && t667.ok && t667.n == 1, "plan at 100 MS/s: 50.5, 60, 66.67 MS/s accepted (N 1)");
        int tbad = 0; std::mt19937_64 g2(20261126);
        for (int i = 0; i < 20000; ++i) {
            const double b = std::uniform_real_distribution<double>(v6::BW_MIN, v6::BW_MAX)(g2);
            const v6::Plan t = v6::plan_bw(b, 100e6);
            const double sf = t.r >= 1.0 ? 0.0 : std::min(std::nearbyint((1.0 / t.r - 1.0) * 4294967296.0), 4294967295.0);
            if (!t.ok || !(t.r > 0.5 && t.r <= 1.0) || std::fabs(t.bw_actual - b) > 0.05 + 1e-9 * b || 100e6 / t.n < b || double(t.step) != sf) ++tbad;
        }
        check(tbad == 0, "plan at 100 MS/s: every bandwidth 0.1 .. 100 MS/s accepted, r in (1/2, 1], step = the formula, bw_actual exact (" + std::to_string(tbad) + " bad of 20000)");
        const v6::Plan t23 = v6::plan_bw(200e6 / 3, 100e6);
        check(t23.ok && t23.step == 0x80000000u, "plan at 100 MS/s: bw 200e6/3 (r 2/3 exactly) -> step 2^31 (no coercion any more), " + std::to_string(t23.step));
        check(v6::step_of(0.5 + 1e-12) == 0xFFFFFFFFu && v6::step_of(0.75) == 0x55555555u, "step_of: clamped at the 32-bit top, 0.75 -> 0x55555555");
        check(v6::step_of(1.0) == 0 && v6::step_of(1.0 + 1e-9) == 0 && v6::step_of(0.4) == 0xFFFFFFFFu && v6::step_of(std::nan("")) == 0,
              "step_of guards: r >= 1 / NaN -> 0 (no negative cast), r <= 1/2 -> the register's top");
        const v6::Plan m184 = v6::plan_bw(100e6, 184.32e6), m184b = v6::plan_bw(90e6, 184.32e6);
        check(!m184.ok && m184.why.find("above the resampler") != std::string::npos && m184b.ok && m184b.n == 2,
              "review S1: a 184.32 MS/s radio at BW 100 (N 1 -> 184 MS/s into the resampler) refused; BW 90 -> N 2 accepted: " + m184.why);
        const v6::FilterQ q51 = v6::filter_q(0.51), q505 = v6::filter_q(0.505), q58 = v6::filter_q(0.585), q7 = v6::filter_q(0.7), q5 = v6::filter_q(0.5000001);
        check(q51.alias_db == -50.0 && q51.ripple_db == 0.191 && q505.alias_db == -48.2 && q505.ripple_db == 0.212 && q58.alias_db == -68.2
              && q7.alias_db == -83.3 && q7.ripple_db < 0.03 && q5.alias_db == -48.2,
              "filter quality table read pessimistically: r 0.51 -50.0 dB / 0.191 dB, 0.505 -48.2 (the worse neighbour), 0.585 -68.2, 0.7 -83.3, r -> 1/2 -48.2");

    }
    check(p80.ok && p80.n == 2 && p80.step == 0x40000000u, "plan 80 MS/s: N 2, r 0.8, step 0x40000000 (architecture doc 8.1)");
    check(p100.ok && p100.n == 2 && p100.step == 0, "plan 100 MS/s: N 2, r 1, step 0");
    check(p01.ok && p01.n == 2000 && p01.step == 0, "plan 100 kS/s: N 2000 (= 250 x 8), r 1");
    for (double b : { 99999.0, 100e6 + 1.0, -1.0, 0.0, std::nan(""), 1e9 })
        check(!v6::plan_bw(b).ok, "plan refuses bandwidth " + std::to_string(b));
}

// ------------------------------------------------------------------ budget
static void test_budget() {
    check(v6::frames_per_packet(1, 349) == 349 && v6::frames_per_packet(2, 349) == 174 && v6::frames_per_packet(3, 349) == 116 &&
          v6::frames_per_packet(4, 349) == 87, "frames per packet 349 / 174 / 116 / 87 at fcap 349 (BUILD_PLAN B)");
    check(v6::frames_per_packet(4, 0) == 1 && v6::frames_per_packet(4, 600) == 87 && v6::frames_per_packet(1, 22) == 22, "fcap clamp 1..349");
    // one full k = 1 packet: 349 words -> 1,482 B of wire time (BUILD_PLAN B)
    const double w1 = v6::lane_wire_Bps(2.0 * 349.0, 1, 349);   // bw such that 349 words/s: one packet per second
    check(std::fabs(w1 - 1482.0) < 1e-9, "k 1 full packet = 1,482 B of wire time");
    const double l100 = v6::lane_wire_Bps(100e6, 4, 349);
    check(std::fabs(l100 - (800e6 + 200e6 / 348.0 * 86.0)) < 1.0, "100 MS/s all open = 800 MB/s + 86 B x packets/s");
    check(l100 / v6::LINK_10G_BPS > 0.67 && l100 / v6::LINK_10G_BPS < 0.69, "100 MS/s all open ~68 % of one 10 GbE link (DESIGN 1)");
}

// ------------------------------------------------------------------ taps
static void test_taps(const char* path) {
    const v6::Taps id = v6::identity_taps();
    check(v6::taps_valid(id) && id[16] == v6::TAP_ONE && id[256 * 32 + 16] == v6::TAP_ONE, "identity taps: row p tap 16 = 2^22");
    std::ifstream f(path);
    check(bool(f), std::string("taps file opened: ") + path);
    if (!f) return;
    std::string line; int tables = 0;
    while (std::getline(f, line)) {
        if (line.empty() || line[0] != 'R') continue;
        std::istringstream h(line.substr(2)); double r = 0; unsigned long long cs = 0, st = 0; h >> r >> cs >> st;
        v6::Taps py; py.reserve(size_t(v6::TAP_WRITES));
        for (int p = 0; p < v6::TAP_ROWS && std::getline(f, line); ++p) {
            std::istringstream rs(line); long v; while (rs >> v) py.push_back(int32_t(v));
        }
        const v6::Taps cc = v6::design_taps(r);
        int diff = 0, first = -1;
        for (size_t i = 0; i < py.size() && i < cc.size(); ++i) if (py[i] != cc[i]) { if (first < 0) first = int(i); ++diff; }
        char b[256];
        std::snprintf(b, sizeof b, "taps r %.17g: C++ == Python table exactly (%zu values, %d differ%s)", r, py.size(), diff,
                      first >= 0 ? (", first at " + std::to_string(first)).c_str() : "");
        check(py.size() == size_t(v6::TAP_WRITES) && cc.size() == py.size() && diff == 0, b);
        check(v6::taps_valid(cc), "taps r " + std::to_string(r) + ": every row sums to 2^22, all within 25 bit");
        std::snprintf(b, sizeof b, "checksum r %.17g: C++ %08x == gen_noc tw_checksum %08llx", r, v6::tw_checksum(cc), cs);
        check(uint64_t(v6::tw_checksum(cc)) == cs, b);
        check(r >= 1.0 ? true : uint64_t(v6::step_of(r)) == st, "step r " + std::to_string(r) + " == resamp_model.step_of");
        ++tables;
    }
    check(tables >= 6, "taps file holds >= 6 tables (" + std::to_string(tables) + ")");
}

// ------------------------------------------------------------------ parser
struct Ref { int ant; uint32_t lo; std::vector<uint32_t> w; };
static std::vector<uint32_t> make_pkt(int ant, uint32_t lo, int mask, int frames, uint32_t seed, int partial = 0) {
    std::vector<uint32_t> w = { (0xA5u << 24) | (uint32_t(ant) << 16), lo, 0 };
    int s[4]; int k = 0; for (int c = 0; c < 4; ++c) if (mask >> c & 1) s[k++] = c;
    uint32_t w2 = 0; for (int i = 0; i < 4; ++i) w2 |= uint32_t(i < k ? s[i] : 0xFF) << (24 - 8 * i);
    w[2] = w2;
    for (int f = 0; f < frames; ++f) for (int i = 0; i < k; ++i) w.push_back((seed + uint32_t(f)) * 0x9E3779B1u ^ uint32_t(s[i] << 28));
    for (int i = 0; i < partial; ++i) w.push_back(0xDEAD0000u | uint32_t(i));
    return w;
}
static void test_parser() {
    int bad = 0, cases = 0;
    for (int ant = 0; ant < 4; ++ant) for (int mask = 1; mask < 16; ++mask) for (int fcap : { 1, 2, 22, 87, 349, 511 }) {
        int k = 0; for (int c = 0; c < 4; ++c) k += mask >> c & 1;
        const int fm = v6::frames_per_packet(k, fcap);
        for (int fr : { 1, fm / 2 > 0 ? fm / 2 : 1, fm }) {
            const std::vector<uint32_t> w = make_pkt(ant, 0x0D4B82D7u, mask, fr, uint32_t(ant * 1000 + mask * 10 + fr));
            v6::Pkt p; ++cases;
            if (v6::parse_packet(w.data(), w.size(), ant, fcap, p) != v6::REJ_OK || p.k != k || p.mask != mask || p.frames != fr ||
                p.partial != 0 || p.lo_half != 0x0D4B82D7u) { ++bad; continue; }
            for (int f = 0; f < fr; ++f) for (int c = 0; c < 4; ++c) if (mask >> c & 1) {   // demux == construction
                const int s = v6::slot_of(p, c);
                if (s < 0 || p.iq[size_t(f * k + s)] != ((uint32_t(ant * 1000 + mask * 10 + fr) + uint32_t(f)) * 0x9E3779B1u ^ uint32_t(c << 28))) ++bad;
            }
        }
    }
    check(bad == 0, "parser accepts and demuxes every mask x fcap x frame count (" + std::to_string(cases) + " packets, " + std::to_string(bad) + " bad)");
    auto rej = [&](std::vector<uint32_t> w, int ant, int fcap, int want, const char* what) {
        v6::Pkt p; const int r = v6::parse_packet(w.data(), w.size(), ant, fcap, p);
        check(r == want, std::string("reject ") + what + ": got " + v6::reject_name(r) + ", want " + v6::reject_name(want));
    };
    const std::vector<uint32_t> good = make_pkt(2, 123, 0x5, 10, 7);
    { auto w = good; w.resize(3); rej(w, 2, 349, v6::REJ_SHORT, "header only (3 words)"); }
    { auto w = good; w[0] ^= 0x01000000u; rej(w, 2, 349, v6::REJ_MARKER, "marker A4"); }
    rej(good, 0, 349, v6::REJ_ANT, "antenna 2 on lane 0");
    { auto w = good; w[0] |= 1u; rej(w, 2, 349, v6::REJ_W0LOW, "W0[15:0] != 0"); }
    { auto w = good; w[2] = 0x0200FFFFu; rej(w, 2, 349, v6::REJ_SLOTS, "slots not ascending (02 00)"); }
    { auto w = good; w[2] = 0x00FF02FFu; rej(w, 2, 349, v6::REJ_SLOTS, "channel after an empty slot"); }
    { auto w = good; w[2] = 0x04FFFFFFu; rej(w, 2, 349, v6::REJ_SLOTS, "channel number 4"); }
    { auto w = good; w[2] = 0xFFFFFFFFu; rej(w, 2, 349, v6::REJ_SLOTS, "no channel"); }
    { auto w = good; w[2] = 0x0101FFFFu; rej(w, 2, 349, v6::REJ_SLOTS, "channel repeated"); }
    rej(make_pkt(1, 0, 0xF, 88, 1), 1, 349, v6::REJ_TOO_LONG, "88 frames of 4 channels (> 87)");
    rej(make_pkt(1, 0, 0x1, 23, 1), 1, 22, v6::REJ_TOO_LONG, "23 frames at fcap 22");
    rej(make_pkt(1, 0, 0x7, 0, 1, 2), 1, 349, v6::REJ_NO_FRAME, "only a partial frame (2 of 3 words)");
    {   v6::Pkt p; const auto w = make_pkt(3, 9, 0xB, 5, 3, 2);   // order-error early close: 5 frames + 2 words
        const int r = v6::parse_packet(w.data(), w.size(), 3, 349, p);
        check(r == v6::REJ_OK && p.frames == 5 && p.partial == 2 && p.k == 3, "early-closed packet: 5 whole frames kept, 2 partial words counted"); }
}

// ------------------------------------------------------------------ v6.1 packets (2026-12-14, v6/rtl/v61/DESIGN.md 1-3)
static uint64_t pw_of(uint32_t x) { const int32_t i = int16_t(x >> 16), q = int16_t(x & 0xFFFFu); return uint64_t(i * i) + uint64_t(q * q); }
// channelizer packet A6: W3 = idx, W4 = the RTL's code of each open slot over the whole frames (bad_code: slot 0 + 1)
static std::vector<uint32_t> make_a6(int ant, int mask, int frames, uint32_t idx, uint32_t seed, int partial = 0, bool bad_code = false) {
    std::vector<uint32_t> w = make_pkt(ant, 0x01234567u, mask, frames, seed, partial);
    w[0] = (0xA6u << 24) | (uint32_t(ant) << 16);
    int k = 0; for (int c = 0; c < 4; ++c) k += mask >> c & 1;
    uint32_t w4 = 0xFFFFFFFFu;
    for (int sl = 0; sl < k; ++sl) {
        uint64_t S = 0; for (int f = 0; f < frames; ++f) S += pw_of(w[size_t(3 + f * k + sl)]);
        uint32_t c = uint32_t(v6::dbfs_code(S, uint64_t(frames))); if (bad_code && sl == 0) c = (c + 1) % 255;
        w4 = (w4 & ~(0xFFu << (24 - 8 * sl))) | (c << (24 - 8 * sl));
    }
    w.insert(w.begin() + 3, { idx, w4 });
    return w;
}
static std::vector<uint32_t> make_a7(int ant, int n, uint32_t idx, uint32_t seed) {
    std::vector<uint32_t> w = { (0xA7u << 24) | (uint32_t(ant) << 16), 0x01234567u, 0xFEFFFFFFu, idx, 0 };
    uint64_t S = 0; for (int i = 0; i < n; ++i) { const uint32_t x = (seed + uint32_t(i)) * 0x9E3779B1u; w.push_back(x); S += pw_of(x); }
    w[4] = (uint32_t(v6::dbfs_code(S, uint64_t(n))) << 24) | 0x00FFFFFFu;
    return w;
}
static void test_parser_v61(const char* dbfs_tab) {
    int bad = 0, cases = 0;
    for (int ant = 0; ant < 4; ++ant) for (int mask = 1; mask < 16; ++mask) for (int fcap : { 1, 22, 347, 349 }) {
        int k = 0; for (int c = 0; c < 4; ++c) k += mask >> c & 1;
        const int fm = std::min(fcap < 1 ? 1 : (fcap > 347 ? 347 : fcap), 347 / k);
        for (int fr : { 1, fm }) {
            const auto w = make_a6(ant, mask, fr, 0x80000000u + uint32_t(fr), uint32_t(mask * 7 + fr)); v6::Pkt p; ++cases;
            if (v6::parse_packet(w.data(), w.size(), ant, fcap, p, v6::FMT_V61) != v6::REJ_OK || p.raw || p.k != k || p.mask != mask || p.frames != fr
                || p.idx != 0x80000000u + uint32_t(fr) || p.iq != w.data() + 5) { ++bad; continue; }
        }
    }
    check(bad == 0, "v6.1 A6 accepted for every mask x fcap (cap 347) x frame count, W3 + IQ start right (" + std::to_string(cases) + " packets, " + std::to_string(bad) + " bad)");
    {   v6::Pkt p; const auto w = make_a7(2, 347, 77, 5);
        check(v6::parse_packet(w.data(), w.size(), 2, 347, p, v6::FMT_V61) == v6::REJ_OK && p.raw && p.k == 1 && p.mask == 1 && p.frames == 347 && p.idx == 77,
              "v6.1 A7 (raw) 347 samples: raw, k 1 on channel 0, W3 = sample index"); }
    auto rej = [&](std::vector<uint32_t> w, int fcap, int want, const char* what) {
        v6::Pkt p; const int r = v6::parse_packet(w.data(), w.size(), 1, fcap, p, v6::FMT_V61);
        check(r == want, std::string("v6.1 reject ") + what + ": got " + v6::reject_name(r) + ", want " + v6::reject_name(want));
    };
    rej(make_pkt(1, 0, 0x3, 10, 1), 347, v6::REJ_MARKER, "a v6.0 packet (A5) on the v6.1 image");
    { auto w = make_a6(1, 0x3, 10, 0, 1); w.resize(5); rej(w, 347, v6::REJ_SHORT, "header only (5 words)"); }
    rej(make_a6(1, 0xF, 87, 0, 1), 347, v6::REJ_TOO_LONG, "87 frames of 4 channels (> 86 at cap 347)");
    rej(make_a6(1, 0x1, 348, 0, 1), 349, v6::REJ_TOO_LONG, "348 frames of 1 channel (fcap 349 clamps to 347)");
    rej(make_a7(1, 348, 0, 1), 347, v6::REJ_TOO_LONG, "raw packet of 348 samples");
    { auto w = make_a7(1, 10, 0, 1); w[2] = 0x00FFFFFFu; rej(w, 347, v6::REJ_SLOTS, "raw W2 != FEFFFFFF"); }
    { auto w = make_a7(1, 10, 0, 1); w[4] &= 0xFFFF00FFu; rej(w, 347, v6::REJ_W4, "raw W4 with a non-FF byte"); }
    { auto w = make_a6(1, 0x3, 10, 0, 1); w[4] |= 0xFF000000u; rej(w, 347, v6::REJ_W4, "A6 W4: open slot coded FF"); }
    { auto w = make_a6(1, 0x3, 10, 0, 1); w[4] &= 0xFFFF00FFu; rej(w, 347, v6::REJ_W4, "A6 W4: code in an empty slot"); }
    {   v6::Pkt p; const auto w = make_a6(1, 0x5, 10, 0, 1);
        check(v6::parse_packet(w.data(), w.size(), 1, 349, p, v6::FMT_V60) == v6::REJ_MARKER, "v6.0 parser refuses an A6 packet (marker)"); }
    // LaneOut: W4 check, index checks, raw on channel 0 only
    std::vector<size_t> got(4, 0);
    v6::LaneOut out(1, 347, v6::Z_SC16, 1u << 20, [&](int c, const void*, size_t len) { got[size_t(c)] += len / 4; }, v6::FMT_V61);
    for (int c = 0; c < 4; ++c) out.set_subscribed(c, true);
    v6::LaneStats st; const uint32_t run1 = 1u << 8, run2 = 2u << 8;
    out.packet(make_a6(1, 0xF, 86, 1000, 1).data(), 5 + 86 * 4, run1, st);         // frames 1000..1085
    out.packet(make_a6(1, 0x3, 20, 1086, 2).data(), 5 + 20 * 2, run1, st);         // back to back
    out.packet(make_a6(1, 0x3, 20, 5000, 3).data(), 5 + 20 * 2, run1, st);         // closed time: larger index, normal
    out.packet(make_a7(1, 347, 0, 4).data(), 5 + 347, run1, st);                   // raw 0..346
    out.packet(make_a7(1, 347, 347, 5).data(), 5 + 347, run1, st);                 // raw continuous
    out.packet(make_a7(1, 100, 1041, 6).data(), 5 + 100, run1, st);                // raw 694..1040 discarded -> raw_gap
    out.packet(make_a6(1, 0x1, 10, 5019, 7).data(), 5 + 10, run1, st);             // inside the previous packet -> idx_back
    out.packet(make_a6(1, 0x1, 10, 0, 8).data(), 5 + 10, run2, st);                // a new start: index 0 again, no fault
    out.packet(make_a6(1, 0x1, 10, 10, 9, 0, true).data(), 5 + 10, run2, st);      // a wrong code -> dbfs_bad
    out.flush_all();
    check(st.pkts == 9 && st.raw_pkts == 3 && st.raw_samples == 794, "LaneOut v6.1: 9 packets, 3 raw (794 samples)");
    check(st.idx_back == 1 && st.raw_gap == 1, "LaneOut v6.1: index going back 1 (overlap), raw gap 1 (discarded raw packet); closed time + new start not faults ("
          + std::to_string(st.idx_back.load()) + ", " + std::to_string(st.raw_gap.load()) + ")");
    check(st.dbfs_checked == 4 + 2 + 2 + 3 + 1 + 1 + 1 && st.dbfs_bad == 1, "LaneOut v6.1: every open channel's W4 checked (" + std::to_string(st.dbfs_checked.load())
          + "), the one wrong code found (" + std::to_string(st.dbfs_bad.load()) + ")");
    // channel 0: 3 x A6 + raw + 3 x A6 (1 channel); 1..3: every channelizer packet's frames (closed channels as zeros, D6), no raw
    check(got[0] == 86 + 20 + 20 + 794 + 30 && got[1] == 86 + 40 + 30 && got[2] == 86 + 40 + 30 && got[3] == 86 + 40 + 30,
          "LaneOut v6.1: raw samples on channel 0 only, channelizer frames on every channel (" + std::to_string(got[0]) + "," + std::to_string(got[1]) + ","
          + std::to_string(got[2]) + "," + std::to_string(got[3]) + ")");
    {   // review 2026-12-14 B1 / S2: a long closed time (> 2^30 indexes at the lane's rate) and a raw period after a
        // channelizer period re-base the sequence instead of counting idx_back / raw_gap
        v6::LaneOut o2(1, 347, v6::Z_SC16, 1u << 20, [](int, const void*, size_t) {}, v6::FMT_V61);
        o2.set_index_rate(40e6);                                  // BW 80: 40e6 frames/s
        v6::LaneStats s2; const uint32_t r1 = 1u << 8; const uint64_t sec = 1000000000ull;
        o2.packet(make_a6(1, 0x1, 10, 0xF0000000u, 1).data(), 15, r1, s2, 1 * sec);
        o2.packet(make_a6(1, 0x1, 10, 0x10000000u, 2).data(), 15, r1, s2, 61 * sec);   // 60 s quiet: 2.4e9 frames, index wrapped
        o2.packet(make_a7(1, 100, 0, 3).data(), 105, r1, s2, 62 * sec);                 // raw 0..99
        o2.packet(make_a6(1, 0x1, 10, 0x10000100u, 4).data(), 15, r1, s2, 62 * sec + 1000);
        o2.packet(make_a7(1, 100, 900000, 5).data(), 105, r1, s2, 62 * sec + 2000);    // raw again: its counter ran on
        o2.packet(make_a6(1, 0x1, 10, 0x10000105u, 6).data(), 15, r1, s2, 62 * sec + 3000);   // overlap 0x10000100 + 10: back
        check(s2.idx_back == 1 && s2.raw_gap == 0, "W3 check: 60 s closed (index wrapped) and raw after channelizer re-base; a real overlap still counted ("
              + std::to_string(s2.idx_back.load()) + ", " + std::to_string(s2.raw_gap.load()) + ")");
    }
    {   // v6.1 indexed stream: messages contiguous in index, a new one at a gap / kind change / new start, header right
        struct M { int c; v6::IxHdr h; std::vector<int16_t> d; };
        std::vector<M> msgs;
        v6::LaneOut o3(1, 347, v6::Z_SC16, 1u << 20, [](int, const void*, size_t) {}, v6::FMT_V61);
        o3.set_ix_publish([&](int c, const void* p, size_t len) { M m; m.c = c; std::memcpy(&m.h, p, sizeof m.h);
            const int16_t* q = reinterpret_cast<const int16_t*>(static_cast<const char*>(p) + sizeof m.h); m.d.assign(q, q + (len - sizeof m.h) / 2); msgs.push_back(m); });
        o3.set_subscribed_ix(0, true); o3.set_subscribed_ix(1, true);
        v6::LaneStats s3; const uint32_t r1 = 7u << 8, r2 = 8u << 8;
        const auto a = make_a6(1, 0x3, 20, 100, 1), b = make_a6(1, 0x1, 10, 120, 2), cpk = make_a6(1, 0x3, 5, 500, 3);
        const auto rw = make_a7(1, 50, 9000, 4), d2 = make_a6(1, 0x1, 4, 0, 5);
        o3.packet(a.data(), a.size(), r1, s3); o3.packet(b.data(), b.size(), r1, s3);   // 100..129 contiguous (ch1 zeros in b)
        o3.packet(cpk.data(), cpk.size(), r1, s3);                                     // gap -> new message at 500
        o3.packet(rw.data(), rw.size(), r1, s3);                                       // raw: kind 1 on channel 0 only
        o3.packet(d2.data(), d2.size(), r2, s3);                                       // new start, index 0
        o3.flush_all();
        auto find = [&](int c, uint32_t kind, uint32_t first, uint32_t run, uint32_t n) { for (auto& m : msgs) if (m.c == c && m.h.magic == v6::IX_MAGIC
            && m.h.version == 2 && m.h.kind == kind && m.h.first == first && m.h.run == run && m.h.n == n && m.d.size() == 2 * n) return true;
            return false; };
        const bool ok = msgs.size() == 7 && find(0, 0, 100, 7, 30) && find(1, 0, 100, 7, 30) && find(0, 0, 500, 7, 5) && find(1, 0, 500, 7, 5)
            && find(0, 1, 9000, 7, 50) && find(0, 0, 0, 8, 4) && find(1, 0, 0, 8, 4);
        // ch0 sample 20 of the first message = packet b frame 0 (I = high half of the word)
        bool val = false; for (auto& m : msgs) if (m.c == 0 && m.h.first == 100) val = m.d[40] == int16_t(b[5] >> 16) && m.d[41] == int16_t(b[5] & 0xFFFF);
        check(ok && val, "indexed stream: 7 messages (ch0 4 incl. raw kind 1, ch1 3: gap, new start), headers + samples right (" + std::to_string(msgs.size()) + ")");
    }
    {   // 2026-12-17 indexed stream v2: radio time of raw messages. tick(i) = vita_first + (i - 16) x N, ns = tick x 1e9 / tick rate
        struct M { int c; v6::IxHdr h; size_t n; };
        std::vector<M> msgs;
        v6::LaneOut o4(1, 347, v6::Z_FC32, 1u << 20, [](int, const void*, size_t) {}, v6::FMT_V61);
        o4.set_ix_publish([&](int c, const void* p, size_t len) { M m; m.c = c; std::memcpy(&m.h, p, sizeof m.h); m.n = (len - sizeof m.h) / 8; msgs.push_back(m); });
        o4.set_subscribed_ix(0, true);
        v6::TimeBase base; base.run = 7; base.ok = true; base.x0_ticks = 1000000; base.n_ticks = 2; base.tick_hz = 100e6; base.host_start_ns = 0;
        v6::TimeBase tb = base;
        o4.set_time_base([&](uint32_t run, v6::TimeBase& t) { t = tb; return t.run == run; });
        v6::LaneStats s4; const uint32_t r7 = 7u << 8, r8 = 8u << 8; const uint64_t ms = 1000000ull;
        o4.packet(make_a7(1, 347, 0, 1).data(), 5 + 347, r7, s4, 1 * ms); o4.flush_all();      // raw 0..346: t(0) = (1e6 - 32) ticks
        o4.packet(make_a7(1, 100, 347, 2).data(), 5 + 100, r7, s4, 2 * ms); o4.flush_all();    // 347: (1e6 + 662) ticks = 10006620 ns
        o4.packet(make_a7(1, 100, 1000, 3).data(), 5 + 100, r7, s4, 3 * ms); o4.flush_all();   // after a discarded packet: its own time
        o4.packet(make_a6(1, 0x1, 10, 50, 4).data(), 5 + 10, r7, s4, 4 * ms); o4.flush_all();  // channelizer: no time (not wired)
        o4.packet(make_a7(1, 10, 0, 5).data(), 5 + 10, r8, s4, 5 * ms); o4.flush_all();        // run 8, time base still run 7: none
        tb = base; tb.run = 8; tb.ok = false;
        o4.packet(make_a7(1, 10, 10, 6).data(), 5 + 10, r8, s4, 6 * ms); o4.flush_all();       // run 8, proof failed: none
        auto at = [&](size_t i) -> const v6::IxHdr& { return msgs[i].h; };
        const bool n_ok = msgs.size() == 6 && at(0).version == 2 && at(0).kind == 1 && msgs[0].c == 0;
        check(n_ok && (at(0).flags & v6::IX_TIME_VALID) && at(0).t_first_ns == 9999680 && (at(1).flags & v6::IX_TIME_VALID) && at(1).t_first_ns == 10006620
              && at(2).t_first_ns == 10019680, "radio time: raw messages stamped exactly (9999680 / 10006620 / 10019680 ns at 100 MHz, N 2), a discarded packet re-anchors");
        check(n_ok && !(at(3).flags & v6::IX_TIME_VALID) && at(3).kind == 0 && !(at(4).flags & v6::IX_TIME_VALID) && !(at(5).flags & v6::IX_TIME_VALID),
              "radio time: none for the channelizer, for a run without its time base, or after a failed start proof");
        v6::TimeBase u = base; u.tick_hz = 200e6; u.n_ticks = 4; u.x0_ticks = 2000001;         // UBX: 200 MHz, N 4, FIRST_OFS 1
        check(v6::raw_time_ns(u, 16) == 10000005 && v6::raw_time_ns(u, 16 + 50000000) == 1010000005, "radio time at 200 MHz: x[0] and 1 s later exact to the ns");
        // 32-bit wrap at 50 MS/s (85.9 s): host clock picks the wrap; never goes back
        const uint64_t W = 1ull << 32; const double R = 50e6; const uint64_t s1 = 1000000000ull;
        check(v6::unwrap_index(100, 0, 0, 0, R) == 100 && v6::unwrap_index(uint32_t(W - 10), W - 1000, 0, 0, R) == W - 10
              && v6::unwrap_index(5, W - 10, 0, 1000, R) == W + 5, "unwrap: plain, near the top, across the wrap");
        check(v6::unwrap_index(1000, 0, 0, 90 * s1, R) == W + 1000 && v6::unwrap_index(1000, 0, 0, 180 * s1, R) == 2 * W + 1000,
              "unwrap: 90 s / 180 s of channelizer time before a raw message -> 1 / 2 wraps from the host clock");
        check(v6::unwrap_index(50, W + 100, 0, 0, R) == 2 * W + 50, "unwrap: an index below the anchor's low word is the next wrap (never back)");
    }
    // dBFS code == the Python bit-exact model (tools: generated table "S F code")
    std::ifstream f(dbfs_tab); unsigned long long S, F; int c, n = 0, d = 0;
    while (f >> S >> F >> c) { ++n; if (v6::dbfs_code(S, F) != c) ++d; }
    check(n >= 20000 && d == 0, "dbfs_code == dbfs_model.py code() for " + std::to_string(n) + " (S, F) values (" + std::to_string(d) + " differ)");
}

// permanent receive-path fix (2026-11-24): RSS queue prediction, CPU list / mask parsing, restart backoff
static void test_sys() {
    using namespace v6sys;
    const std::vector<uint8_t> ms = { 0x6d,0x5a,0x56,0xda,0x25,0x5b,0x0e,0xc2,0x41,0x67,0x25,0x3d,0x43,0xa3,0x8f,0xb0,0xd0,0xca,0x2b,0xcb,
                                      0xae,0x7b,0x30,0xb4,0x77,0xcb,0x2d,0xa3,0x80,0x30,0xf2,0x0c,0x6a,0x42,0xb7,0x3b,0xbe,0xac,0x01,0xfa };
    check(toeplitz(ms, { 66,9,149,187, 161,142,100,80, 0x0a,0xea, 0x06,0xe6 }) == 0x51ccc178u, "Toeplitz: Microsoft RSS vector IPv4+ports = 0x51ccc178");
    check(toeplitz(ms, { 66,9,149,187, 161,142,100,80 }) == 0x323e8fc2u, "Toeplitz: Microsoft RSS vector IPv4 only = 0x323e8fc2");
    // the workstation's AQC113 key (ethtool -x enp101s0, 2026-11-24) + table 0..7 x 8: queues confirmed on hardware by
    // per-queue counters (S14c ports 51561 / 58365 -> 2 / 4, S16 33225 / 50861 -> 5 / 6, S17 33233 / 43859 -> 4 / 7)
    const std::vector<uint8_t> aq = { 0x1e,0xad,0x71,0x87,0x65,0xfc,0x26,0x7d,0x0d,0x45,0x67,0x74,0xcd,0x06,0x1a,0x18,0xb6,0xc1,0xf0,0xc7,
                                      0xbb,0x18,0xbe,0xf8,0x19,0x13,0x4b,0xa9,0xd0,0x3e,0xfe,0x70,0x25,0x03,0xab,0x50,0x6a,0x8b,0x82,0x0c };
    std::vector<uint32_t> tbl; for (int i = 0; i < 64; ++i) tbl.push_back(uint32_t(i & 7));
    const uint32_t x310 = (192u << 24) | (168u << 16) | (40u << 8) | 2u, pc = (192u << 24) | (168u << 16) | (40u << 8) | 1u;
    const int want[6][2] = { { 51561, 2 }, { 58365, 4 }, { 33225, 5 }, { 50861, 6 }, { 33233, 4 }, { 43859, 7 } };
    for (auto& w : want) check(rss_queue(aq, tbl, x310, pc, 49153, uint16_t(w[0])) == w[1], "RSS queue of port " + std::to_string(w[0]) + " = " + std::to_string(w[1]) + " (hardware-confirmed)");
    check(rss_queue({}, tbl, x310, pc, 1, 2) == -1 && rss_queue(aq, {}, x310, pc, 1, 2) == -1, "RSS queue: no key / table -> -1");
    check(parse_cpu_list("0-3,8,10-11\n") == std::set<int>{ 0, 1, 2, 3, 8, 10, 11 }, "cpu list 0-3,8,10-11");
    check(parse_cpu_list("10,26") == std::set<int>{ 10, 26 } && parse_cpu_list("x").empty(), "cpu list: siblings / garbage");
    check(parse_cpu_mask("000001ff") == std::set<int>{ 0, 1, 2, 3, 4, 5, 6, 7, 8 }, "RPS mask 1ff = CPUs 0-8");
    check(parse_cpu_mask("00000000,00020000") == std::set<int>{ 17 } && parse_cpu_mask("0").empty(), "RPS mask with comma / off");
    {   // dual 10 GbE: RX queue q -> MSI-X vector q of the NIC's PCI function (real /proc/interrupts lines, 2026-11-25)
        int irq = -1, vec = -1;
        const std::string l96 = " 96:          0          0  IR-PCI-MSIX-0000:b4:00.0    0-edge      enp180s0";
        const std::string l104 = "104:          5          1  IR-PCI-MSIX-0000:b4:00.0    8-edge      enp180s0";
        check(parse_msix_line(l96, "0000:b4:00.0", irq, vec) && irq == 96 && vec == 0, "MSI-X line: irq 96 = vector 0");
        check(parse_msix_line(l104, "0000:b4:00.0", irq, vec) && irq == 104 && vec == 8, "MSI-X line: irq 104 = vector 8 (service)");
        check(!parse_msix_line(l96, "0000:65:00.0", irq, vec) && !parse_msix_line(l96, "0000:b4:00", irq, vec), "MSI-X line: other / prefix PCI function refused");
        check(!parse_msix_line("NMI:   0   0   Non-maskable interrupts", "0000:b4:00.0", irq, vec)
              && !parse_msix_line(" 97:  0  IR-PCI-MSIX-0000:b4:00.0    x-edge  enp180s0", "0000:b4:00.0", irq, vec), "MSI-X line: not an IRQ line / bad vector refused");
        check(core_of({ 1, 17 }) == 1 && core_of({ 17, 1 }) == 1 && core_of({}) == -1, "core of a CPU = lowest sibling");
        {   // 2026-11-26 --net-cpus avoid: this workstation's layout (IRQ A 1-8, B 17-24, RPS A 0-8, B 17-24; twin = c +- 16)
            std::set<int> all, net; std::map<int, std::set<int>> sib;
            for (int c = 0; c < 32; ++c) all.insert(c);
            for (int c = 0; c <= 8; ++c) net.insert(c);
            for (int c = 17; c <= 24; ++c) net.insert(c);
            for (int c : net) sib[c] = { c % 16, c % 16 + 16 };
            const std::set<int> h = host_cpus(all, net, sib);
            check(cpu_list_str(h) == "9-15,25-31", "host CPUs = 9-15,25-31 (the taskset of the 2026-11-26 run), got " + cpu_list_str(h));
            check(cpu_list_str(host_cpus(all, { 3 }, { { 3, { 3, 19 } } })) == "0-2,4-18,20-31", "one network CPU removes it and its twin");
            std::set<int> user; for (int c = 10; c <= 20; ++c) user.insert(c);   // a user taskset is respected (intersection)
            check(cpu_list_str(host_cpus(user, net, sib)) == "10-15", "a user's taskset stays the limit");
            check(cpu_list_str(host_cpus(all, net, {})) == "9-16,25-31", "without sibling data only the network CPUs are removed");
            check(cpu_list_str({}) == "-" && cpu_list_str({ 5 }) == "5" && cpu_list_str({ 1, 2, 4 }) == "1-2,4", "cpu list text");
        }
        // control path out of step: the exact texts of the 2026-11-25 s30_dual100 log (host log lines 565 / 578)
        const std::string start_fail = "EnvironmentError: IOError: Block ctrl (CE_02_Port_50) packet parse error - EnvironmentError: IOError: Expected packet index: 4018 Received index: 4019";
        const std::string abort_msg = "EnvironmentError: IOError: [0/Radio_1] sr_write() failed: EnvironmentError: IOError: Block ctrl (CE_02_Port_50) packet parse error - EnvironmentError: IOError: Expected packet index: 4021 Received index: 4022";
        const std::string timeout_msg = "EnvironmentError: IOError: Block ctrl (CE_03_Port_60) no response packet - AssertionError: bool(buff)";
        check(ctl_out_of_step(start_fail) && ctl_out_of_step(abort_msg), "control out of step: both real messages recognised");
        check(!ctl_out_of_step(timeout_msg) && !ctl_out_of_step("Expected SID: 1  Received SID: 2") && !ctl_out_of_step(""),
              "control out of step: a timeout / SID error / empty text is not");
    }
    check(restart_wait_s(0, 2) == 0 && restart_wait_s(2, 2) == 0 && restart_wait_s(3, 2) == 0.25 && restart_wait_s(5, 2) == 1.0
          && restart_wait_s(6, 2) == 2.0 && restart_wait_s(50, 2) == 2.0 && restart_wait_s(9, 0.3) == 0.3, "restart backoff 0,0,0,0.25,..,cap");
    // runtime link budget: lane wire loads from the real plan (all channels open, fcap 349)
    auto w = [](double bw) { return v6::lane_wire_Bps(v6::plan_bw(bw).bw_actual, 4, 349); };
    const double L = v6::LINK_10G_BPS, cap = L * 0.9; double need = 0, lim = 0;
    check(!runtime_bw_ok({ w(80e6), w(40e6) }, { w(80e6), w(72e6) }, 1, L, cap, w(80e6) + w(40e6), need, lim) && need > L,
          "bw: 80+40 (accepted 82 %) -> 80+72 (103 %) refused (the 2026-11-24 manual run)");
    check(runtime_bw_ok({ w(72e6), w(72e6) }, { w(72e6), w(60e6) }, 1, L, cap, w(72e6) * 2, need, lim), "bw: 72+72 oversubscribed -> 72+60 (lower) allowed");
    check(!runtime_bw_ok({ w(72e6), w(72e6) }, { w(80e6), w(72e6) }, 1, L, cap, w(72e6) * 2, need, lim), "bw: 72+72 (98 %) -> 80+72 (103 %) refused even though the start was oversubscribed");
    check(runtime_bw_ok({ w(80e6), w(72e6) }, { w(80e6), w(60e6) }, 1, L, cap, w(80e6) + w(72e6), need, lim), "bw: started 80+72 (> link) -> 80+60 (lower) allowed");
    check(!runtime_bw_ok({ w(80e6), w(72e6) }, { w(80e6), w(80e6) }, 1, L, cap, w(80e6) + w(72e6), need, lim), "bw: started 80+72 -> 80+80 (higher, > link) refused");
    check(runtime_bw_ok({ w(80e6), w(40e6) }, { w(60e6), w(40e6) }, 1, L, cap, w(80e6) + w(40e6), need, lim), "bw: 80+40 -> 60+40 allowed");
    // 2026-11-26 (HemP: 72 + 72 refused in MON): with --oversubscribe the runtime cap is the line rate, as at start
    check(runtime_bw_ok({ w(20e6), w(72e6) }, { w(72e6), w(72e6) }, 1, L, L, w(1e6) * 2, need, lim) && need < L,
          "bw --oversubscribe: 20+72 -> 72+72 (98 %) allowed although the start (1 MS/s lanes) accepted far less");
    check(!runtime_bw_ok({ w(20e6), w(72e6) }, { w(72e6), w(72e6) }, 1, L, cap, w(1e6) * 2, need, lim),
          "bw without --oversubscribe: 20+72 -> 72+72 (98 % > 90 %) still refused");
    check(!runtime_bw_ok({ w(72e6), w(72e6) }, { w(80e6), w(72e6) }, 1, L, L, w(72e6) * 2, need, lim) && need > L,
          "bw --oversubscribe: 72+72 -> 80+72 (103 % > the line) refused");
    {   // review 2026-11-26 finding 4: started 100,20,100,20 on two links (A 136 %, B 27 %): B may not be raised above the line
        const double a = w(100e6), b = w(20e6), c = w(90e6);
        check(runtime_bw_ok({ a, b, a, b }, { a, a, a, b }, 2, L, L, 2 * a, need, lim), "per link: B 20+20 -> 100+20 (82 %) allowed");
        check(!runtime_bw_ok({ a, a, a, b }, { a, a, a, a }, 2, L, L, 2 * a, need, lim), "per link: B 100+20 -> 100+100 (136 %) refused although A stays at 136 %");
        check(!runtime_bw_ok({ a, b, a, b }, { c, c, c, c }, 2, L, L, 2 * a, need, lim), "per link: all -> 90 (A falls to 122 %, B jumps 27 -> 122 %) refused");
        check(runtime_bw_ok({ a, b, a, b }, { c, b, c, b }, 2, L, L, 2 * a, need, lim), "per link: A 136 % -> 122 % (falling, B unchanged) allowed");
        const std::vector<int> swapped = { 1, 0, 0, 1 };                 // review S2: the MEASURED links (lanes 0 / 1 swapped)
        // lanes 1, 2 at 100 on link A (136 %), lanes 0, 3 at 20 on link B; raise lane 0 to 100
        check(runtime_bw_ok({ b, a, a, b }, { a, a, a, b }, 2, L, L, 2 * a, need, lim, &swapped),
              "review S2: with the measured links lane 0 is on link B: B 20+20 -> 100+20 (82 %) allowed");
        check(!runtime_bw_ok({ b, a, a, b }, { a, a, a, b }, 2, L, L, 2 * a, need, lim),
              "review S2: the k % 2 assumption would charge it to link A (82 -> 136 %, refused): the measured links matter");
        check(!runtime_bw_ok({ a, a, a, b }, { a, a, a, w(80e6) }, 2, L, L, 2 * a, need, lim) && std::fabs(need - (a + w(80e6))) < 1.0,
              "review M5: the refusal reports the refused link's load (B 100+80), not the fuller link A");
    }
    check(runtime_bw_ok({ w(80e6), w(80e6), w(80e6) }, { w(80e6), w(80e6), w(40e6) }, 2, L, 2 * cap, 0, need, lim)
          && !runtime_bw_ok({ w(80e6), w(40e6), w(40e6) }, { w(80e6), w(40e6), w(80e6) }, 2, L, cap, w(80e6) + w(40e6), need, lim),
          "bw with --addr2: per link (lanes 0 and 2 share link 0)");
}

int main(int argc, char** argv) {
    std::printf("test_v6_host: plan\n");   test_plan();
    std::printf("test_v6_host: budget\n"); test_budget();
    std::printf("test_v6_host: taps\n");   test_taps(argc > 1 ? argv[1] : "taps.txt");
    std::printf("test_v6_host: parser\n"); test_parser();
    std::printf("test_v6_host: parser v6.1\n"); test_parser_v61(argc > 2 ? argv[2] : "dbfs.txt");
    std::printf("test_v6_host: sys\n");    test_sys();
    std::printf("UNIT RESULT: %d PASS %d FAIL\n", npass, nfail);
    return nfail == 0 ? 0 : 1;
}
