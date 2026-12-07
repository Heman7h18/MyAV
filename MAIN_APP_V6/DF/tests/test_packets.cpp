// test_packets.cpp - unit tests for include/df_packets.hpp. Exit code 0 = all passed.
#include "df_packets.hpp"
#include "sample_set.hpp"

#include <chrono>
#include <cstdio>
#include <random>

static int g_fail = 0, g_pass = 0;
#define CHECK(cond)                                                                 \
    do {                                                                            \
        if (cond) ++g_pass;                                                         \
        else { ++g_fail; std::printf("  FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); } \
    } while (0)

template <class F>
static bool throws(F f) {
    try { f(); } catch (const df::PacketError&) { return true; }
    return false;
}

// float equality that treats NaN == NaN (null stays null)
static bool same(float a, float b) { return (std::isnan(a) && std::isnan(b)) || a == b; }

static bool equal(const df::Body& x, const df::Body& y) {
    if (x.index() != y.index()) return false;
    if (auto a = std::get_if<df::ModuleRequest>(&x)) {
        auto b = std::get_if<df::ModuleRequest>(&y);
        return a->cf_hz == b->cf_hz && a->src == b->src && same(a->velocity, b->velocity);
    }
    if (auto a = std::get_if<df::P1>(&x)) {
        auto b = std::get_if<df::P1>(&y);
        return a->cf_hz == b->cf_hz && a->bw_hz == b->bw_hz && a->gain_db == b->gain_db &&
               a->cycles == b->cycles && a->threshold_db == b->threshold_db;
    }
    if (auto a = std::get_if<df::P2>(&x)) {
        auto b = std::get_if<df::P2>(&y);
        return a->cf_hz == b->cf_hz && a->src == b->src && a->cycle == b->cycle &&
               a->ant_mask == b->ant_mask && a->n_ant == b->n_ant &&
               a->samp_rate_hz == b->samp_rate_hz && a->n_samples == b->n_samples &&
               same(a->velocity, b->velocity) && a->iq == b->iq;
    }
    if (auto a = std::get_if<df::P3>(&x)) {
        auto b = std::get_if<df::P3>(&y);
        return a->cf_hz == b->cf_hz && a->source_no == b->source_no;
    }
    if (auto a = std::get_if<df::CycleStart>(&x)) {
        auto b = std::get_if<df::CycleStart>(&y);
        return a->cycle_no == b->cycle_no && a->cf_hz == b->cf_hz;
    }
    auto a = std::get_if<df::P4>(&x);
    auto b = std::get_if<df::P4>(&y);
    return a->cf_hz == b->cf_hz && a->src == b->src && a->source_no == b->source_no &&
           a->ant_mask == b->ant_mask && a->n_ant == b->n_ant &&
           a->samp_rate_hz == b->samp_rate_hz && a->n_samples == b->n_samples &&
           same(a->velocity, b->velocity) && same(a->az_deg, b->az_deg) &&
           same(a->el_deg, b->el_deg) && a->iq == b->iq;
}

static void test_header_layout() {
    std::puts("header layout (byte offsets)");
    df::P1 p;
    p.cf_hz = 1.0;  // 0x3FF0000000000000
    p.cycles = 3;
    auto b = df::encode(p, {0x11223344u, 0x55667788u, 0x0102030405060708ull});
    CHECK(b.size() == 32 + 26);
    CHECK(b[0] == 'D' && b[1] == 'F' && b[2] == 'P' && b[3] == 'K');
    CHECK(b[4] == 0 && b[5] == 0);                    // version 0
    CHECK(b[6] == 0x11 && b[7] == 0);                 // type P1
    CHECK(b[8] == 0x44 && b[11] == 0x11);             // req_id LE
    CHECK(b[12] == 0x88 && b[15] == 0x55);            // seq LE
    CHECK(b[16] == 0x08 && b[23] == 0x01);            // time_ns LE
    CHECK(b[24] == 26 && b[25] == 0 && b[26] == 0 && b[27] == 0);   // payload_len
    CHECK(b[28] == 0 && b[29] == 0 && b[30] == 0 && b[31] == 0);    // reserved
    CHECK(b[32 + 7] == 0x3F && b[32 + 6] == 0xF0);    // cf_hz f64 LE
    CHECK(b[32 + 20] == 3 && b[32 + 21] == 0);        // cycles at payload offset 20
}

static void test_round_trip() {
    std::puts("round trip, every sample packet, field for field");
    for (const auto& s : df_test::sample_set()) {
        auto bytes = df::encode(s.body, s.hdr);
        df::Packet p = df::decode(bytes);
        bool ok = equal(s.body, p.body) && p.hdr.req_id == s.hdr.req_id &&
                  p.hdr.seq == s.hdr.seq && p.hdr.time_ns == s.hdr.time_ns &&
                  p.hdr.payload_len == bytes.size() - 32 && p.hdr.version == 0 &&
                  p.hdr.reserved == 0;
        std::printf("  %-10s %4zu bytes  %s\n", s.name.c_str(), bytes.size(), ok ? "ok" : "MISMATCH");
        CHECK(ok);
        CHECK(df::encode(p.body, s.hdr) == bytes);   // re-encode is byte-identical
    }
}

static void test_sizes() {
    std::puts("payload sizes");
    auto set = df_test::sample_set();
    auto size_of = [&](const char* n) {
        for (auto& s : set) if (s.name == n) return df::encode(s.body, s.hdr).size() - 32;
        return size_t(0);
    };
    CHECK(size_of("modreq") == 13);
    CHECK(size_of("modreq_null") == 13);
    CHECK(size_of("p1") == 26);
    CHECK(size_of("p2") == 28 + 3 * 5 * 8);
    CHECK(size_of("p3") == 10 + 4 * 2);
    CHECK(size_of("p3_empty") == 10);
    CHECK(size_of("p4_null") == 37 + 4 * 4 * 8);
    CHECK(size_of("p4_filled") == 37);
    CHECK(size_of("cycle") == 6 + 2 * 8);
    CHECK(size_of("cycle_empty") == 6);
}

static void test_request_velocity() {
    std::puts("module request: velocity (m/s) round-trips, default is null, old 9-byte request refused");
    df::ModuleRequest d;
    CHECK(df::is_null(d.velocity));   // unknown unless the module gives it
    auto p = std::get<df::ModuleRequest>(df::decode(df::encode(d)).body);
    CHECK(df::is_null(p.velocity));
    d.velocity = 0.0f;                // 0 m/s is a real velocity, not null
    p = std::get<df::ModuleRequest>(df::decode(df::encode(d)).body);
    CHECK(!df::is_null(p.velocity) && p.velocity == 0.0f);
    d.velocity = -340.25f;
    p = std::get<df::ModuleRequest>(df::decode(df::encode(d)).body);
    CHECK(p.velocity == -340.25f);
    // a request without the velocity field (payload 9) is truncated -> refused
    auto b = df::encode(d);
    b.resize(32 + 9);
    b[24] = 9;
    bool threw = false;
    try { df::decode(b.data(), b.size()); } catch (const df::PacketError&) { threw = true; }
    CHECK(threw);
}

static void test_null_az_el() {
    std::puts("P4 null AZ/EL stays null; default P4 is null");
    df::P4 d;
    CHECK(df::is_null(d.az_deg) && df::is_null(d.el_deg));
    auto p = std::get<df::P4>(df::decode(df::encode(d)).body);
    CHECK(df::is_null(p.az_deg) && df::is_null(p.el_deg));
    d.az_deg = 0.0f;   // 0 is a real bearing, not null
    p = std::get<df::P4>(df::decode(df::encode(d)).body);
    CHECK(!df::is_null(p.az_deg) && p.az_deg == 0.0f && df::is_null(p.el_deg));
}

static void test_errors() {
    std::puts("bad packets are rejected");
    df::P2 p2 = std::get<df::P2>(df_test::sample_set()[2].body);
    auto good = df::encode(p2, {1, 1, 1});

    auto bad = good; bad[0] = 'X';
    CHECK(throws([&] { df::decode(bad); }));                       // magic
    bad = good; bad[4] = 1;
    CHECK(throws([&] { df::decode(bad); }));                       // version
    bad = good; bad[6] = 0x16;
    CHECK(throws([&] { df::decode(bad); }));                       // unknown type
    CHECK(throws([&] { df::decode(good.data(), 20); }));           // shorter than header
    CHECK(throws([&] { df::decode(good.data(), good.size() - 1); }));   // size != 32+len
    bad = good; bad.push_back(0);
    CHECK(throws([&] { df::decode(bad); }));                       // extra byte, len unchanged
    bad = good; bad[32 + 11] = 4;                                  // n_ant 3 -> 4, mask has 3 bits
    CHECK(throws([&] { df::decode(bad); }));
    bad = good; bad[32 + 10] = 0x1B;                               // mask bit 4 (antenna 5)
    CHECK(throws([&] { df::decode(bad); }));
    bad = good; bad[32 + 20] = 6;                                  // n_samples 5 -> 6: IQ short
    CHECK(throws([&] { df::decode(bad); }));
    bad = good; bad[24] = 0; bad[25] = 0; bad[26] = 0; bad[27] = 0x20;   // payload_len 512 MiB
    CHECK(throws([&] { df::decode_header(bad.data(), bad.size()); }));

    df::P3 p3; p3.source_no = {1, 2};
    auto b3 = df::encode(p3);
    b3[32 + 8] = 3;                                                // claims 3 sources, has 2
    CHECK(throws([&] { df::decode(b3); }));

    auto e = p2; e.iq.pop_back();
    CHECK(throws([&] { df::encode(e); }));                         // iq size wrong
    e = p2; e.n_ant = 2;
    CHECK(throws([&] { df::encode(e); }));                         // n_ant vs mask
    df::P4 p4; p4.ant_mask = 0x10; p4.n_ant = 1; p4.n_samples = 0;
    CHECK(throws([&] { df::encode(p4); }));                        // antenna 5
}

static void test_forward_compat() {
    std::puts("newer v0 sender with extra trailing fields still decodes");
    for (const auto& s : df_test::sample_set()) {
        auto b = df::encode(s.body, s.hdr);
        uint32_t len = uint32_t(b.size() - 32) + 6;
        b.insert(b.end(), {0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF});
        for (int i = 0; i < 4; ++i) b[24 + i] = uint8_t(len >> (8 * i));
        df::Packet p = df::decode(b);
        CHECK(equal(p.body, s.body));
    }
}

static void test_framer() {
    std::puts("stream framer: packets split at every byte and at random points");
    std::vector<uint8_t> stream;
    auto set = df_test::sample_set();
    for (int rep = 0; rep < 3; ++rep)
        for (auto& s : set) { auto b = df::encode(s.body, s.hdr); stream.insert(stream.end(), b.begin(), b.end()); }

    for (int mode = 0; mode < 2; ++mode) {
        df::Framer f;
        std::mt19937 rng(7);
        std::vector<df::Packet> got;
        size_t pos = 0;
        while (pos < stream.size()) {
            size_t n = mode == 0 ? 1 : std::uniform_int_distribution<size_t>(1, 300)(rng);
            n = std::min(n, stream.size() - pos);
            f.push(stream.data() + pos, n);
            pos += n;
            while (auto p = f.next()) got.push_back(std::move(*p));
        }
        CHECK(got.size() == set.size() * 3);
        CHECK(f.buffered() == 0);
        bool ok = got.size() == set.size() * 3;
        for (size_t i = 0; ok && i < got.size(); ++i) ok = equal(got[i].body, set[i % set.size()].body);
        CHECK(ok);
    }
    df::Framer f;
    uint8_t junk[40] = {'J', 'U', 'N', 'K'};
    f.push(junk, sizeof junk);
    CHECK(throws([&] { f.next(); }));   // out of sync -> caller closes the connection
}

static void test_large_iq() {
    std::puts("large P2: 4 antennas x 1M samples (one 100 ms cycle at 10 MS/s)");
    df::P2 p;
    p.ant_mask = 0xF; p.n_ant = 4; p.n_samples = 1u << 20; p.samp_rate_hz = 10e6; p.cycle = 1;
    p.iq.resize(size_t(4) << 20);
    std::mt19937 rng(1);
    std::normal_distribution<float> g;
    for (auto& c : p.iq) c = {g(rng), g(rng)};
    auto t0 = std::chrono::steady_clock::now();
    auto b = df::encode(p);
    auto t1 = std::chrono::steady_clock::now();
    auto q = std::get<df::P2>(df::decode(b).body);
    auto t2 = std::chrono::steady_clock::now();
    CHECK(b.size() == 32 + 28 + (size_t(4) << 20) * 8);
    CHECK(q.iq == p.iq);
    std::printf("  %.1f MB  encode %.1f ms  decode %.1f ms\n", b.size() / 1e6,
                std::chrono::duration<double, std::milli>(t1 - t0).count(),
                std::chrono::duration<double, std::milli>(t2 - t1).count());
}

int main() {
    test_header_layout();
    test_round_trip();
    test_sizes();
    test_request_velocity();
    test_null_az_el();
    test_errors();
    test_forward_compat();
    test_framer();
    test_large_iq();
    std::printf("\n%d checks passed, %d failed\n", g_pass, g_fail);
    return g_fail ? 1 : 0;
}
