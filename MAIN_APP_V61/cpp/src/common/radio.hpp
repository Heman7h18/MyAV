// MAIN_APP_V6: the product implementation is V6Radio (src/sched/v6_radio.cpp: v6 channelizer image through rx_channelize_v6).
// The radio as the scheduler sees it. Before MAIN_APP_V6 the product implementation was UhdRadio (src/sched/uhd_radio.cpp: X310 + 2 x TwinRX,
// stock FPGA image, UHD 3.15). Tests supply their own implementation; the scheduler never knows the difference.
// The lanes are split into independent STREAMS (groups): all lanes of a group share one sample rate and are read together.
// UhdRadio had group 0 = lanes 0, 2, 3 and group 1 = lane 1; V6Radio gives every lane its own group (each lane is its own stream).
//
// DF mode (2026-11-25, DF integrated into the main application): the same radio is switched to DF for the DF
// Freq Scheduler and back. The scheduler pauses monitoring and stops the streams first (MonScheduler::pause_mon),
// then df_enter(); df_exit() restores the monitoring setup, then the scheduler restarts the streams (resume_mon).
#pragma once
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

#include "dsp.hpp"

namespace mon {

constexpr int64_t TIME_UNKNOWN = INT64_MIN;     // no radio time for these samples

class Radio {
public:
    virtual ~Radio() {}
    virtual double rate(int lane) const = 0;                   // stream rate of lane lane
    // MAIN_APP_V61 (2026-12-14): true once when the lane's stream rate changed (v6.1 live channelizer <-> raw switch);
    // *r = the new rate. recv() delivers no sample of the new rate before this was read.
    virtual bool rate_changed(int lane, double* r) { (void)lane; (void)r; return false; }
    virtual int groups() const = 0;                          // number of independent streams
    virtual std::vector<int> group_lanes(int g) const = 0;
    virtual void start() = 0;                                // start streaming all groups
    virtual void stop() = 0;
    virtual void tune(int lane, double cf_hz) = 0;             // retune one lane (own LO); returns when accepted
    virtual double set_gain(int lane, double db) = 0;          // returns the gain actually in effect
    virtual void gain_range(int lane, double* lo, double* hi) = 0;
    virtual double set_bandwidth(int lane, double bw_hz) = 0;  // returns the bandwidth actually in effect (= the lane's stream rate)
    // fills up to n samples for each lane of group g (bufs[i] belongs to group_lanes(g)[i]); returns the count written (1..n;
    // V6Radio may return fewer than n: a gated lane's short burst), 0 on timeout, -1 on a fatal error.
    // *t0_ns: the radio's own time of the first returned sample in ns (UHD rx_metadata time_spec), TIME_UNKNOWN when the radio did not say.
    virtual long recv(int g, cf32* const* bufs, size_t n, bool* overflow, int64_t* t0_ns) = 0;
    virtual int lo_locked(int lane) = 0;                       // 1 locked, 0 not locked, -1 unknown
    // Streams are stopped: take whatever is still queued on them, so the next start() begins clean with a fresh time anchor (re-anchor after an overflow).
    virtual void drain_streams() {}

    // ---- DF mode (defaults: not supported) ----
    struct DfCapture {
        double t0_s = 0;                                     // radio time of the first sample (all 4 lanes)
        double rate_hz = 0;
        std::vector<std::vector<cf32>> lane;                   // 4 rows, one per lane, n samples each
    };
    virtual bool df_supported() const { return false; }
    // Monitoring streams are already stopped. Shared LO (board B exports), DDCs at 0 Hz, MON gains remembered.
    virtual void df_enter() { throw std::runtime_error("this radio has no DF mode"); }
    // Phase-correct timed tune of all 4 lanes to cf_hz at gain_db, sample rate rate_hz on all 4 lanes.
    virtual void df_tune(double cf_hz, double gain_db, double rate_hz) { (void)cf_hz; (void)gain_db; (void)rate_hz; throw std::runtime_error("no DF mode"); }
    // One coherent capture: n samples of all 4 lanes starting at the same radio time.
    virtual void df_capture(uint32_t n, DfCapture* out) { (void)n; (void)out; throw std::runtime_error("no DF mode"); }
    // Back to the monitoring setup (own LO per lane, MON rates, MON gains). The streams stay stopped.
    virtual void df_exit() { throw std::runtime_error("no DF mode"); }

