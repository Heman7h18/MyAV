// TEST ONLY - synthetic data, not part of the product.
// Stands in for the scheduler's dashboard feed (PROTOCOL.md section 2) so the Qt dashboard can be checked without a radio.
// Band names / CFs / dwells are the real plan (scan_plan.py); every level, spectrum, module count is SYNTHETIC.
//   dash_feed_fixture [--port P] [--garbage] [--drop-after SECONDS] [--period-ms N]
// Prints every control line it receives ("RX: GAIN 2 15.0"); GAIN / PIN / UNPIN change its synthetic state and show in status.
#include <arpa/inet.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#include "protocol.hpp"

struct B { const char* name; double cf, dwell; };
struct Ch { const char* name; const char* port; int looks; double frame_ms; double gain; std::vector<B> bands; };

static std::vector<Ch> plan() {
    return {
        {"Lane 0 Drone", "A/RX1", 38, 10108, 25,
         {{"Sub-GHz ISM 865.5", 865.5e6, 256}, {"DroneID 2401.0", 2401e6, 256}, {"WiFi2.4 ch1 2413.5", 2413.5e6, 256},
          {"WiFi5 ch36 5181.5", 5181.5e6, 256}, {"DroneID 5758.0", 5758e6, 256}, {"WiFi5 ch165 5826.5", 5826.5e6, 256}}},
        {"Lane 1 Terrestrial", "A/RX2", 42, 9156, 10,
         {{"D-STAR 145.0", 145.0e6, 50}, {"TETRA 420.0", 420.0e6, 142}, {"DMR 446.100", 446.1e6, 150}, {"P25 450.0", 450.0e6, 450},
          {"NXDN 451.0", 451.0e6, 200}, {"AIS 161.975", 161.975e6, 400}, {"ADS-B 1090", 1090e6, 400}}},
        {"Lane 2 Radar", "B/RX1", 5, 800, 25,
         {{"L 1200-1400", 1300e6, 150}, {"S 2700-3100", 2900e6, 150}, {"S 3000-3500", 3250e6, 150}, {"C 5140-5900", 5520e6, 150},
          {"C 5400-5900", 5650e6, 150}}},
        {"Lane 3 Cellular DL", "B/RX2", 9, 180, 25,
         {{"2G 925.2-934.8", 930e6, 10}, {"2G 935.2-959.8", 947.5e6, 10}, {"2G 1805-1880", 1842.5e6, 10}, {"B28 758-803", 780.5e6, 10},
          {"B5 869-894", 881.5e6, 10}, {"B8 925-960", 942.5e6, 10}, {"B1 2110-2170", 2140e6, 10}, {"B40 2300-2400", 2350e6, 10},
          {"n78 3300-3670", 3485e6, 10}}},
    };
}

static unsigned rng_state = 12345;
static double urand() { rng_state = rng_state * 1664525u + 1013904223u; return (rng_state >> 8) / 16777216.0; }
static double now_s() { using namespace std::chrono; return duration<double>(system_clock::now().time_since_epoch()).count(); }

struct Client { int fd; std::string rbuf; };

static void wr(int fd, const std::string& s) {
    size_t o = 0;
    while (o < s.size()) {
        ssize_t n = ::send(fd, s.data() + o, s.size() - o, MSG_NOSIGNAL);
        if (n <= 0) { if (errno == EAGAIN) { usleep(1000); continue; } return; }
        o += size_t(n);
    }
}

