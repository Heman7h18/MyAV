#include "agc_link.hpp"

#include <fcntl.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sstream>

#include "agc/packet.hpp"
#include "agc/v61_packet.hpp"
#include "net.hpp"

namespace mon {

namespace {
constexpr size_t MAX_QUEUE_BYTES = 4u << 20;    // a slow / stuck AGC: inputs beyond this are dropped (counted), never block a scan

void say(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
void say(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    std::printf("[agc] ");
    std::vprintf(fmt, ap);
    std::printf("\n");
    std::fflush(stdout);
    va_end(ap);
}

// a field of the AGC's diagnostic JSON (flat object, our own peer): number / true / false / "text"
bool jfield(const std::string& j, const char* name, std::string* out) {
    const std::string k = std::string("\"") + name + "\":";
    const size_t p = j.find(k);
    if (p == std::string::npos) return false;
    size_t a = p + k.size();
    if (a < j.size() && j[a] == '"') {
        const size_t e = j.find('"', a + 1);
        if (e == std::string::npos) return false;
        *out = j.substr(a + 1, e - a - 1);
        return true;
    }
    size_t e = a;
    while (e < j.size() && j[e] != ',' && j[e] != '}') e++;
    *out = j.substr(a, e - a);
    return true;
}
double jdouble(const std::string& j, const char* name) {
    std::string v;
    if (!jfield(j, name, &v) || v == "null") return NAN;
    char* e = nullptr;
    const double d = std::strtod(v.c_str(), &e);
    return e && *e == 0 ? d : NAN;
}

// the last <= 347 samples as int16 IQ (the v6.1 IQ word: I [31:16], Q [15:0]), 1.0 = 32768
std::vector<int16_t> to_sc16(const std::vector<cf32>& x) {
    const size_t n = std::min(x.size(), agcw::V61_MAX_IQ_WORDS), off = x.size() - n;
    std::vector<int16_t> v(2 * n);
    auto q = [](float f) { return int16_t(std::max(-32768L, std::min(32767L, std::lround(double(f) * 32768.0)))); };
    for (size_t i = 0; i < n; i++) { v[2 * i] = q(x[off + i].real()); v[2 * i + 1] = q(x[off + i].imag()); }
    return v;
}
}  // namespace

double AgcLink::Decision::rffe_gain_db() const { return 22.0 * __builtin_popcount(lna_bits & 0xF) - 0.5 * dca_code; }

std::string AgcLink::Decision::lna_word() const {
    std::string s;
    for (int b = 3; b >= 0; b--) s += (lna_bits >> b & 1) ? '1' : '0';
    return s;
}

std::string AgcLink::Decision::dca_word() const {
    std::string s;
    for (int b = 5; b >= 0; b--) s += (dca_code >> b & 1) ? '1' : '0';
    return s;
}

std::string AgcLink::Decision::packet_hex(int i) const {
    if (i < 0 || i > 2) return "";
    agc::PacketBytes b;
    std::copy(raw.begin() + 6 * i, raw.begin() + 6 * i + 6, b.begin());
    return agc::toHex(b);
}

std::string AgcLink::Decision::json_fields() const {
    auto num = [](double v, const char* fmt) {
        if (!std::isfinite(v)) return std::string("null");
        char b[48];
        std::snprintf(b, sizeof b, fmt, v);
        return std::string(b);
    };
    std::string act;                                   // the AGC's action word (letters / '_' only; anything else dropped)
    for (char c : action) if (std::isalnum(static_cast<unsigned char>(c)) || c == '_') act += c;
    std::string s = "\"action\":\"" + act + "\",\"gain\":" + num(gain, "%.1f") + ",\"lna\":\"" + lna_word() + "\",\"lnas_on\":" +
                    std::to_string(lnas_on()) + ",\"dca_db\":" + num(dca_db(), "%.1f") + ",\"dca_code\":" + std::to_string(dca_code) +
                    ",\"dca_word\":\"" + dca_word() + "\",\"seq\":" + std::to_string(seq) + ",\"p_dbm\":" + num(p_dbm, "%.1f") +
                    ",\"dbfs\":" + num(dbfs, "%.1f") + ",\"clipped\":" + (clipped ? "true" : "false") + ",\"lane_used\":" +
                    (lane_used >= 0 ? std::to_string(lane_used) : std::string("null")) + ",\"pkt\":[";
    for (int i = 0; i < 3; i++) s += (i ? ",\"" : "\"") + packet_hex(i) + "\"";
    return s + "]";
}

AgcLink::AgcLink(int port) : port_(port) {}

AgcLink::~AgcLink() { stop(); }

bool AgcLink::start() {
    lfd_ = tcp_listen_local(port_);
    if (lfd_ < 0) { say("cannot listen on the AGC port %d - the core runs without AGC (plan gains)", port_); return false; }
    if (::pipe(wake_) != 0) { close_fd(lfd_); lfd_ = -1; return false; }
    fcntl(wake_[0], F_SETFL, O_NONBLOCK);
    fcntl(wake_[1], F_SETFL, O_NONBLOCK);
    run_ = true;
    th_ = std::thread([this] { run(); });
    say("AGC port 127.0.0.1:%d open: waiting for the AGC (AGC/agc_service); plan gains until it answers", port_);
    return true;
}

void AgcLink::stop() {
    if (!run_.exchange(false)) return;
    if (wake_[1] >= 0) { char c = 1; (void)!::write(wake_[1], &c, 1); }
    if (th_.joinable()) th_.join();
    if (cfd_ >= 0) close_fd(cfd_);
    if (lfd_ >= 0) close_fd(lfd_);
    for (int& f : wake_) if (f >= 0) { ::close(f); f = -1; }
    cfd_ = lfd_ = -1;
    connected_ = false;
}

void AgcLink::set_on(bool v) {
    if (on_.exchange(v) != v)
        say("AGC %s", !v ? "OFF: no inputs, no decisions applied (plan gains)"
                         : show_ ? "SHOW: inputs sent, decisions calculated and shown, NOT applied (plan gains)"
                                 : "ON: inputs sent, decisions applied");
}

void AgcLink::set_show(bool v) {
    if (show_.exchange(v) != v)
        say("AGC %s", v ? "SHOW mode: decisions calculated and shown only (plan gains kept, no RFFE words; RFFE told 0 dB)"
                        : "APPLY mode: decisions applied");
}

void AgcLink::enqueue(std::vector<uint8_t> b) {
    {
        std::lock_guard<std::mutex> g(mu_);
        if (cfd_ < 0 || !connected_) return;
        if (out_bytes_ + b.size() > MAX_QUEUE_BYTES) { dropped_++; return; }
        out_bytes_ += b.size();
        out_.push_back(std::move(b));
    }
    char c = 1;
    (void)!::write(wake_[1], &c, 1);
}

void AgcLink::send_mon(int lane, double cf_hz, uint32_t tag, const std::vector<cf32>& iq, double usrp, double rffe) {
    if (!active() || lane < 0 || lane > 3) return;
    agcw::Input in;
    in.usrp_valid = std::isfinite(usrp);
    in.rffe_valid = std::isfinite(rffe);
    in.usrp_applied = in.usrp_valid ? float(usrp) : 0.f;
    in.rffe_applied = in.rffe_valid ? float(rffe) : 0.f;
    const std::vector<int16_t> s = to_sc16(iq);
    std::vector<std::vector<int16_t>> slots;
    if (!s.empty()) slots.push_back(s);
    else slots.push_back({});
    in.packets.push_back(agcw::words_to_bytes(agc::buildV61(agc::kMagicMon, uint8_t(lane), 2.0 * agcw::lo_half(cf_hz), {}, tag, {}, slots)));
    agcw::Frame f;
    f.type = agcw::INPUT;
    f.scope = agcw::MON;
    f.lane = uint8_t(lane);
    f.tag = tag;
    f.payload = agcw::encode_input(in);
    inputs_++;
    if (s.empty()) lookups_asked_++;
    enqueue(agcw::encode(f));
}

void AgcLink::send_df(double cf_hz, uint32_t tag, const std::vector<std::vector<cf32>>& lanes, const std::array<double, 4>& usrp,
                      const std::array<double, 4>& rffe) {
    if (!active()) return;
    const double lo = 2.0 * agcw::lo_half(cf_hz);
    std::vector<uint8_t> all;
    for (uint8_t l = 0; l < 4; l++) {                    // one INPUT per lane (antenna): its A6 packet (channel 0) + its gains
        agcw::Input in;
        in.usrp_valid = std::isfinite(usrp[l]);
        in.rffe_valid = std::isfinite(rffe[l]);
        in.usrp_applied = in.usrp_valid ? float(usrp[l]) : 0.f;
        in.rffe_applied = in.rffe_valid ? float(rffe[l]) : 0.f;
        const std::vector<int16_t> s = l < lanes.size() ? to_sc16(lanes[l]) : std::vector<int16_t>();   // no IQ: the lookup
        in.packets.push_back(agcw::words_to_bytes(agc::buildV61(agc::kMagicDf, l, lo, {0}, tag, {}, {s})));
        agcw::Frame f;
        f.type = agcw::INPUT;
        f.scope = agcw::DF;
        f.lane = l;
        f.tag = tag;
        f.payload = agcw::encode_input(in);
        const std::vector<uint8_t> b = agcw::encode(f);
        all.insert(all.end(), b.begin(), b.end());
        inputs_++;
    }
    if (lanes.empty()) lookups_asked_++;
    enqueue(std::move(all));                             // the four together: agc_service --df common answers them as one
}

bool AgcLink::decision(uint8_t scope, uint8_t lane, double cf_hz, Decision* out) const {
    std::lock_guard<std::mutex> g(mu_);
    const auto it = dec_.find(key(scope, lane, agcw::lo_half(cf_hz)));
    if (it == dec_.end()) return false;
    if (out) *out = it->second;
    return true;
}

bool AgcLink::has_decision(uint8_t scope, uint8_t lane, double cf_hz) const { return decision(scope, lane, cf_hz, nullptr); }

bool AgcLink::wait_decision(uint8_t scope, uint8_t lane, double cf_hz, uint32_t tag, int timeout_ms) const {
    std::unique_lock<std::mutex> g(mu_);
    const uint64_t k = key(scope, lane, agcw::lo_half(cf_hz));
    return cv_.wait_for(g, std::chrono::milliseconds(timeout_ms), [&] {
        const auto it = dec_.find(k);
        return (it != dec_.end() && it->second.tag == tag) || !connected_;
    }) && connected_;
}

bool AgcLink::holds(uint8_t scope) const {
    std::lock_guard<std::mutex> g(mu_);
    for (const auto& kv : dec_)
        if (uint8_t(kv.first >> 40) == scope) return true;
    return false;
}

void AgcLink::reset(uint8_t scope, uint8_t lane) {
    {
        std::lock_guard<std::mutex> g(mu_);
        for (auto it = dec_.begin(); it != dec_.end();) {
            const uint8_t s = uint8_t(it->first >> 40), l = uint8_t(it->first >> 32);
            if (s == scope && (lane == agcw::LANE_ALL || l == lane)) it = dec_.erase(it);
            else ++it;
        }
    }
    agcw::Frame f;
    f.type = agcw::RESET;
    f.scope = scope;
    f.lane = lane;
    enqueue(agcw::encode(f));
    say("RESET %s%s: decisions forgotten, the AGC starts again from its lookup", scope == agcw::DF ? "DF" : "monitoring",
        scope == agcw::MON && lane != agcw::LANE_ALL ? (" lane " + std::to_string(lane)).c_str() : "");
}

std::string AgcLink::status_fields() const {
    std::ostringstream s;
    size_t nd;
    std::string peer;
    { std::lock_guard<std::mutex> g(mu_); nd = dec_.size(); peer = peer_; }
    s << "\"port\":" << port_ << ",\"connected\":" << (connected_ ? "true" : "false") << ",\"on\":" << (on_ ? "true" : "false")
      << ",\"show_only\":" << (show_ ? "true" : "false")
      << ",\"peer\":\"" << peer << "\",\"inputs\":" << inputs_ << ",\"lookups_asked\":" << lookups_asked_ << ",\"decisions\":" << decisions_
      << ",\"frequencies\":" << nd << ",\"applied\":" << applied_ << ",\"rejected\":" << rejected_ << ",\"stale\":" << stale_
      << ",\"gaps\":" << gaps_ << ",\"dropped\":" << dropped_;
    return s.str();
}

void AgcLink::drop_client(const char* why) {
    {
        std::lock_guard<std::mutex> g(mu_);
        close_fd(cfd_);
        cfd_ = -1;
        out_.clear();
        out_bytes_ = out_off_ = 0;
        have_seq_ = false;                      // a new AGC starts its own seq
    }
    cv_.notify_all();
    if (connected_.exchange(false)) say("AGC disconnected (%s): the last decisions stay in use, plan gains for anything new", why);
}

void AgcLink::on_frame(const agcw::Frame& f) {
    if (f.type == agcw::HELLO) {
        const std::string h(f.payload.begin(), f.payload.end());
        { std::lock_guard<std::mutex> g(mu_); hello_ = h; }
        const bool was = connected_.exchange(true);
        say("AGC connected: %s", h.c_str());
        if (!was && on_connect) on_connect();
        return;
    }
    if (f.type != agcw::DECISION) { rejected_++; say("frame type %d from the AGC ignored", f.type); return; }
    auto reject = [&](const std::string& why) {
        const uint64_t n = ++rejected_;
        if (n <= 20 || n % 100 == 0) say("decision rejected (%s lane %d look %u): %s [%llu rejected]", f.scope == agcw::DF ? "DF" : "MON",
                                          f.lane, f.tag, why.c_str(), (unsigned long long)n);
    };
    if (f.payload.size() < agcw::DECISION_BYTES) return reject("shorter than the 3 packets");
    if (!((f.scope == agcw::MON || f.scope == agcw::DF) && f.lane < 4))
        return reject("bad scope / lane");
    agc::Packet p[3];
    const agc::PacketType want[3] = {agc::PacketType::Lna, agc::PacketType::Dca, agc::PacketType::Gain};
    for (int i = 0; i < 3; i++) {
        agc::PacketBytes b;
        std::copy(f.payload.begin() + 6 * i, f.payload.begin() + 6 * i + 6, b.begin());
        const auto d = agc::decode(b);
        if (!d) return reject("packet " + std::to_string(i + 1) + " invalid (" + agc::toHex(b) + ")");
        if (d->type != want[i]) return reject("packets not in the order LNA, DCA, GAIN");
        p[i] = *d;
    }
    if (p[1].seq != p[0].seq || p[2].seq != p[0].seq) return reject("the 3 packets carry different seq");
    if (p[1].lo_half != p[0].lo_half || p[2].lo_half != p[0].lo_half) return reject("the 3 packets carry different LOs");
    Decision d;
    d.lna_bits = p[0].payload;
    d.dca_code = p[1].payload;
    d.gain = p[2].payload / 2.0;
    d.seq = p[0].seq;
    d.tag = f.tag;
    std::copy(f.payload.begin(), f.payload.begin() + agcw::DECISION_BYTES, d.raw.begin());   // the packets as received (display)
    const std::string js(f.payload.begin() + agcw::DECISION_BYTES, f.payload.end());
    jfield(js, "action", &d.action);
    d.p_dbm = jdouble(js, "p_dbm");
    d.dbfs = jdouble(js, "dbfs");
    const double lu = jdouble(js, "lane_used");
    if (std::isfinite(lu) && lu >= 0 && lu < 4) d.lane_used = int(lu);
    std::string cl;
    d.clipped = jfield(js, "clipped", &cl) && cl == "true";
    {
        std::lock_guard<std::mutex> g(mu_);
        if (have_seq_) {
            const int dist = agc::seqDistance(d.seq, last_seq_);
            if (dist == 0 || dist >= 32) { stale_++; return; }     // the same decision again, or older than the last one taken
            if (dist > 1) gaps_++;
        }
        have_seq_ = true;
        last_seq_ = d.seq;
        if (dec_.size() > 20000) dec_.clear();                     // bounded: frequencies come back with their next decision
        dec_[key(f.scope, f.lane, p[0].lo_half)] = d;
    }
    decisions_++;
    cv_.notify_all();
}

void AgcLink::run() {
    agcw::Framer fr;
    std::vector<uint8_t> buf(65536);
    while (run_) {
        pollfd p[3];
        int n = 0;
        p[n++] = {wake_[0], POLLIN, 0};
        p[n++] = {lfd_, POLLIN, 0};
        int cfd;
        bool want_out;
        { std::lock_guard<std::mutex> g(mu_); cfd = cfd_; want_out = !out_.empty(); }
        if (cfd >= 0) p[n++] = {cfd, short(POLLIN | (want_out ? POLLOUT : 0)), 0};
        if (::poll(p, nfds_t(n), 500) < 0) continue;
        if (p[0].revents & POLLIN) { char c[64]; while (::read(wake_[0], c, sizeof c) > 0) {} }
        if (p[1].revents & POLLIN) {
            sockaddr_in a{};
            socklen_t al = sizeof a;
            const int fd = ::accept(lfd_, reinterpret_cast<sockaddr*>(&a), &al);
            if (fd >= 0) {
                if (cfd >= 0) {
                    say("a second AGC connected - refused (one AGC at a time)");
                    close_fd(fd);
                } else {
                    int one = 1;
                    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
                    fcntl(fd, F_SETFL, fcntl(fd, F_GETFL) | O_NONBLOCK);
                    char ip[32];
                    std::snprintf(ip, sizeof ip, "%u.%u.%u.%u:%u", a.sin_addr.s_addr & 0xFF, a.sin_addr.s_addr >> 8 & 0xFF,
                                  a.sin_addr.s_addr >> 16 & 0xFF, a.sin_addr.s_addr >> 24, ntohs(a.sin_port));
                    std::lock_guard<std::mutex> g(mu_);
                    cfd_ = fd;
                    peer_ = ip;
                    fr = agcw::Framer();
                }
            }
        }
        if (cfd < 0 || n < 3) continue;
        if (p[2].revents & (POLLERR | POLLHUP | POLLNVAL) && !(p[2].revents & POLLIN)) { drop_client("connection closed"); continue; }
        if (p[2].revents & POLLIN) {
            const ssize_t r = ::recv(cfd, buf.data(), buf.size(), 0);
            if (r == 0 || (r < 0 && errno != EAGAIN && errno != EWOULDBLOCK)) { drop_client("connection closed"); continue; }
            if (r > 0) {
                fr.push(buf.data(), size_t(r));
                agcw::Frame f;
                while (fr.next(&f)) on_frame(f);
                if (!fr.error().empty()) { say("broken stream from the AGC: %s", fr.error().c_str()); drop_client("broken stream"); continue; }
            }
        }
        if (p[2].revents & POLLOUT) {
            bool broken = false;
            {
                std::lock_guard<std::mutex> g(mu_);
                while (!out_.empty() && cfd_ >= 0) {
                    const std::vector<uint8_t>& b = out_.front();
                    const ssize_t w = ::send(cfd_, b.data() + out_off_, b.size() - out_off_, MSG_NOSIGNAL);
                    if (w < 0 && errno != EAGAIN && errno != EWOULDBLOCK) { broken = true; break; }
                    if (w <= 0) break;
                    out_off_ += size_t(w);
                    if (out_off_ < b.size()) break;
                    out_bytes_ -= b.size();
                    out_off_ = 0;
                    out_.pop_front();
                }
            }
            if (broken) drop_client("send failed");
        }
    }
}

}  // namespace mon