    // ---- MAIN_APP_V6 (2026-12-02): the v6 channelizer radio. The defaults are the old behaviour. ----
    // false: recv() never gives a radio time (the core's re-anchor after an overflow is then useless and stays off)
    virtual bool has_time() const { return true; }
    // 2026-12-17: true = recv() returns in *t0_ns the radio time of ITS first sample, exact for every read (v6.1 indexed stream v2:
    // the X310 timekeeper via the host), so the scheduler takes it per read instead of anchoring once and counting samples (samples
    // dropped at a retune or a gap would make the count wrong). A gap is reported as *overflow on the read that starts after it.
    virtual bool time_per_read() const { return false; }
    // true while the lane's stream is healthy although it delivers nothing (the FPGA sends a lane only while its
    // detector has it open): the core's liveness tick and "no samples" log follow this instead of the sample flow
    virtual bool alive(int lane) { (void)lane; return false; }
    // samples dropped at the start of every retuned look (ms); < 0 = the core's SETTLE_MS
    virtual double settle_ms() const { return -1.0; }
    // FPGA detector threshold (dB over the floor, all lanes); returns the radio's reply ("" = not supported)
    virtual std::string set_threshold(double db) { (void)db; return ""; }
    // antenna switch: selection "1,2,3" / "all" / "none"; returns the radio's reply ("" = not supported)
    virtual std::string set_antennas(const std::string& sel) { (void)sel; return ""; }
    // live lane bandwidth (2026-12-15, HemP: "BW should change in real time, no restarts"): the lane's MON bandwidth from now on;
    // the radio flags rate_changed() so the scheduler re-announces the lane's rate to its modules; "" = not supported
    virtual std::string set_lane_bw(int lane, double bw_hz) { (void)lane; (void)bw_hz; return ""; }
    // AGC (2026-12-21): the RFFE words of the lane's RF front end, from the AGC's decision: lna_bits bit 3 = LNA1 ... bit 0 = LNA4
    // (1 = on), dca_code = DCA attenuation in 0.5 dB steps (0..63). They go FPGA -> RFFE lines. Returns the radio's reply,
    // "" = not supported (V6Radio today: the FPGA has no RFFE lines yet; the core then applies only the 2945 gain and tells
    // the AGC it does not know the RFFE gain). Called in monitoring (one lane) and in DF mode (all four lanes).
    virtual std::string set_rffe(int lane, uint8_t lna_bits, uint8_t dca_code) { (void)lane; (void)lna_bits; (void)dca_code; return ""; }
    // AGC (2026-12-21): in DF mode, after df_tune (which sets one gain on all four lanes), the 2945 gain of ONE lane (each DF
    // lane has its own AGC: SCHEDULER_INTEGRATION.md 3.4, the A6 packet's lane picks the RFFE chain). Returns the radio's
    // reply ("OK..." = in effect), "" = not supported (the lane then stays at the df_tune gain).
    virtual std::string df_set_gain(int lane, double db) { (void)lane; (void)db; return ""; }
    // look info (2026-12-03, HemP: per look the dBFS of the lane's open channels and the CF / BW settle times): text for the
    // core's look log line about the look that just ended on this lane ("" = not supported); *other_open = a channel other
    // than channel 0 (the one the core reads) was open in it; *ch0_open = the radio saw channel 0 samples in it
    virtual std::string look_info(int lane, bool retuned, bool* other_open, bool* ch0_open) {
        (void)lane; (void)retuned; *other_open = false; *ch0_open = false; return "";
    }
};

}  // namespace mon
