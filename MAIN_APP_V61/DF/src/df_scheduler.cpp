// df_scheduler.cpp - see df_scheduler.hpp for the cycle flow (as the AoA module expects it).
#include "df_scheduler.hpp"

#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cstdlib>
#include <sstream>
#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <set>

namespace df {

void log(const char* fmt, ...) {
    timespec ts;
    clock_gettime(CLOCK_REALTIME, &ts);
    tm t;
    localtime_r(&ts.tv_sec, &t);
    char msg[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(msg, sizeof msg, fmt, ap);
    va_end(ap);
    std::fprintf(stderr, "%02d:%02d:%02d.%03ld [df] %s\n", t.tm_hour, t.tm_min, t.tm_sec,
                 ts.tv_nsec / 1000000, msg);
    std::fflush(stderr);
}

namespace {

void set_nonblock(int fd) { fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK); }

int listen_on(const std::string& addr, int port, int& bound) {
    int fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) throw std::runtime_error(std::string("socket: ") + strerror(errno));
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    sockaddr_in sa{};
    sa.sin_family = AF_INET;
    sa.sin_port = htons(uint16_t(port));
    if (inet_pton(AF_INET, addr.c_str(), &sa.sin_addr) != 1) {
        close(fd);
        throw std::runtime_error("bad bind_addr " + addr);
    }
    if (bind(fd, reinterpret_cast<sockaddr*>(&sa), sizeof sa) < 0 || listen(fd, 16) < 0) {
        std::string e = strerror(errno);
        close(fd);
        throw std::runtime_error("cannot listen on " + addr + ":" + std::to_string(port) + ": " + e);
    }
    socklen_t len = sizeof sa;
    getsockname(fd, reinterpret_cast<sockaddr*>(&sa), &len);
    bound = ntohs(sa.sin_port);
    set_nonblock(fd);
    return fd;
}

const char* role_name(int i) { return i == 0 ? "module" : i == 1 ? "AoA" : i == 2 ? "sub" : "status"; }

// status_port JSON: numbers (NaN / inf = null)
std::string jnum(double v, const char* fmt = "%.6g") {
    if (!std::isfinite(v)) return "null";
    char b[64];
    std::snprintf(b, sizeof b, fmt, v);
    return b;
}

std::string fmt_hz(double hz) {
    char b[64];
    std::snprintf(b, sizeof b, "%.6f MHz", hz / 1e6);
    return b;
}

std::string fmt_velocity(float v) {
    if (std::isnan(v)) return "null";
    char b[32];
    std::snprintf(b, sizeof b, "%.2f m/s", v);
    return b;
}

std::string fmt_angle(float v) {
    if (std::isnan(v)) return "null";
    char b[32];
    std::snprintf(b, sizeof b, "%.2f", v);
    return b;
}

}  // namespace

// ------------------------------------------------------------------ setup
Scheduler::Scheduler(Config cfg, Radio& radio) : cfg_(std::move(cfg)), radio_(radio) {
    priority_rule = [](const P3& p) {
        std::vector<uint16_t> out;
        std::set<uint16_t> seen;
        for (uint16_t s : p.source_no)
            if (seen.insert(s).second) out.push_back(s);
        return out;
    };
}

Scheduler::~Scheduler() {
    {
        std::lock_guard<std::mutex> lk(radio_mu_);
        radio_quit_ = true;
    }
    radio_cv_.notify_all();
    if (radio_thread_.joinable()) radio_thread_.join();
    for (auto& [id, c] : conns_) close(c->fd);
    for (int fd : listen_fd_) if (fd >= 0) close(fd);
    for (int fd : wake_pipe_) if (fd >= 0) close(fd);
    for (int fd : radio_pipe_) if (fd >= 0) close(fd);
}

void Scheduler::start() {
    if (pipe2(wake_pipe_, O_CLOEXEC | O_NONBLOCK) < 0 || pipe2(radio_pipe_, O_CLOEXEC | O_NONBLOCK) < 0)
        throw std::runtime_error("pipe failed");
    const int ports[4] = {cfg_.module_port, cfg_.aoa_port, cfg_.sub_port, cfg_.status_port};
    for (int i = 0; i < 4; ++i)
        if (i < 3 || cfg_.status_port >= 0) listen_fd_[i] = listen_on(cfg_.bind_addr, ports[i], bound_[i]);
    radio_thread_ = std::thread([this] { radio_loop(); });
    log("Freq Scheduler up: radio=%s  module port %d, AoA port %d, sub port %d, status port %s (%s)",
        radio_.name().c_str(), bound_[0], bound_[1], bound_[2],
        bound_[3] >= 0 ? std::to_string(bound_[3]).c_str() : "off", cfg_.bind_addr.c_str());
    log("priority setup: %s; looks in a row per source: drone %u, other %u; batch gather %.2f s",
        cfg_.priority_groups ? "drone bands first, then other (GNSS / IMSI)" : "rank by rank over all bands",
        cfg_.track_weight_drone, cfg_.track_weight_other, cfg_.gather_s);
    log("P1 defaults: BW %.3f MHz, gain %.1f dB, scan frames %u, threshold %.1f dB, antennas 0x%X",
        cfg_.bw_hz / 1e6, cfg_.gain_db, cfg_.scan_cycles, cfg_.threshold_db, cfg_.ant_mask);
    log("cycles: up to %d frequencies per cycle, t_revisit %.3f s, each request %s",
        cfg_.max_freqs, cfg_.t_revisit_s,
        cfg_.request_cycles ? (std::to_string(cfg_.request_cycles) + " cycle(s)").c_str() : "until its module leaves");
    if (cfg_.request_track_answers) log("a request ends after %u track answers (AZ/EL), then monitoring / the next request",
                                        cfg_.request_track_answers);
    log("tracking: %s after one scan period, rounds >= %.3f s apart; a new module request starts a new scanning "
        "period; request limit %s; lost after %s; a scan without sources %s",
        cfg_.track_repeats ? (std::to_string(cfg_.track_repeats) + " round(s)").c_str()
        : "rounds until a source is lost / a new request / the request ends", cfg_.t_track_s,
        cfg_.request_max_s > 0 ? (std::to_string(int(cfg_.request_max_s)) + " s").c_str() : "none",
        cfg_.lost_after ? (std::to_string(cfg_.lost_after) + " 'not found' in a row -> " +
                           (cfg_.lost_rescan ? "rescan" : "dropped, no rescan (back to monitoring)")).c_str() : "(off)",
        cfg_.end_on_no_source ? "ends the request" : "is scanned again");
    {
        std::string ch;
        for (size_t i = 0; i < cfg_.channel_bw_hz.size(); ++i)
            if (cfg_.channel_bw_hz[i] > 0)
                ch += (ch.empty() ? "" : ", ") + std::string(src_name(uint8_t(i))) + " " + std::to_string(int(cfg_.channel_bw_hz[i])) + " Hz";
        log("channel filter: %s; min channel SNR %s; DC +-%.0f Hz excluded", ch.empty() ? "off" : ch.c_str(),
            cfg_.min_snr_db > 0 ? (std::to_string(cfg_.min_snr_db).substr(0, 4) + " dB").c_str() : "off", cfg_.dc_exclude_hz);
    }
    log("signal check: %s; track look %u samples, scan frame %u samples",
        cfg_.lost_drop_db > 0 ? ("a track look " + std::to_string(cfg_.lost_drop_db).substr(0, 4) +
                                 " dB below the scan = no signal (not sent to the AoA, counts as not found)").c_str() : "off",
        cfg_.track_samples, cfg_.scan_samples);
}

void Scheduler::stop() {
    stop_.store(true);
    if (wake_pipe_[1] >= 0) {
        char b = 1;
        ssize_t r = write(wake_pipe_[1], &b, 1);
        (void)r;
    }
}

