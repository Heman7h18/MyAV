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

// radio 0 port 0 settings bus (db_fe range, x300_db_fe_core / db_control: SR_BASE 160)
static const uint32_t SR_CTRL  = 248;         // fp_uart_tx (fp_uart_x300 SR_BASE 248)
static const uint32_t SR_RAW   = 249;
static const uint32_t SR_PAIR  = 250;
static const uint32_t SR_CLEAR = 251;
static const uint32_t SR_PIN   = 252;         // fp_uart_x300: [4] own enable, [3:0] pin (default 0x13)
static const uint32_t RB_STATUS = 24;         // readback: {MARKER, status}
static const uint32_t RB_PIN    = 25;         // readback: {MARKER, 27'd0, own enable, pin}
static const uint32_t MARKER = 0x46505541;    // "FPUA"
static const uint32_t ST_OVF = 1u << 31, ST_REJ = 1u << 30, ST_BUSY = 1u << 29, ST_ENABLE = 1u << 28;

inline uint32_t queue(uint32_t st) { return (st >> 16) & 0x3F; }
inline uint32_t pin_word(int pin) { return 0x10u | (uint32_t(pin) & 0xFu); }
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

// antenna map (HemP 2026-10-07): output Y(n-1) = antenna n, n = 1..8; 0 = none (all lines low)
static const int ANT_MAX = 8;
inline uint8_t ant_byte(int ant) { return ant >= 1 && ant <= ANT_MAX ? uint8_t(1u << (ant - 1)) : uint8_t(0); }
inline std::string ant_name(int ant) {
    if (ant == 0) return "none";
    if (ant >= 1 && ant <= ANT_MAX) return std::to_string(ant);
    if (ant == -2) return "raw";
    return "unknown";
}

// ---------------------------------------------------------------- control commands
// ping | status | ant <1..8|none> | out <hex 00..ff>   optional final "until=<unix ms>": the
// sender's deadline -- a command read after it is refused instead of being run late.
struct Cmd {
    enum Type { PING, STATUS, ANT, OUT, BAD } t = BAD;
    int ant = 0;
    int val = 0;
    long long until_ms = 0;
    std::string err;
};

inline Cmd parse_cmd(const std::string& line) {
    Cmd c; std::istringstream is(line); std::string w, v, extra; is >> w;
    auto bad = [&](const std::string& e) { c.t = Cmd::BAD; c.err = e; return c; };
    if (w == "ping") c.t = Cmd::PING;
    else if (w == "status") c.t = Cmd::STATUS;
    else if (w == "ant") {
        if (!(is >> v) || v.compare(0, 6, "until=") == 0) return bad("ant: antenna missing (1..8 or none)");
        if (v == "none" || v == "0") c.ant = 0;
        else if (v.size() == 1 && v[0] >= '1' && v[0] <= '0' + ANT_MAX) c.ant = v[0] - '0';
        else return bad("ant: must be 1..8 or none, got '" + v + "'");
        c.t = Cmd::ANT;
    } else if (w == "out") {
        if (!(is >> v) || v.compare(0, 6, "until=") == 0) return bad("out: byte missing (hex 00..ff)");
        char* e = nullptr; const long x = std::strtol(v.c_str(), &e, 16);
        if (v.empty() || v.size() > 2 || !e || *e || x < 0 || x > 255) return bad("out: byte must be hex 00..ff, got '" + v + "'");
        c.val = int(x); c.t = Cmd::OUT;
    } else return bad("unknown command '" + w + "'");
    if (is >> extra) {
        if (extra.compare(0, 6, "until=") != 0) return bad("unexpected '" + extra + "'");
        const std::string u = extra.substr(6); char* e = nullptr;
        errno = 0;
        c.until_ms = std::strtoll(u.c_str(), &e, 10);
        if (u.empty() || !e || *e || errno == ERANGE || c.until_ms <= 0) return bad("until= needs unix milliseconds");
        if (is >> extra) return bad("unexpected '" + extra + "'");
    }
    return c;
}

} // namespace antsw
