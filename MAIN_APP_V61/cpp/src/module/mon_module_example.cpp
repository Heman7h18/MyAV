// Reference module client: shows the buffer protocol a module speaks (PROTOCOL.md section 1).
//   mon_module_example --lane 0..3 [--name NAME] [--port BASE] [--count N] [--hold-ms MS] [--cf-min HZ --cf-max HZ]
// It connects to the lane's buffer, announces itself, then loops: send 'R' (ready to receive), read one
// EntryHeader (ready to send) + IQ, print CF / samples / mean power. --hold-ms keeps it busy after each entry so the
// scheduler's drop-and-count on a slow module can be seen. --cf-min/--cf-max: a module takes only the CFs it cares about.
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

#include "dsp.hpp"
#include "net.hpp"
#include "protocol.hpp"

int main(int argc, char** argv) {
    int lane = 0, base = mon::MODULE_BASE_PORT, count = 0, hold = 0;
    std::string name = "example", host = "127.0.0.1";
    double cfmin = 0, cfmax = 1e12;
    for (int i = 1; i < argc; i++) {
        auto arg = [&](const char* n) { return !std::strcmp(argv[i], n) && i + 1 < argc; };
        if (arg("--lane")) lane = std::atoi(argv[++i]);
        else if (arg("--name")) name = argv[++i];
        else if (arg("--port")) base = std::atoi(argv[++i]);
        else if (arg("--host")) host = argv[++i];
        else if (arg("--count")) count = std::atoi(argv[++i]);
        else if (arg("--hold-ms")) hold = std::atoi(argv[++i]);
        else if (arg("--cf-min")) cfmin = std::atof(argv[++i]);
        else if (arg("--cf-max")) cfmax = std::atof(argv[++i]);
        else { std::fprintf(stderr, "unknown or incomplete option: %s\n", argv[i]); return 2; }
    }
    if (lane < 0 || lane >= mon::NLANES) { std::fprintf(stderr, "--lane must be 0..3\n"); return 2; }
    const int port = base + mon::lane_port_offset(lane);   // lane 0 5301, 1 5302, 2 5304, 3 5303
    int fd = mon::tcp_connect_local(host, port);
    if (fd < 0) { std::fprintf(stderr, "cannot connect to %s:%d\n", host.c_str(), port); return 1; }
    mon::ModuleHello mh;
    std::strncpy(mh.name, name.c_str(), sizeof mh.name - 1);
    mon::StreamHello sh;
    if (!mon::send_all(fd, &mh, sizeof mh) || !mon::recv_all(fd, &sh, sizeof sh) || std::memcmp(sh.magic, "MONS", 4) != 0) {
        std::fprintf(stderr, "no StreamHello from the scheduler\n");
        return 1;
    }
    std::printf("[%s] lane %u  %.0f S/s  protocol v%u\n", name.c_str(), sh.lane, sh.samp_rate, sh.version);
    int got = 0;
    while (!count || got < count) {
        if (!mon::send_all(fd, &mon::RECV_READY, 1)) break;           // ready to receive ONE entry
        mon::EntryHeader h;
        if (!mon::recv_all(fd, &h, sizeof h) || std::memcmp(h.magic, "MONB", 4) != 0) break;   // ready to send
        std::vector<mon::cf32> iq(h.n);
        if (!mon::recv_all(fd, iq.data(), (size_t)h.n * sizeof(mon::cf32))) break;
        got++;
        if (h.cf_hz < cfmin || h.cf_hz > cfmax) continue;             // not this module's band
        double p = 0;
        for (const auto& s : iq) p += std::norm(s);
        std::printf("[%s] entry %d  CF %.4f MHz  %u samples  mean power %.1f dBFS\n", name.c_str(), got, h.cf_hz / 1e6, h.n,
                    10.0 * std::log10(p / (h.n ? h.n : 1) + 1e-15));
        std::fflush(stdout);
        if (hold) std::this_thread::sleep_for(std::chrono::milliseconds(hold));
    }
    mon::close_fd(fd);
    return 0;
}
