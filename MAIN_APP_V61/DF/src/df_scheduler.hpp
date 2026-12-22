// df_scheduler.hpp - DF Freq Scheduler, cycles as the AoA module expects them
// (AOA/original/SCHEDULER_INTEGRATION.md, sections 1-8).
//
// Requests: a module sends a module request (CF, SRC, velocity) [module port]. It stays active for
// `request_cycles` cycles (0 = until the module disconnects). Requests for the same CF share one
// frequency slot: the AoA keys all of its state by frequency, so one CF may appear only once per cycle.
//
// One CYCLE (repeats while requests are active and an AoA is connected):
//   CycleStart -> AoA                         (guide rule 1: the AoA clears its IDs and frame counters)
//   SCAN PERIOD  frames 1, 2, 3; in each frame every frequency of the cycle once, in the same order
//                (guide rule 2: exactly 3 scan packets per frequency; rule 3: evenly spaced, at
//                least t_revisit_s apart when set)
//            2 scheduler -> radio:  P1 (CF, BW, gain, cycles=3, thr)       [Radio::tune]
//            3 radio -> scheduler:  IQ, 4 antennas                          [Radio::capture]
//            4 scheduler -> AoA:    P2 (frame k, + velocity)                [AoA port]
//            5 AoA -> scheduler:    P3 (CF, sources S1..Sn), after that frequency's frame 3
//   TRACK PERIOD (guide rule 4: after the scan period, each ID ONCE per cycle, promptly)
//            6 priority: per frequency the P3 order; then rank by rank over the frequencies
//              (S1 of every frequency first, then S2, ...), as the AoA's own stub scheduler does
//            7 scheduler -> radio:  P1 (tune to that frequency)             [Radio::tune]
//            8 radio -> scheduler:  IQ
//            9 scheduler -> AoA:    P4 with AZ, EL = null (+ velocity)      [AoA port]
//           10 AoA -> scheduler:    P4 with AZ, EL filled
//           11 scheduler -> module: P4 (no IQ), to every module that asked for that CF [module port]
//           12 scheduler -> sub:    P4 -> Dashboard UI                      [sub port]
//   The track period repeats `track_repeats` rounds (each ID once per round, rounds >= t_track_s apart): the user's
//   DF plan (scan once, then keep tracking the chosen sources). A new module request ends the tracking after the
//   current round item and starts a new scanning period; after track_repeats rounds a new scan starts as well.
//   then the next cycle starts fresh (guide rule 5: IDs are per cycle).
//
// A frequency's packets carry its slot's req_id (the first request for that CF in the cycle) and
// always the same cf_hz value (guide rule 6). One radio: cycles run one at a time.
//
// DF plan 2026-12-21 (priority setup, all off by default, on in config/df_scheduler.cfg):
//   priority_groups     step 6 puts the sources of DRONE bands (a request from SRC 4) first, then the OTHER group's (GNSS, IMSI)
//   track_weight_*      each source gets that many looks in a row per round: drone x5, other x2 -> S1 x5, S2 x5, S4 x2, repeat.
//                       A source with lost_after misses in a row stops its looks for that round (then lost_rescan applies).
//   gather_s            from idle, the first cycle waits this long, so a batch the gate releases together joins ONE cycle
//   status_port (5804)  JSON lines out, one per change and at least every second: phase, bands, sources, track plan with
//                       looks / misses / last AZ-EL, requests, seconds of DF (monitoring paused), for the DF console. It also takes two
//                       settings lines (df_gate sends them; the operator sets them in the DF console), answered with a "df_ack" line:
//                         weights D O       looks in a row per round: drone sources D, other sources O (1..100); the current track plan too
//                         order S,S,...     track order by request source (4 = drone, 1 = GNSS, 7 = IMSI ...), from the next track plan;
//                                           without it: drone bands first, then the other group (priority_groups)
//   A request the scheduler refuses (bad CF, untunable, bad velocity) now closes that connection, so the gate sees it at once.
//   Requests that arrive during the scan period join the next scanning period after the first track round (they waited
//   until the track period ended before).
#pragma once
#include "df_channel.hpp"
#include "df_config.hpp"
#include "df_packets.hpp"
#include "df_radio.hpp"

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

