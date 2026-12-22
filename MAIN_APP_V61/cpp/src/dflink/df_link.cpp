#include "df_link.hpp"

#include <algorithm>
#include <chrono>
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
    for (auto& L : lane_) L.rffe_set = false;   // AGC: monitoring may have set other RFFE words since the last DF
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
    if (lane_gains_) sched_.resend_gains();   // AGC: a lane had its own DF gain: each lane sets its monitoring gain again
    lane_gains_ = false;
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
    // AGC (2026-12-21): each lane's decision for this CF replaces the P1 gain on that lane. Order as the AGC guide (section 2):
    // tune (df_tune, lane 0's gain on all four), the RFFE words of each lane, then the 2945 gain of a lane that differs.
    std::array<AgcLink::Decision, 4> d;
    std::array<bool, 4> use{};
    std::array<double, 4> want{};
    const bool show = agc_ && agc_->show_only();   // AGC SHOW (2026-12-22): decisions shown only: P1 gain, no RFFE words
    for (int l = 0; l < 4; l++) {
        use[l] = agc_ && agc_->on() && agc_->decision(agcw::DF, uint8_t(l), p1.cf_hz, &d[l]);
        want[l] = use[l] && !show ? d[l].gain : p1.gain_db;
    }
    std::array<std::string, 4> rffe, gr;
    try {
        sched_.with_radio([&](mon::Radio& r) {
            r.df_tune(p1.cf_hz, want[0], rate);
            for (int l = 0; l < 4 && !rffe_none_ && !show; l++)
                if (use[l] && (rffe[l] = r.set_rffe(l, d[l].lna_bits, d[l].dca_code)).empty()) break;
            for (int l = 1; l < 4 && !gain_none_; l++)
                if (std::fabs(want[l] - want[0]) > 0.01 && (gr[l] = r.df_set_gain(l, want[l])).empty()) break;
            return 0;
        });
    } catch (const std::exception& e) {
        throw df::RadioError(e.what());
    }
    for (int l = 0; l < 4; l++) {
        LaneAgc& L = lane_[l];
        if (use[l] && !rffe_none_ && !show) {
            if (rffe[l].empty()) {
                rffe_none_ = true;
                for (auto& x : lane_) x.rffe_set = false;
                std::printf("[agc] DF: this radio has no RFFE control: LNA / DCA words not sent, only the 2945 gain is applied\n");
            } else {
                L.rffe_set = true;
                L.lna = d[l].lna_bits;
                L.dca = d[l].dca_code;
            }
        }
        L.gain = want[0];
        if (l > 0 && std::fabs(want[l] - want[0]) > 0.01 && !gain_none_) {
            if (gr[l].empty()) {
                gain_none_ = true;
                std::printf("[agc] DF: this radio cannot set one lane's gain in DF: every lane runs at lane 0's gain %.1f dB "
                            "(the AGC is told so)\n", want[0]);
            } else if (gr[l].compare(0, 2, "OK") == 0) {
                L.gain = want[l];
                lane_gains_ = true;
            } else {
                std::printf("[agc] DF lane %d gain %.1f dB refused by the radio (%s): it runs at %.1f dB\n", l, want[l], gr[l].c_str(), want[0]);
            }
        }
        L.used = use[l];
        L.d = d[l];
        if (use[l] && !show) agc_->note_applied();
    }
    std::array<uint32_t, 4> packed{};
    bool any = false;
    for (int l = 0; l < 4; l++)
        if (use[l]) {
            any = true;
            packed[l] = uint32_t(d[l].lna_bits) << 16 | uint32_t(d[l].dca_code) << 8 | uint32_t(std::lround(2 * d[l].gain) & 0xFF);
        }
    auto seen = agc_seen_.find(agcw::lo_half(p1.cf_hz));
    if (any && (seen == agc_seen_.end() || seen->second != packed)) {   // the change log: once per new set of decisions at this CF
        if (agc_seen_.size() > 4096) agc_seen_.clear();
        agc_seen_[agcw::lo_half(p1.cf_hz)] = packed;
        std::string s;
        for (int l = 0; l < 4; l++) {
            char b[160];
            if (use[l])
                std::snprintf(b, sizeof b, "\n[agc]   lane %d: %-10s 2945 gain %.1f dB (set %.1f), LNA %s, DCA %.1f dB%s  (seq %d, P %.1f dBm)", l,
                              d[l].action.c_str(), d[l].gain, lane_[l].gain, d[l].lna_word().c_str(), d[l].dca_db(),
                              show ? " [SHOW: calculated only, not applied]" : lane_[l].rffe_set ? "" : " [RFFE not set]", d[l].seq, d[l].p_dbm);
            else
                std::snprintf(b, sizeof b, "\n[agc]   lane %d: no AGC decision, P1 gain %.1f dB", l, lane_[l].gain);
            s += b;
        }
        std::printf("[agc] DF %.4f MHz (P1 gain %.1f dB):%s\n", p1.cf_hz / 1e6, p1.gain_db, s.c_str());
        std::fflush(stdout);
    }
    publish_agc_locked(p1);
    rate_ = rate;
    tuned_ = true;
    sched_.set_df_tuned(p1.cf_hz, rate);
    last_p1_ = p1;
    have_p1_ = true;
}

