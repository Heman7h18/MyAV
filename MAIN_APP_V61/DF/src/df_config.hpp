// df_config.hpp - Freq Scheduler settings. File format: "key = value" lines, '#' comments.
#pragma once
#include "df_packets.hpp"
#include <algorithm>
#include <array>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>

namespace df {

struct Config {
    // Network. DF has its own ports so the MON core (5301-5304) is untouched.
    std::string bind_addr   = "127.0.0.1";
    int         module_port = 5801;   // modules: module request in, P4 (AZ/EL filled) out
    int         aoa_port    = 5802;   // AoA: P2 / P4 (null) out, P3 / P4 (filled) in
    int         sub_port    = 5803;   // sub: P4 (filled) out to the Dashboard UI and any listener
    int         status_port = -1;     // DF plan 2026-12-21: JSON status lines out (the DF console), 5804 in the cfg; -1 = off, 0 = any free port

    // Priority setup (DF plan 2026-12-21). Group of a band = drone when a request for it came from the drone module (SRC 4), else
    // "other" (GNSS, IMSI). Each track round: every source of a drone band track_weight_drone looks in a row, then every source of
    // an other band track_weight_other looks in a row (S1 x5, S2 x5, S4 x2, repeat). The defaults keep the old behaviour.
    bool     priority_groups    = false;   // drone bands' sources first, then the other group's (false: rank by rank over all bands)
    uint32_t track_weight_drone = 1;       // looks in a row per drone source per round (plan: 5)
    uint32_t track_weight_other = 1;       // looks in a row per other source per round (plan: 2)
    // A batch of requests released together (df_gate, automatic mode) arrives over several connections: from idle, the first cycle waits
    // this long so they all join it (one CycleStart, one scan period). 0 = start at once.
    double   gather_s           = 0.0;

    // P1 (sent to the radio part for every job). Values until the user sets them.
    double   bw_hz        = 5e6;
    float    gain_db      = 30.0f;
    uint16_t scan_cycles  = 3;       // scan frames per frequency per cycle: exactly 3 (AoA guide rule 2)
    float    threshold_db = 10.0f;   // unit still open (dB over noise floor or dBFS)
    uint8_t  ant_mask     = 0xF;     // antennas 1-4

    // Capture length per P2 (scanning) and per P4 (tracking), samples per antenna.
    uint32_t scan_samples  = 262144;
    uint32_t track_samples = 65536;

    // Cycles (AoA guide): scan period (3 frames over all frequencies) + track period (each ID once).
    uint32_t request_cycles = 10;    // cycles a module request stays active; 0 = until its module disconnects
    int      max_freqs      = 4;     // frequencies per cycle; more requests wait for a later cycle
    double   t_revisit_s    = 0.0;   // frames start at least this far apart; 0 = back-to-back (still even)
    // User's DF plan (2026-11-30): the scanning period runs once, then the TRACKING PERIOD REPEATS for the chosen sources;
    // a new module request starts a new scanning period.
    uint32_t track_repeats  = 1;     // track rounds (each ID once per round) after one scan period; then a new scan
                                     // (the AoA's sector widens with every repeat). 0 = until a new request / request end
    double   t_track_s      = 0.0;   // track rounds start at least this far apart; 0 = back-to-back
    double   request_max_s  = 0.0;   // a request ends after this long, at the end of a round (0 = no limit)
    uint32_t request_track_answers = 0;   // user 2026-11-30 "after 10 cycles it should go back to monitoring" = 10 track
                                          // answers: a request ends after this many track rounds WITH an AZ/EL answer
                                          // (misses do not count; a lost source scans again and the count goes on). 0 = off
    // User 2026-11-30: "if the source is not got it should scan again ... not detected in scanning it should go back to
    // monitoring or the next request".
    uint32_t lost_after       = 0;     // this many AoA "not found" (AZ/EL null) answers in a row for a tracked source = lost
                                       // -> the tracking ends and a new scanning period starts (0 = off)
    bool     end_on_no_source = false; // a scan period whose P3 has no source ends that frequency's request(s)
    bool     lost_rescan      = true;  // a lost source starts a new scanning period; false (user 2026-11-30: "don't rescan,
                                       // back to monitoring"): it is dropped, and a frequency with no source left ends its request
    // Signal check (2026-11-30): the AoA logic returns an angle even for a look with noise only (0 "not found" in 128
    // live answers). A track look whose strongest 1 ms blocks (90th percentile, all antennas) are this many dB below the
    // same frequency's scan frames has no signal: it is NOT sent to the AoA and counts as "not found" (0 = off).
    double   lost_drop_db     = 0.0;
    // Stage 2 of the user's DF plan (P1 carries a BW): only the requested radio's channel goes to the AoA.
    std::array<double, 16> channel_bw_hz{};   // per source (key channel_bw_<source name>, e.g. channel_bw_terrestrial
                                              // = 12500); 0 = the whole capture (no channel filter) for that source
    double   min_snr_db       = 0.0;   // with a channel filter: a scan whose best frame has less channel SNR ends the request
                                       // as "no source"; a track look with less = "not found" (0 = off)
    double   dc_exclude_hz    = 50.0;  // bins this close to DC are not part of the channel (the receiver's own LO leakage)
    double channel_bw(uint8_t src) const { return src < channel_bw_hz.size() ? channel_bw_hz[src] : 0.0; }

