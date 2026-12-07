// Scan plan: every lane's band list and dwell (lane = one v6 FPGA channelizer, 0..3; docs/NAMING.md). Ported 1:1 from guru_mon_scan/scan_plan.py (same frequency list,
// same dwell times, same frame order). Each look now also carries the bandwidth and gain the scheduler sends to the USRP.
#pragma once
#include <string>
#include <vector>

namespace mon {

constexpr double SWITCH_MS = 10.0;     // retune + settle after every look (user: 10 ms)
constexpr double SETTLE_MS = 14.0;     // first samples of a look not used: 10 ms switch + retune transient + chunk boundary
constexpr double LOOK_BW_HZ = 1e6;     // basic minimal bandwidth (the old 1 GbE set: 4 lanes x 1 MS/s = 16 MB/s)
constexpr double LANE0_BW_HZ = 20e6;   // lane 0 (drone, the old CH1) at 20 MHz (user 2026-11-05: the drone module's own X310 rate, per its repo - DeviceProfile max_sample_rate_hz). No host decimation, module gets the full 20 MS/s. Old 1 GbE link budget: lane 0 20 + lane 1 2 + lane 3 1 + lane 2 1 = 24 MS/s x 4B = 96 MB/s - at the 1 GbE edge (the drone repo saw ~89 MB/s starve this X310's RFNoC control channel); reliable 20 MS/s needs 10GbE.
constexpr double CELL_BW_HZ = 500e3;   // lane 3 cellular (old name CH3; CH4 before 2026-11-26) is cut to 500 kHz on the host (low-pass + decimate by 2): one GSM channel (270.833 kbaud GMSK needs >= 0.27 MS/s complex) + guard, and the centre of an LTE carrier; user 2026-11-04 "bandwidth less, as the module needs"
constexpr double LANE1_BW_HZ = 200e3;  // lane 1 is cut to 200 kHz on the host (low-pass + decimate), as before
constexpr double LANE1_STREAM_HZ = 2e6; // lane 1's own radio stream: ADS-B needs >= 2 MS/s (user: ADS-B 2 MS/s ONLY, every other band stays 200 kS/s)
constexpr double ADSB_RATE_HZ = 2e6;   // IQ rate of the ADS-B look as delivered to the modules
constexpr double PIN_DWELL_MS = 600000.0;
constexpr int LANE_TERR = 1;           // lane 1 = terrestrial + air/maritime
constexpr int LANE_CELLULAR = 3;       // lane 3 (B/RX2) = Cellular DL / IMSI (old name CH3; user 2026-11-26: "chan3 = IMSI, CH4 has no modules")
constexpr int LANE_RADAR = 2;          // lane 2 (B/RX1) = Radar, no module (old name CH4); the DF LO master

struct Look {
    std::string name;
    double cf_hz;
    double dwell_ms;
    double bw_hz;      // bandwidth sent to the USRP = the stream rate of this look's lane
    double gain_db;    // RX gain sent to the USRP for this look
    double rate_hz;    // sample rate of the IQ delivered to the modules (lane 1: 200 kS/s, ADS-B 2 MS/s; lane 3 cellular: its module rate)
};

const char* lane_name(int lane);       // "Lane 0 Drone" ...
const char* lane_port(int lane);           // "A/RX1" ...
const char* lane_antenna(int lane);        // "RX1" / "RX2" (UHD antenna name)
const char* subdev_spec();             // "A:0 A:1 B:0 B:1" (lane k = UHD channel k)

// One frame of lane 0..3, in scan order. gain_db goes into every look of the lane.
std::vector<Look> frame_for(int lane, double gain_db);
// Distinct bands of a frame in order of first appearance (for the dashboard / band lock).
std::vector<Look> distinct_bands(const std::vector<Look>& frame);
// Per-band overrides from a CSV file (--bands): lines "lane,band name,gain_db[,bw_hz]" (lane 0..3), '#' = comment. The values are
// the user's; nothing is invented. Applies to every look of that band in frames[lane]. Returns "" or an error text
// (unknown lane / band, bad number) - the caller must refuse to start on an error.
std::string load_band_overrides(const std::string& path, std::vector<std::vector<Look>>& frames);
// Total frame time = sum(dwell + SWITCH_MS).
double frame_ms(const std::vector<Look>& frame);
// Lane 1 air & maritime bands (AIS, ADS-B).
bool is_air_band(const std::string& name);

}  // namespace mon