// ------------------------------------------------------------------ event loop
void Scheduler::run() {
    std::vector<pollfd> pfds;
    std::vector<int> ids;
    while (!stop_.load()) {
        pfds.clear();
        ids.clear();
        pfds.push_back({wake_pipe_[0], POLLIN, 0});
        pfds.push_back({radio_pipe_[0], POLLIN, 0});
        for (int fd : listen_fd_) pfds.push_back({fd, POLLIN, 0});
        for (auto& [id, c] : conns_) {
            short ev = POLLIN;
            if (!c->out.empty()) ev |= POLLOUT;
            pfds.push_back({c->fd, ev, 0});
            ids.push_back(id);
        }
        if (poll(pfds.data(), pfds.size(), timeout_ms()) < 0) {
            if (errno == EINTR) continue;
            log("poll failed: %s", strerror(errno));
            break;
        }
        char junk[256];
        if (pfds[0].revents) while (read(wake_pipe_[0], junk, sizeof junk) > 0) {}
        if (pfds[1].revents) {
            while (read(radio_pipe_[0], junk, sizeof junk) > 0) {}
            std::deque<RadioResult> results;
            {
                std::lock_guard<std::mutex> lk(radio_mu_);
                results.swap(radio_results_);
            }
            for (auto& r : results) on_radio_result(std::move(r));
        }
        for (int i = 0; i < 4; ++i)
            if (pfds[2 + i].revents & POLLIN) accept_on(i);   // an unused port has fd -1: poll ignores it
        for (size_t k = 0; k < ids.size(); ++k) {
            Conn* c = conn(ids[k]);
            short re = pfds[6 + k].revents;
            if (!c || c->dead || !re) continue;
            if (re & (POLLIN | POLLHUP | POLLERR)) read_conn(*c);
            if (!c->dead && (re & POLLOUT)) write_conn(*c);
        }
        // remove closed connections (their jobs were handled in close_conn)
        for (auto it = conns_.begin(); it != conns_.end();)
            it = it->second->dead ? conns_.erase(it) : std::next(it);
        check_timeouts();
        maybe_start_cycle();
        update_activity();
        publish_status();
    }
    if (activity_ && on_activity) on_activity(false);   // give the radio back on the way out
    log("Freq Scheduler stopping");
}

Scheduler::Conn* Scheduler::conn(int id) {
    auto it = conns_.find(id);
    return it == conns_.end() || it->second->dead ? nullptr : it->second.get();
}

void Scheduler::accept_on(int which) {
    for (;;) {
        sockaddr_in sa{};
        socklen_t len = sizeof sa;
        int fd = accept4(listen_fd_[which], reinterpret_cast<sockaddr*>(&sa), &len,
                         SOCK_NONBLOCK | SOCK_CLOEXEC);
        if (fd < 0) return;
        int one = 1;
        setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
        char ip[INET_ADDRSTRLEN] = "?";
        inet_ntop(AF_INET, &sa.sin_addr, ip, sizeof ip);
        auto c = std::make_unique<Conn>();
        c->id = ++next_conn_id_;
        c->fd = fd;
        c->role = Role(which);
        c->peer = std::string(ip) + ":" + std::to_string(ntohs(sa.sin_port));
        if (c->role == Role::AoA && aoa_conn_) {
            log("AoA connection from %s refused: an AoA is already connected", c->peer.c_str());
            close(fd);
            continue;
        }
        if (c->role == Role::AoA) aoa_conn_ = c->id;
        log("%s connected from %s (conn %d)", role_name(which), c->peer.c_str(), c->id);
        Conn& added = *c;
        conns_[c->id] = std::move(c);
        if (added.role == Role::Status) {                    // the current state at once, then changes
            std::string line = status_json() + "\n";
            send_to(added, std::vector<uint8_t>(line.begin(), line.end()));
        }
    }
}

void Scheduler::read_conn(Conn& c) {
    static thread_local std::vector<uint8_t> buf(1 << 20);
    for (;;) {
        ssize_t n = recv(c.fd, buf.data(), buf.size(), 0);
        if (n > 0) {
            if (c.role == Role::Sub) continue;                               // output only; ignore anything sent
            if (c.role == Role::Status) {                                    // settings lines (df_gate): weights / order
                c.text_in.append(reinterpret_cast<const char*>(buf.data()), size_t(n));
                size_t nl;
                while ((nl = c.text_in.find('\n')) != std::string::npos) {
                    const std::string line = c.text_in.substr(0, nl);
                    c.text_in.erase(0, nl + 1);
                    on_status_command(c, line);
                    if (c.dead) return;
                }
                if (c.text_in.size() > 4096) { close_conn(c, "status port: line too long"); return; }
                continue;
            }
            c.in.push(buf.data(), size_t(n));
            try {
                while (auto p = c.in.next()) {
                    on_packet(c, std::move(*p));
                    if (c.dead) return;
                }
            } catch (const PacketError& e) {
                close_conn(c, std::string("bad packet: ") + e.what());
                return;
            }
            continue;
        }
        if (n == 0) { close_conn(c, "closed by peer"); return; }
        if (errno == EAGAIN || errno == EWOULDBLOCK) return;
        if (errno == EINTR) continue;
        close_conn(c, strerror(errno));
        return;
    }
}

void Scheduler::write_conn(Conn& c) {
    while (!c.out.empty()) {
        auto& front = c.out.front();
        ssize_t n = send(c.fd, front.data() + c.out_off, front.size() - c.out_off, MSG_NOSIGNAL);
        if (n < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) return;
            if (errno == EINTR) continue;
            close_conn(c, strerror(errno));
            return;
        }
        c.out_off += size_t(n);
        c.out_bytes -= size_t(n);
        if (c.out_off == front.size()) {
            c.out.pop_front();
            c.out_off = 0;
        }
    }
}

void Scheduler::send_to(Conn& c, std::vector<uint8_t> bytes) {
    if (c.dead) return;
    if (c.out_bytes + bytes.size() > cfg_.max_out_bytes) {
        close_conn(c, "not reading its data (output backlog over max_out_bytes)");
        return;
    }
    c.out_bytes += bytes.size();
    c.out.push_back(std::move(bytes));
    write_conn(c);
}

void Scheduler::close_conn(Conn& c, const std::string& why) {
    if (c.dead) return;
    c.dead = true;
    close(c.fd);
    log("%s conn %d (%s) closed: %s", role_name(int(c.role)), c.id, c.peer.c_str(), why.c_str());
    if (c.role == Role::AoA && aoa_conn_ == c.id) {
        aoa_conn_ = 0;
        on_aoa_lost();
    } else if (c.role == Role::Module) {
        on_module_lost(c.id);
    }
}

void Scheduler::on_packet(Conn& c, Packet&& p) {
    if (c.role == Role::Module) {
        if (auto* m = std::get_if<ModuleRequest>(&p.body)) on_module_request(c, *m);
        else log("module conn %d sent %s; modules may only send a module request (ignored)",
                 c.id, type_name(p.hdr.type));
        return;
    }
    // AoA
    if (auto* m = std::get_if<P3>(&p.body)) on_p3(p.hdr, *m);
    else if (auto* m = std::get_if<P4>(&p.body)) on_p4_back(p.hdr, std::move(*m));
    else log("AoA sent %s; AoA may only send P3 or P4 (ignored)", type_name(p.hdr.type));
}

// ------------------------------------------------------------------ requests
// Step 1
// A refused request closes its connection (DF plan 2026-12-21): df_gate sends each request on its own connection and sees the close
// at once (before, it waited for a DF that never came). A module connected directly loses its other requests on that connection too.
void Scheduler::on_module_request(Conn& c, const ModuleRequest& m) {
    if (!std::isfinite(m.cf_hz) || m.cf_hz <= 0) {
        log("step 1: module request from conn %d rejected: bad CF %g", c.id, m.cf_hz);
        close_conn(c, "request refused (bad CF)");
        return;
    }
    if (!radio_.supports(m.cf_hz)) {
        log("step 1: module request from conn %d rejected: radio cannot tune to %s", c.id,
            fmt_hz(m.cf_hz).c_str());
        close_conn(c, "request refused (radio cannot tune there)");
        return;
    }
    if (std::isinf(m.velocity)) {   // a number or null (NaN); infinity is neither
        log("step 1: module request from conn %d rejected: bad velocity %g", c.id, m.velocity);
        close_conn(c, "request refused (bad velocity)");
        return;
    }
    Request r;
    r.req_id = ++next_req_id_;
    r.cf_hz = m.cf_hz;
    r.src = m.src;
    r.velocity = m.velocity;
    r.module_conn = c.id;
    r.since = Clock::now();
    waiting_.push_back(r);
    log("step 1: module request req_id=%u CF %s velocity %s from %s (conn %d); joins the next cycle "
        "(%zu waiting)", r.req_id, fmt_hz(r.cf_hz).c_str(), fmt_velocity(r.velocity).c_str(),
        src_name(r.src), c.id, waiting_.size());
    // User's plan: "a new module request starts a new scanning period". While tracking, the current item finishes
    // (never cut a capture: an aborted timed capture leaves the DF streams out of step) and the cycle ends.
    if (cycle_ && cycle_->phase == Phase::Track) {
        cycle_->new_request = true;
        if (cycle_->track_wait_until && !radio_busy_) {   // between rounds: nothing in flight, end now
            const uint32_t rounds = cycle_->round;
            end_cycle("track period done (" + std::to_string(rounds) + " round(s)): a new module request starts a new "
                      "scanning period", true);
        }
    }
}