    // How long to wait for AoA.
    double p3_timeout_s = 10.0;
    double p4_timeout_s = 5.0;

    // A job interrupted by an AoA disconnect is retried this many times.
    int max_attempts = 3;

    // Drop a client whose unsent data grows beyond this (it stopped reading).
    size_t max_out_bytes = size_t(512) * 1024 * 1024;

    // Radio (X310). Used by the real df_scheduler; the test bench ignores them.
    std::string radio_args       = "addr=192.168.10.2";
    double      max_samp_rate_hz = 6.25e6;   // 4 lanes x sc16 on 1 GbE (the default; MAIN_APP_V6 sets 32e6 in its cfg)
    double      cmd_lead_s       = 0.05;
    double      lock_check_s     = 0.007;
    double      capture_lead_s   = 0.02;
};

inline Config load_config(const std::string& path) {
    Config c;
    std::ifstream in(path);
    if (!in) throw std::runtime_error("cannot open config " + path);
    std::string line;
    int ln = 0;
    while (std::getline(in, line)) {
        ++ln;
        if (auto h = line.find('#'); h != std::string::npos) line.erase(h);
        auto eq = line.find('=');
        auto trim = [](std::string s) {
            size_t a = s.find_first_not_of(" \t\r"), b = s.find_last_not_of(" \t\r");
            return a == std::string::npos ? std::string() : s.substr(a, b - a + 1);
        };
        if (trim(line).empty()) continue;
        if (eq == std::string::npos)
            throw std::runtime_error(path + ":" + std::to_string(ln) + ": expected key = value");
        std::string k = trim(line.substr(0, eq)), v = trim(line.substr(eq + 1));
        auto num = [&](void) -> double {
            size_t used = 0;
            double d = 0;
            try { d = std::stod(v, &used); } catch (...) { used = 0; }
            if (used != v.size() || !std::isfinite(d))
                throw std::runtime_error(path + ":" + std::to_string(ln) + ": bad number for " + k);
            return d;
        };
        if      (k == "bind_addr")     c.bind_addr = v;
        else if (k == "module_port")   c.module_port = int(num());
        else if (k == "aoa_port")      c.aoa_port = int(num());
        else if (k == "sub_port")      c.sub_port = int(num());
        else if (k == "status_port")   c.status_port = int(num());
        else if (k == "priority_groups")    c.priority_groups = num() != 0;
        else if (k == "track_weight_drone") c.track_weight_drone = uint32_t(num());
        else if (k == "track_weight_other") c.track_weight_other = uint32_t(num());
        else if (k == "gather_s")      c.gather_s = num();
        else if (k == "bw_hz")         c.bw_hz = num();
        else if (k == "gain_db")       c.gain_db = float(num());
        else if (k == "scan_cycles")   c.scan_cycles = uint16_t(num());
        else if (k == "threshold_db")  c.threshold_db = float(num());
        else if (k == "ant_mask")      c.ant_mask = uint8_t(std::stoul(v, nullptr, 0));
        else if (k == "scan_samples")  c.scan_samples = uint32_t(num());
        else if (k == "track_samples") c.track_samples = uint32_t(num());
        else if (k == "request_cycles") c.request_cycles = uint32_t(num());
        else if (k == "max_freqs")     c.max_freqs = int(num());
        else if (k == "t_revisit_s")   c.t_revisit_s = num();
        else if (k == "track_repeats") c.track_repeats = uint32_t(num());
        else if (k == "t_track_s")     c.t_track_s = num();
        else if (k == "request_max_s") c.request_max_s = num();
        else if (k == "request_track_answers") c.request_track_answers = uint32_t(num());
        else if (k == "lost_after")    c.lost_after = uint32_t(num());
        else if (k == "end_on_no_source") c.end_on_no_source = num() != 0;
        else if (k == "lost_rescan")   c.lost_rescan = num() != 0;
        else if (k == "lost_drop_db")  c.lost_drop_db = num();
        else if (k == "min_snr_db")    c.min_snr_db = num();
        else if (k == "dc_exclude_hz") c.dc_exclude_hz = num();
        else if (k.rfind("channel_bw_", 0) == 0) {
            const std::string name = k.substr(11);
            int id = -1;
            for (int s = 0; s < 16; ++s) {
                std::string a = src_name(uint8_t(s)), b = name;
                for (auto& ch : a) ch = char(std::tolower(ch));
                for (auto& ch : b) ch = char(std::tolower(ch));
                if (a == b) { id = s; break; }
            }
            if (id < 0) throw std::runtime_error(path + ":" + std::to_string(ln) + ": unknown source in " + k);
            c.channel_bw_hz[size_t(id)] = num();
        }
        else if (k == "track_rounds")
            throw std::runtime_error(path + ":" + std::to_string(ln) +
                                     ": track_rounds was replaced by track_repeats (track rounds after one scan period)");
        else if (k == "p3_timeout_s")  c.p3_timeout_s = num();
        else if (k == "p4_timeout_s")  c.p4_timeout_s = num();
        else if (k == "max_attempts")  c.max_attempts = int(num());
        else if (k == "max_out_bytes") c.max_out_bytes = size_t(num());
        else if (k == "radio_args")       c.radio_args = v;
        else if (k == "max_samp_rate_hz") c.max_samp_rate_hz = num();
        else if (k == "cmd_lead_s")       c.cmd_lead_s = num();
        else if (k == "lock_check_s")     c.lock_check_s = num();
        else if (k == "capture_lead_s")   c.capture_lead_s = num();
        else throw std::runtime_error(path + ":" + std::to_string(ln) + ": unknown key " + k);
    }
    if (c.scan_cycles != 3)
        throw std::runtime_error("scan_cycles must be 3 (the AoA needs exactly 3 scan frames per frequency)");
    if (c.max_freqs < 1) throw std::runtime_error("max_freqs must be >= 1");
    if (c.t_revisit_s < 0) throw std::runtime_error("t_revisit_s must be >= 0");
    if (c.t_track_s < 0) throw std::runtime_error("t_track_s must be >= 0");
    if (c.lost_drop_db < 0) throw std::runtime_error("lost_drop_db must be >= 0");
    for (double bw : c.channel_bw_hz)
        if (bw < 0 || bw >= c.bw_hz) throw std::runtime_error("channel_bw_* must be >= 0 and below bw_hz");
    const bool any_ch = std::any_of(c.channel_bw_hz.begin(), c.channel_bw_hz.end(), [](double b) { return b > 0; });
    auto p2 = [](uint32_t n) { return n >= 2 && (n & (n - 1)) == 0; };
    if (any_ch && (!p2(c.scan_samples) || !p2(c.track_samples)))
        throw std::runtime_error("with a channel filter, scan_samples and track_samples must be powers of two (e.g. 262144)");
    if (c.request_max_s < 0) throw std::runtime_error("request_max_s must be >= 0");
    if (c.track_repeats == 0 && c.request_cycles == 0 && c.request_max_s == 0)
        throw std::runtime_error("track_repeats = 0 with request_cycles = 0 needs request_max_s > 0 (else DF could keep the radio forever)");
    if (c.max_attempts < 1) throw std::runtime_error("max_attempts must be >= 1");
    if (c.track_weight_drone < 1 || c.track_weight_drone > 100 || c.track_weight_other < 1 || c.track_weight_other > 100)
        throw std::runtime_error("track_weight_drone / track_weight_other must be 1..100");
    if (c.gather_s < 0 || c.gather_s > 10) throw std::runtime_error("gather_s must be 0..10 s");
    if (c.status_port < -1 || c.status_port > 65535) throw std::runtime_error("status_port must be -1 (off), 0 (any) or a port");
    if (c.ant_mask == 0 || (c.ant_mask >> 4)) throw std::runtime_error("ant_mask must be 0x1..0xF");
    if (c.scan_samples == 0 || c.track_samples == 0) throw std::runtime_error("samples must be > 0");
    return c;
}

}  // namespace df
