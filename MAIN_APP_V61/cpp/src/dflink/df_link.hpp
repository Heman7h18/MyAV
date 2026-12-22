// df_link.hpp - DF inside the main application (2026-11-25).
//
// The DF Freq Scheduler (MAIN_APP/DF, ports 5801-5803) runs inside mon_scheduler and uses the core's ONE radio through
// this link. User decisions: DF runs inside the MON core; monitoring STOPS completely while DF is active.
//
//   DF scheduler on_activity(true)  -> enter():   MonScheduler::pause_mon() (scan + stream threads parked, streams
//                                                  stopped), Radio::df_enter() (shared LO, DDC at 0 Hz)
//   tune(P1) / capture()            -> Radio::df_tune() / df_capture() under the core's radio lock
//   DF scheduler on_activity(false) -> release(): Radio::df_exit() (own LOs, monitoring rates and gains back),
//                                                  MonScheduler::resume_mon() (streams restarted, every lane retuned)
// tune / capture also enter DF mode by themselves if a radio task arrives before on_activity(true).
//
// AGC (2026-12-21): with an AGC on the core's AGC port, every capture's IQ goes to the AGC (scope DF, one input per lane), and
// each lane runs at the AGC's decision for it at this CF instead of the P1 gain. agc_service gives the four lanes ONE common
// decision by default (user 2026-12-21: DF works on one frequency, the gain is the same; the strongest antenna sets it):
// df_tune with that gain + the same RFFE words on every lane. (agc_service --df lane: each lane its own decision; then
// df_tune sets lane 0's gain and df_set_gain a lane whose gain differs.) A new decision for the CF in use is applied before the next capture (re-tune). The
// first tune of a CF asks the AGC for its lookup at once. Without an AGC or a decision: the P1 gain on every lane.
#pragma once
#include <array>
#include <map>
#include <mutex>
#include <string>

#include "df_radio.hpp"   // DF scheduler's radio interface (MAIN_APP/DF/src)
#include "scheduler.hpp"  // MonScheduler (core)
#include "agc_link.hpp"   // AGC link (core)

namespace mon {

class DfLink : public df::Radio {
public:
    // max_samp_rate_hz: 4 lanes in DF must fit the 1 GbE link (DF config max_samp_rate_hz)
    DfLink(mon::Radio& radio, MonScheduler& sched, double max_samp_rate_hz);

    std::string name() const override;
    bool supports(double cf_hz) const override;
    void tune(const df::P1& p1) override;
    df::Capture capture(uint8_t ant_mask, uint32_t n_samples) override;

    void set_active(bool on);   // from the DF scheduler's on_activity
    bool in_df() const;
    void set_agc(AgcLink* agc) { agc_ = agc; }   // before the DF scheduler starts

private:
    void enter_locked();
    void release_locked();
    void tune_locked(const df::P1& p1);

    mon::Radio& radio_;
    MonScheduler& sched_;
    double max_rate_;
    mutable std::mutex mu_;      // one DF radio operation at a time; release waits for an operation in flight
    bool in_df_ = false;
    bool tuned_ = false;         // tuned since the last enter (MON may have moved the LOs in between)
    bool have_p1_ = false;
    df::P1 last_p1_;
    double rate_ = 0;
    // AGC, per lane (antenna / RFFE chain)
    struct LaneAgc {
        double gain = 0;            // 2945 gain the lane runs at (P1's or the AGC's, as the radio took it)
        bool used = false;          // gain / RFFE words come from the AGC decision `d`
        AgcLink::Decision d;
        bool rffe_set = false;      // the RFFE words below are in effect
        uint8_t lna = 0, dca = 0;
    };
    AgcLink* agc_ = nullptr;
    std::array<LaneAgc, 4> lane_{};
    bool rffe_none_ = false;        // the radio has no RFFE control (V6Radio today)
    bool gain_none_ = false;        // the radio cannot set one lane's gain in DF: every lane at lane 0's gain
    bool lane_gains_ = false;       // a lane got its own gain in this DF visit: monitoring re-sends every lane's gain after it
    uint32_t agc_tag_ = 0;
    uint32_t agc_sent_tag_ = 0;    // the last capture's input: the next capture on the same CF waits for its answer (<= 20 ms)
    double agc_sent_cf_ = 0;
    std::map<uint32_t, std::array<uint32_t, 4>> agc_seen_;   // LO / 2 -> the decisions last logged there (change log)
    bool agc_newer_locked(int lane, const AgcLink::Decision& d) const;   // d differs from what the lane runs now
    void agc_wait_locked(double cf_hz, uint32_t tag) const;              // the four lanes' answers to input `tag` (<= 20 ms in all)
    void publish_agc_locked(const df::P1& p1);                           // the words the DF lanes run at -> status line df_agc (dashboard)
};

}  // namespace mon
