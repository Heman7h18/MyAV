// Offline: UHD 3.15 X300 RX transport as eth_manager.cpp builds it = udp_zero_copy (num_recv_frames N) wrapped in
// zero_copy_recv_offload (its own "zero_copy_recv" thread, inbox depth N). Consumer = get_recv_buff + release.
// usage: offload_ceiling <consumer_core> <offload_core|-1> <seconds> <N> <tx_core>...
// build: g++ -std=c++14 -O2 -pthread offload_ceiling.cpp -o offload_ceiling -Iinc -I$R/include -L$R/lib -luhd -lboost_system -Wl,-rpath,$R/lib
//        (R = ~/miniforge3/envs/rfnoc3; inc/ = the UHD-3.15.LTS public header zero_copy_recv_offload.hpp, not shipped by conda)
#include <uhd/transport/udp_zero_copy.hpp>
#include <uhd/transport/zero_copy_recv_offload.hpp>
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
static void pin(int c) { if (c < 0) return; cpu_set_t s; CPU_ZERO(&s); CPU_SET(c, &s); pthread_setaffinity_np(pthread_self(), sizeof s, &s); }
static double now() { return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count(); }
static double cpu_s(int who) { rusage r; getrusage(who, &r); return r.ru_utime.tv_sec + r.ru_stime.tv_sec + 1e-6 * (r.ru_utime.tv_usec + r.ru_stime.tv_usec); }
int main(int argc, char** argv) {
    if (argc < 6) { std::fprintf(stderr, "usage: offload_ceiling <consumer_core> <offload_core|-1> <seconds> <N> <tx_core>...\n"); return 1; }
    const int cc = std::atoi(argv[1]), oc = std::atoi(argv[2]); const double T = std::atof(argv[3]); const size_t N = std::atoi(argv[4]);
    const int DEV_PORT = 47200;
    uhd::transport::zero_copy_if::sptr x; uint16_t lp = 0; size_t sb = 0;
    std::thread mk([&] {   // the offload thread inherits this thread's affinity (in the host: get_rx_stream's thread)
        pin(oc);
        uhd::transport::zero_copy_xport_params p; p.recv_frame_size = 8000; p.send_frame_size = 8000; p.num_recv_frames = N; p.num_send_frames = 32;
        uhd::transport::udp_zero_copy::buff_params bp;
        auto u = uhd::transport::udp_zero_copy::make("127.0.0.1", std::to_string(DEV_PORT), p, bp, uhd::device_addr_t("recv_buff_size=100000000"));
        lp = u->get_local_port(); sb = bp.recv_buff_size;
        x = uhd::transport::zero_copy_recv_offload::make(u, 0.1);
    });
    mk.join();
    pin(cc);
    std::vector<std::thread> tx;
    for (int i = 5; i < argc; ++i) tx.emplace_back([=] {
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
    unsigned long got = 0, s0 = sent; const double c0 = cpu_s(RUSAGE_THREAD), p0 = cpu_s(RUSAGE_SELF), t0 = now();
    while (now() - t0 < T) { auto b = x->get_recv_buff(0.1); if (b) ++got; }
    const double dt = now() - t0, cpu = cpu_s(RUSAGE_THREAD) - c0, pcpu = cpu_s(RUSAGE_SELF) - p0; const unsigned long sn = sent - s0;
    run = false; for (auto& t : tx) t.join();
    std::printf("N %5zu consumer core %2d offload core %3d: %8.0f pkt/s received of %8.0f sent  consumer cpu %3.0f %%  process cpu %4.0f %% (incl. senders)  sockbuf %zu\n",
                N, cc, oc, got / dt, sn / dt, 100.0 * cpu / dt, 100.0 * pcpu / dt, sb);
    x.reset();
}
