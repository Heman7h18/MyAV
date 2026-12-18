// test_v6_host.cpp -- offline unit tests of the v6 host's pure parts (v6_plan.hpp, v6_taps.hpp, v6_packet.hpp).
// No UHD, no device. Usage: test_v6_host <taps file from tools/dump_taps.py>. Prints PASS / FAIL per check and
// "UNIT RESULT: n PASS m FAIL"; exit 0 only with 0 FAIL. Local only, 2026-11-16.
#include "v6_plan.hpp"
#include "v6_taps.hpp"
#include "v6_packet.hpp"
#include "v6_sys.hpp"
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
        uint32_t s = p.r >= 1.0 ? 0u : uint32_t(std::nearbyint((1.0 / p.r - 1.0) * 4294967296.0));
        if (s == 0x80000000u) s = 0x7FFFFFFFu;                       // the documented coercion at r = 2/3 + tiny
        if (p.step != s || p.step >= 0x80000000u || std::fabs(p.bw_actual - b) > 0.05 + 1e-9 * b) ++nstep;
    }
    check(nok == 0, "plan_bw accepts every bandwidth in 100e3 .. 100e6 (" + std::to_string(bws.size()) + " values, " + std::to_string(nok) + " refused)");
    check(nrep == 0, "plan: N representable, ddc_rate = 200e6 / N >= bw (" + std::to_string(nrep) + " bad)");
    check(nlarge == 0, "plan: N is the LARGEST such decimation (" + std::to_string(nlarge) + " bad)");
    check(nr == 0, "plan: r in (2/3, 1] (" + std::to_string(nr) + " bad)");
    check(nstep == 0, "plan: step = round(2^32 (1/r - 1)) < 2^31, 0 at r 1, bw_actual within 0.05 S/s + 1e-9 (" + std::to_string(nstep) + " bad)");
    const v6::Plan p80 = v6::plan_bw(80e6), p100 = v6::plan_bw(100e6), p01 = v6::plan_bw(100e3);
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
    check(runtime_bw_ok({ w(80e6), w(80e6), w(80e6) }, { w(80e6), w(80e6), w(40e6) }, 2, L, 2 * cap, 0, need, lim)
          && !runtime_bw_ok({ w(80e6), w(40e6), w(40e6) }, { w(80e6), w(40e6), w(80e6) }, 2, L, cap, w(80e6) + w(40e6), need, lim),
          "bw with --addr2: per link (lanes 0 and 2 share link 0)");
}

int main(int argc, char** argv) {
    std::printf("test_v6_host: plan\n");   test_plan();
    std::printf("test_v6_host: budget\n"); test_budget();
    std::printf("test_v6_host: taps\n");   test_taps(argc > 1 ? argv[1] : "taps.txt");
    std::printf("test_v6_host: parser\n"); test_parser();
    std::printf("test_v6_host: sys\n");    test_sys();
    std::printf("UNIT RESULT: %d PASS %d FAIL\n", npass, nfail);
    return nfail == 0 ? 0 : 1;
}
