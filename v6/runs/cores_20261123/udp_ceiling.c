// Offline per-core UDP receive ceiling on this PC (loopback, no USRP, no root). One receiver thread pinned to core R
// does what UHD 3.15's transport does per packet (one recv() of a <=1472 B datagram) or, with -m, recvmmsg(32);
// K sender threads pinned to other cores blast 1416 B datagrams (= one full v6 gate packet). Prints received pkt/s,
// receiver CPU %, and the equivalent 10 GbE wire rate (1482 B per packet on the wire).
// usage: udp_ceiling <rx_core> <seconds> <mmsg 0|1> <tx_core>...
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>
static atomic_int run = 1; static atomic_ulong sent = 0; static int port = 47100;
static void pin(int c) { if (c < 0) return; cpu_set_t s; CPU_ZERO(&s); CPU_SET(c, &s); pthread_setaffinity_np(pthread_self(), sizeof s, &s); }
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
static void* tx(void* a) {
    pin((int)(long)a);
    int s = socket(AF_INET, SOCK_DGRAM, 0); struct sockaddr_in d = { .sin_family = AF_INET, .sin_port = htons(port) };
    d.sin_addr.s_addr = htonl(INADDR_LOOPBACK); connect(s, (void*)&d, sizeof d);
    static char buf[1416]; struct mmsghdr m[64]; struct iovec v[64];
    for (int i = 0; i < 64; ++i) { v[i].iov_base = buf; v[i].iov_len = 1416; memset(&m[i], 0, sizeof m[i]); m[i].msg_hdr.msg_iov = &v[i]; m[i].msg_hdr.msg_iovlen = 1; }
    while (run) { int n = sendmmsg(s, m, 64, 0); if (n > 0) sent += n; }
    return 0;
}
int main(int argc, char** argv) {
    if (argc < 5) { fprintf(stderr, "usage: udp_ceiling <rx_core> <seconds> <mmsg 0|1> <tx_core>...\n"); return 1; }
    int rc = atoi(argv[1]); double T = atof(argv[2]); int mm = atoi(argv[3]);
    pin(rc);
    int s = socket(AF_INET, SOCK_DGRAM, 0); int sz = 100000000; setsockopt(s, SOL_SOCKET, SO_RCVBUF, &sz, sizeof sz);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(port) }; a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(s, (void*)&a, sizeof a)) { perror("bind"); return 1; }
    struct timeval to = { 0, 100000 }; setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &to, sizeof to);
    pthread_t t[32]; int k = 0;
    for (int i = 4; i < argc && k < 32; ++i) pthread_create(&t[k++], 0, tx, (void*)(long)atoi(argv[i]));
    static char rb[32][1472]; struct mmsghdr m[32]; struct iovec v[32];
    for (int i = 0; i < 32; ++i) { v[i].iov_base = rb[i]; v[i].iov_len = 1472; memset(&m[i], 0, sizeof m[i]); m[i].msg_hdr.msg_iov = &v[i]; m[i].msg_hdr.msg_iovlen = 1; }
    usleep(300000);                                    // warm up, then measure
    unsigned long got = 0, s0 = sent; struct rusage r0, r1; getrusage(RUSAGE_THREAD, &r0); double t0 = now();
    while (now() - t0 < T) {
        if (mm) { int n = recvmmsg(s, m, 32, 0, 0); if (n > 0) got += n; }
        else    { if (recv(s, rb[0], 1472, 0) > 0) ++got; }
    }
    double dt = now() - t0; unsigned long sn = sent - s0; getrusage(RUSAGE_THREAD, &r1);
    double cpu = (r1.ru_utime.tv_sec - r0.ru_utime.tv_sec + r1.ru_stime.tv_sec - r0.ru_stime.tv_sec)
               + 1e-6 * (r1.ru_utime.tv_usec - r0.ru_utime.tv_usec + r1.ru_stime.tv_usec - r0.ru_stime.tv_usec);
    run = 0; for (int i = 0; i < k; ++i) pthread_join(t[i], 0);
    printf("rx core %2d %-8s senders %d: received %8.0f pkt/s (sent %8.0f pkt/s, %4.1f %% not received)  rx cpu %3.0f %%  = %.2f Gb/s on 10GbE wire\n",
           rc, mm ? "recvmmsg" : "recv", k, got / dt, sn / dt, 100.0 * (1.0 - (double)got / (sn ? sn : 1)), 100.0 * cpu / dt, got / dt * 1482 * 8e-9);
    return 0;
}