namespace df {

class Scheduler {
public:
    Scheduler(Config cfg, Radio& radio);
    ~Scheduler();
    Scheduler(const Scheduler&) = delete;
    Scheduler& operator=(const Scheduler&) = delete;

    // Bind the three ports and start the radio worker. Throws on failure.
    void start();
    // Event loop; returns after stop().
    void run();
    // Safe from any thread and from a signal handler.
    void stop();

    int module_port() const { return bound_[0]; }
    int aoa_port() const { return bound_[1]; }
    int sub_port() const { return bound_[2]; }
    int status_port() const { return bound_[3]; }   // -1 when off

    // Step 6, per frequency. Default: the order AoA gave in P3 (S1 first), duplicates removed.
    std::function<std::vector<uint16_t>(const P3&)> priority_rule;

    // Called from the event loop when DF starts / stops needing the radio: true while a cycle runs, or requests are
    // active and an AoA is connected (so cycles will run). The main application pauses monitoring on true and resumes
    // it on false. Not called from the radio worker.
    std::function<void(bool)> on_activity;

private:
    using Clock = std::chrono::steady_clock;
    enum class Role { Module, AoA, Sub, Status };
    struct Conn {
        int id = 0;
        int fd = -1;
        Role role = Role::Module;
        std::string peer;
        Framer in;
        std::deque<std::vector<uint8_t>> out;
        size_t out_off = 0;
        size_t out_bytes = 0;
        bool dead = false;
        std::string text_in;              // status port: settings lines not yet complete
    };
    // One module request.
    struct Request {
        uint32_t req_id = 0;
        double cf_hz = 0;
        uint8_t src = 0;
        float velocity = std::nanf("");   // target m/s from the module request; NaN = null
        int module_conn = 0;
        uint32_t cycles_done = 0;
        int failures = 0;                 // cycles in a row stopped by AoA loss or a radio error
        std::chrono::steady_clock::time_point since{};   // when it arrived (request_max_s)
        uint32_t answers = 0;             // track rounds in which it got an AZ/EL answer (request_track_answers)
    };
    // One frequency of the current cycle.
    struct Slot {
        enum class State { Scanning, WaitP3, GotP3, NoP3 };
        double cf_hz = 0;
        uint32_t lead = 0;                // req_id carried by this frequency's packets
        uint8_t src = 0;                  // from the lead request
        float velocity = std::nanf("");   // from the lead request
        bool drone = false;               // DF plan group: a request for this CF came from the drone module (SRC 4)
        std::vector<uint32_t> req_ids;    // every request for this CF in this cycle
        bool dead = false;                // all its requesters left: skipped
        State state = State::Scanning;
        std::optional<Clock::time_point> p3_deadline;
        std::vector<uint16_t> order;      // priority from P3
        double scan_level_db = std::nan("");   // strongest scan frame: 90th percentile 1 ms block power (signal check)
        double scan_snr_db = std::nan("");     // best channel SNR of the scan frames (channel filter)
    };
    struct TrackItem {
        size_t slot;
        uint16_t source;
        uint32_t misses = 0;              // AoA "not found" answers in a row (lost_after)
        bool answered = false;            // an AZ/EL answer in the current round
        bool dropped = false;             // lost and not rescanned (lost_rescan = 0): no longer tracked
        uint32_t weight = 1;              // looks in a row per round (track_weight_drone / track_weight_other)
        uint32_t looks = 0, answers = 0;  // in this cycle: looks sent to the AoA, AZ/EL answers (status only)
        float az = std::nanf(""), el = std::nanf("");   // last AZ/EL answer (status only)
    };
    enum class Phase { Scan, WaitP3, Track };
    struct Cycle {
        uint32_t no = 0;
        uint64_t token = 0;                // radio results for another token are dropped
        std::vector<Slot> slots;
        Phase phase = Phase::Scan;
        size_t step = 0;                   // scan step: frame = step / n + 1, slot = step % n
        Clock::time_point start;
        std::optional<Clock::time_point> wait_until;   // t_revisit pause before the next frame
        std::vector<TrackItem> track;
        size_t tidx = 0;
        uint32_t trep = 0;                 // looks done of track[tidx] in this round (its weight in a row)
        bool waiting_p4 = false;
        uint32_t p4_seq = 0;
        std::optional<Clock::time_point> p4_deadline;
        uint32_t round = 0;                            // track rounds completed in this cycle
        Clock::time_point round_start;
        std::optional<Clock::time_point> track_wait_until;   // t_track_s pause before the next round
        bool new_request = false;                      // a module request arrived: new scanning period after this item
    };
    struct RadioTask {
        uint64_t token = 0;
        bool tune = false;
        P1 p1;
        uint8_t ant_mask = 0;
        uint32_t n_samples = 0;
    };
    struct RadioResult {
        uint64_t token = 0;
        bool ok = false;
        std::string err;
        Capture cap;
    };

