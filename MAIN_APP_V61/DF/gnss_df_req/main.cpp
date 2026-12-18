// gnss_df_req (MAIN_APP_V61, 2026-12-15, HemP "1"): the GNSS module's jamming / spoofing DF requests -> the DF request gate, and the
// bearings back into the GNSS window.
//
//   gnss_desktop (gnss-desktop-v3)  TCP :5557  JSON lines {"event":"start|update|end","freqHz":..,"band":..,...}  (it listens; we connect)
//        -> this program -> ModuleRequest(cf = freqHz, src 1 = GNSS) -> df_gate :5811 (waits there for Approve / AUTO, priority)
//   df_gate forwards the DF scheduler's answers on the same connection; every P4 with an AZ / EL ->
//        -> JSON line {"azDeg":..,"elDeg":..,"freqHz":..,"band":..} -> gnss_desktop TCP :5559 (its DF angle port; it listens, we connect)
//
// 2026-12-15 (HemP, after 754 requests in 11 min from short GNSS events): ONE request per threshold crossing. Per band: when its
// jamming level (levelDb of a start / update line) reaches --level-db (40) a single DF request goes to the gate; that band sends
// nothing more until it is back to normal (an "end" line, or an update below the threshold), then the next crossing requests again.
// No repeats, no re-request when the frequency moves. All three links reconnect by themselves (GNSS listens only while it has a
// receiver: with no u-blox plugged in nothing is ever requested).
//   --gnss H:P [127.0.0.1:5557]  --angles H:P [127.0.0.1:5559]  --df H:P [127.0.0.1:5811]  --level-db L [40]  --dry (log, send nothing)
#include "df_packets.hpp"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <ctime>
#include <map>
#include <regex>
#include <string>
#include <vector>

static volatile sig_atomic_t g_stop = 0;
static void on_signal(int) { g_stop = 1; }

static double now_s() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }

static void say(const char* fmt, ...) {
    char ts[16];
    std::time_t t = std::time(nullptr);
    std::strftime(ts, sizeof ts, "%H:%M:%S", std::localtime(&t));
    std::printf("%s ", ts);
    va_list ap;
    va_start(ap, fmt);
    std::vprintf(fmt, ap);
    va_end(ap);
    std::printf("\n");
    std::fflush(stdout);
}

struct Addr { std::string host; int port = 0; };
static bool parse_addr(const std::string& s, Addr& a) {
    const size_t c = s.rfind(':');
    if (c == std::string::npos) return false;
    a.host = s.substr(0, c);
    a.port = std::atoi(s.c_str() + c + 1);
    return !a.host.empty() && a.port > 0 && a.port < 65536;
}

