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
#pragma once
#include <mutex>
#include <string>

#include "df_radio.hpp"   // DF scheduler's radio interface (MAIN_APP/DF/src)
#include "scheduler.hpp"  // MonScheduler (core)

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
};

}  // namespace mon
