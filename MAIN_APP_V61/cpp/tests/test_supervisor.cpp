// TEST: mon_supervisor restarts a crashing, a silent and a wedged-scan-thread scheduler, leaves a healthy one alone, mirrors the
// scheduler's output into its log, and stops its child on SIGTERM. The schedulers are stubs (test_stub_scheduler); the
// supervisor's timings are shortened with --grace / --stall / --max-age.   test_supervisor SUPERVISOR STUB
#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>
#include <string>
#include <thread>

static int g_fail = 0;
#define CHECK(cond, ...) do { bool ok_ = (cond); std::printf("  [%s] ", ok_ ? "PASS" : "FAIL"); std::printf(__VA_ARGS__); std::printf("\n"); if (!ok_) g_fail++; } while (0)

static int count(const std::string& s, const std::string& pat) {
    int n = 0;
    for (size_t p = s.find(pat); p != std::string::npos; p = s.find(pat, p + 1)) n++;
    return n;
}

struct Run { std::string out, log; long last_pid = 0; };

static Run run(const std::string& sup, const std::string& stub, const std::string& mode, int seconds) {
    std::string logf = "supervisor_" + mode + ".log";
    int pf[2];
    if (pipe(pf) != 0) std::exit(2);
    pid_t p = fork();
    if (p == 0) {
        dup2(pf[1], 1); dup2(pf[1], 2); close(pf[0]); close(pf[1]);
        execl(sup.c_str(), sup.c_str(), "--scheduler", stub.c_str(), "--log", logf.c_str(), "--grace", "1", "--stall", "1",
              "--max-age", "1.5", "--hb-age", "15", "--", mode.c_str(), (char*)nullptr);
        _exit(127);
    }
    close(pf[1]);
    fcntl(pf[0], F_SETFL, O_NONBLOCK);
    Run r;
    auto end = std::chrono::steady_clock::now() + std::chrono::seconds(seconds);
    char b[4096];
    while (std::chrono::steady_clock::now() < end) {
        ssize_t k;
        while ((k = read(pf[0], b, sizeof b)) > 0) r.out.append(b, (size_t)k);
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
    kill(p, SIGTERM);
    waitpid(p, nullptr, 0);
    ssize_t k;
    while ((k = read(pf[0], b, sizeof b)) > 0) r.out.append(b, (size_t)k);
    close(pf[0]);
    std::ifstream lf(logf);
    std::stringstream ss;
    ss << lf.rdbuf();
    r.log = ss.str();
    size_t q = r.out.rfind("pid=");
    if (q != std::string::npos) r.last_pid = std::atol(r.out.c_str() + q + 4);
    return r;
}

int main(int argc, char** argv) {
    if (argc < 3) return 2;
    const std::string sup = argv[1], stub = argv[2];
    const char* S = "started mon_scheduler";
    {
        Run r = run(sup, stub, "crash", 9);
        CHECK(count(r.out, S) >= 3 && r.out.find("restart in 4s") != std::string::npos,
              "a crashing scheduler is restarted with a growing pause (%d starts)", count(r.out, S));
    }
    {
        Run r = run(sup, stub, "silent", 9);
        CHECK(r.out.find("stalled") != std::string::npos && count(r.out, S) >= 2, "a silent scheduler is declared stalled and restarted");
    }
    {
        Run r = run(sup, stub, "wedge", 8);
        CHECK(r.out.find("RESTART") != std::string::npos && count(r.out, S) >= 2,
              "a scheduler whose scan thread reports 40 s is restarted although it talks");
    }
    {
        Run r = run(sup, stub, "good", 7);
        CHECK(count(r.out, S) == 1 && r.out.find("RESTART") == std::string::npos, "a healthy scheduler is left alone (1 start)");
        CHECK(r.log.find("[hb]") != std::string::npos, "its output is mirrored into the supervisor log file");
        CHECK(r.last_pid > 0 && kill((pid_t)r.last_pid, 0) != 0, "SIGTERM stopped the child (pid %ld is gone)", r.last_pid);
    }
    std::printf("%s (%d failed)\n", g_fail ? "FAILED" : "ALL PASSED", g_fail);
    return g_fail ? 1 : 0;
}
