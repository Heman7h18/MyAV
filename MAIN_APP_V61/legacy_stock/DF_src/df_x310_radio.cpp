// df_x310_radio.cpp - USRP-2945 radio for DF.
//
// Everything here repeats what was verified on this unit for the guru DF work
// (guru/oot/engine/twinrx_engine.cpp, 2026-09-19..30), adapted from hopping to
// "tune, then capture N samples":
//   * subdev A:0 A:1 B:0 B:1, antennas RX1/RX2/RX1/RX2, DC offset correction on
//   * ONE shared LO, exported by board B: ch0/ch1 external, ch2 internal + export,
//     ch3 companion (the B->A LO cables are the ones that work)
//   * DDC pinned at 0 Hz once by an untimed tune, and NEVER given a command time
//     (a DDC's timed writes never retire and wedge the X310 after ~72 of them)
//   * tune = timed: gains at T, channel c's RF tune at T + c*0.4 ms, the same RF
//     tunes again at T + 3 ms (one pass leaves the LO in another phase state)
//   * lo_locked is read on ch2 only (the channel with the synthesiser) and only
//     after T + 7 ms (a read issued while a timed command waits is queued behind it)
//   * 5.00-5.14 GHz retune trap: UHD picks a high-side LO1 that never locks; fall
//     back to low-side LO1 = RF - 1.25 GHz on ch2 only (ch2 phase may then step 180°)
//   * a capture is one timed NUM_SAMPS_AND_DONE burst on all 4 channels in one
//     streamer: the first packet must carry exactly the commanded time and the burst
//     exactly the commanded length, else the capture is refused
//   * never a continuous stream, so nothing can overflow between captures
#include "df_x310_radio.hpp"

#include <uhd/types/stream_cmd.hpp>
#include <uhd/types/tune_request.hpp>
#include <uhd/usrp/multi_usrp.hpp>
#include <uhd/utils/thread.hpp>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <thread>

namespace df {

void log(const char* fmt, ...) __attribute__((format(printf, 1, 2)));

namespace {

constexpr size_t NCH = 4;
constexpr size_t LO_MASTER = 2;          // board B, first channel: owns and exports the LO
constexpr double STEP = 0.0004;          // stagger between channel tunes
constexpr double SECOND_PASS = 0.003;    // second tune pass
constexpr double TWINRX_IF1 = 1.25e9;    // first IF: LO1 = RF +/- 1.25 GHz
constexpr double MASTER_CLOCK = 200e6;   // X310 with TwinRX

using clk = std::chrono::steady_clock;

class X310Radio : public Radio {
public:
    explicit X310Radio(const X310Settings& s) : s_(s) {
        u_ = uhd::usrp::multi_usrp::make(uhd::device_addr_t(s.args + ",recv_buff_size=33554432"));
        u_->set_clock_source("internal", 0);
        u_->set_rx_subdev_spec(uhd::usrp::subdev_spec_t("A:0 A:1 B:0 B:1"), 0);
        for (int attempt = 1;; ++attempt) {
            try {
                u_->set_time_unknown_pps(uhd::time_spec_t(0.0));
                break;
            } catch (const std::exception& e) {
                log("X310: PPS time sync attempt %d failed: %s", attempt, e.what());
                if (attempt == 3) throw;
            }
        }
        for (size_t ch = 0; ch < NCH; ++ch) {
            u_->set_rx_antenna(ch % 2 == 0 ? "RX1" : "RX2", ch);
            u_->set_rx_dc_offset(true, ch);
        }
        for (size_t ch = 0; ch < NCH; ++ch) {
            try {
                u_->set_rx_lo_export_enabled(false, uhd::usrp::multi_usrp::ALL_LOS, ch);
            } catch (const std::exception& e) {
                log("X310: clearing LO export on ch%zu: %s", ch, e.what());
            }
        }
        const char* src[NCH] = {"external", "external", "internal", "companion"};
        for (size_t ch = 0; ch < NCH; ++ch)
            u_->set_rx_lo_source(src[ch], uhd::usrp::multi_usrp::ALL_LOS, ch);
        u_->set_rx_lo_export_enabled(true, uhd::usrp::multi_usrp::ALL_LOS, LO_MASTER);

        // (the 4-channel streamer is created by set_rate(), after the DDCs below are pinned)

        // Pin every DDC at 0 Hz with an untimed tune. From here on only the RF
        // frontend is ever tuned (dsp policy NONE), so the DDC never gets a command time.
        uhd::tune_request_t req(2.4e9);
        req.rf_freq = 2.4e9;
        req.rf_freq_policy = uhd::tune_request_t::POLICY_MANUAL;
        req.dsp_freq = 0.0;
        req.dsp_freq_policy = uhd::tune_request_t::POLICY_MANUAL;
        for (size_t ch = 0; ch < NCH; ++ch) {
            auto r = u_->set_rx_freq(req, ch);
            if (r.actual_dsp_freq != 0.0)
                throw RadioError("DDC not at 0 Hz on ch" + std::to_string(ch));
        }
        set_rate(s.max_samp_rate_hz);
        auto pp = u_->get_pp_string();
        log("X310 ready: %s", pp.substr(0, pp.find('\n')).c_str());
        log("X310: LO exported by ch2 (board B); ch0/ch1 external, ch3 companion; DDC pinned at 0 Hz");
    }

