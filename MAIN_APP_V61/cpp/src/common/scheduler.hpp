// The Freq Scheduler: walks every lane's frame, sends CF + BW + gain to the radio per look, waits the 10 ms switch and
// the dwell, tags the returned IQ with the CF and gives it to the lane's module buffer. MAIN_APP_V6 (2026-12-02): no
// detector of its own any more; a look is ACTIVE when the v6 FPGA's activity detector sent samples of it.
#pragma once
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <map>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "dsp.hpp"
#include "feed_server.hpp"
#include "module_server.hpp"
#include "plan.hpp"
#include "protocol.hpp"
#include "radio.hpp"

namespace mon {

class AgcLink;   // agc_link.hpp: the AGC program on the core's AGC port (2026-12-21)

struct SchedConfig {
    double gain = 25.0;                  // RX gain of lanes 0, 2, 3 (plan default)
    double lane1_gain = 10.0;            // lane 1: low, strong close radios clip the ADC otherwise
    // lane 3 cellular's IQ rate to its module: the stream is low-passed and decimated to this on the host (default 500 kS/s, one GSM channel);
    // 0 = no decimation, the module gets the full lane 3 stream rate (user 2026-11-26: IMSI's LTE decode needs the whole cell)
    double cell_module_hz = CELL_BW_HZ;
    double lane1_module_hz = LANE1_BW_HZ;   // lane 1 IQ rate to its modules (0 = the full lane 1 rate, no host decimation)
    double dc_alpha = 0.001;             // DC removal corner (0 = off)
    int module_base_port = MODULE_BASE_PORT;
    int feed_port = FEED_PORT;
    std::string results_dir = "results";
    std::string bands_file;              // optional per-band gain / bw overrides (CSV, see plan.hpp)
    std::vector<std::pair<int, std::string>> pins;   // start with a lane locked on a band (lane 0..3, band name)
    std::vector<int> off;                                       // --off N: lanes (0..3) with NO monitoring radio stream (2026-12-01);
                                                                //   not scanned, ENABLE refused; DF still uses the input
    std::vector<int> disabled;                                  // --disable N: lanes (0..3) not scanned from the start (the UI's DISABLE / ENABLE switch them live)
    // --module-driven N (2026-12-01, user: "if the modules mention scheduling, follow that only for monitoring"): lane N follows its
    // module's own schedule. A module hold may name ANY frequency (10 MHz - 6 GHz), not only a plan band; the core tunes there and runs
    // no plan of its own on that lane while the module asks. After module_idle_s with no request the lane goes back to the
    // core's plan (a dead module never leaves a lane unwatched), and follows the module again at its next request.
    std::vector<int> module_driven;
    double module_idle_s = 10.0;
    // --entry-ms L:MS (2026-12-16, HemP "follow the B210 timing"): lane L's buffer entries are at most MS long (default 250 ms). Lane 1
    // terrestrial Search needs 32 ms per look: a 250 ms entry made every look wait for the whole entry (and moved 100 MB per look).
    std::vector<std::pair<int, double>> entry_ms;
    // scan only some bands of a lane (0..3, text): a look is kept when its name contains one of the texts given for its lane, e.g. (1, "GNSS")
    // = lane 1 scans only GNSS L1 / L2 / L5 (a test of one module). The plan itself is unchanged.
    std::vector<std::pair<int, std::string>> only;
    bool verbose = true;
};

class MonScheduler {
public:
    MonScheduler(Radio& radio, const SchedConfig& cfg);
    ~MonScheduler();
    bool start();                        // false: a port could not be opened
    void stop();
    bool running() const { return run_; }
    bool failed() const { return failed_; }     // the radio stream died (the watchdog should restart us)
    uint64_t overflows() const { return overflows_; }
    double oldest_tick_age(int* lane) const;     // liveness of the scan threads

    // DF (2026-11-25): monitoring stops completely while DF uses the radio (user's choice). pause_mon() parks the four scan
    // threads and the stream threads, then stops the streams; resume_mon() restarts them and retunes every lane.
    // Parked scan threads keep their liveness tick fresh, so the watchdog does not restart a paused core.
    void pause_mon();                    // throws if the threads do not park within 5 s
    void resume_mon();
    void resend_gains();                 // AGC (DF gave a lane its own gain): every lane sets its gain again at its next look (call while paused)
    bool mon_paused() const { return paused_; }
    // DfLink: the CF and rate DF tuned all 4 lanes to (one shared LO) - shown on the dashboard while DF has the radio
    void set_df_tuned(double cf_hz, double rate_hz) { df_cf_ = cf_hz; df_rate_ = rate_hz; }
    // DfLink (2026-12-22, AGC words in the MON dashboard): the AGC words the DF lanes run at, as one JSON object (the status
    // line's df_agc; "" = none yet). Kept after DF ends: the dashboard shows it as the last DF.
    void set_df_agc(const std::string& json) { std::lock_guard<std::mutex> g(df_agc_mu_); df_agc_ = json; }
    // run f(radio) under the one radio lock (the DF link's radio calls)
    template <class F> auto with_radio(F f) -> decltype(f(std::declval<Radio&>())) {
        std::lock_guard<std::mutex> g(radio_mu_);
        return f(radio_);
    }
    // AGC (2026-12-21): call before start(). Each look then sends its IQ to the AGC and runs at the AGC's decision for its
    // LO (the operator's GAIN override still wins); a gain or RFFE change on a band the lane stays on is settled like a retune.
    void set_agc(AgcLink* agc);

private:
    struct LookTag { uint64_t key = 0; double cf = 0; bool retuned = true; bool wide = false; bool close = false; };
    struct LaneState;
    struct GainStep;                                       // the gain (and RFFE words) a look runs at
    GainStep gain_wanted(LaneState& c, const Look& lk);
    bool gain_changes(const LaneState& c, const GainStep& s) const;
    void agc_prefetch();                                   // the AGC connected: ask for the lookup of every plan band
    AgcLink* agc_ = nullptr;

