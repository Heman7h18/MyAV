// imsi_df_req (MAIN_APP_V61, 2026-12-15, HemP: "DF requests are not coming from IMSI"): the IMSI module's direction-finding alerts
// -> the DF request gate.
//
//   list_monitor (modules/cellular)  connects to scheduler_address = tcp://127.0.0.1:5700 and writes one JSON line per alert:
//   {"source":7,"center_freq_hz":875300000}  -- sent when a scanned channel's IMSI-exposure ratio is above 0 and at least the
//   dashboard's Alert threshold (scheduler_min_ratio), once per scan of that channel (README section 14 of the IMSI zip)
//        -> this program (listens) -> ModuleRequest(cf, src 7 = IMSI) -> df_gate :5811 (Approve / AUTO, priority)
//   The gate forwards the DF answers here; IMSI has no angle input, so P4 bearings are only logged.
// One alert = one request (no repeats). The gate link reconnects by itself.
//   --listen H:P [127.0.0.1:5700]  --df H:P [127.0.0.1:5811]  --dry (log, send nothing)
#include "df_packets.hpp"

#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cerrno>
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


static double num_field(const std::string& j, const char* k) {
    std::smatch m;
    std::regex re(std::string("\"") + k + "\"\\s*:\\s*(-?[0-9.eE+-]+)");
    return std::regex_search(j, m, re) ? std::atof(m[1].str().c_str()) : NAN;
}

int main(int argc, char** argv) {
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    std::signal(SIGPIPE, SIG_IGN);
    Addr lis;
    parse_addr("127.0.0.1:5700", lis);
    Link gate{"DF gate"};
    parse_addr("127.0.0.1:5811", gate.addr);
    bool dry = false;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto next = [&]() -> std::string { if (i + 1 >= argc) { std::fprintf(stderr, "%s needs a value\n", a.c_str()); std::exit(2); } return argv[++i]; };
        bool ok = true;
        if (a == "--listen") ok = parse_addr(next(), lis);
        else if (a == "--df") ok = parse_addr(next(), gate.addr);
        else if (a == "--dry") dry = true;
        else { std::fprintf(stderr, "usage: imsi_df_req [--listen H:P] [--df H:P] [--dry]\n"); return 2; }
        if (!ok) { std::fprintf(stderr, "bad value for %s\n", a.c_str()); return 2; }
    }
    const int srv = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    sockaddr_in sa{};
    sa.sin_family = AF_INET;
    sa.sin_port = htons((uint16_t)lis.port);
    if (inet_pton(AF_INET, lis.host.c_str(), &sa.sin_addr) != 1 || bind(srv, (sockaddr*)&sa, sizeof sa) != 0 || listen(srv, 4) != 0) {
        say("cannot listen on %s:%d: %s", lis.host.c_str(), lis.port, std::strerror(errno));
        return 1;
    }
    say("imsi_df_req: IMSI alerts (list_monitor -> %s:%d) -> ModuleRequest src 7 IMSI -> DF gate %s:%d%s", lis.host.c_str(), lis.port,
        gate.addr.host.c_str(), gate.addr.port, dry ? " (dry run: nothing sent)" : "");

    struct Client { int fd; std::string rx; };
    std::vector<Client> clients;
    uint32_t seq = 0;
    long long alerts = 0, sent = 0, answers = 0;
    double t_stat = now_s();
    while (!g_stop) {
        if (!dry) gate.try_connect();
        std::vector<pollfd> pf{{srv, POLLIN, 0}};
        if (gate.up()) pf.push_back({gate.fd, POLLIN, 0});
        const size_t c0 = pf.size();
        for (auto& c : clients) pf.push_back({c.fd, POLLIN, 0});
        if (poll(pf.data(), pf.size(), 500) < 0) continue;
        if (pf[0].revents & POLLIN) {
            const int c = accept(srv, nullptr, nullptr);
            if (c >= 0) { clients.push_back({c, {}}); say("IMSI module connected"); }
        }
        if (gate.up() && c0 == 2 && (pf[1].revents & (POLLIN | POLLHUP | POLLERR)) && gate.read_some()) {
            while (gate.rx.size() >= df::kHeaderSize) {               // the DF answers, forwarded by the gate: logged
                uint32_t plen;
                std::memcpy(&plen, gate.rx.data() + 24, 4);
                if (std::memcmp(gate.rx.data(), "DFPK", 4) != 0 || plen > (64u << 20)) { gate.drop("bad packet from the gate"); break; }
                if (gate.rx.size() < df::kHeaderSize + plen) break;
                try {
                    const df::Packet p = df::decode((const uint8_t*)gate.rx.data(), df::kHeaderSize + plen);
                    if (const df::P4* p4 = std::get_if<df::P4>(&p.body))
                        if (!std::isnan(p4->az_deg)) { ++answers; say("bearing %.4f MHz: AZ %.1f EL %.1f deg", p4->cf_hz / 1e6, p4->az_deg, p4->el_deg); }
                } catch (const std::exception& e) { say("packet from the gate not decoded: %s", e.what()); }
                gate.rx.erase(0, df::kHeaderSize + plen);
            }
        }
        for (size_t i = c0; i < pf.size(); ++i) {
            Client& c = clients[i - c0];
            if (!(pf[i].revents & (POLLIN | POLLHUP | POLLERR))) continue;
            char buf[4096];
            const ssize_t r = recv(c.fd, buf, sizeof buf, 0);
            if (r <= 0) { close(c.fd); c.fd = -1; say("IMSI module disconnected"); continue; }
            c.rx.append(buf, (size_t)r);
            size_t nl;
            while ((nl = c.rx.find('\n')) != std::string::npos) {
                const std::string line = c.rx.substr(0, nl);
                c.rx.erase(0, nl + 1);
                const double f = num_field(line, "center_freq_hz");
                if (!(f > 0)) { say("IMSI line ignored (no center_freq_hz): %.120s", line.c_str()); continue; }
                ++alerts;
                if (dry) { say("IMSI alert %.4f MHz -> would request DF", f / 1e6); continue; }
                if (!gate.up()) { say("IMSI alert %.4f MHz NOT sent: the DF gate is not connected", f / 1e6); continue; }
                df::ModuleRequest mr;
                mr.cf_hz = std::round(f);
                mr.src = df::SRC_IMSI;
                const auto pk = df::encode(mr, df::HeaderInfo{0, ++seq, 0});
                if (gate.send_all(pk.data(), pk.size())) { ++sent; say("IMSI alert %.4f MHz -> DF request #%u to the gate", f / 1e6, seq); }
            }
            if (c.rx.size() > (1u << 20)) c.rx.clear();
        }
        clients.erase(std::remove_if(clients.begin(), clients.end(), [](const Client& c) { return c.fd < 0; }), clients.end());
        if (now_s() - t_stat >= 300) { say("status: %lld IMSI alerts, %lld DF requests sent, %lld bearings", alerts, sent, answers); t_stat = now_s(); }
    }
    say("stopped: %lld IMSI alerts, %lld DF requests sent, %lld bearings", alerts, sent, answers);
    return 0;
}