void Scheduler::update_activity() {
    const bool a = cycle_.has_value() || (aoa_conn_ && (!active_.empty() || !waiting_.empty()));
    if (a == activity_) return;
    activity_ = a;
    if (a) active_since_ = Clock::now();
    log("DF %s", a ? "ACTIVE: needs the radio" : "idle: radio not needed");
    if (on_activity) on_activity(a);
}

Scheduler::Request* Scheduler::request(uint32_t req_id) {
    for (auto& r : active_)
        if (r.req_id == req_id) return &r;
    return nullptr;
}

void Scheduler::finish_request(uint32_t req_id, const std::string& why) {
    auto it = std::find_if(active_.begin(), active_.end(), [&](const Request& r) { return r.req_id == req_id; });
    if (it == active_.end()) return;
    log("req_id=%u finished: %s", req_id, why.c_str());
    active_.erase(it);
}

// Signal check: power (dB, all antennas) of the 90th percentile of 1 ms blocks. A DMR burst (30 ms in every 60 ms) or a
// continuous signal both give their signal level; a look with noise only gives the noise level.
static double strong_block_db(const Capture& c) {
    const unsigned n_ant = ant_count(c.ant_mask);
    const uint32_t n = c.n_samples;
    if (!n_ant || !n || c.iq.size() < size_t(n_ant) * n) return std::nan("");
    // 1 ms blocks; a short look still gets at least 8 blocks (a look shorter than one block must not switch the check off)
    const uint32_t blk = std::max<uint32_t>(16, std::min<uint32_t>(uint32_t(c.samp_rate_hz / 1000.0), n / 8));
    std::vector<double> p;
    for (uint32_t b0 = 0; b0 + blk <= n; b0 += blk) {
        double acc = 0;
        for (unsigned a = 0; a < n_ant; ++a)
            for (uint32_t k = b0; k < b0 + blk; ++k) acc += double(std::norm(c.iq[size_t(a) * n + k]));
        p.push_back(acc / double(blk * n_ant));
    }
    if (p.empty()) return std::nan("");
    const size_t i = std::min(p.size() - 1, size_t(0.9 * double(p.size())));
    std::nth_element(p.begin(), p.begin() + long(i), p.end());
    return 10.0 * std::log10(std::max(p[i], 1e-30));
}

// ------------------------------------------------------------------ cycles
void Scheduler::maybe_start_cycle() {
    if (cycle_ || radio_busy_ || !aoa_conn_) return;   // one radio; cycles wait for an AoA
    // gather_s (DF plan 2026-12-21): from idle, wait a moment so a batch the gate released together joins this one cycle
    if (cfg_.gather_s > 0 && active_.empty() && !waiting_.empty()) {
        const auto now = Clock::now();
        if (!gather_until_) {
            gather_until_ = now + std::chrono::microseconds(long(cfg_.gather_s * 1e6));
            log("step 1: first request from idle: gathering requests for %.2f s (a batch joins one cycle)", cfg_.gather_s);
            return;
        }
        if (now < *gather_until_) return;
    }
    gather_until_.reset();
    // Waiting requests join: a CF already in the rotation always joins (same slot); a new CF only
    // while there is room for it (max_freqs).
    auto has_cf = [&](double cf) {
        return std::any_of(active_.begin(), active_.end(), [&](const Request& r) { return r.cf_hz == cf; });
    };
    auto n_freqs = [&] {
        std::vector<double> cfs;
        for (auto& r : active_)
            if (std::find(cfs.begin(), cfs.end(), r.cf_hz) == cfs.end()) cfs.push_back(r.cf_hz);
        return cfs.size();
    };
    for (auto it = waiting_.begin(); it != waiting_.end();) {
        if (has_cf(it->cf_hz) || n_freqs() < size_t(cfg_.max_freqs)) {
            active_.push_back(*it);
            it = waiting_.erase(it);
        } else {
            ++it;
        }
    }
    if (active_.empty()) return;

    Cycle cy;
    cy.no = ++next_cycle_no_;
    cy.token = ++next_token_;
    cy.start = Clock::now();
    for (auto& r : active_) {
        auto s = std::find_if(cy.slots.begin(), cy.slots.end(), [&](const Slot& x) { return x.cf_hz == r.cf_hz; });
        if (s == cy.slots.end()) {
            Slot n;
            n.cf_hz = r.cf_hz;
            n.lead = r.req_id;
            n.src = r.src;
            n.velocity = r.velocity;
            cy.slots.push_back(n);
            s = cy.slots.end() - 1;
        }
        s->req_ids.push_back(r.req_id);
        if (r.src == SRC_DRONE) s->drone = true;   // a drone band: a request for it came from the drone module
    }
    CycleStart cs;
    cs.cycle_no = cy.no;
    std::string list;
    for (auto& s : cy.slots) {
        cs.cf_hz.push_back(s.cf_hz);
        list += (list.empty() ? "" : ", ") + fmt_hz(s.cf_hz) + " (req_id";
        for (uint32_t id : s.req_ids) list += " " + std::to_string(id);
        list += ")";
    }
    cycle_ = std::move(cy);
    log("cycle %u start: %zu frequenc%s: %s", cycle_->no, cycle_->slots.size(),
        cycle_->slots.size() == 1 ? "y" : "ies", list.c_str());
    if (Conn* aoa = conn(aoa_conn_)) send_to(*aoa, encode(cs, {0, next_seq(), 0}));
    if (!cycle_) return;   // AoA dropped while sending
    scan_next();
}

void Scheduler::submit_capture(double cf_hz, uint16_t p1_cycles, uint32_t n_samples) {
    RadioTask t;
    t.token = cycle_->token;
    t.ant_mask = cfg_.ant_mask;
    t.n_samples = n_samples;
    t.tune = !tuned_cf_ || *tuned_cf_ != cf_hz;   // the radio stays on the last CF
    t.p1.cf_hz = cf_hz;
    t.p1.bw_hz = cfg_.bw_hz;
    t.p1.gain_db = cfg_.gain_db;
    t.p1.cycles = p1_cycles;
    t.p1.threshold_db = cfg_.threshold_db;
    tuned_cf_ = cf_hz;
    radio_busy_ = true;
    {
        std::lock_guard<std::mutex> lk(radio_mu_);
        radio_task_ = std::move(t);
    }
    radio_cv_.notify_one();
}