    std::string name() const override { return "X310/TwinRX (" + s_.args + ")"; }

    bool supports(double cf_hz) const override {
        return cf_hz >= kTwinRxMinHz && cf_hz <= kTwinRxMaxHz;
    }

    void tune(const P1& p1) override {
        if (!supports(p1.cf_hz)) throw RadioError("CF outside the TwinRX range");
        // Sample rate: the smallest 200 MHz / N that covers the bandwidth.
        if (p1.bw_hz <= 0) throw RadioError("bandwidth must be > 0");
        double want = MASTER_CLOCK / std::floor(MASTER_CLOCK / p1.bw_hz);
        if (want > s_.max_samp_rate_hz * 1.000001)
            throw RadioError("BW " + std::to_string(p1.bw_hz / 1e6) +
                             " MHz needs more than max_samp_rate_hz (4 channels on 1 GbE)");
        if (std::fabs(want - rate_) > 1e-3) set_rate(want);

        std::vector<double> gains(NCH);
        for (size_t ch = 0; ch < NCH; ++ch) {
            auto r = u_->get_rx_gain_range(ch);
            gains[ch] = std::max(r.start(), std::min(r.stop(), double(p1.gain_db)));
        }
        if (gains[0] != double(p1.gain_db))
            log("X310: gain %.1f dB clamped to %.1f dB", p1.gain_db, gains[0]);

        // timed, staggered, two-pass RF tune (phase-correct on this unit)
        const auto h0 = clk::now();
        const double T = u_->get_time_now().get_real_secs() + s_.cmd_lead_s;
        u_->set_command_time(uhd::time_spec_t(T));
        for (size_t ch = 0; ch < NCH; ++ch) u_->set_rx_gain(gains[ch], ch);
        uhd::tune_request_t req(p1.cf_hz);
        req.rf_freq = p1.cf_hz;
        req.rf_freq_policy = uhd::tune_request_t::POLICY_MANUAL;
        req.dsp_freq_policy = uhd::tune_request_t::POLICY_NONE;
        for (size_t ch = 0; ch < NCH; ++ch) {
            u_->set_command_time(uhd::time_spec_t(T + ch * STEP));
            u_->set_rx_freq(req, ch);
        }
        u_->set_command_time(uhd::time_spec_t(T + SECOND_PASS));
        for (size_t ch = 0; ch < NCH; ++ch) u_->set_rx_freq(req, ch);
        u_->clear_command_time();
        const double sent_after = std::chrono::duration<double>(clk::now() - h0).count();
        if (sent_after > s_.cmd_lead_s - 0.005)
            throw RadioError("tune commands took " + std::to_string(sent_after * 1e3) +
                             " ms to send; they may have reached the radio late");

        // wait (host clock, never a radio read) until the commands have run
        std::this_thread::sleep_until(h0 + std::chrono::duration<double>(s_.cmd_lead_s + s_.lock_check_s));
        bool locked = u_->get_rx_sensor("lo_locked", LO_MASTER).to_bool();
        if (!locked) {
            // 5.00-5.14 GHz retune trap: force low-side LO1 on the exporting channel only
            const double lo1 = p1.cf_hz - TWINRX_IF1;
            log("X310: LO not locked at %.6f MHz; low-side LO1 fallback %.6f MHz on ch2",
                p1.cf_hz / 1e6, lo1 / 1e6);
            u_->set_rx_lo_freq(lo1, "LO1", LO_MASTER);
            std::this_thread::sleep_for(std::chrono::milliseconds(20));
            locked = u_->get_rx_sensor("lo_locked", LO_MASTER).to_bool();
            if (!locked) throw RadioError("LO did not lock at " + std::to_string(p1.cf_hz / 1e6) + " MHz");
            log("X310: WARNING low-side LO1 in use at %.6f MHz: ch2 phase can step 180 deg on "
                "every re-lock; phase calibration must be redone at this CF", p1.cf_hz / 1e6);
        }
        cf_ = p1.cf_hz;
    }

