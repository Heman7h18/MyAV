// Offline ceiling of UHD 3.15's own UDP transport (the layer under rx_streamer::recv) on one pinned core: loopback,
// no USRP, no root. Receiver = uhd::transport::udp_zero_copy, get_recv_buff() + release per packet (exactly what the
// X300 rx path does per frame); senders = K pinned threads sending 1416 B datagrams from the "device" port.
// Does NOT include the CHDR packet handler / converter / flow-control acks above it.
// usage: uhd_xport_ceiling <rx_core> <seconds> <tx_core>...
#include <uhd/transport/udp_zero_copy.hpp>
#include <arpa/inet.h>
#include <pthread.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>
static std::atomic<bool> run{true}; static std::atomic<unsigned long> sent{0};
static void pin(int c) { cpu_set_t s; CPU_ZERO(&s); CPU_SET(c, &s); pthread_setaffinity_np(pthread_self(), sizeof s, &s); }
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
static double cpu_s() { rusage r; getrusage(RUSAGE_THREAD, &r); return r.ru_utime.tv_sec + r.ru_stime.tv_sec + 1e-6 * (r.ru_utime.tv_usec + r.ru_stime.tv_usec); }
int main(int argc, char** argv) {
    if (argc < 4) { std::fprintf(stderr, "usage: uhd_xport_ceiling <rx_core> <seconds> <tx_core>...\n"); return 1; }
    const int rc = std::atoi(argv[1]); const double T = std::atof(argv[2]); const int DEV_PORT = 47200;
    pin(rc);
    uhd::transport::zero_copy_xport_params p; p.recv_frame_size = 1472; p.send_frame_size = 1472; p.num_recv_frames = 32; p.num_send_frames = 32;
    uhd::transport::udp_zero_copy::buff_params bp;
    auto x = uhd::transport::udp_zero_copy::make("127.0.0.1", std::to_string(DEV_PORT), p, bp, uhd::device_addr_t("recv_buff_size=100000000"));
    const uint16_t lp = x->get_local_port();
    std::vector<std::thread> tx;
    for (int i = 3; i < argc; ++i) tx.emplace_back([=] {
        pin(std::atoi(argv[i]));
        int s = socket(AF_INET, SOCK_DGRAM, 0); int one = 1; setsockopt(s, SOL_SOCKET, SO_REUSEPORT, &one, sizeof one);
        sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(DEV_PORT); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        if (bind(s, (sockaddr*)&a, sizeof a)) { perror("bind"); return; }
        sockaddr_in d = a; d.sin_port = htons(lp); connect(s, (sockaddr*)&d, sizeof d);
        static char buf[1416]; mmsghdr m[64]; iovec v[64];
        for (int k = 0; k < 64; ++k) { v[k] = { buf, 1416 }; std::memset(&m[k], 0, sizeof m[k]); m[k].msg_hdr.msg_iov = &v[k]; m[k].msg_hdr.msg_iovlen = 1; }
        while (run) { int n = sendmmsg(s, m, 64, 0); if (n > 0) sent += n; }
    });
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
    unsigned long got = 0, s0 = sent; const double c0 = cpu_s(), t0 = now();
    while (now() - t0 < T) { auto b = x->get_recv_buff(0.1); if (b) ++got; }
    const double dt = now() - t0, cpu = cpu_s() - c0; const unsigned long sn = sent - s0;
    run = false; for (auto& t : tx) t.join();
    std::printf("rx core %2d UHD get_recv_buff senders %zu: received %8.0f pkt/s (sent %8.0f pkt/s, %4.1f %% not received)  rx cpu %3.0f %%  = %.2f Gb/s on 10GbE wire (sock buf %zu B)\n",
                rc, tx.size(), got / dt, sn / dt, 100.0 * (1.0 - double(got) / (sn ? sn : 1)), 100.0 * cpu / dt, got / dt * 1482 * 8e-9, bp.recv_buff_size);
}
