// test_antsw.cpp -- unit tests of antsw.hpp. Expected UART bytes are the LITERAL values HemP
// verified on the bench with CuteCom (CP2102 -> LV8153, address 000, 2026-10-06), not formulas.
// Local work, never published.
#include <cstdio>
#include <string>
#include "antsw.hpp"

static int fails = 0, checks = 0;
#define CHECK(c, ...) do { ++checks; if (!(c)) { ++fails; std::printf("FAIL %s:%d ", __FILE__, __LINE__); std::printf(__VA_ARGS__); std::printf("\n"); } } while (0)

int main()
{
    using namespace antsw;
    // ---- bench table (README / USRP_AUX_IO guide section 4.4): output byte -> two UART bytes
    struct { uint8_t y; uint8_t b1, b2; } bench[] = {
        {0x00, 0x01, 0x01}, {0xFF, 0xF1, 0xF1}, {0x55, 0x51, 0x51}, {0xAA, 0xA1, 0xA1},
        {0x01, 0x11, 0x01}, {0x02, 0x21, 0x01}, {0x04, 0x41, 0x01}, {0x08, 0x81, 0x01},
        {0x10, 0x01, 0x11}, {0x20, 0x01, 0x21}, {0x40, 0x01, 0x41}, {0x80, 0x01, 0x81},
        {0x0F, 0xF1, 0x01}, {0xF0, 0x01, 0xF1}, {0x3C, 0xC1, 0x31}, {0xC8, 0x81, 0xC1}};
    for (auto& t : bench) {
        CHECK(frame1(0, t.y) == t.b1, "frame1(%02x) = %02x, bench %02x", t.y, frame1(0, t.y), t.b1);
        CHECK(frame2(0, t.y) == t.b2, "frame2(%02x) = %02x, bench %02x", t.y, frame2(0, t.y), t.b2);
    }
    // address in bits 1..3 (README address table: all-high byte F1/F3/F5/.../FF)
    const uint8_t allhi[8] = {0xF1, 0xF3, 0xF5, 0xF7, 0xF9, 0xFB, 0xFD, 0xFF};
    for (int a = 0; a < 8; ++a) CHECK(frame1(a, 0xFF) == allhi[a] && frame2(a, 0xFF) == allhi[a], "address %d", a);
    // ---- antenna map (HemP): Y0 = ant 1, Y1 = ant 2, ... Y7 = ant 8, none = 0
    const uint8_t amap[9] = {0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80};
    for (int a = 0; a <= 8; ++a) CHECK(ant_byte(a) == amap[a], "ant_byte(%d) = %02x", a, ant_byte(a));
    CHECK(ant_byte(9) == 0 && ant_byte(-1) == 0, "out-of-range antennas map to none");
    // ---- registers
    CHECK(pair_word(0, 0x04) == 0x004, "pair_word");
    CHECK(pair_word(5, 0xA5) == 0x5A5, "pair_word chip 5");
    CHECK(ctrl_word(true, 0, 20833) == 0x80005161u, "ctrl_word 9600 @ 200 MHz");
    CHECK(clks_per_bit(200e6, 9600) == 20833 && clks_per_bit(184.32e6, 9600) == 19200 &&
          clks_per_bit(200e6, 19200) == 10417 && clks_per_bit(200e6, 2400) == 83333, "clks_per_bit");
    CHECK(clks_per_bit(1e3, 9600) == 16, "clks_per_bit floor 16");
    CHECK(queue(0x00150000u) == 0x15 && queue(0xFFFFFFFFu) == 0x3F, "queue field");
    CHECK(parse_cmd("ant 3 until=99999999999999999999999").t == Cmd::BAD, "until= overflow is rejected");
    CHECK(DATA_PIN == 1, "data on Data[1] = DB-15 pin 3");
    // ---- parser: single antennas, lists, all / none
    struct { const char* in; Cmd::Type t; int mask; } ok[] = {
        {"ping", Cmd::PING, 0}, {"status", Cmd::STATUS, 0}, {"ant 1", Cmd::ANT, 0x01},
        {"ant 8", Cmd::ANT, 0x80}, {"ant none", Cmd::ANT, 0}, {"ant 0", Cmd::ANT, 0},
        {"ant 3 until=1790000000000", Cmd::ANT, 0x04}, {"ant 2,3", Cmd::ANT, 0x06}, {"ant 3,2", Cmd::ANT, 0x06},
        {"ant 2 3", Cmd::ANT, 0x06}, {"ant 1,2 8", Cmd::ANT, 0x83}, {"ant 2,2,3", Cmd::ANT, 0x06},
        {"ant all", Cmd::ANT, 0xFF}, {"ant 1,2,3,4,5,6,7,8", Cmd::ANT, 0xFF}, {"ant 1,4,6,7", Cmd::ANT, 0x69},
        {"ant 8,1 until=1790000000000", Cmd::ANT, 0x81}, {"ant all until=1790000000000", Cmd::ANT, 0xFF}};
    for (auto& t : ok) {
        const Cmd c = parse_cmd(t.in);
        CHECK(c.t == t.t && c.mask == t.mask, "parse '%s' -> type %d mask %02x err '%s'", t.in, int(c.t), c.mask, c.err.c_str());
    }
    CHECK(parse_cmd("ant 3 until=1790000000000").until_ms == 1790000000000LL, "until value");
    CHECK(parse_cmd("ant 2,3 until=1790000000000").until_ms == 1790000000000LL, "until value after a list");
    // every one of the 256 combinations: as the host prints it, reversed, and space separated
    for (int m = 0; m < 256; ++m) {
        const std::string n = mask_name(uint8_t(m));
        std::string rev, sp;
        if (m == 0) rev = sp = "none";
        else for (int a = ANT_MAX; a >= 1; --a)
            if (m & ant_byte(a)) { rev += (rev.empty() ? "" : ","); rev += char('0' + a); sp = std::string(1, char('0' + a)) + (sp.empty() ? "" : " ") + sp; }
        for (const std::string& f : {n, rev, sp}) {
            const Cmd c = parse_cmd("ant " + f + " until=1790000000000");
            CHECK(c.t == Cmd::ANT && c.mask == m, "all 256: 'ant %s' -> mask %02x (want %02x) err '%s'", f.c_str(), c.mask, m, c.err.c_str());
        }
    }
    CHECK(mask_name(0x00) == "none" && mask_name(0x06) == "2,3" && mask_name(0xFF) == "1,2,3,4,5,6,7,8" &&
          mask_name(0x81) == "1,8", "mask_name");
    const char* bad[] = {"", "ant", "ant 9", "ant 10", "ant -1", "ant x", "ant 3x", "out a5", "pin 3", "reset",
                         "foo", "ant 3 extra", "ant 3 until=", "ant 3 until=0", "ant 3 until=12x",
                         "ant 3 until=5 more", "ping until=-4", "thr 0 9", "bw 0 200e3",
                         "ant 2,,3", "ant 2,", "ant ,2", "ant ,", "ant 2,9", "ant none,3", "ant 3 none", "ant all,1",
                         "ant all none", "ant 0,1", "ant 23", "ant 2;3", "ant 2-3", "ant ALL", "ant 2,3 until=1 4",
                         "ant until=5 3", "status 3", "ping 1"};
    for (auto b : bad) CHECK(parse_cmd(b).t == Cmd::BAD, "'%s' must be rejected", b);
    CHECK(parse_cmd("ant until=1790000000000").err.find("missing") != std::string::npos, "ant + deadline only: 'missing'");
    std::printf("test_antsw: %d checks, %d failed -> %s\n", checks, fails, fails ? "FAIL" : "PASS");
    return fails ? 1 : 0;
}