    Capture capture(uint8_t ant_mask, uint32_t n_samples) override {
        if (cf_ <= 0) throw RadioError("capture before tune");
        if (ant_mask == 0 || (ant_mask >> NCH)) throw RadioError("bad antenna mask");
        if (!rt_set_) {
            uhd::set_thread_priority_safe();
            rt_set_ = true;
        }
        // all 4 channels are received (one streamer = one shared time stamp);
        // antennas not in the mask are dropped afterwards
        for (auto& b : buf_) b.resize(n_samples);
        const double t0 = u_->get_time_now().get_real_secs() + s_.capture_lead_s;
        uhd::stream_cmd_t sc(uhd::stream_cmd_t::STREAM_MODE_NUM_SAMPS_AND_DONE);
        sc.num_samps = n_samples;
        sc.stream_now = false;
        sc.time_spec = uhd::time_spec_t(t0);
        rx_->issue_stream_cmd(sc);

        uhd::rx_metadata_t md;
        size_t got = 0;
        double timeout = s_.capture_lead_s + 0.2;
        bool first = true;
        std::vector<void*> bp(NCH);
        while (got < n_samples) {
            for (size_t c = 0; c < NCH; ++c) bp[c] = buf_[c].data() + got;
            size_t n = rx_->recv(bp, std::min<size_t>(spp_, n_samples - got), md, timeout, true);
            timeout = 0.2;
            if (md.error_code != uhd::rx_metadata_t::ERROR_CODE_NONE) {
                drain();
                throw RadioError(std::string("stream error after ") + std::to_string(got) +
                                 " of " + std::to_string(n_samples) + " samples: " + md.strerror());
            }
            if (first && n) {
                first = false;
                const double off = (md.time_spec.get_real_secs() - t0) * rate_;
                if (std::fabs(off) > 0.01) {
                    drain();
                    throw RadioError("burst started " + std::to_string(off) +
                                     " samples away from the commanded time");
                }
            }
            got += n;
            if (md.end_of_burst && got < n_samples) {
                throw RadioError("burst ended early: " + std::to_string(got) + " of " +
                                 std::to_string(n_samples) + " samples");
            }
        }
        Capture c;
        c.time_ns = uint64_t(std::llround(t0 * 1e9));
        c.samp_rate_hz = rate_;
        c.ant_mask = ant_mask;
        c.n_samples = n_samples;
        c.iq.reserve(size_t(ant_count(ant_mask)) * n_samples);
        for (size_t ch = 0; ch < NCH; ++ch)
            if (ant_mask & (1u << ch)) c.iq.insert(c.iq.end(), buf_[ch].begin(), buf_[ch].end());
        return c;
    }

private:
    // UHD 3.15 (device3 update_rx_streamers): after each channel's rate change it asks every live streamer for ONE input
    // rate and throws "Multiple sampling rates upstream of RX Terminator" while a multi-channel streamer's channels differ
    // (seen on the X310 2026-11-26). So the 4-channel streamer is released before the rates change and created again after.
    void set_rate(double fs) {
        u_->clear_command_time();
        rx_.reset();
        u_->set_rx_rate(fs);
        rate_ = u_->get_rx_rate(0);
        for (size_t ch = 1; ch < NCH; ++ch)
            if (std::fabs(u_->get_rx_rate(ch) - rate_) > 1e-3)
                throw RadioError("channels run at different sample rates");
        uhd::stream_args_t sa("fc32", "sc16");
        sa.channels = {0, 1, 2, 3};
        rx_ = u_->get_rx_stream(sa);
        spp_ = rx_->get_max_num_samps();
        log("X310: sample rate %.6f MS/s on all 4 channels", rate_ / 1e6);
    }

    // after an error, take whatever is left of the burst so the next capture starts clean
    void drain() {
        uhd::rx_metadata_t md;
        std::vector<void*> bp(NCH);
        for (size_t c = 0; c < NCH; ++c) bp[c] = buf_[c].data();
        for (int i = 0; i < 1000; ++i) {
            rx_->recv(bp, std::min<size_t>(spp_, buf_[0].size()), md, 0.05, true);
            if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_TIMEOUT || md.end_of_burst) break;
        }
    }

    X310Settings s_;
    uhd::usrp::multi_usrp::sptr u_;
    uhd::rx_streamer::sptr rx_;
    size_t spp_ = 0;
    double rate_ = 0;
    double cf_ = 0;
    bool rt_set_ = false;
    std::vector<cf32> buf_[NCH];
};

}  // namespace

std::unique_ptr<Radio> make_x310_radio(const X310Settings& s) {
    return std::unique_ptr<Radio>(new X310Radio(s));
}

}  // namespace df