// Steps 2/3: the next scan step (frame k, frequency i), or the end of the scan period.
void Scheduler::scan_next() {
    Cycle& cy = *cycle_;
    const size_t n = cy.slots.size();
    while (cy.step < 3 * n && cy.slots[cy.step % n].dead) ++cy.step;
    if (cy.step >= 3 * n) {
        cy.phase = Phase::WaitP3;
        log("cycle %u: scan period done (3 frames), waiting for P3", cy.no);
        check_scan_done();
        return;
    }
    const unsigned frame = unsigned(cy.step / n) + 1;
    // Guide rule 3: frames evenly spaced, at least t_revisit_s apart (frame k starts at (k-1) T).
    if (cfg_.t_revisit_s > 0 && frame > 1 && !cy.wait_until) {
        auto at = cy.start + std::chrono::microseconds(long(cfg_.t_revisit_s * (frame - 1) * 1e6));
        bool first_of_frame = true;
        for (size_t i = (frame - 1) * n; i < cy.step; ++i)
            if (!cy.slots[i % n].dead) first_of_frame = false;
        if (first_of_frame && Clock::now() < at) {
            cy.wait_until = at;
            return;   // check_timeouts() calls scan_next() at that time
        }
    }
    cy.wait_until.reset();
    const Slot& s = cy.slots[cy.step % n];
    log("step 2: cycle %u frame %u/3 req_id=%u: P1 -> radio  CF %s BW %.3f MHz gain %.1f cycles 3 "
        "threshold %.1f", cy.no, frame, s.lead, fmt_hz(s.cf_hz).c_str(), cfg_.bw_hz / 1e6, cfg_.gain_db,
        cfg_.threshold_db);
    submit_capture(s.cf_hz, uint16_t(cfg_.scan_cycles), cfg_.scan_samples);
}

// Steps 3/4 and 8/9
void Scheduler::on_radio_result(RadioResult&& r) {
    radio_busy_ = false;
    if (!cycle_ || r.token != cycle_->token) {
        log("radio result for a cycle that was stopped: dropped");
        return;
    }
    Cycle& cy = *cycle_;
    if (!r.ok) {
        tuned_cf_.reset();   // radio state unknown after an error
        end_cycle("radio error: " + r.err, false);
        return;
    }
    Conn* aoa = conn(aoa_conn_);
    if (!aoa) return;   // AoA vanished; on_aoa_lost() already stopped the cycle
    const Capture& cap = r.cap;
    const uint8_t n_ant = uint8_t(ant_count(cap.ant_mask));
    const uint64_t token = cy.token;

    if (cy.phase == Phase::Scan) {
        const size_t n = cy.slots.size();
        const unsigned frame = unsigned(cy.step / n) + 1;
        Slot& s = cy.slots[cy.step % n];
        if (s.dead) {   // its requesters left while the capture ran
            ++cy.step;
            scan_next();
            return;
        }
        if (const double bw = cfg_.channel_bw(s.src); bw > 0) {   // stage 2: only the requested channel goes to the AoA
            const ChannelStats st = chan_.run(r.cap.iq, n_ant, cap.n_samples, cap.samp_rate_hz, bw, cfg_.dc_exclude_hz);
            if (st.ok && !(st.snr_db <= s.scan_snr_db)) s.scan_snr_db = st.snr_db;
            log("step 3: cycle %u frame %u/3 req_id=%u channel %s +-%.2f kHz: SNR %.1f dB, signal at %+.0f Hz; strongest in the "
                "%.1f MHz capture: %+.1f kHz (%.1f dB over noise)%s", cy.no, frame, s.lead, fmt_hz(s.cf_hz).c_str(), bw / 2e3,
                st.snr_db, st.peak_off_hz, cap.samp_rate_hz / 1e6, st.wide_peak_off_hz / 1e3, st.wide_peak_over_noise_db,
                st.ok ? "" : " (filter not applied)");
        }
        if (cfg_.lost_drop_db > 0) {
            const double lv = strong_block_db(cap);
            if (std::isfinite(lv) && !(lv <= s.scan_level_db)) s.scan_level_db = lv;   // the strongest frame
        }
        P2 p;
        p.cf_hz = s.cf_hz;
        p.src = s.src;
        p.cycle = uint8_t(frame);
        p.ant_mask = cap.ant_mask;
        p.n_ant = n_ant;
        p.samp_rate_hz = cap.samp_rate_hz;
        p.n_samples = cap.n_samples;
        p.velocity = s.velocity;
        p.iq = std::move(r.cap.iq);
        std::vector<uint8_t> bytes;
        try {
            bytes = encode(p, {s.lead, next_seq(), cap.time_ns});
        } catch (const PacketError& e) {
            end_cycle(std::string("radio gave an inconsistent capture: ") + e.what(), false);
            return;
        }
        log("step 3: cycle %u frame %u/3 req_id=%u IQ in: %u antennas x %u samples @ %.3f MS/s", cy.no,
            frame, s.lead, n_ant, cap.n_samples, cap.samp_rate_hz / 1e6);
        log("step 4: cycle %u req_id=%u P2 frame %u -> AoA (%zu bytes, velocity %s)", cy.no, s.lead, frame,
            bytes.size(), fmt_velocity(p.velocity).c_str());
        if (frame == 3) {
            s.state = Slot::State::WaitP3;
            s.p3_deadline = Clock::now() + std::chrono::milliseconds(long(cfg_.p3_timeout_s * 1000));
        }
        send_to(*aoa, std::move(bytes));
        if (!cycle_ || cycle_->token != token) return;   // AoA dropped while sending
        ++cycle_->step;
        scan_next();
        return;
    }

    // Tracking: step 8 -> step 9
    const TrackItem& it = cy.track[cy.tidx];
    const Slot& s = cy.slots[it.slot];
    if (s.dead) {   // its requesters left while the capture ran
        skip_track_item();
        return;
    }
    if (const double bw = cfg_.channel_bw(s.src); bw > 0) {   // stage 2: channel only; channel SNR = is the radio there?
        const ChannelStats st = chan_.run(r.cap.iq, n_ant, cap.n_samples, cap.samp_rate_hz, bw, cfg_.dc_exclude_hz);
        log("step 8: cycle %u req_id=%u S%u channel SNR %.1f dB, signal at %+.0f Hz; strongest in the capture %+.1f kHz "
            "(%.1f dB over noise)", cy.no, s.lead, it.source, st.snr_db, st.peak_off_hz, st.wide_peak_off_hz / 1e3,
            st.wide_peak_over_noise_db);
        if (cfg_.min_snr_db > 0 && st.ok && !(st.snr_db >= cfg_.min_snr_db)) {
            TrackItem& ti = cy.track[cy.tidx];
            ++ti.misses;
            log("step 8: cycle %u req_id=%u S%u: NO SIGNAL in the channel (SNR %.1f dB < %.1f dB): not sent to the AoA, counted "
                "as not found (%u%s in a row)", cy.no, s.lead, it.source, st.snr_db, cfg_.min_snr_db, ti.misses,
                cfg_.lost_after ? (" of " + std::to_string(cfg_.lost_after)).c_str() : "");
            ++ti.looks;
            advance_track();
            return;
        }
    }
    if (cfg_.lost_drop_db > 0 && std::isfinite(s.scan_level_db)) {   // signal check: no signal = "not found", AoA not asked
        const double lv = strong_block_db(cap);
        if (std::isfinite(lv) && lv < s.scan_level_db - cfg_.lost_drop_db) {
            TrackItem& ti = cy.track[cy.tidx];
            ++ti.misses;
            log("step 8: cycle %u req_id=%u S%u: NO SIGNAL in the track look (%.1f dB, scan %.1f dB, limit -%.1f dB): not sent "
                "to the AoA, counted as not found (%u%s in a row)", cy.no, s.lead, it.source, lv, s.scan_level_db,
                cfg_.lost_drop_db, ti.misses, cfg_.lost_after ? (" of " + std::to_string(cfg_.lost_after)).c_str() : "");
            ++ti.looks;
            advance_track();
            return;
        }
    }
    P4 p;
    p.cf_hz = s.cf_hz;
    p.src = s.src;
    p.source_no = it.source;
    p.ant_mask = cap.ant_mask;
    p.n_ant = n_ant;
    p.samp_rate_hz = cap.samp_rate_hz;
    p.n_samples = cap.n_samples;
    p.velocity = s.velocity;
    p.iq = std::move(r.cap.iq);   // az_deg / el_deg stay NaN (null)
    std::vector<uint8_t> bytes;
    try {
        cy.p4_seq = next_seq();
        bytes = encode(p, {s.lead, cy.p4_seq, cap.time_ns});
    } catch (const PacketError& e) {
        end_cycle(std::string("radio gave an inconsistent capture: ") + e.what(), false);
        return;
    }
    log("step 8: cycle %u req_id=%u S%u IQ in: %u antennas x %u samples", cy.no, s.lead, it.source, n_ant,
        cap.n_samples);
    log("step 9: cycle %u req_id=%u P4 S%u (AZ, EL = null) -> AoA (%zu bytes)", cy.no, s.lead, it.source,
        bytes.size());
    cy.waiting_p4 = true;
    cy.p4_deadline = Clock::now() + std::chrono::milliseconds(long(cfg_.p4_timeout_s * 1000));
    ++cy.track[cy.tidx].looks;
    send_to(*aoa, std::move(bytes));
}

