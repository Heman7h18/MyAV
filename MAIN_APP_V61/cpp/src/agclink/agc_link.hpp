// agc_link.hpp - the AGC in the main application (2026-12-21), connected to the scheduler the way the AoA is.
//
// The core (mon_scheduler: the monitoring scheduler + the DF scheduler inside) listens on its AGC port (default 5806,
// 127.0.0.1); the AGC program (AGC/agc_service, the AGC team's agc_core inside) connects as a client. One AGC at a time.
// Wire format: AGC/include/agc_wire.hpp (the agreed v6.1 input packet and 6-byte output packets, in a small envelope).
//
//   monitoring  after each look the scan thread sends INPUT (MON, lane): one v6.1 A7 packet with the look's last raw IQ
//               (up to 347 words) + the gains that were in effect. The DECISION comes back asynchronously and is kept per
//               (lane, LO); the lane applies it at its next look on that LO (SCHEDULER_INTEGRATION.md section 2: pending[f]).
//   DF          after each DF capture DfLink sends four INPUTs (DF, lane 0..3), each one v6.1 A6 packet with that lane's IQ and
//               gains, and keeps one decision per lane, applied at the next tune / capture on that CF. agc_service answers the
//               four with one common decision by default (the strongest antenna sets it: one frequency, the same gain on the
//               four DF antennas); --df lane gives each lane its own.
//   lookups     when the AGC connects the core asks for every plan band at once (INPUT without IQ = lookup), so a band's
//               first look already runs at the lookup gain; a frequency outside the plan gets its lookup after its first look.
//
// Receiver rules (section 4a): the three packets LNA, DCA, GAIN must be valid, in that order, with one seq and one LO;
// a seq older than the last one taken (distance 32..63) is stale and dropped; a gap is counted. The LO check is the
// lookup itself: a decision is only used at the LO it names.
// Precedence on a lane: the operator's GAIN override > the AGC decision > the plan gain. AGC OFF (control line) = the
// core neither sends inputs nor applies decisions: plan gains as before the AGC.
#pragma once
#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cmath>
#include <cstdint>
#include <deque>
#include <functional>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "agc_wire.hpp"
#include "dsp.hpp"

namespace mon {

class AgcLink {
public:
    struct Decision {
        uint8_t lna_bits = 0;          // bit 3 = LNA1 ... bit 0 = LNA4, 1 = on
        uint8_t dca_code = 0;          // DCA attenuation, 0.5 dB steps
        double gain = 0;               // 2945 gain setting (dB)
        uint8_t seq = 0;
        uint32_t tag = 0;              // the input it answers (look key / capture number)
        std::string action;            // lookup / keep / rffe_only / extra_usrp / less_usrp (from the AGC's diagnostic)
        double p_dbm = NAN, dbfs = NAN;
        bool clipped = false;
        double rffe_gain_db() const;   // 22 dB x LNAs on - DCA
        std::string lna_word() const;  // "LNA1 LNA2 LNA3 LNA4", e.g. "1111"
        double dca_db() const { return 0.5 * dca_code; }
    };

    explicit AgcLink(int port);
    ~AgcLink();
    bool start();                      // false: the port could not be opened (logged; the core runs without AGC)
    void stop();
    int port() const { return port_; }
    bool connected() const { return connected_; }
    bool on() const { return on_; }
    bool active() const { return on_ && connected_; }   // inputs are sent
    void set_on(bool v);

    // inputs. iq: the raw IQ as the core got it (1.0 = full scale = int16 32768); the last 347 samples are sent.
    // usrp / rffe: the gains in effect during the capture (NaN = not known: the AGC assumes its own last command).
    void send_mon(int lane, double cf_hz, uint32_t tag, const std::vector<cf32>& iq, double usrp, double rffe);
    // DF: one INPUT per lane (lanes empty = ask the four lanes' lookups), usrp / rffe per lane
    void send_df(double cf_hz, uint32_t tag, const std::vector<std::vector<cf32>>& lanes, const std::array<double, 4>& usrp,
                 const std::array<double, 4>& rffe);
    // the newest decision for this LO (scope agcw::MON or agcw::DF, lane 0..3)
    bool decision(uint8_t scope, uint8_t lane, double cf_hz, Decision* out) const;
    bool has_decision(uint8_t scope, uint8_t lane, double cf_hz) const;
    // wait (at most timeout_ms) until the decision answering input `tag` for this LO is in: a look / capture that follows the
    // previous one on the same LO at once then runs at its answer, not one look later. false = not in time (the last decision stays).
    bool wait_decision(uint8_t scope, uint8_t lane, double cf_hz, uint32_t tag, int timeout_ms) const;
    void reset(uint8_t scope, uint8_t lane);   // forget the decisions here and tell the AGC to forget its state
    bool holds(uint8_t scope) const;           // the core keeps decisions of this scope
    void note_applied() { applied_++; }
    std::string status_fields() const;         // JSON fields (no braces) for the core's status line

    std::function<void()> on_connect;          // after the AGC's HELLO, from the link thread (the core asks for its lookups)

private:
    void run();
    void enqueue(std::vector<uint8_t> b);
    void on_frame(const agcw::Frame& f);
    void drop_client(const char* why);
    static uint64_t key(uint8_t scope, uint8_t lane, uint32_t lo_half) { return uint64_t(scope) << 40 | uint64_t(lane) << 32 | lo_half; }

    int port_;
    int lfd_ = -1, cfd_ = -1, wake_[2] = {-1, -1};
    std::thread th_;
    std::atomic<bool> run_{false}, connected_{false}, on_{true};
    mutable std::mutex mu_;                    // queue + decisions + counters below
    mutable std::condition_variable cv_;       // a decision came in
    std::deque<std::vector<uint8_t>> out_;
    size_t out_bytes_ = 0, out_off_ = 0;
    std::map<uint64_t, Decision> dec_;
    bool have_seq_ = false;
    uint8_t last_seq_ = 0;
    std::string peer_, hello_;
    std::atomic<uint64_t> inputs_{0}, decisions_{0}, rejected_{0}, stale_{0}, gaps_{0}, dropped_{0}, applied_{0}, lookups_asked_{0};
};

}  // namespace mon
