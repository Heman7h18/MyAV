#include "df_link.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>

namespace mon {

namespace {
// MAIN_APP_V6: DF runs on the v6 channelizer. Channel 0 of a lane at bandwidth BW passes BW/4 and streams at
// BW/2, so a DF bandwidth bw_hz needs BW = 4 x bw_hz: the radio is asked for lane 0's stream rate 2 x bw_hz (the
// channelizer's lowest BW is 100 kS/s -> at least 50 kS/s).
constexpr double V6_MIN_RATE_HZ = 50e3;
constexpr double TWINRX_MIN_HZ = 10e6, TWINRX_MAX_HZ = 6e9;
}  // namespace

DfLink::DfLink(mon::Radio& radio, MonScheduler& sched, double max_samp_rate_hz)
    : radio_(radio), sched_(sched), max_rate_(max_samp_rate_hz) {
    if (!radio_.df_supported()) throw std::runtime_error("the radio has no DF mode");
}

std::string DfLink::name() const { return "MON core radio (DF mode on demand, monitoring paused during DF)"; }

bool DfLink::supports(double cf_hz) const { return cf_hz >= TWINRX_MIN_HZ && cf_hz <= TWINRX_MAX_HZ; }

bool DfLink::in_df() const {
    std::lock_guard<std::mutex> g(mu_);
    return in_df_;
}

void DfLink::enter_locked() {
    if (in_df_) return;
    sched_.pause_mon();                                   // parks every monitoring thread, stops the streams
    try {
        sched_.with_radio([](mon::Radio& r) { r.df_enter(); return 0; });
    } catch (...) {
        try { sched_.with_radio([](mon::Radio& r) { r.df_exit(); return 0; }); } catch (...) {}
        sched_.resume_mon();
        throw;
    }
    in_df_ = true;
    tuned_ = false;
}

void DfLink::release_locked() {
    if (!in_df_) return;
    in_df_ = false;
    try {
        sched_.with_radio([](mon::Radio& r) { r.df_exit(); return 0; });
    } catch (const std::exception& e) {
        std::printf("[df] leaving DF mode failed: %s - monitoring resumes, its retunes reset the lanes\n", e.what());
    }
    sched_.set_df_tuned(0.0, 0.0);
    sched_.resume_mon();
}

void DfLink::set_active(bool on) {
    std::lock_guard<std::mutex> g(mu_);
    if (on) enter_locked();
    else release_locked();
}

void DfLink::tune_locked(const df::P1& p1) {
    if (!supports(p1.cf_hz)) throw df::RadioError("CF outside the TwinRX range");
    if (p1.bw_hz <= 0) throw df::RadioError("bandwidth must be > 0");
    const double rate = std::max(V6_MIN_RATE_HZ, 2.0 * p1.bw_hz);           // channel 0 passes rate / 2 = bw_hz
    if (rate > max_rate_ * 1.000001)
        throw df::RadioError("BW " + std::to_string(p1.bw_hz / 1e6) + " MHz needs more than max_samp_rate_hz");
    try {
        sched_.with_radio([&](mon::Radio& r) { r.df_tune(p1.cf_hz, p1.gain_db, rate); return 0; });
    } catch (const std::exception& e) {
        throw df::RadioError(e.what());
    }
    rate_ = rate;
    tuned_ = true;
    sched_.set_df_tuned(p1.cf_hz, rate);
    last_p1_ = p1;
    have_p1_ = true;
}

void DfLink::tune(const df::P1& p1) {
    std::lock_guard<std::mutex> g(mu_);
    enter_locked();
    tune_locked(p1);
}

df::Capture DfLink::capture(uint8_t ant_mask, uint32_t n_samples) {
    std::lock_guard<std::mutex> g(mu_);
    if (ant_mask == 0 || (ant_mask >> 4)) throw df::RadioError("bad antenna mask");
    enter_locked();
    if (!tuned_) {   // the DF scheduler does not retune an unchanged CF; after a MON interval the LOs moved: tune again
        if (!have_p1_) throw df::RadioError("capture before tune");
        tune_locked(last_p1_);
    }
    mon::Radio::DfCapture dc;
    try {
        sched_.with_radio([&](mon::Radio& r) { r.df_capture(n_samples, &dc); return 0; });
    } catch (const std::exception& e) {
        tuned_ = false;   // state after a stream error is unknown: tune again before the next capture
        throw df::RadioError(e.what());
    }
    if (dc.lane.size() != 4) throw df::RadioError("DF capture did not return 4 lanes");
    df::Capture c;
    c.time_ns = uint64_t(std::llround(dc.t0_s * 1e9));
    c.samp_rate_hz = dc.rate_hz;
    c.ant_mask = ant_mask;
    c.n_samples = n_samples;
    c.iq.reserve(size_t(df::ant_count(ant_mask)) * n_samples);
    for (size_t lane = 0; lane < 4; ++lane) {
        if (!(ant_mask & (1u << lane))) continue;
        if (dc.lane[lane].size() != n_samples) throw df::RadioError("DF capture: wrong length on lane" + std::to_string(lane));
        c.iq.insert(c.iq.end(), dc.lane[lane].begin(), dc.lane[lane].end());
    }
    return c;
}

}  // namespace mon