// Steps 5/6
void Scheduler::on_p3(const Header& h, const P3& p) {
    Slot* s = nullptr;
    if (cycle_)
        for (auto& x : cycle_->slots)
            if (x.lead == h.req_id && !x.dead) s = &x;
    if (!s || s->state != Slot::State::WaitP3) {
        log("step 5: P3 req_id=%u not expected now (ignored)", h.req_id);
        return;
    }
    std::string list;
    for (uint16_t n : p.source_no) list += (list.empty() ? "S" : ", S") + std::to_string(n);
    log("step 5: cycle %u req_id=%u P3 from AoA: CF %s, %zu source(s) %s", cycle_->no, s->lead,
        fmt_hz(p.cf_hz).c_str(), p.source_no.size(), list.c_str());
    if (p.cf_hz != s->cf_hz)
        log("step 5: note: P3 CF %s differs from the scanned CF %s", fmt_hz(p.cf_hz).c_str(),
            fmt_hz(s->cf_hz).c_str());
    s->order = priority_rule(p);
    s->state = Slot::State::GotP3;
    s->p3_deadline.reset();
    if (cfg_.channel_bw(s->src) > 0 && cfg_.min_snr_db > 0 && !(s->scan_snr_db >= cfg_.min_snr_db) && !s->order.empty()) {
        log("step 5: cycle %u req_id=%u %s: no signal in the channel during the scan (best SNR %.1f dB < %.1f dB): the AoA's "
            "%zu source(s) are not the requested radio -> no source", cycle_->no, s->lead, fmt_hz(s->cf_hz).c_str(),
            s->scan_snr_db, cfg_.min_snr_db, s->order.size());
        s->order.clear();
    }
    if (s->order.empty() && cfg_.end_on_no_source) {   // user: not detected in scanning -> monitoring / next request
        const std::vector<uint32_t> ids = s->req_ids;
        s->dead = true;
        for (uint32_t id : ids)
            finish_request(id, "the scan found no source on " + fmt_hz(s->cf_hz) + " (back to monitoring / the next request)");
    }
    check_scan_done();
}

// After the scan period and every frequency's P3 (or its timeout): step 6, then the track period.
void Scheduler::check_scan_done() {
    Cycle& cy = *cycle_;
    if (cy.phase != Phase::WaitP3) return;
    for (auto& s : cy.slots)
        if (!s.dead && s.state == Slot::State::WaitP3) return;
    cy.track.clear();
    size_t max_rank = 0;
    for (auto& s : cy.slots)
        if (!s.dead) max_rank = std::max(max_rank, s.order.size());
    // Rank by rank over the bands (S1 of every band first, then S2 ...). DF plan 2026-12-21 (priority_groups): the drone bands'
    // sources first, then the other group's; each source gets its group's weight in looks in a row per round. With a source order
    // from the status port (the operator's, through df_gate) the bands go in that order instead: one pass per place in the order.
    auto pass_of = [&](const Slot& sl) -> int {
        if (!order_.empty()) {
            const int src = sl.drone ? int(SRC_DRONE) : int(sl.src);    // a band a drone asked for counts as a drone band
            const auto it = std::find(order_.begin(), order_.end(), src);
            return int(it - order_.begin());                             // a source not in the order: after all of them
        }
        return cfg_.priority_groups && !sl.drone ? 1 : 0;
    };
    const int n_pass = !order_.empty() ? int(order_.size()) + 1 : (cfg_.priority_groups ? 2 : 1);
    for (int pass = 0; pass < n_pass; ++pass)
        for (size_t rank = 0; rank < max_rank; ++rank)
            for (size_t i = 0; i < cy.slots.size(); ++i) {
                const Slot& sl = cy.slots[i];
                if (sl.dead || rank >= sl.order.size()) continue;
                if (pass_of(sl) != pass) continue;
                TrackItem t{i, sl.order[rank]};
                t.weight = sl.drone ? cfg_.track_weight_drone : cfg_.track_weight_other;
                cy.track.push_back(t);
            }
    if (cy.track.empty()) {
        end_cycle("AoA found no sources", true);
        return;
    }
    std::string ord;
    for (auto& t : cy.track)
        ord += (ord.empty() ? "" : " > ") + std::string("S") + std::to_string(t.source) + "@" +
               fmt_hz(cy.slots[t.slot].cf_hz) + (t.weight > 1 ? " x" + std::to_string(t.weight) : "");
    std::string src_order;
    for (int s : order_) src_order += (src_order.empty() ? "" : " > ") + std::string(src_name(uint8_t(s)));
    if (!src_order.empty()) ord += " (source order " + src_order + ")";
    log("step 6: cycle %u priority %s; TRACK period (%s per round, %s)", cy.no, ord.c_str(),
        cfg_.track_weight_drone > 1 || cfg_.track_weight_other > 1
            ? ("drone sources " + std::to_string(cfg_.track_weight_drone) + " looks, other " + std::to_string(cfg_.track_weight_other)).c_str()
            : "each ID once",
        cfg_.track_repeats ? (std::to_string(cfg_.track_repeats) + " round(s)").c_str() : "rounds until a new request");
    cy.phase = Phase::Track;
    cy.round = 0;
    // A request that arrived during the scan period (it could not join this cycle) starts a new scanning period after the first round,
    // as one arriving now would (it used to wait until this track period ended, possibly for good).
    if (waiting_can_join()) {
        cy.new_request = true;
        log("step 6: cycle %u: a request arrived during the scan period: new scanning period after this round", cy.no);
    }
    begin_round();
}

// One track round: every chosen ID once (steps 7-12 each).
void Scheduler::begin_round() {
    Cycle& cy = *cycle_;
    cy.track_wait_until.reset();
    for (auto& t : cy.track) t.answered = false;
    cy.round_start = Clock::now();
    cy.tidx = 0;
    cy.trep = 0;
    if (cy.round > 0) log("step 6: cycle %u track round %u", cy.no, cy.round + 1);
    track_next();
}

