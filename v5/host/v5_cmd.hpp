// v5_cmd.hpp -- control commands of the v5 host (rx_channelize_v5, REP :5560). Pure C++14, no UHD,
// no ZMQ: tested offline by test_v5_host.cpp. Local only (HemP / Avgarde Systems), 2026-10-14.
//
//   ping | status | start | stop | resync
//   thr  <rx|all> <dB>      detector threshold (SR 137), live, no restart          6..24
//   gain <rx|all> <dB>      RX gain, live, no restart                              0..31.5
//   bw   [all] <Hz>         DDC output rate of EVERY chain + coherent restart     100e3..66.67e6 (sum capped by the link)
//   freq [<rx>|all] <Hz>    RX LO + coherent restart after LO lock                10e6..6e9
//   ant  <list>             antenna switch (SN74LV8153): 1..8 list, all, none + coherent restart
//   xch  <0..15>            channel of the A-B pair stream (frame-aligned samples of chains A and B), live
//   mode coh|mon|df [<lo Hz> <bw Hz>]   operating mode (2026-10-28, HemP):
//                           COH (default, as before): per-chain or common LO/BW, every change = coherent restart of all;
//                           MON: each chain its own LO and BW, a per-chain change restarts THAT chain only, look lists;
//                           DF:  every chain on ONE LO and ONE BW, every start coherent (one tick T for all)
//   look <rx> off | <lo Hz>:<bw Hz>:<dwell ms>[,...]   MON only: the chain hops through the list (dwell 1000..600000 ms)
//   ... optional last token until=<unix ms>: the sender's deadline (a command read after it is refused)
// rx = the USRP RX chain as given with --ant (0..3). "start", "bw", "freq", "ant" and "resync" all
// end in the same coherent restart: every chain stops, every channelizer is soft-reset, and every
// radio starts streaming on ONE device-time tick T (coherent.hpp).
#pragma once
#include "../../fp_uart/host/antsw.hpp"
#include <cerrno>
#include <cmath>
#include <algorithm>
#include <cstdlib>
#include <sstream>
#include <string>
#include <vector>