// 2026-12-22 (AGC words in the MON dashboard): the words each DF lane runs at -> the core's status line (df_agc). common = every
// lane with a decision has the same LNA / DCA words and 2945 gain (agc_service --df common, the default).
void DfLink::publish_agc_locked(const df::P1& p1) {
    if (!agc_) return;
    auto num = [](double v, const char* fmt) {
        if (!std::isfinite(v)) return std::string("null");
        char b[48];
        std::snprintf(b, sizeof b, fmt, v);
        return std::string(b);
    };
    const AgcLink::Decision* first = nullptr;
    bool common = true;
    for (const LaneAgc& L : lane_) {
        if (!L.used) continue;
        if (!first) first = &L.d;
        else if (L.d.lna_bits != first->lna_bits || L.d.dca_code != first->dca_code || std::fabs(L.d.gain - first->gain) > 0.01) common = false;
    }
    const double now = std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
    std::string j = "{\"cf\":" + num(p1.cf_hz, "%.1f") + ",\"p1_gain\":" + num(p1.gain_db, "%.1f") + ",\"time\":" + num(now, "%.3f") +
                    ",\"common\":" + (first && common ? "true" : "false") + ",\"lane_used\":" +
                    (first && common && first->lane_used >= 0 ? std::to_string(first->lane_used) : std::string("null")) +
                    ",\"rffe_none\":" + (rffe_none_ ? "true" : "false") + ",\"show_only\":" + (agc_->show_only() ? "true" : "false") + ",\"lanes\":[";
    for (int l = 0; l < 4; l++) {
        const LaneAgc& L = lane_[l];
        j += l ? ",{" : "{";
        j += "\"used\":" + std::string(L.used ? "true" : "false") + ",\"gain_set\":" + num(L.gain, "%.1f") + ",\"rffe_set\":" +
             (L.rffe_set ? "true" : "false") + ",\"rffe_none\":" + (rffe_none_ ? "true" : "false") + ",\"show_only\":" + (agc_->show_only() ? "true" : "false");
        if (L.used) j += "," + L.d.json_fields();
        j += "}";
    }
    sched_.set_df_agc(j + "]}");
}

bool DfLink::agc_newer_locked(int lane, const AgcLink::Decision& d) const {
    const LaneAgc& L = lane_[lane];
    return !L.used || d.seq != L.d.seq || std::fabs(d.gain - L.d.gain) > 0.01 ||
           (!rffe_none_ && (d.lna_bits != L.d.lna_bits || d.dca_code != L.d.dca_code));
}