// After every ID of a round: the next round (t_track_s after the last one started), or the end of the cycle.
void Scheduler::round_done() {
    Cycle& cy = *cycle_;
    cy.waiting_p4 = false;
    cy.p4_deadline.reset();
    ++cy.round;
    const auto now = Clock::now();
    if (cfg_.request_track_answers) {   // count the round for every request of a slot that got an answer in it
        std::vector<size_t> slots_answered;
        for (auto& t : cy.track)
            if (t.answered && std::find(slots_answered.begin(), slots_answered.end(), t.slot) == slots_answered.end())
                slots_answered.push_back(t.slot);
        bool reached = false;
        for (size_t si : slots_answered)
            for (uint32_t id : cy.slots[si].req_ids)
                if (Request* r = request(id)) reached = (++r->answers >= cfg_.request_track_answers) || reached;
        if (reached) {
            end_cycle("track period done (" + std::to_string(cy.round) + " round(s)): " + std::to_string(cfg_.request_track_answers) +
                      " track answers delivered", true);
            return;
        }
    }
    bool expired = false;
    if (cfg_.request_max_s > 0)
        for (auto& s : cy.slots)
            for (uint32_t id : s.req_ids)
                if (const Request* r = request(id))
                    expired = expired || std::chrono::duration<double>(now - r->since).count() >= cfg_.request_max_s;
    const std::string rounds = std::to_string(cy.round) + " round(s)";
    if (cfg_.track_repeats == 1) { end_cycle("track period done", true); return; }   // the AoA guide's one round per cycle
    const bool any_item = std::any_of(cy.track.begin(), cy.track.end(),
                                      [&](const TrackItem& t) { return !cy.slots[t.slot].dead && !t.dropped; });
    if (!any_item) { end_cycle("track period done (" + rounds + "): no source left to track", true); return; }
    if (cy.new_request) {
        end_cycle("track period done (" + rounds + "): a new module request starts a new scanning period", true);
        return;
    }
    if (cfg_.lost_after && cfg_.lost_rescan)
        for (auto& t : cy.track)
            if (!cy.slots[t.slot].dead && t.misses >= cfg_.lost_after) {
                end_cycle("track period done (" + rounds + "): S" + std::to_string(t.source) + "@" + fmt_hz(cy.slots[t.slot].cf_hz) +
                          " lost (" + std::to_string(t.misses) + " 'not found' in a row): new scanning period", true);
                return;
            }
    if (cfg_.lost_after && !cfg_.lost_rescan) {   // user: no rescan - a lost source is dropped; no source left -> monitoring
        for (auto& t : cy.track)
            if (!t.dropped && !cy.slots[t.slot].dead && t.misses >= cfg_.lost_after) {
                t.dropped = true;
                log("step 6: cycle %u S%u@%s lost (%u 'not found' in a row): no longer tracked (no rescan)", cy.no, t.source,
                    fmt_hz(cy.slots[t.slot].cf_hz).c_str(), t.misses);
            }
        for (size_t i = 0; i < cy.slots.size(); ++i) {
            Slot& sl = cy.slots[i];
            if (sl.dead) continue;
            bool has = false, left = false;
            for (auto& t : cy.track)
                if (t.slot == i) { has = true; left = left || !t.dropped; }
            if (!has || left) continue;
            const std::vector<uint32_t> ids = sl.req_ids;
            sl.dead = true;
            for (uint32_t id : ids)
                finish_request(id, "source lost on " + fmt_hz(sl.cf_hz) + " (" + std::to_string(cfg_.lost_after) +
                                       " 'not found' in a row): back to monitoring / the next request");
        }
        const bool left = std::any_of(cy.track.begin(), cy.track.end(),
                                      [&](const TrackItem& t) { return !cy.slots[t.slot].dead && !t.dropped; });
        if (!left) { end_cycle("track period done (" + rounds + "): every source lost: back to monitoring", true); return; }
    }
    if (expired) { end_cycle("track period done (" + rounds + "): request_max_s reached", true); return; }
    if (cfg_.track_repeats && cy.round >= cfg_.track_repeats) {
        end_cycle("track period done (" + rounds + "): rescan", true);
        return;
    }
    const auto at = cy.round_start + std::chrono::microseconds(long(cfg_.t_track_s * 1e6));
    if (now < at) {
        cy.track_wait_until = at;   // check_timeouts() starts the round at that time
        return;
    }
    begin_round();
}

// Step 7: the next ID of the track period, or the end of the cycle.
void Scheduler::track_next() {
    Cycle& cy = *cycle_;
    cy.waiting_p4 = false;
    cy.p4_deadline.reset();
    while (cy.tidx < cy.track.size() && (cy.slots[cy.track[cy.tidx].slot].dead || cy.track[cy.tidx].dropped)) {
        ++cy.tidx;
        cy.trep = 0;
    }
    if (cy.tidx >= cy.track.size()) {
        round_done();
        return;
    }
    const TrackItem& it = cy.track[cy.tidx];
    const Slot& s = cy.slots[it.slot];
    if (it.weight > 1)
        log("step 7: cycle %u req_id=%u S%u look %u/%u: P1 -> radio  CF %s", cy.no, s.lead, it.source, cy.trep + 1, it.weight,
            fmt_hz(s.cf_hz).c_str());
    else
        log("step 7: cycle %u req_id=%u S%u: P1 -> radio  CF %s", cy.no, s.lead, it.source, fmt_hz(s.cf_hz).c_str());
    submit_capture(s.cf_hz, 1, cfg_.track_samples);
}

// DF plan 2026-12-21: a source gets its weight in looks in a row (drone x5, other x2), unless it is lost on the way (lost_after
// misses in a row: the rest of its looks this round are skipped; round_done() then applies lost_rescan as before).
void Scheduler::advance_track() {
    Cycle& cy = *cycle_;
    const TrackItem& t = cy.track[cy.tidx];
    const bool lost = cfg_.lost_after && t.misses >= cfg_.lost_after;
    if (++cy.trep >= t.weight || lost || t.dropped || cy.slots[t.slot].dead) {
        cy.trep = 0;
        ++cy.tidx;
    }
    track_next();
}

void Scheduler::skip_track_item() {
    Cycle& cy = *cycle_;
    cy.trep = 0;
    ++cy.tidx;
    track_next();
}

bool Scheduler::waiting_can_join() const {
    std::vector<double> cfs;
    for (auto& r : active_)
        if (std::find(cfs.begin(), cfs.end(), r.cf_hz) == cfs.end()) cfs.push_back(r.cf_hz);
    for (auto& w : waiting_)
        if (std::find(cfs.begin(), cfs.end(), w.cf_hz) != cfs.end() || cfs.size() < size_t(cfg_.max_freqs)) return true;
    return false;
}

// Steps 10/11/12
void Scheduler::on_p4_back(const Header& h, P4&& p) {
    if (!cycle_ || cycle_->phase != Phase::Track || !cycle_->waiting_p4) {
        log("step 10: P4 req_id=%u S%u not expected now (ignored)", h.req_id, p.source_no);
        return;
    }
    Cycle& cy = *cycle_;
    const TrackItem it = cy.track[cy.tidx];
    const Slot s = cy.slots[it.slot];   // copy: a send can close a connection and change the cycle
    if (h.req_id != s.lead || p.source_no != it.source) {
        log("step 10: P4 req_id=%u S%u not expected now (ignored)", h.req_id, p.source_no);
        return;
    }
    cy.waiting_p4 = false;
    cy.p4_deadline.reset();
    const uint64_t token = cy.token;
    const uint32_t cno = cy.no;
    log("step 10: cycle %u req_id=%u P4 S%u from AoA: AZ %s, EL %s", cno, s.lead, p.source_no,
        fmt_angle(p.az_deg).c_str(), fmt_angle(p.el_deg).c_str());
    if (!std::isnan(p.az_deg) && !std::isnan(p.el_deg)) {
        TrackItem& ti = cy.track[cy.tidx];
        ti.answered = true;
        ++ti.answers;
        ti.az = p.az_deg;
        ti.el = p.el_deg;
    }
    if (cfg_.lost_after) {   // the AoA's "not found" (AZ/EL null) in a row
        TrackItem& ti = cy.track[cy.tidx];
        if (std::isnan(p.az_deg) || std::isnan(p.el_deg)) {
            ++ti.misses;
            log("step 10: cycle %u S%u@%s not found by the AoA (%u of %u in a row)", cno, ti.source, fmt_hz(s.cf_hz).c_str(),
                ti.misses, cfg_.lost_after);
        } else {
            ti.misses = 0;
        }
    }
    // Modules and the UI get the result, not the IQ (keeps the outputs small).
    p.iq.clear();
    p.n_samples = 0;
    for (uint32_t id : s.req_ids) {   // every module that asked for this CF, with its own req_id
        const Request* r = request(id);
        if (!r) continue;
        const int mc = r->module_conn;
        const uint8_t src = r->src;
        if (Conn* m = conn(mc)) {
            send_to(*m, encode(p, {id, next_seq(), h.time_ns}));
            log("step 11: cycle %u req_id=%u P4 S%u -> %s (conn %d)", cno, id, p.source_no, src_name(src), mc);
        }
    }
    std::vector<uint8_t> bytes = encode(p, {s.lead, next_seq(), h.time_ns});
    int n_sub = 0;
    for (auto& [id, c] : conns_)
        if (c->role == Role::Sub && !c->dead) { send_to(*c, bytes); ++n_sub; }
    log("step 12: cycle %u req_id=%u P4 S%u -> sub (%d listener%s)", cno, s.lead, p.source_no, n_sub,
        n_sub == 1 ? "" : "s");
    if (!cycle_ || cycle_->token != token) return;
    advance_track();
}

