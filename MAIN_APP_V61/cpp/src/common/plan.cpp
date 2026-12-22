#include "plan.hpp"

#include <algorithm>
#include <cctype>
#include <cstring>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <sstream>

namespace mon {

namespace {
struct B { const char* name; double cf; double dwell; };

// ---- lane 0 Drone (A/RX1; old name CH1) ----
// 2026-12-01 (user: "remove the old drone completely, adopt only the new drone work"): the bands of the lane 0 drone module's own coordinated
// schedule (github subeep/cpp-wifi-lora-emitter-detector, src/coordinated_schedule.hpp default_schedule at 20 MS/s), as recorded from
// the running module on this X310 (38 centres in 100 s). While the module is asking, lane 0 follows IT (--module-driven) and this plan is
// not run; it is the fallback when the module is silent (and the bands the module's holds are checked against when lane 0 is not
// module-driven). The old Replay/DoS, DroneID-listen-2442 and FPV/433 MHz bands of the previous drone are gone.
// Wi-Fi centres are the channel + 1.5 MHz (WIFI_CHANNEL_CAPTURE_OFFSET_HZ, keeps the channel clear of the DC guard); DroneID 2401.0 /
// 5758.0 / 5778.0 and the "gap" centres are the drone's own (DroneID + gap fill to cover the whole band at 20 MS/s: +/-8.8 MHz usable).
// 2026-12-15 (HemP, drone final_v1 at 50 MS/s): the new detector's 11 wideband windows (coverage_windows + the sub-GHz LoRa centre of
// modules/drone/src/four_band_schedule.hpp), each visited with the lane at 50 MS/s raw. The module drives lane 0 (any frequency it asks for);
// this list is the MON dashboard table, the fallback plan after module_idle_s and the nearest-band gain lookup (air_gain.csv). Dwell here is
// the plan's 256 ms; the module's own dwells are 512 ms sub-GHz and 160 ms (+ 20 ms settle) per window. The old 38 per-channel centres
// (20 MS/s, Wi-Fi channel + 1.5 MHz, DroneID and gap centres) are gone.
// 2026-12-18 (HemP, drone FPV survey: 5.3-5.96 GHz + 1.2 GHz, modules/drone/src/drones/diy_visits.hpp, 50 ms visits): two survey windows
// added so the survey's holds get a gain of their own band (module_look takes gain / BW / rate from the nearest band here): without them
// every 1.2 GHz visit (1082.2-1357.8 MHz) took the 865.5 MHz sub-GHz gain. "FPV 1.2 GHz 1220.0" = the middle of the 9 windows at 50 MS/s
// (nearest band for all of them); "FPV 5.5 GHz 5527.0" = the middle of the 11 windows in the Wi-Fi DFS gap 5347.9-5706.1 MHz (5347.9 /
// 5383.7 stay nearest 5242.0, 5670.3 / 5706.1 nearest 5743.0, 5869.2-5941.8 nearest 5832.0). Gain = --gain (25 dB) until air_gain.csv
// has a measured row for them.
const B LANE0_DRONE[] = {
    {"Sub-GHz ISM 865.5", 865.5e6, 256.0},            // the module's sub-GHz (LoRa IN865) centre
    {"FPV 1.2 GHz 1220.0", 1220.0e6, 256.0},          // the module's 1.2 GHz FPV survey (analog video 1080-1360 MHz)
    {"2.4 GHz 2418.5", 2418.5e6, 256.0},
    {"2.4 GHz 2442.5", 2442.5e6, 256.0},
    {"2.4 GHz 2465.5", 2465.5e6, 256.0},
    {"5.1 GHz 5172.0", 5172.0e6, 256.0},
    {"5.1 GHz 5208.0", 5208.0e6, 256.0},
    {"5.1 GHz 5242.0", 5242.0e6, 256.0},
    {"FPV 5.5 GHz 5527.0", 5527.0e6, 256.0},          // the module's 5.3-5.7 GHz FPV survey (the Wi-Fi DFS gap)
    {"5.8 GHz 5743.0", 5743.0e6, 256.0},
    {"5.8 GHz 5775.0", 5775.0e6, 256.0},
    {"5.8 GHz 5806.0", 5806.0e6, 256.0},
    {"5.8 GHz 5832.0", 5832.0e6, 256.0},
};

// ---- lane 1 Terrestrial + Air/Maritime (A/RX2; old name CH2) ----
const B LANE1_TERR[] = {
    // 2026-11-03 (user): the frequencies are those of the terrestrial module's own band table (c-conversion repo), not the old
    // Python plan's; dwell: DMR 10 s, every other protocol 1 s.
    {"D-STAR 439.4125", 439.4125e6, 1000.0},
    {"TETRA 420.0", 420.0e6, 1000.0},
    {"DMR 446.118528", 446.118528e6, 10000.0},
    {"P25 450.09375", 450.09375e6, 1000.0},
    {"NXDN 451.09375", 451.09375e6, 1000.0},
    {"NXDN48 451.00625", 451.00625e6, 1000.0},
    {"X2-TDMA 452.0", 452.0e6, 1000.0},
    {"ProVoice 453.0", 453.0e6, 1000.0},
};
const B LANE1_AIR[] = {
    {"AIS 162.0", 162.0e6, 1000.0},
    {"ADS-B 1090", 1090.0e6, 1000.0},
};
// GNSS (user 2026-11-03, "3 frequencies"): L1, L2, L5 - the GNSS module's Sweep (jamming) detector needs the 2 MS/s view, like ADS-B.
// Dwell 1 s, like the terrestrial protocols (user 2026-11-05: "all should work like terrestrial"); was 400 ms.
const B LANE1_GNSS[] = {
    {"GNSS L1 1575.42", 1575.42e6, 1000.0},
    {"GNSS L2 1227.60", 1227.60e6, 1000.0},
    {"GNSS L5 1176.45", 1176.45e6, 1000.0},
};

// ---- lane 2 Radar (B/RX1; old name CH4, CH3 until 2026-11-26): 150 ms dwell + 10 ms switch = 160 ms per look ----
const B RADAR[] = {
    {"L 1200-1400", 1300e6, 150.0},
    {"S 2700-3100", 2900e6, 150.0},
    {"S 3000-3500", 3250e6, 150.0},
    {"C 5140-5900", 5520e6, 150.0},
    {"C 5400-5900", 5650e6, 150.0},
};

// ---- lane 3 Cellular downlink / IMSI (B/RX2; old name CH3, CH4 until 2026-11-26): 10 ms dwell + 10 ms switch = 20 ms per band ----
// 2026-12-01 (user: "dwell time for each band should be 40 seconds, currently 10 ms"): every cellular band is looked at for 40 s (was 10 ms), so the
// cellular module (its own dwell_seconds = 40) gets a continuous 40 s stream per band; the lane 3 frame is now 16 x 40 s.
const B CELL[] = {
    {"LTE 2463 875.3", 875300000.0, 40000.0},
    {"LTE 3576 937.6", 937600000.0, 40000.0},
    {"GSM 54 945.8", 945800000.0, 40000.0},
    {"GSM 55 946.0", 946000000.0, 40000.0},
    {"GSM 74 949.8", 949800000.0, 40000.0},
    {"GSM 78 950.6", 950600000.0, 40000.0},
    {"LTE 1301 1815.1", 1815100000.0, 40000.0},
    {"LTE 1424 1827.4", 1827400000.0, 40000.0},
    {"LTE 1451 1830.1", 1830100000.0, 40000.0},
    {"LTE 1582 1843.2", 1843200000.0, 40000.0},
    {"LTE 240 2134.0", 2134000000.0, 40000.0},
    {"LTE 340 2144.0", 2144000000.0, 40000.0},
    {"LTE 38750 2310.0", 2310000000.0, 40000.0},
    {"LTE 38948 2329.8", 2329800000.0, 40000.0},
    {"LTE 39125 2347.5", 2347500000.0, 40000.0},
    {"LTE 39275 2362.5", 2362500000.0, 40000.0},
};

// Indexed by the FPGA lane (2026-12-03, HemP: "naming should be according to my FPGA terms"): lane k = antenna input k = UHD
// channel k. Cellular has always been cabled on B/RX2 = lane 3 and the radar on B/RX1 = lane 2 (2026-11-26 only swapped the old
// CH3 / CH4 numbers); the old names: lane 0 = CH1, lane 1 = CH2, lane 2 = CH4, lane 3 = CH3.
const char* NAMES[4] = {"Lane 0 Drone", "Lane 1 Terrestrial", "Lane 2 Radar", "Lane 3 Cellular DL"};
const char* PORTS[4] = {"A/RX1", "A/RX2", "B/RX1", "B/RX2"};
const char* ANTS[4] = {"RX1", "RX2", "RX1", "RX2"};

template <size_t N>
void add(std::vector<Look>& v, const B (&a)[N], double gain, bool lane1 = false, double rate_out = LOOK_BW_HZ,
         double stream_hz = LOOK_BW_HZ) {
    for (const B& b : a) {
        const bool wide = std::strstr(b.name, "ADS-B") != nullptr || std::strstr(b.name, "GNSS") != nullptr;      // delivered at the full 2 MS/s
        v.push_back({b.name, b.cf, b.dwell, lane1 ? LANE1_STREAM_HZ : stream_hz, gain, lane1 ? (wide ? ADSB_RATE_HZ : LANE1_BW_HZ) : rate_out});
    }
}
}  // namespace

const char* lane_name(int lane) { return NAMES[lane]; }
const char* lane_port(int lane) { return PORTS[lane]; }
const char* lane_antenna(int lane) { return ANTS[lane]; }
const char* subdev_spec() { return "A:0 A:1 B:0 B:1"; }

std::vector<Look> frame_for(int lane, double gain) {
    std::vector<Look> v;
    switch (lane) {
        case 0:                              // the new drone module's own bands, lane 0 at 20 MHz (stream + module feed)
            add(v, LANE0_DRONE, gain, false, LANE0_BW_HZ, LANE0_BW_HZ);
            break;
        case 1:                              // 8 cycles of: 8 terrestrial protocols, AIS, ADS-B
            // user 2026-11-04 ("noise should show for all"): AIS and ADS-B are in EVERY cycle, not once per frame, so their spectra refresh
            // about every 19 s, like the terrestrial bands'.
            // user 2026-11-26: "in CH2 (lane 1) only make the schedule for terrestrial and air-maritime, don't search the GNSS bands, keep the
            // module": GNSS L1 / L2 / L5 (LANE1_GNSS, still defined above) are no longer in the frame. The GNSS module stays connected;
            // it gets no GNSS IQ and a GNSS hold is refused ("no band of this lane there").
            for (int i = 0; i < 8; i++) { add(v, LANE1_TERR, gain, true); add(v, LANE1_AIR, gain, true); }
            break;
        case LANE_RADAR: add(v, RADAR, gain); break;                     // lane 2 radar
        case LANE_CELLULAR: add(v, CELL, gain, false, CELL_BW_HZ); break;   // lane 3 cellular / IMSI
    }
    return v;
}

std::vector<Look> distinct_bands(const std::vector<Look>& frame) {
    std::vector<Look> out;
    for (const Look& l : frame) {
        bool seen = false;
        for (const Look& o : out) if (o.name == l.name) { seen = true; break; }
        if (!seen) out.push_back(l);
    }
    return out;
}

std::string load_band_overrides(const std::string& path, std::vector<std::vector<Look>>& frames) {
    std::ifstream in(path);
    if (!in) return "cannot open " + path;
    std::string line;
    int ln = 0;
    while (std::getline(in, line)) {
        ln++;
        size_t a = line.find_first_not_of(" \t\r");
        if (a == std::string::npos || line[a] == '#') continue;
        std::vector<std::string> f;
        std::stringstream ss(line.substr(a));
        std::string t;
        while (std::getline(ss, t, ',')) {
            size_t b = t.find_first_not_of(" \t\r"), e = t.find_last_not_of(" \t\r");
            f.push_back(b == std::string::npos ? "" : t.substr(b, e - b + 1));
        }
        std::string where = path + ":" + std::to_string(ln) + ": ";
        if (f.size() < 3 || f.size() > 4) return where + "expected lane,band name,gain_db[,bw_hz]";
        char* e = nullptr;
        long lane = std::strtol(f[0].c_str(), &e, 10);
        if (f[0].empty() || *e || lane < 0 || lane >= (long)frames.size()) return where + "lane must be 0.." + std::to_string(frames.size() - 1);
        double g = std::strtod(f[2].c_str(), &e);
        if (f[2].empty() || *e || !std::isfinite(g)) return where + "bad gain '" + f[2] + "'";
        double bw = 0;
        if (f.size() == 4) {
            bw = std::strtod(f[3].c_str(), &e);
            if (f[3].empty() || *e || !(bw > 0)) return where + "bad bandwidth '" + f[3] + "'";
        }
        bool found = false;
        for (Look& l : frames[lane])
            if (l.name == f[1]) { l.gain_db = g; if (bw > 0) l.bw_hz = bw; found = true; }
        if (!found) return where + "lane " + std::to_string(lane) + " has no band '" + f[1] + "'";
    }
    return "";
}

double frame_ms(const std::vector<Look>& frame) {
    double t = 0;
    for (const Look& l : frame) t += l.dwell_ms + SWITCH_MS;
    return t;
}

bool is_air_band(const std::string& name) {
    std::string n = name;
    std::transform(n.begin(), n.end(), n.begin(), [](unsigned char c) { return std::toupper(c); });
    return n.rfind("AIS", 0) == 0 || n.find("ADS-B") != std::string::npos;
}

}  // namespace mon