void DfLink::agc_wait_locked(double cf_hz, uint32_t tag) const {
    const auto until = std::chrono::steady_clock::now() + std::chrono::milliseconds(20);
    for (int l = 0; l < 4; l++) {
        const auto left = std::chrono::duration_cast<std::chrono::milliseconds>(until - std::chrono::steady_clock::now()).count();
        if (!agc_->wait_decision(agcw::DF, uint8_t(l), cf_hz, tag, int(std::max<long long>(0, left)))) return;
    }
}

void DfLink::tune(const df::P1& p1) {
    std::lock_guard<std::mutex> g(mu_);
    enter_locked();
    // a CF the AGC has no decision for yet: ask for the four lanes' lookups and wait for them (<= 20 ms), so the first
    // capture already runs at them (the AGC guide, section 2: first visit = firstFrame, applied before the capture)
    if (agc_ && agc_->active() && !agc_->has_decision(agcw::DF, 0, p1.cf_hz)) {
        const std::array<double, 4> none = {NAN, NAN, NAN, NAN};
        const uint32_t tag = ++agc_tag_;
        agc_->send_df(p1.cf_hz, tag, {}, none, none);
        agc_wait_locked(p1.cf_hz, tag);
    }
    tune_locked(p1);
}

df::Capture DfLink::capture(uint8_t ant_mask, uint32_t n_samples) {
    std::lock_guard<std::mutex> g(mu_);
    if (ant_mask == 0 || (ant_mask >> 4)) throw df::RadioError("bad antenna mask");
    enter_locked();
    if (!tuned_) {   // the DF scheduler does not retune an unchanged CF; after a MON interval the LOs moved: tune again
        if (!have_p1_) throw df::RadioError("capture before tune");
        tune_locked(last_p1_);
    } else if (agc_ && agc_->on() && !agc_->show_only()) {   // AGC: a newer decision of any lane for the CF in use is applied before this capture
        if (agc_sent_tag_ && agcw::lo_half(agc_sent_cf_) == agcw::lo_half(last_p1_.cf_hz)) agc_wait_locked(last_p1_.cf_hz, agc_sent_tag_);
        bool newer = false;
        for (int l = 0; l < 4 && !newer; l++) {
            AgcLink::Decision d;
            newer = agc_->decision(agcw::DF, uint8_t(l), last_p1_.cf_hz, &d) && agc_newer_locked(l, d);
        }
        if (newer) tune_locked(last_p1_);
    }
    mon::Radio::DfCapture dc;
    try {
        sched_.with_radio([&](mon::Radio& r) { r.df_capture(n_samples, &dc); return 0; });
    } catch (const std::exception& e) {
        tuned_ = false;   // state after a stream error is unknown: tune again before the next capture
        throw df::RadioError(e.what());
    }
    if (dc.lane.size() != 4) throw df::RadioError("DF capture did not return 4 lanes");
    agc_sent_tag_ = 0;
    if (agc_ && agc_->active()) {   // AGC: this capture's IQ, one input per lane, with the gains each lane ran at
        std::array<double, 4> usrp, rffe;
        std::vector<std::vector<cf32>> iq(4);
        for (int l = 0; l < 4; l++) {
            const LaneAgc& L = lane_[l];
            usrp[l] = L.gain;
            rffe[l] = agc_->show_only() ? 0.0 : L.rffe_set ? 22.0 * __builtin_popcount(L.lna & 0xF) - 0.5 * L.dca : NAN;
            // the guide (3.3, 5): a level counts only with the gains it was taken at. A lane that ran neither at an AGC
            // decision nor with known RFFE words (a radio with RFFE control) sends no IQ: at most a lookup request.
            if ((L.used || L.rffe_set || rffe_none_) && !dc.lane[l].empty()) {
                const size_t n = std::min(dc.lane[l].size(), agcw::V61_MAX_IQ_WORDS);
                iq[l].assign(dc.lane[l].end() - long(n), dc.lane[l].end());
            }
        }
        agc_->send_df(last_p1_.cf_hz, ++agc_tag_, iq, usrp, rffe);
        agc_sent_tag_ = agc_tag_;
        agc_sent_cf_ = last_p1_.cf_hz;
    }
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