// completed = the cycle ran to its end (counts towards request_cycles); otherwise it was stopped
// (AoA loss, radio error) and counts as a failure for its requests.
void Scheduler::end_cycle(const std::string& why, bool completed) {
    // the cycle's last answers go out on the status port first: when the round's last P4 and the cycle's end come in one step
    // (the next cycle starts at once), the DF console otherwise keeps the plan from before that answer
    if (cycle_ && !cycle_->track.empty()) publish_status();
    Cycle cy = std::move(*cycle_);
    cycle_.reset();
    log("cycle %u end: %s", cy.no, why.c_str());
    for (auto& s : cy.slots)
        for (uint32_t id : s.req_ids) {
            Request* r = request(id);
            if (!r) continue;
            if (completed) {
                r->failures = 0;
                ++r->cycles_done;
                const double age = std::chrono::duration<double>(Clock::now() - r->since).count();
                if (cfg_.request_track_answers && r->answers >= cfg_.request_track_answers)
                    finish_request(id, std::to_string(r->answers) + " track answers delivered: back to monitoring / the next request");
                else if (cfg_.request_cycles && r->cycles_done >= cfg_.request_cycles)
                    finish_request(id, std::to_string(r->cycles_done) + " cycle(s) done");
                else if (cfg_.request_max_s > 0 && age >= cfg_.request_max_s)
                    finish_request(id, "request_max_s reached (" + std::to_string(int(age)) + " s)");
            } else if (++r->failures >= cfg_.max_attempts) {
                finish_request(id, "dropped after " + std::to_string(r->failures) + " stopped cycles in a row");
            }
        }
}

int Scheduler::timeout_ms() const {
    if (!cycle_) {
        if (!gather_until_) return 1000;   // the status line still goes out every second
        auto left = std::chrono::duration_cast<std::chrono::milliseconds>(*gather_until_ - Clock::now()).count();
        return int(std::clamp<long long>(left + 1, 0, 1000));
    }
    std::optional<Clock::time_point> first;
    auto take = [&](const std::optional<Clock::time_point>& t) {
        if (t && (!first || *t < *first)) first = t;
    };
    take(cycle_->wait_until);
    take(cycle_->track_wait_until);
    take(cycle_->p4_deadline);
    for (auto& s : cycle_->slots) take(s.p3_deadline);
    if (!first) return 1000;
    auto left = std::chrono::duration_cast<std::chrono::milliseconds>(*first - Clock::now()).count();
    return int(std::clamp<long long>(left + 1, 0, 1000));
}

void Scheduler::check_timeouts() {
    if (!cycle_) return;
    const auto now = Clock::now();
    Cycle& cy = *cycle_;
    if (cy.wait_until && now >= *cy.wait_until && !radio_busy_) {
        scan_next();
        if (!cycle_) return;
    }
    if (cycle_->track_wait_until && now >= *cycle_->track_wait_until && !radio_busy_) {
        begin_round();
        if (!cycle_) return;
    }
    bool p3_changed = false;
    for (auto& s : cycle_->slots)
        if (!s.dead && s.state == Slot::State::WaitP3 && s.p3_deadline && now >= *s.p3_deadline) {
            log("step 5: cycle %u req_id=%u no P3 from AoA within %.1f s: %s not tracked this cycle", cycle_->no,
                s.lead, cfg_.p3_timeout_s, fmt_hz(s.cf_hz).c_str());
            s.state = Slot::State::NoP3;
            s.p3_deadline.reset();
            p3_changed = true;
        }
    if (p3_changed) {
        check_scan_done();
        if (!cycle_) return;
    }
    if (cycle_->waiting_p4 && cycle_->p4_deadline && now >= *cycle_->p4_deadline) {
        const TrackItem& it = cycle_->track[cycle_->tidx];
        log("step 10: cycle %u req_id=%u no P4 for S%u within %.1f s, moving on", cycle_->no,
            cycle_->slots[it.slot].lead, it.source, cfg_.p4_timeout_s);
        advance_track();
    }
}

void Scheduler::on_aoa_lost() {
    if (!cycle_) return;
    end_cycle("stopped: AoA disconnected; the requests start a fresh cycle when an AoA connects", false);
}

void Scheduler::on_module_lost(int conn_id) {
    size_t before = waiting_.size();
    waiting_.erase(std::remove_if(waiting_.begin(), waiting_.end(),
                                  [&](const Request& r) { return r.module_conn == conn_id; }),
                   waiting_.end());
    if (before != waiting_.size())
        log("dropped %zu waiting request(s) of module conn %d", before - waiting_.size(), conn_id);
    std::vector<uint32_t> gone;
    for (auto& r : active_)
        if (r.module_conn == conn_id) gone.push_back(r.req_id);
    for (uint32_t id : gone) finish_request(id, "module disconnected");
    if (!cycle_ || gone.empty()) return;
    bool any_live = false;
    for (auto& s : cycle_->slots) {
        s.req_ids.erase(std::remove_if(s.req_ids.begin(), s.req_ids.end(),
                                       [&](uint32_t id) { return std::find(gone.begin(), gone.end(), id) != gone.end(); }),
                        s.req_ids.end());
        if (s.req_ids.empty() && !s.dead) {
            s.dead = true;
            s.p3_deadline.reset();
            log("cycle %u: %s has no requester left: skipped", cycle_->no, fmt_hz(s.cf_hz).c_str());
        }
        any_live = any_live || !s.dead;
    }
    if (!any_live) {
        end_cycle("no requester left", false);
        return;
    }
    // The slot being waited on may have just died.
    if (cycle_->phase == Phase::WaitP3) check_scan_done();
    else if (cycle_->phase == Phase::Track && cycle_->waiting_p4 &&
             cycle_->slots[cycle_->track[cycle_->tidx].slot].dead) {
        skip_track_item();
    }
}