namespace v5 {

enum Mode { COH = 0, MON = 1, DF = 2 };
inline const char* mode_name(int m) { return m == MON ? "MON" : m == DF ? "DF" : "COH"; }

struct Look { double lo = 0, bw = 0, dwell_s = 0; };   // one MON look: LO, DDC rate, dwell
static const double DWELL_MIN_MS = 1000, DWELL_MAX_MS = 600000;   // >= 1 s: detector warm-up + hang + floor window
static const size_t LOOKS_MAX = 64;

struct Cmd {
    enum Type { PING, STATUS, START, STOP, RESYNC, THR, GAIN, BW, FREQ, ANT, XCH, MODE, LOOK, BAD } t = BAD;
    int rx = -1;                  // -1 = all chains
    double val = 0;
    uint8_t mask = 0;             // ANT: the switch byte (Y0 = antenna 1 ... Y7 = antenna 8)
    long long until_ms = 0;
    std::string err;
    int mode = 0;                 // MODE: COH / MON / DF
    double lo = 0;                // MODE df: common LO (0 = keep chain A's), val = common BW (0 = keep chain A's)
    std::vector<Look> looks;      // LOOK: empty = off
};

static const double THR_MIN = 6.0, THR_MAX = 24.0, GAIN_MIN = 0.0, GAIN_MAX = 31.5;
static const double BW_MIN = 100e3, BW_MAX = 66.67e6, FREQ_MIN = 10e6, FREQ_MAX = 6e9;   // BW_MAX: 200 MHz / 3 (host rounds to it)

inline bool parse_num(const std::string& s, double& v) {
    if (s.empty()) return false;
    char* e = nullptr; errno = 0; v = std::strtod(s.c_str(), &e);
    return e && !*e && errno != ERANGE && std::isfinite(v);
}

inline Cmd parse_cmd(const std::string& line) {
    Cmd c; std::istringstream is(line); std::string w; is >> w;
    auto bad = [&](const std::string& e) { Cmd b; b.t = Cmd::BAD; b.err = e; return b; };
    if (w == "ant") {                                   // same syntax as antsw_host (fp_uart/host/antsw.hpp)
        const antsw::Cmd a = antsw::parse_cmd(line);
        if (a.t != antsw::Cmd::ANT) return bad(a.err);
        c.t = Cmd::ANT; c.mask = a.mask; c.until_ms = a.until_ms; return c;
    }
    std::vector<std::string> tok; std::string x;
    while (is >> x) tok.push_back(x);
    if (!tok.empty() && tok.back().compare(0, 6, "until=") == 0) {
        const std::string u = tok.back().substr(6); char* e = nullptr; errno = 0;
        c.until_ms = std::strtoll(u.c_str(), &e, 10);
        if (u.empty() || !e || *e || errno == ERANGE || c.until_ms <= 0) return bad("until= needs unix milliseconds");
        tok.pop_back();
    }
    for (const auto& t : tok) if (t.compare(0, 6, "until=") == 0) return bad("until= must be the last token");
    auto rx_of = [&](const std::string& s, bool allow_all) -> bool {
        if (allow_all && s == "all") { c.rx = -1; return true; }
        if (s.size() == 1 && s[0] >= '0' && s[0] <= '3') { c.rx = s[0] - '0'; return true; }
        return false;
    };
    if (w == "ping" || w == "status" || w == "start" || w == "stop" || w == "resync") {
        // "start all" / "stop all" are accepted too: v5 starts and stops the whole coherent group
        if (tok.size() > 1 || (tok.size() == 1 && tok[0] != "all"))
            return bad(w + ": acts on all chains together (coherent group); no arguments");
        c.t = w == "ping" ? Cmd::PING : w == "status" ? Cmd::STATUS : w == "start" ? Cmd::START
            : w == "stop" ? Cmd::STOP : Cmd::RESYNC;
        return c;
    }
    if (w == "thr" || w == "gain") {
        if (tok.size() != 2) return bad(w + ": <rx|all> <dB>");
        if (!rx_of(tok[0], true)) return bad(w + ": rx must be 0..3 or all");
        if (!parse_num(tok[1], c.val)) return bad(w + ": value is not a number");
        if (w == "thr") { c.t = Cmd::THR; if (c.val < THR_MIN || c.val > THR_MAX) return bad("thr: dB must be 6..24"); }
        else { c.t = Cmd::GAIN; if (c.val < GAIN_MIN || c.val > GAIN_MAX) return bad("gain: dB must be 0..31.5"); }
        return c;
    }
    if (w == "bw") {
        if (tok.size() == 2) {
            if (!rx_of(tok[0], true)) return bad("bw: rx must be 0..3 or all");
            tok.erase(tok.begin());
        }
        if (tok.size() != 1) return bad("bw: bw [<rx>|all] <Hz>");
        if (!parse_num(tok[0], c.val)) return bad("bw: value is not a number");
        if (c.val < BW_MIN || c.val > BW_MAX) return bad("bw: Hz must be 100e3..66.67e6");
        c.t = Cmd::BW; return c;
    }
    if (w == "xch") {
        if (tok.size() != 1) return bad("xch: xch <channel 0..15>");
        if (!parse_num(tok[0], c.val) || c.val != std::floor(c.val) || c.val < 0 || c.val > 15) return bad("xch: channel must be 0..15");
        c.t = Cmd::XCH; return c;
    }
    if (w == "mode") {
        if (tok.empty()) return bad("mode: mode coh|mon|df [<lo Hz> <bw Hz>]");
        const std::string m = tok[0];
        if (m == "coh") c.mode = COH; else if (m == "mon") c.mode = MON; else if (m == "df") c.mode = DF;
        else return bad("mode: coh, mon or df");
        if (tok.size() == 3) {
            if (c.mode != DF) return bad("mode: LO and BW only with df");
            if (!parse_num(tok[1], c.lo) || !parse_num(tok[2], c.val)) return bad("mode df: LO and BW must be numbers (Hz)");
            if (c.lo < FREQ_MIN || c.lo > FREQ_MAX) return bad("mode df: LO must be 10e6..6e9 Hz");
            if (c.val < BW_MIN || c.val > BW_MAX) return bad("mode df: BW must be 100e3..66.67e6 Hz");
        } else if (tok.size() != 1) return bad("mode: mode coh|mon|df [<lo Hz> <bw Hz>]");
        c.t = Cmd::MODE; return c;
    }
    if (w == "look") {
        if (tok.size() < 2) return bad("look: look <rx> off | <lo Hz>:<bw Hz>:<dwell ms>[,...]");
        if (!rx_of(tok[0], false)) return bad("look: rx must be 0..3");
        if (tok.size() == 2 && tok[1] == "off") { c.t = Cmd::LOOK; return c; }
        std::string all;                                   // looks separated by commas and/or spaces
        for (size_t i = 1; i < tok.size(); ++i) { all += tok[i]; all += ','; }
        std::string item;
        for (char ch : all) {
            if (ch != ',') { item += ch; continue; }
            if (item.empty()) continue;
            Look L; double ms = 0; const size_t a = item.find(':'), b = item.find(':', a == std::string::npos ? a : a + 1);
            if (a == std::string::npos || b == std::string::npos || item.find(':', b + 1) != std::string::npos ||
                !parse_num(item.substr(0, a), L.lo) || !parse_num(item.substr(a + 1, b - a - 1), L.bw) || !parse_num(item.substr(b + 1), ms))
                return bad("look: '" + item + "' is not <lo Hz>:<bw Hz>:<dwell ms>");
            if (L.lo < FREQ_MIN || L.lo > FREQ_MAX) return bad("look: LO must be 10e6..6e9 Hz ('" + item + "')");
            if (L.bw < BW_MIN || L.bw > BW_MAX) return bad("look: BW must be 100e3..66.67e6 Hz ('" + item + "')");
            if (ms < DWELL_MIN_MS || ms > DWELL_MAX_MS) return bad("look: dwell must be 1000..600000 ms ('" + item + "')");
            L.dwell_s = ms / 1e3; c.looks.push_back(L); item.clear();
            if (c.looks.size() > LOOKS_MAX) return bad("look: at most 64 looks per chain");
        }
        if (c.looks.empty()) return bad("look: no look given");
        c.t = Cmd::LOOK; return c;
    }
    if (w == "freq") {
        if (tok.size() == 2) { if (!rx_of(tok[0], true)) return bad("freq: rx must be 0..3 or all"); tok.erase(tok.begin()); }
        if (tok.size() != 1) return bad("freq: freq [<rx>|all] <Hz>");
        if (!parse_num(tok[0], c.val)) return bad("freq: value is not a number");
        if (c.val < FREQ_MIN || c.val > FREQ_MAX) return bad("freq: Hz must be 10e6..6e9");
        c.t = Cmd::FREQ; return c;
    }
    return bad("unknown command '" + w + "'");
}

// what the operating mode refuses ("" = allowed): DF keeps every chain on one LO and one BW; look lists are MON only
inline std::string mode_refuses(int mode, const Cmd& c) {
    if (mode == DF && (c.t == Cmd::FREQ || c.t == Cmd::BW) && c.rx >= 0)
        return std::string("ERR DF: every chain shares one LO and one BW: use '") + (c.t == Cmd::FREQ ? "freq" : "bw") +
               " all <Hz>' (or 'mode mon' for separate settings)";
    if (mode != MON && c.t == Cmd::LOOK && !c.looks.empty()) return "ERR look: MON mode only ('mode mon' first)";
    return "";
}

// the rate the DDC really runs at for a requested BW: 200 MHz / a whole divider >= 3 (as the host's set_rate). The link
// budget is summed over THESE rates (review 2026-10-28: a requested 57.2 MS/s runs at 66.67, divider 3)
inline double ddc_rate(double bw) { return 200e6 / std::max(3.0, std::round(200e6 / bw)); }

// MON link budget: the most a chain can stream = its peak look rate while it scans, else its current rate
inline double peak_rate(const std::vector<Look>& looks, double current) {
    if (looks.empty()) return current;
    double m = 0; for (const auto& L : looks) m = std::max(m, ddc_rate(L.bw));
    return m;
}

// deadline check shared by both control ports
inline std::string expired(long long until_ms, long long now_ms) {
    if (!until_ms || now_ms <= until_ms) return "";
    char e[120]; std::snprintf(e, sizeof e, "ERR expired: read %.1f s after the sender's deadline; ignored",
                               double(now_ms - until_ms) / 1000.0);
    return e;
}

} // namespace v5