// one TCP client link that reconnects; quiet after the first failure until it comes back
struct Link {
    explicit Link(const char* n) : name(n) {}
    const char* name;
    Addr addr;
    int fd = -1;
    double next_try = 0;
    bool told_down = false;
    std::string rx;                                     // bytes read but not yet used
    bool up() const { return fd >= 0; }
    void drop(const char* why) {
        if (fd >= 0) { close(fd); fd = -1; say("%s %s:%d lost (%s)", name, addr.host.c_str(), addr.port, why); }
        rx.clear();
        next_try = now_s() + 2.0;
    }
    void try_connect() {
        if (fd >= 0 || now_s() < next_try) return;
        next_try = now_s() + 2.0;
        int s = socket(AF_INET, SOCK_STREAM, 0);
        sockaddr_in sa{};
        sa.sin_family = AF_INET;
        sa.sin_port = htons((uint16_t)addr.port);
        if (s < 0 || inet_pton(AF_INET, addr.host.c_str(), &sa.sin_addr) != 1 || connect(s, (sockaddr*)&sa, sizeof sa) != 0) {
            if (s >= 0) close(s);
            if (!told_down) { say("%s %s:%d not reachable yet (retrying every 2 s, quietly)", name, addr.host.c_str(), addr.port); told_down = true; }
            return;
        }
        int one = 1;
        setsockopt(s, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
        fd = s;
        told_down = false;
        say("connected to %s %s:%d", name, addr.host.c_str(), addr.port);
    }
    bool send_all(const void* p, size_t n) {
        if (fd < 0) return false;
        const char* c = (const char*)p;
        while (n) {
            ssize_t w = ::send(fd, c, n, MSG_NOSIGNAL);
            if (w <= 0) { drop("send failed"); return false; }
            c += w;
            n -= (size_t)w;
        }
        return true;
    }
    bool read_some() {                                   // false = closed
        char buf[65536];
        ssize_t r = ::recv(fd, buf, sizeof buf, 0);
        if (r <= 0) { drop(r == 0 ? "closed by peer" : "read error"); return false; }
        rx.append(buf, (size_t)r);
        return true;
    }
};

struct Threat { std::string band; double cf = 0, level = NAN; bool above = false; };   // above = crossed, not yet back to normal

static std::string str_field(const std::string& j, const char* k) {
    std::smatch m;
    std::regex re(std::string("\"") + k + "\"\\s*:\\s*\"([^\"]*)\"");
    return std::regex_search(j, m, re) ? m[1].str() : std::string();
}
static double num_field(const std::string& j, const char* k) {
    std::smatch m;
    std::regex re(std::string("\"") + k + "\"\\s*:\\s*(-?[0-9.eE+-]+)");
    return std::regex_search(j, m, re) ? std::atof(m[1].str().c_str()) : NAN;
}

int main(int argc, char** argv) {
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    Link gnss{"GNSS requests"}, angles{"GNSS angle port"}, gate{"DF gate"};
    parse_addr("127.0.0.1:5557", gnss.addr);
    parse_addr("127.0.0.1:5559", angles.addr);
    parse_addr("127.0.0.1:5811", gate.addr);
    double level_db = 40;
    bool dry = false;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto next = [&]() -> std::string { if (i + 1 >= argc) { std::fprintf(stderr, "%s needs a value\n", a.c_str()); std::exit(2); } return argv[++i]; };
        bool ok = true;
        if (a == "--gnss") ok = parse_addr(next(), gnss.addr);
        else if (a == "--angles") ok = parse_addr(next(), angles.addr);
        else if (a == "--df") ok = parse_addr(next(), gate.addr);
        else if (a == "--level-db") { level_db = std::atof(next().c_str()); ok = level_db > -50 && level_db < 200; }
        else if (a == "--dry") dry = true;
        else { std::fprintf(stderr, "usage: gnss_df_req [--gnss H:P] [--angles H:P] [--df H:P] [--level-db L] [--dry]\n"); return 2; }
        if (!ok) { std::fprintf(stderr, "bad value for %s\n", a.c_str()); return 2; }
    }
    say("gnss_df_req: GNSS jamming / spoofing (%s:%d) -> ModuleRequest src 1 GNSS -> DF gate %s:%d; bearings -> GNSS %s:%d; one request per crossing of %.1f dB%s",
        gnss.addr.host.c_str(), gnss.addr.port, gate.addr.host.c_str(), gate.addr.port, angles.addr.host.c_str(), angles.addr.port, level_db,
        dry ? " (dry run: nothing sent)" : "");

    std::map<std::string, Threat> threats;            // key: band label (+ frequency when GNSS gives no label)
    uint32_t seq = 0;
    long long sent = 0, answers = 0, forwarded = 0;
    auto request = [&](Threat& t, const char* why) {
        if (dry) { say("would request DF %.4f MHz (%s, %s)", t.cf / 1e6, t.band.c_str(), why); return; }
        if (!gate.up()) { say("DF %.4f MHz (%s) not sent: the DF gate is not connected", t.cf / 1e6, t.band.c_str()); return; }
        df::ModuleRequest mr;
        mr.cf_hz = std::round(t.cf);
        mr.src = df::SRC_GNSS;
        const auto pk = df::encode(mr, df::HeaderInfo{0, ++seq, 0});
        if (gate.send_all(pk.data(), pk.size())) { ++sent; say("%s %s %.4f MHz -> DF request #%u to the gate", why, t.band.c_str(), t.cf / 1e6, seq); }
    };