int main(int argc, char** argv) {
    int port = mon::FEED_PORT, period_ms = 150;
    bool garbage = false;
    double drop_after = 0;
    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--port") && i + 1 < argc) port = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--garbage")) garbage = true;
        else if (!strcmp(argv[i], "--drop-after") && i + 1 < argc) drop_after = atof(argv[++i]);
        else if (!strcmp(argv[i], "--period-ms") && i + 1 < argc) period_ms = atoi(argv[++i]);
        else { fprintf(stderr, "usage: dash_feed_fixture [--port P] [--garbage] [--drop-after S] [--period-ms N]\n"); return 2; }
    }
    fprintf(stderr, "TEST ONLY - synthetic data, not part of the product (port %d%s)\n", port, garbage ? ", garbage injection on" : "");
    std::vector<Ch> P = plan();
    double gain[4], over[4] = {-1, -1, -1, -1};
    std::string pin[4];
    for (int i = 0; i < 4; ++i) gain[i] = P[i].gain;

    int ls = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons(uint16_t(port));
    inet_pton(AF_INET, "127.0.0.1", &a.sin_addr);
    if (bind(ls, (sockaddr*)&a, sizeof a) || listen(ls, 4)) { perror("bind/listen"); return 1; }
    fcntl(ls, F_SETFL, O_NONBLOCK);
    (void)over;

    std::vector<Client> cl;
    const double t0 = now_s();
    double nextLook = t0, nextSec = t0;
    int idx[4] = {0, 0, 0, 0}, frame[4] = {0, 0, 0, 0}, lookNo = 0;
    long sent[3] = {0, 0, 0}, drops[3] = {0, 0, 0};

    auto bcast = [&](const std::string& s) { for (auto& c : cl) wr(c.fd, s); };
    auto plan_msgs = [&](int fd) {
        char b[256];
        snprintf(b, sizeof b, "{\"type\":\"hello\",\"ver\":2,\"nlanes\":4,\"samp_rate\":1000000,\"switch_ms\":10}\n");
        wr(fd, b);
        for (int c = 0; c < 4; ++c) {
            std::string s = "{\"type\":\"plan\",\"lane\":" + std::to_string(c) + ",\"name\":\"" + P[c].name + "\",\"port\":\"" + P[c].port +
                            "\",\"frame_looks\":" + std::to_string(P[c].looks) + ",\"frame_ms\":" + std::to_string(int(P[c].frame_ms)) + ",\"bands\":[";
            for (size_t k = 0; k < P[c].bands.size(); ++k) {
                snprintf(b, sizeof b, "%s{\"name\":\"%s\",\"cf\":%.0f,\"dwell\":%.0f,\"bw\":1000000,\"gain\":%.0f}", k ? "," : "",
                         P[c].bands[k].name, P[c].bands[k].cf, P[c].bands[k].dwell, P[c].gain);
                s += b;
            }
            wr(fd, s + "]}\n");
        }
    };
    auto look_line = [&](int c, int k, bool nulls) {
        const B& bd = P[c].bands[size_t(k)];
        const bool act = !nulls && ((lookNo + c) % 7 == 0);
        std::string sp;
        double peak = -200, tone_bin = 128 + 40 + 11 * k;
        for (int i = 0; i < 256; ++i) {
            double v = -95 + 4 * urand();
            if (act) v = std::max(v, -55 - 0.8 * std::fabs(i - tone_bin) * 4 + 2 * urand());
            if (i > 0 && i != 128 && v > peak) peak = v;
            char t[24];
            snprintf(t, sizeof t, "%s%.1f", i ? "," : "", v);
            sp += t;
        }
        char hd[700];
        std::string nb = act ? "\"nb_active\":true,\"nb_db\":" + std::to_string(28.5) + ",\"nb_mhz\":" +
                                  std::to_string((bd.cf + (tone_bin - 128) / 256.0 * 1e6) / 1e6) + ",\"nb_dbfs\":-55.0,\"nb_bw_khz\":12.0"
                             : "\"nb_active\":false,\"nb_db\":null,\"nb_mhz\":null,\"nb_dbfs\":null,\"nb_bw_khz\":null";
        snprintf(hd, sizeof hd,
                 "{\"type\":\"look\",\"lane\":%d,\"band\":\"%s\",\"cf\":%.0f,\"idx\":%d,\"frame\":%d,\"peak\":%s,\"floor\":-82.5,\"active\":%s,"
                 "\"power_on\":%s,%s,\"gain\":%.1f,\"dwell\":%.0f,\"lo_locked\":%s,\"time\":%.3f,\"span_hz\":1000000,",
                 c, bd.name, bd.cf, k, frame[c], nulls ? "null" : std::to_string(peak).c_str(), act ? "true" : "false", act ? "true" : "false",
                 nb.c_str(), gain[c], bd.dwell, nulls ? "null" : "true", now_s());
        return std::string(hd) + "\"spec\":[" + sp + "]}\n";
    };

    for (;;) {
        const double t = now_s();
        if (drop_after > 0 && t - t0 >= drop_after) {
            fprintf(stderr, "dropping all clients and exiting (--drop-after)\n");
            for (auto& c : cl) close(c.fd);
            close(ls);
            return 0;
        }
        std::vector<pollfd> pf{{ls, POLLIN, 0}};
        for (auto& c : cl) pf.push_back({c.fd, POLLIN, 0});
        poll(pf.data(), nfds_t(pf.size()), 20);
        if (pf[0].revents & POLLIN) {
            int fd = accept(ls, nullptr, nullptr);
            if (fd >= 0) {
                fcntl(fd, F_SETFL, O_NONBLOCK);
                cl.push_back({fd, ""});
                plan_msgs(fd);
                fprintf(stderr, "client connected\n");
            }
        }
        for (size_t i = 0; i < cl.size();) {
            bool dead = false;
            if (pf[i + 1].revents & (POLLIN | POLLHUP | POLLERR)) {
                char b[512];
                ssize_t n = recv(cl[i].fd, b, sizeof b, 0);
                if (n <= 0 && errno != EAGAIN) dead = true;
                else if (n > 0) {
                    cl[i].rbuf.append(b, size_t(n));
                    size_t nl;
                    while ((nl = cl[i].rbuf.find('\n')) != std::string::npos) {
                        std::string ln = cl[i].rbuf.substr(0, nl);
                        cl[i].rbuf.erase(0, nl + 1);
                        printf("RX: %s\n", ln.c_str());
                        fflush(stdout);
                        int c = 0;
                        double g = 0;
                        char nm[128] = "";
                        if (sscanf(ln.c_str(), "GAIN %d %lf", &c, &g) == 2 && c >= 0 && c <= 3) gain[c] = g;
                        else if (sscanf(ln.c_str(), "GAIN %d AUTO", &c) == 1 && c >= 0 && c <= 3) gain[c] = P[c].gain;
                        else if (sscanf(ln.c_str(), "PIN %d %127[^\n]", &c, nm) == 2 && c >= 0 && c <= 3) pin[c] = nm;
                        else if (sscanf(ln.c_str(), "UNPIN %d", &c) == 1 && c >= 0 && c <= 3) pin[c].clear();
                    }
                }
            }
            if (dead) { close(cl[i].fd); cl.erase(cl.begin() + long(i)); fprintf(stderr, "client gone\n"); pf.erase(pf.begin() + long(i) + 1); }
            else ++i;
        }
        if (cl.empty()) continue;
        if (t >= nextLook) {
            nextLook = t + period_ms / 1000.0;
            ++lookNo;
            for (int c = 0; c < 4; ++c) {
                int k = idx[c];
                if (!pin[c].empty()) {
                    for (size_t j = 0; j < P[c].bands.size(); ++j) if (pin[c] == P[c].bands[j].name) k = int(j);
                }
                bcast(look_line(c, k, false));
                if (pin[c].empty() && ++idx[c] >= int(P[c].bands.size())) { idx[c] = 0; ++frame[c]; }
            }
            if (garbage && lookNo % 10 == 0) {
                bcast("this is not json at all\n");
                bcast("{bad json\n");
                bcast("[1,2,3]\n");
                bcast("{\"type\":\"zzz\",\"x\":1}\n");
                bcast("{\"type\":\"look\",\"lane\":9,\"band\":\"x\"}\n");
                bcast("{\"type\":\"look\",\"lane\":2}\n");                              // look with every field missing
                bcast(look_line(0, 1, true));                                          // nulls: peak / lo_locked
                std::string full = look_line(2, 0, false);                             // one valid line, split in two writes
                bcast(full.substr(0, full.size() / 2));
                usleep(40000);
                bcast(full.substr(full.size() / 2));
            }
        }
        if (t >= nextSec) {
            nextSec = t + 1.0;
            sent[0] += 7; sent[1] += 5; sent[2] += 5; if (lookNo % 13 == 0) { ++drops[0]; }
            char b[512];
            snprintf(b, sizeof b, "{\"type\":\"modules\",\"lane\":1,\"clients\":[{\"name\":\"example-a\",\"sent\":%ld,\"drops\":%ld}]}\n", sent[0], drops[0]);
            bcast(b);
            snprintf(b, sizeof b, "{\"type\":\"modules\",\"lane\":2,\"clients\":[{\"name\":\"example-b\",\"sent\":%ld,\"drops\":%ld},{\"name\":\"example-c\",\"sent\":%ld,\"drops\":%ld}]}\n", sent[1], drops[1], sent[2], drops[2]);
            bcast(b);
            bcast("{\"type\":\"modules\",\"lane\":3,\"clients\":[]}\n");
            bcast("{\"type\":\"modules\",\"lane\":4,\"clients\":[]}\n");
            std::string pj = "[", gj = "[", pg = "[";
            for (int c = 0; c < 4; ++c) {
                char g[40];
                snprintf(g, sizeof g, "%s%.1f", c ? "," : "", gain[c]);
                gj += g;
                snprintf(g, sizeof g, "%s%.1f", c ? "," : "", P[c].gain);
                pg += g;
                pj += std::string(c ? "," : "") + "\"" + pin[c] + "\"";
            }
            snprintf(b, sizeof b, "{\"type\":\"status\",\"uptime\":%.1f,\"overflows\":0,\"gain\":%s],\"pin\":%s],\"plan_gain\":%s]}\n", t - t0,
                     gj.c_str(), pj.c_str(), pg.c_str());
            bcast(b);
        }
    }
}
