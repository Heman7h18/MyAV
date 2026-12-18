// antsw.hpp -- antenna switch (SN74LV8153 over the X310 front-panel UART): registers, encoding,
// antenna map and the control-command parser. Pure C++ (no UHD, no ZMQ) so the same code can go
// into the channelizer host later. Local work (HemP / Avgardesystems), never published.
#pragma once
#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <sstream>
#include <string>

namespace antsw {

// radio 0 port 0 settings bus (db_fe range): fp_uart_tx in fp_uart_x300, SR_BASE 248
static const uint32_t SR_CTRL  = 248;
static const uint32_t SR_RAW   = 249;         // not used by the host
static const uint32_t SR_PAIR  = 250;
static const uint32_t SR_CLEAR = 251;
static const uint32_t RB_STATUS = 24;         // readback: {MARKER, status}
static const uint32_t MARKER = 0x46505541;    // "FPUA"
static const uint32_t ST_OVF = 1u << 31, ST_REJ = 1u << 30, ST_BUSY = 1u << 29, ST_ENABLE = 1u << 28;
static const int DATA_PIN = 1;                // fixed in the image: Data[1] = DB-15 pin 3

inline uint32_t queue(uint32_t st) { return (st >> 16) & 0x3F; }
inline std::string hex32(uint32_t v) { char b[12]; std::snprintf(b, sizeof b, "%08x", v); return b; }

// clks_per_bit = round(radio_clk / baud); the RTL treats values below 16 as 16
inline uint32_t clks_per_bit(double rate_hz, int baud) {
    const double c = std::floor(rate_hz / baud + 0.5);
    return c < 16 ? 16u : c > 1048575 ? 1048575u : uint32_t(c);
}
inline uint32_t ctrl_word(bool en, unsigned gap, uint32_t cpb) {
    return (en ? 1u << 31 : 0u) | ((gap & 0xFu) << 24) | (cpb & 0xFFFFFu);
}
// PAIR register: [10:8] chip address, [7:0] output byte (the FPGA builds the two frames)
inline uint32_t pair_word(int chip, uint8_t byte) { return (uint32_t(chip & 7) << 8) | byte; }
// the two UART bytes the FPGA puts on the line for one output byte (for tests / documentation)
inline uint8_t frame1(int chip, uint8_t byte) { return uint8_t(((byte & 0x0F) << 4) | ((chip & 7) << 1) | 1); }
inline uint8_t frame2(int chip, uint8_t byte) { return uint8_t((byte & 0xF0) | ((chip & 7) << 1) | 1); }

// antenna map (HemP): Y0 = ant 1, Y1 = ant 2, ... Y7 = ant 8; 0 = none (all lines low).
// Any combination may be on at once: the byte is the OR of the chosen antennas' bits.
static const int ANT_MAX = 8;
inline uint8_t ant_byte(int ant) { return ant >= 1 && ant <= ANT_MAX ? uint8_t(1u << (ant - 1)) : uint8_t(0); }
// "none" or the antennas in ascending order, e.g. byte 06 -> "2,3"
inline std::string mask_name(uint8_t m) {
    if (m == 0) return "none";
    std::string s;
    for (int a = 1; a <= ANT_MAX; ++a)
        if (m & ant_byte(a)) { if (!s.empty()) s += ','; s += char('0' + a); }
    return s;
}

// ---------------------------------------------------------------- control commands
// ping | status | ant <selection>   optional final "until=<unix ms>": the sender's deadline -- a
// command read after it is refused instead of being run late.
// selection: "none" (or 0), "all", or antennas 1..8 as a comma and/or space separated list in any
// order ("2,3", "7 1 4", "1,2 8"); duplicates are harmless. The selection REPLACES the whole byte.
struct Cmd {
    enum Type { PING, STATUS, ANT, BAD } t = BAD;
    uint8_t mask = 0;
    long long until_ms = 0;
    std::string err;
};

inline Cmd parse_cmd(const std::string& line) {
    Cmd c; std::istringstream is(line); std::string w, tok; is >> w;
    auto bad = [&](const std::string& e) { c.t = Cmd::BAD; c.err = e; return c; };
    bool have_tok = false;                                   // tok holds a token read but not used yet
    if (w == "ping") c.t = Cmd::PING;
    else if (w == "status") c.t = Cmd::STATUS;
    else if (w == "ant") {
        int items = 0; bool special = false;
        while (is >> tok) {
            if (tok.compare(0, 6, "until=") == 0) { have_tok = true; break; }
            for (size_t p = 0;;) {
                const size_t q = tok.find(',', p);
                const std::string e = tok.substr(p, q == std::string::npos ? std::string::npos : q - p);
                if (e.empty()) return bad("ant: empty item in '" + tok + "'");
                if (e == "none" || e == "0") special = true;
                else if (e == "all") { special = true; c.mask = 0xFF; }
                else if (e.size() == 1 && e[0] >= '1' && e[0] <= '0' + ANT_MAX) c.mask |= ant_byte(e[0] - '0');
                else return bad("ant: antennas are 1..8 (a list like 2,3,7), all or none; got '" + e + "'");
                ++items;
                if (q == std::string::npos) break;
                p = q + 1;
            }
        }
        if (items == 0) return bad("ant: antenna missing (1..8, a list like 2,3,7, all or none)");
        if (special && items > 1) return bad("ant: none / all cannot be combined with other antennas");
        c.t = Cmd::ANT;
    } else return bad("unknown command '" + w + "'");
    if (have_tok || is >> tok) {
        if (tok.compare(0, 6, "until=") != 0) return bad("unexpected '" + tok + "'");
        const std::string u = tok.substr(6); char* e = nullptr;
        errno = 0;
        c.until_ms = std::strtoll(u.c_str(), &e, 10);
        if (u.empty() || !e || *e || errno == ERANGE || c.until_ms <= 0) return bad("until= needs unix milliseconds");
        if (is >> tok) return bad("unexpected '" + tok + "'");
    }
    return c;
}

} // namespace antsw