    void scan_lane(int lane);
    void measure(int lane, const Look& lk, int idx, int frame_no, bool retune);
    void recv_group(int g);
    void fatal(const char* where, const std::exception& e);
    void stat_loop();
    // t0_ns: radio time of x[0] (TIME_UNKNOWN: none); gap: the radio lost samples just before x[0] (the entry in progress is ended)
    void process_chunk(LaneState& c, const cf32* x, size_t n, int64_t t0_ns, bool gap);
    void sink(LaneState& c, const cf32* x, size_t n, int64_t t_ns);
    void flush_entry(LaneState& c);
    void set_lane_rate(LaneState& c, double rate, bool at_start);   // MAIN_APP_V61: start + live raw switch
    void close_if_pending(LaneState& c);             // recv thread: a pending look end with no chunk since (closed lane)
    uint64_t begin_look(LaneState& c, double cf, bool retuned, bool wide);
    void end_look(LaneState& c);                          // the look is over: no more samples into its entry before the radio is retuned
    void apply_gain(LaneState& c, const GainStep& s, const Look& lk);
    void handle_control(const std::string& line);
    std::vector<std::string> hello_lines() const;
    std::string pin_of(LaneState& c);
    void on_hold(int lane, const std::string& module, double cf_hz, uint32_t ms);
    void on_release(int lane, const std::string& module);
    std::string hold_of(LaneState& c);                    // band a module holds this lane on right now ("" = none)
    bool module_look(LaneState& c, Look* out, std::string* owner);   // module-driven lane: the look the module asks for now (false = none recent)
    static bool find_in(LaneState& c, const std::string& name, Look* out);   // a band of this lane by name
    void log(const char* fmt, ...) const;

    Radio& radio_;
    SchedConfig cfg_;
    std::vector<std::unique_ptr<LaneState>> lanes_;
    std::unique_ptr<FeedServer> feed_;
    std::atomic<bool> run_{false};
    std::atomic<bool> failed_{false};
    bool sleep_ms(double ms);                    // interruptible by stop(); exact total
    bool sleep_look_ms(double ms, const std::atomic<bool>* abort_flag = nullptr,     // a look's wait: interruptible by stop(), by pause_mon(),
                       const std::atomic<bool>* abort_flag2 = nullptr,
                       std::atomic<double>* tick = nullptr, const std::atomic<double>* rx = nullptr,             // the lane's DISABLE flag and a module's new frequency
                       int lane = -1);                                                                             // MAIN_APP_V6: radio_.alive(lane) also keeps the tick
    std::atomic<double> thr_db_{NAN};            // MAIN_APP_V6: FPGA detector threshold last accepted (THR)
    std::mutex ant_mu_;
    std::string antennas_;                       // MAIN_APP_V6: antenna selection last accepted (ANT)
    void park(LaneState* c);                          // a monitoring thread waits here while monitoring is paused
    bool take_force_retune(int lane);
    std::atomic<bool> paused_{false};
    std::atomic<double> df_cf_{0.0}, df_rate_{0.0};   // what DF tuned ALL 4 lanes to (status line, for the dashboard)
    std::mutex df_agc_mu_;
    std::string df_agc_;                              // set_df_agc (status line df_agc)
    std::mutex park_mu_;
    std::condition_variable park_cv_;
    int parked_ = 0;
    std::atomic<bool> force_retune_[NLANES];
    std::atomic<uint64_t> overflows_{0};
    std::atomic<uint64_t> key_{0};
    std::vector<std::thread> scan_;
    std::vector<std::thread> recv_;
    std::thread stat_;
    // Re-anchor (2026-12-01): after an overflow the radio time of the samples is unknown until the streams start again (the X310's later packet stamps
    // step at 2x, only the first one after a timed start is true). About 2 s after an overflow burst the core restarts its streams once
    // (pause, drain, start = a fresh exact anchor), never while DF has the radio, at most once per 10 s.
    std::thread reanchor_th_;
    std::mutex reanchor_mu_;                                   // pause_mon() (DF) waits while a re-anchor runs; a re-anchor never starts in a DF pause
    std::atomic<double> last_ovf_s_{0}, last_reanchor_s_{0};   // steady-clock seconds
    std::atomic<bool> reanchoring_{false};                     // paused_ because of a re-anchor, not DF (status "df_active" stays false)
    void reanchor_loop();
    void reanchor();
    void pause_locked();
    // ONE lock for every control command to the radio (tune, gain, bandwidth, sensor reads), all four lanes. Per-board locks (A: lanes 0/1,
    // B: lanes 2/3) were not enough: the two TwinRX boards share LOs, so a tune on one board also writes the other board's blocks; two scan threads
    // then mixed up control packets ("Expected packet index ... / DDC_1 sr_write() failed", 2026-11-05, with a clean link) and the core restarted.
    std::mutex radio_mu_;
    std::chrono::steady_clock::time_point t0_;
    FILE* logf_ = nullptr;
    std::mutex logmu_;
};

}  // namespace mon