// ------------------------------------------------------------------ status port (DF plan 2026-12-21, the DF console)
// One JSON object per line:
//   {"type":"df_status","phase":"idle|waiting_aoa|gather|starting|scan|wait_p3|track|track_wait","aoa":true,"active":true,
//    "active_s":12,"cycle":3,"frame":2,"round":1,"priority_groups":true,"weights":{"drone":5,"other":2},
//    "bands":[{"cf":2437000000,"src":4,"group":"drone","req_ids":[1],"state":"scan|wait_p3|p3|no_source|no_p3|ended","sources":[1,2]}],
//    "track":[{"cf":..,"src":4,"group":"drone","source":1,"weight":5,"looks":3,"answers":3,"misses":0,"dropped":false,"az":41.5,"el":3.2}],
//    "current":0,"rep":2,"requests":[{"req_id":1,"cf":..,"src":4,"group":"drone","state":"active|waiting"}]}
// "active_s" = seconds since DF took the radio (monitoring paused); "current" / "rep" = the source being looked at and its look in a row.
std::string Scheduler::status_json() const {
    auto group = [](bool drone) { return std::string(drone ? "\"drone\"" : "\"other\""); };
    std::string phase = "idle";
    unsigned frame = 0;
    if (cycle_) {
        const size_t n = cycle_->slots.size();
        if (cycle_->phase == Phase::Scan) {
            phase = "scan";
            frame = n ? unsigned(std::min<size_t>(cycle_->step / n, 2)) + 1 : 1;
        } else if (cycle_->phase == Phase::WaitP3) {
            phase = "wait_p3";
        } else {
            phase = cycle_->track_wait_until ? "track_wait" : "track";
        }
    } else if (!active_.empty() || !waiting_.empty()) {
        phase = !aoa_conn_ ? "waiting_aoa" : gather_until_ ? "gather" : "starting";
    }
    const long active_s = activity_ ? long(std::chrono::duration<double>(Clock::now() - active_since_).count()) : 0;
    std::string s = "{\"type\":\"df_status\",\"phase\":\"" + phase + "\",\"aoa\":" + (aoa_conn_ ? "true" : "false") +
                    ",\"active\":" + (activity_ ? "true" : "false") + ",\"active_s\":" + std::to_string(active_s) +
                    ",\"cycle\":" + std::to_string(cycle_ ? cycle_->no : 0) + ",\"frame\":" + std::to_string(frame) +
                    ",\"round\":" + std::to_string(cycle_ && cycle_->phase == Phase::Track ? cycle_->round + 1 : 0) +
                    ",\"priority_groups\":" + (cfg_.priority_groups ? "true" : "false") +
                    ",\"weights\":{\"drone\":" + std::to_string(cfg_.track_weight_drone) + ",\"other\":" +
                    std::to_string(cfg_.track_weight_other) + "},\"order\":[";
    for (size_t i = 0; i < order_.size(); ++i) s += (i ? "," : "") + std::to_string(order_[i]);
    s += "],\"bands\":[";
    if (cycle_)
        for (size_t i = 0; i < cycle_->slots.size(); ++i) {
            const Slot& sl = cycle_->slots[i];
            const char* st = sl.dead ? "ended"
                             : sl.state == Slot::State::Scanning ? "scan"
                             : sl.state == Slot::State::WaitP3   ? "wait_p3"
                             : sl.state == Slot::State::NoP3     ? "no_p3"
                             : sl.order.empty()                  ? "no_source"
                                                                 : "p3";
            s += std::string(i ? "," : "") + "{\"cf\":" + jnum(sl.cf_hz, "%.1f") + ",\"src\":" + std::to_string(sl.src) +
                 ",\"group\":" + group(sl.drone) + ",\"req_ids\":[";
            for (size_t k = 0; k < sl.req_ids.size(); ++k) s += (k ? "," : "") + std::to_string(sl.req_ids[k]);
            s += std::string("],\"state\":\"") + st + "\",\"sources\":[";
            for (size_t k = 0; k < sl.order.size(); ++k) s += (k ? "," : "") + std::to_string(sl.order[k]);
            s += "]}";
        }
    s += "],\"track\":[";
    const bool tracking = cycle_ && cycle_->phase == Phase::Track;
    if (tracking)
        for (size_t i = 0; i < cycle_->track.size(); ++i) {
            const TrackItem& t = cycle_->track[i];
            const Slot& sl = cycle_->slots[t.slot];
            s += std::string(i ? "," : "") + "{\"cf\":" + jnum(sl.cf_hz, "%.1f") + ",\"src\":" + std::to_string(sl.src) +
                 ",\"group\":" + group(sl.drone) + ",\"source\":" + std::to_string(t.source) + ",\"weight\":" +
                 std::to_string(t.weight) + ",\"looks\":" + std::to_string(t.looks) + ",\"answers\":" + std::to_string(t.answers) +
                 ",\"misses\":" + std::to_string(t.misses) + ",\"dropped\":" + (t.dropped || sl.dead ? "true" : "false") +
                 ",\"az\":" + jnum(t.az, "%.2f") + ",\"el\":" + jnum(t.el, "%.2f") + "}";
        }
    s += "],\"current\":" + std::to_string(tracking && cycle_->tidx < cycle_->track.size() ? long(cycle_->tidx) : -1L) +
         ",\"rep\":" + std::to_string(tracking ? cycle_->trep : 0) + ",\"requests\":[";
    bool first = true;
    auto add_req = [&](const Request& r, const char* st) {
        s += std::string(first ? "" : ",") + "{\"req_id\":" + std::to_string(r.req_id) + ",\"cf\":" + jnum(r.cf_hz, "%.1f") +
             ",\"src\":" + std::to_string(r.src) + ",\"group\":" + group(r.src == SRC_DRONE) + ",\"state\":\"" + st + "\"}";
        first = false;
    };
    for (auto& r : active_) add_req(r, "active");
    for (auto& r : waiting_) add_req(r, "waiting");
    s += "]}";
    return s;
}

// Settings from the status port (df_gate sends them when it connects and whenever the operator changes them in the DF console).
void Scheduler::on_status_command(Conn& c, const std::string& raw) {
    std::string line = raw;
    while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
    if (line.empty()) return;
    std::istringstream in(line);
    std::string cmd, err;
    in >> cmd;
    if (cmd == "weights") {
        long d = 0, o = 0;
        in >> d >> o;
        std::string extra;
        if (in.fail() || (in >> extra) || d < 1 || d > 100 || o < 1 || o > 100) {
            err = "weights D O: two numbers 1..100";
        } else {
            cfg_.track_weight_drone = uint32_t(d);
            cfg_.track_weight_other = uint32_t(o);
            if (cycle_)                                   // the current track plan too (a source past its new count moves on)
                for (auto& t : cycle_->track) t.weight = cycle_->slots[t.slot].drone ? cfg_.track_weight_drone : cfg_.track_weight_other;
            log("settings (conn %d, %s): looks per round: drone sources %ld, other sources %ld", c.id, c.peer.c_str(), d, o);
        }
    } else if (cmd == "order") {
        std::string list, extra;
        in >> list;
        std::vector<int> o;
        std::istringstream ls(list);
        for (std::string t; std::getline(ls, t, ',');) {
            char* end = nullptr;
            const long v = std::strtol(t.c_str(), &end, 10);
            if (t.empty() || *end || v < 0 || v > 8 || std::find(o.begin(), o.end(), int(v)) != o.end()) { err = "order: bad source '" + t + "'"; break; }
            o.push_back(int(v));
        }
        if (err.empty() && (o.empty() || (in >> extra))) err = "order S,S,...: source numbers 0..8 (4 drone, 1 GNSS, 7 IMSI), each once";
        if (err.empty()) {
            order_ = o;
            std::string names;
            for (int s : order_) names += (names.empty() ? "" : " > ") + std::string(src_name(uint8_t(s)));
            log("settings (conn %d, %s): track order %s (from the next track plan)", c.id, c.peer.c_str(), names.c_str());
        }
    } else {
        err = "unknown command (weights D O | order S,S,...)";
    }
    std::string esc;                                       // the command, JSON-escaped, in the answer
    for (char ch : line) {
        if (ch == '"' || ch == '\\') esc += '\\';
        if (static_cast<unsigned char>(ch) >= 0x20) esc += ch;
    }
    const std::string ack = std::string("{\"type\":\"df_ack\",\"ok\":") + (err.empty() ? "true" : "false") + ",\"cmd\":\"" + esc + "\"" +
                            (err.empty() ? "" : ",\"error\":\"" + err + "\"") + "}\n";
    if (!err.empty()) log("status port conn %d: '%s' refused: %s", c.id, esc.c_str(), err.c_str());
    send_to(c, std::vector<uint8_t>(ack.begin(), ack.end()));
    publish_status();                                      // the new settings show at once (the line differs)
}

void Scheduler::publish_status() {
    if (listen_fd_[3] < 0) return;
    bool any = false;
    for (auto& [id, c] : conns_) any = any || (c->role == Role::Status && !c->dead);
    if (!any) return;
    const auto now = Clock::now();
    std::string js = status_json();
    if (js == last_status_ && now - last_status_t_ < std::chrono::seconds(1)) return;
    last_status_ = std::move(js);
    last_status_t_ = now;
    const std::string line = last_status_ + "\n";
    const std::vector<uint8_t> bytes(line.begin(), line.end());
    for (auto& [id, c] : conns_)
        if (c->role == Role::Status && !c->dead) send_to(*c, bytes);
}

// ------------------------------------------------------------------ radio worker
void Scheduler::radio_loop() {
    for (;;) {
        RadioTask t;
        {
            std::unique_lock<std::mutex> lk(radio_mu_);
            radio_cv_.wait(lk, [&] { return radio_quit_ || radio_task_; });
            if (radio_quit_) return;
            t = std::move(*radio_task_);
            radio_task_.reset();
        }
        RadioResult r;
        r.token = t.token;
        try {
            if (t.tune) radio_.tune(t.p1);
            r.cap = radio_.capture(t.ant_mask, t.n_samples);
            r.ok = true;
        } catch (const std::exception& e) {
            r.err = e.what();
        }
        {
            std::lock_guard<std::mutex> lk(radio_mu_);
            radio_results_.push_back(std::move(r));
        }
        char b = 1;
        ssize_t w = write(radio_pipe_[1], &b, 1);
        (void)w;
    }
}

}  // namespace df
