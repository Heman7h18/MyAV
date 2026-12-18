// Offline test of ModuleServer's credit-bounded queue (2026-12-16). Private port 6402.
#include "module_server.hpp"
#include "protocol.hpp"
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>
#include <cstdio>
#include <cstring>
#include <thread>
#include <vector>
using namespace mon;
static bool rx(int fd, void* p, size_t n) { char* b = (char*)p; while (n) { ssize_t k = recv(fd, b, n, 0); if (k <= 0) return false; b += k; n -= k; } return true; }
static int client(int credits) {
    int fd = socket(AF_INET, SOCK_STREAM, 0); sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons(6402); a.sin_addr.s_addr = htonl(0x7f000001);
    if (connect(fd, (sockaddr*)&a, sizeof a)) return -1;
    char hello[32] = "MODT"; std::strncpy(hello + 4, "mq_test", 27); send(fd, hello, 32, 0);
    StreamHello h; rx(fd, &h, sizeof h);
    std::vector<char> c(credits, 'R'); send(fd, c.data(), c.size(), 0);
    return fd;
}
// publish `burst` entries back to back while the client reads nothing, then read them all (crediting each) -> (received, gap flags)
static void run(int credits, int burst, int* got, int* gaps, uint64_t* drops) {
    ModuleServer ms(1, 6402, 1e6); ms.start();
    int fd = client(credits);
    std::this_thread::sleep_for(std::chrono::milliseconds(200));            // hello + credits reach the server
    for (int i = 0; i < burst; i++) ms.publish(100e6 + i, IqPtr(new std::vector<cf32>(20000)), 0, 0);
    *got = *gaps = 0;
    timeval tv{0, 300000}; setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    std::vector<cf32> buf;
    for (;;) {
        TimedEntryHeader e; if (!rx(fd, &e, sizeof e)) break;
        buf.resize(e.n); if (!rx(fd, buf.data(), e.n * sizeof(cf32))) break;
        ++*got; if (e.flags & ENTRY_RADIO_GAP) ++*gaps; send(fd, "R", 1, 0);
    }
    *drops = 0; for (auto& m : ms.clients()) *drops += m.drops;
    close(fd); ms.stop();
}
int main() {
    int fails = 0, got, gaps; uint64_t drops;
    run(1, 20, &got, &gaps, &drops);  std::printf("1 credit, burst 20:   received %d, drops %llu (old behaviour: 1 received, 19 dropped)\n", got, (unsigned long long)drops);
    fails += !(got == 1 && drops == 19);
    run(16, 16, &got, &gaps, &drops); std::printf("16 credits, burst 16: received %d, gaps %d, drops %llu (want 16, 0, 0)\n", got, gaps, (unsigned long long)drops);
    fails += !(got == 16 && gaps == 0 && drops == 0);
    run(16, 20, &got, &gaps, &drops); std::printf("16 credits, burst 20: received %d, drops %llu (want 16, 4)\n", got, (unsigned long long)drops);
    fails += !(got == 16 && drops == 4);
    std::printf("%s\n", fails ? "FAIL" : "ALL PASS");
    return fails;
}