    double t_stat = now_s();
    while (!g_stop) {
        gnss.try_connect();
        angles.try_connect();
        if (!dry) gate.try_connect();
        std::vector<pollfd> pf;
        std::vector<Link*> who;
        for (Link* l : {&gnss, &angles, &gate}) if (l->up()) { pf.push_back({l->fd, POLLIN, 0}); who.push_back(l); }
        if (poll(pf.data(), pf.size(), 500) < 0 && !g_stop) continue;
        for (size_t i = 0; i < pf.size(); ++i) {
            if (!(pf[i].revents & (POLLIN | POLLHUP | POLLERR))) continue;
            Link& l = *who[i];
            if (!l.read_some()) continue;
            if (&l == &gnss) {                            // JSON lines from GNSS
                size_t nl;
                while ((nl = l.rx.find('\n')) != std::string::npos) {
                    const std::string line = l.rx.substr(0, nl);
                    l.rx.erase(0, nl + 1);
                    const std::string ev = str_field(line, "event"), band = str_field(line, "band");
                    const double f = num_field(line, "freqHz");
                    if (ev.empty() || !(f > 0)) continue;
                    const std::string key = band.empty() ? std::to_string((long long)std::llround(f / 1e5)) : band;
                    const double lvl = num_field(line, "levelDb");
                    Threat& t = threats[key];
                    if (t.band.empty()) t.band = key;
                    t.cf = f;
                    if (ev == "end" || !(lvl >= level_db)) {     // back to normal: the next crossing requests again
                        if (t.above) say("GNSS: %s %.4f MHz back to normal (%s, level %.1f dB) -> armed for the next crossing", key.c_str(), f / 1e6,
                                         ev == "end" ? "ended" : "below the threshold", lvl);
                        t.above = false;
                        t.level = lvl;
                        continue;
                    }
                    t.level = lvl;
                    if (t.above) continue;                         // still above: this crossing already has its request
                    t.above = true;
                    say("GNSS: %s %s %.4f MHz crossed %.1f dB (%s, level %.1f dB, confidence %.2f)", str_field(line, "type").c_str(), key.c_str(),
                        f / 1e6, level_db, str_field(line, "kind").c_str(), lvl, num_field(line, "confidence"));
                    request(t, "GNSS threshold crossing");
                }
                if (l.rx.size() > (1u << 20)) l.rx.clear();
            } else if (&l == &gate) {                     // the DF scheduler's answers, forwarded by the gate
                while (l.rx.size() >= df::kHeaderSize) {
                    uint32_t plen;
                    std::memcpy(&plen, l.rx.data() + 24, 4);
                    if (std::memcmp(l.rx.data(), "DFPK", 4) != 0 || plen > (64u << 20)) { l.drop("bad packet from the gate"); break; }
                    if (l.rx.size() < df::kHeaderSize + plen) break;
                    try {
                        const df::Packet p = df::decode((const uint8_t*)l.rx.data(), df::kHeaderSize + plen);
                        if (const df::P4* p4 = std::get_if<df::P4>(&p.body)) {
                            if (!std::isnan(p4->az_deg)) {
                                ++answers;
                                std::string band = "?";
                                for (auto& kv : threats) if (std::fabs(kv.second.cf - p4->cf_hz) < 1e6) band = kv.first;
                                char js[256];
                                std::snprintf(js, sizeof js, "{\"azDeg\":%.2f,\"elDeg\":%.2f,\"freqHz\":%.0f,\"band\":\"%s\"}\n",
                                              p4->az_deg, std::isnan(p4->el_deg) ? 0.0 : p4->el_deg, p4->cf_hz, band.c_str());
                                if (angles.send_all(js, std::strlen(js))) {
                                    ++forwarded;
                                    say("bearing %.4f MHz (%s): AZ %.1f EL %.1f deg -> GNSS window", p4->cf_hz / 1e6, band.c_str(), p4->az_deg, p4->el_deg);
                                } else say("bearing %.4f MHz AZ %.1f not delivered: GNSS angle port not connected", p4->cf_hz / 1e6, p4->az_deg);
                            }
                        }
                    } catch (const std::exception& e) {
                        say("packet from the gate not decoded: %s", e.what());
                    }
                    l.rx.erase(0, df::kHeaderSize + plen);
                }
            } else {
                l.rx.clear();                             // GNSS's angle port sends nothing back
            }
        }
        if (now_s() - t_stat >= 300) {
            size_t above = 0; for (auto& kv : threats) above += kv.second.above;
            say("status: %zu bands above the threshold, %lld requests sent, %lld bearings received, %lld forwarded to GNSS", above, sent, answers, forwarded);
            t_stat = now_s();
        }
    }
    say("stopped: %lld requests sent, %lld bearings received, %lld forwarded", sent, answers, forwarded);
    return 0;
}
