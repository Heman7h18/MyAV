// TEST ONLY: a stand-in for mon_scheduler with four behaviours, so the supervisor can be tested without a radio.
//   crash  : one heartbeat, then exits with code 3
//   silent : one heartbeat, then stops talking and hangs
//   wedge  : keeps talking, but its heartbeat says a scan thread is 40 s old
//   good   : a normal heartbeat every 0.3 s
#include <unistd.h>
#include <cstdio>
#include <cstring>
int main(int argc, char** argv) {
    const char* m = argc > 1 ? argv[1] : "good";
    if (!std::strcmp(m, "crash")) { std::printf("[hb] alive  oldest=lane 0 0.1s\n"); std::fflush(stdout); usleep(300000); return 3; }
    if (!std::strcmp(m, "silent")) { std::printf("[hb] alive  oldest=lane 0 0.1s\n"); std::fflush(stdout); pause(); return 0; }
    for (;;) {
        std::printf("[hb] alive  oldest=lane %d %.1fs overflows=0\n", std::strcmp(m, "wedge") ? 3 : 2, std::strcmp(m, "wedge") ? 0.2 : 40.0);
        std::fflush(stdout);
        usleep(300000);
    }
}