    // network
    void accept_on(int which);
    void read_conn(Conn& c);
    void write_conn(Conn& c);
    void send_to(Conn& c, std::vector<uint8_t> bytes);
    void close_conn(Conn& c, const std::string& why);
    void on_packet(Conn& c, Packet&& p);
    Conn* conn(int id);

    // requests and cycles
    void on_module_request(Conn& c, const ModuleRequest& m);
    void maybe_start_cycle();
    void scan_next();
    void on_radio_result(RadioResult&& r);
    void on_p3(const Header& h, const P3& p);
    void check_scan_done();
    void track_next();
    void advance_track();                  // after a look of track[tidx]: its next look in a row, or the next source
    void skip_track_item();                // track[tidx] cannot be looked at (its band ended): the next source
    bool waiting_can_join() const;         // a waiting request would join the next cycle (its CF is in, or there is room)
    void publish_status();                 // status_port: a line when something changed, at least every second
    void on_status_command(Conn& c, const std::string& line);   // status_port settings: weights D O | order S,S,...
    std::string status_json() const;
    void begin_round();
    void round_done();
    void on_p4_back(const Header& h, P4&& p);
    void end_cycle(const std::string& why, bool completed);
    void check_timeouts();
    int timeout_ms() const;
    void on_aoa_lost();
    void on_module_lost(int conn_id);
    Request* request(uint32_t req_id);
    void finish_request(uint32_t req_id, const std::string& why);
    void submit_capture(double cf_hz, uint16_t p1_cycles, uint32_t n_samples);
    void update_activity();
    bool activity_ = false;
    ChannelFilter chan_;   // stage 2: the requested radio's channel only
    uint32_t next_seq() { return ++seq_; }

    // radio worker
    void radio_loop();

    Config cfg_;
    Radio& radio_;
    int listen_fd_[4] = {-1, -1, -1, -1};
    int bound_[4] = {0, 0, 0, -1};
    std::optional<Clock::time_point> gather_until_;   // gather_s: the first cycle from idle starts at this time
    Clock::time_point active_since_{};                // when DF last became active (status: seconds of monitoring paused)
    Clock::time_point last_status_t_{};               // status_port: when the last line went out, and what it said
    std::string last_status_;
    std::vector<int> order_;                          // track order by request source (status port "order"); empty = groups
    int wake_pipe_[2] = {-1, -1};
    int radio_pipe_[2] = {-1, -1};
    std::atomic<bool> stop_{false};

    std::map<int, std::unique_ptr<Conn>> conns_;
    int next_conn_id_ = 0;
    int aoa_conn_ = 0;   // 0 = no AoA connected

    std::deque<Request> waiting_;     // not yet in a cycle (FIFO)
    std::vector<Request> active_;     // in the cycle rotation
    std::optional<Cycle> cycle_;
    uint32_t next_req_id_ = 0;
    uint32_t next_cycle_no_ = 0;
    uint64_t next_token_ = 0;
    uint32_t seq_ = 0;
    bool radio_busy_ = false;
    std::optional<double> tuned_cf_;  // CF the radio was last tuned to (no retune for the same CF)

    std::thread radio_thread_;
    std::mutex radio_mu_;
    std::condition_variable radio_cv_;
    std::optional<RadioTask> radio_task_;
    std::deque<RadioResult> radio_results_;
    bool radio_quit_ = false;
};

// Timestamped log line to stderr.
void log(const char* fmt, ...) __attribute__((format(printf, 1, 2)));

}  // namespace df
