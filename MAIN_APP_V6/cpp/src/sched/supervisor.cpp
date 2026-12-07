// mon_supervisor: keeps the scheduler (and optionally the dashboard) alive - the C++ replacement of run_monitor.py.
//   mon_supervisor [--scheduler PATH] [--with-dashboard] [--dashboard PATH] [--log FILE]
//                  [--grace S] [--stall S] [--max-age S] [--hb-age S] [-- scheduler options...]
// The scheduler prints "[hb] alive  oldest=lane L X.Xs ..." every 5 s (L = FPGA lane 0..3; "oldest=CHn" before 2026-12-03). It is unhealthy when it is not running, when it has been
// silent longer than --max-age (default 15 s), or when a scan thread reports an age above --hb-age (default 15 s). Health is
// ignored for --grace seconds (20) after a start; unhealthy for --stall seconds (20) -> SIGTERM, 5 s, SIGKILL, restart.
// A scheduler that dies is restarted after a growing pause (2, 4, 8, 10 s) so a radio that is not free yet is retried.
// The dashboard is restarted only if it exits. One Ctrl-C / SIGTERM stops everything.
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace {
volatile sig_atomic_t g_stop = 0;
void on_sig(int) { g_stop = 1; }
double now_s() {
    using namespace std::chrono;
    return duration<double>(steady_clock::now().time_since_epoch()).count();
}

struct Proc {
    std::string name;
    std::vector<std::string> argv;
    pid_t pid = -1;
    int out = -1;                 // read end of the child's stdout/stderr (scheduler only)
    double started = 0, last_out = 0, last_hb_age = 0, bad_since = -1, next_start = 0, pause = 1.0;
    int restarts = 0;
    std::string buf;

    bool alive() {
        if (pid < 0) return false;
        int st;
        pid_t r = waitpid(pid, &st, WNOHANG);
        if (r == pid) {
            std::printf("[watchdog] %s exited (%s %d)\n", name.c_str(), WIFEXITED(st) ? "code" : "signal",
                        WIFEXITED(st) ? WEXITSTATUS(st) : WTERMSIG(st));
            std::fflush(stdout);
            pid = -1;
            if (out >= 0) { close(out); out = -1; }
            return false;
        }
        return true;
    }
    void start(bool capture) {
        int pf[2] = {-1, -1};
        if (capture && pipe(pf) != 0) { std::perror("pipe"); return; }
        pid = fork();
        if (pid == 0) {
            setsid();
            if (capture) { dup2(pf[1], 1); dup2(pf[1], 2); close(pf[0]); close(pf[1]); }
            std::vector<char*> a;
            for (auto& s : argv) a.push_back(const_cast<char*>(s.c_str()));
            a.push_back(nullptr);
            execv(a[0], a.data());
            std::fprintf(stderr, "cannot exec %s: %s\n", a[0], std::strerror(errno));
            _exit(127);
        }
        if (capture) { close(pf[1]); out = pf[0]; fcntl(out, F_SETFL, O_NONBLOCK); }
        started = last_out = now_s();
        bad_since = -1;
        last_hb_age = 0;
        buf.clear();
        std::printf("[watchdog] started %-12s pid=%d (restart #%d)\n", name.c_str(), (int)pid, restarts);
        std::fflush(stdout);
    }
    void stop() {
        if (pid < 0) return;
        kill(-pid, SIGTERM);
        for (int i = 0; i < 50 && alive(); i++) usleep(100000);
        if (pid > 0) { kill(-pid, SIGKILL); waitpid(pid, nullptr, 0); pid = -1; }
        if (out >= 0) { close(out); out = -1; }
    }
};
}  // namespace

int main(int argc, char** argv) {
    std::string dir = "./";
    {
        char p[4096];
        ssize_t n = readlink("/proc/self/exe", p, sizeof p - 1);
        if (n > 0) { p[n] = 0; std::string s(p); dir = s.substr(0, s.rfind('/') + 1); }
    }
    std::string sched = dir + "mon_scheduler", dash = dir + "mon_dashboard", logfn = "mon_scheduler.log";
    bool with_dash = false;
    double grace = 20, stall = 20, max_age = 15, hb_age = 15;
    std::vector<std::string> rest;
    for (int i = 1; i < argc; i++) {
        auto arg = [&](const char* n) { return !std::strcmp(argv[i], n) && i + 1 < argc; };
        if (!std::strcmp(argv[i], "--")) { for (i++; i < argc; i++) rest.push_back(argv[i]); break; }
        else if (arg("--scheduler")) sched = argv[++i];
        else if (arg("--dashboard")) dash = argv[++i];
        else if (!std::strcmp(argv[i], "--with-dashboard")) with_dash = true;
        else if (arg("--log")) logfn = argv[++i];
        else if (arg("--grace")) grace = std::atof(argv[++i]);
        else if (arg("--stall")) stall = std::atof(argv[++i]);
        else if (arg("--max-age")) max_age = std::atof(argv[++i]);
        else if (arg("--hb-age")) hb_age = std::atof(argv[++i]);
        else { std::fprintf(stderr, "unknown or incomplete option: %s\n", argv[i]); return 2; }
    }
    struct sigaction sa;
    std::memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_sig;
    sigaction(SIGINT, &sa, nullptr);
    sigaction(SIGTERM, &sa, nullptr);

    FILE* logf = std::fopen(logfn.c_str(), "w");
    Proc s;
    s.name = "mon_scheduler";
    s.argv.push_back(sched);
    for (auto& r : rest) s.argv.push_back(r);
    Proc d;
    d.name = "mon_dashboard";
    d.argv.push_back(dash);

    std::printf("[watchdog] launching (scheduler log: %s)\n", logfn.c_str());
    s.start(true);
    if (with_dash) { usleep(1500000); d.start(false); }

    while (!g_stop) {
        pollfd pf{s.out, POLLIN, 0};
        if (s.out >= 0) poll(&pf, 1, 200);
        else usleep(200000);
        double now = now_s();
        // drain the scheduler's output: mirror it, keep the log, watch the heartbeat
        if (s.out >= 0) {
            char tmp[4096];
            ssize_t k;
            while ((k = read(s.out, tmp, sizeof tmp)) > 0) {
                s.last_out = now;
                if (logf) { std::fwrite(tmp, 1, (size_t)k, logf); std::fflush(logf); }
                std::fwrite(tmp, 1, (size_t)k, stdout);
                std::fflush(stdout);
                s.buf.append(tmp, (size_t)k);
                size_t nl;
                while ((nl = s.buf.find('\n')) != std::string::npos) {
                    std::string line = s.buf.substr(0, nl);
                    s.buf.erase(0, nl + 1);
                    size_t p = line.find("[hb]");
                    if (p != std::string::npos) {
                        size_t o = line.find("oldest=lane ", p);
                        char* e = nullptr;
                        if (o != std::string::npos) std::strtol(line.c_str() + o + 12, &e, 10);   // the lane number, then the age
                        s.last_hb_age = e ? std::atof(e) : 0;
                    }
                }
                if (s.buf.size() > 65536) s.buf.clear();
            }
        }
        // scheduler health
        bool had = s.pid > 0;
        if (had && !s.alive()) {                                             // it died: back off, then start it again
            s.pause = now - s.started > 60 ? 2.0 : std::min(10.0, s.pause * 2);
            s.restarts++;
            s.next_start = now + s.pause;
            std::printf("[watchdog] mon_scheduler restart in %.0fs\n", s.pause);
            std::fflush(stdout);
        } else if (s.pid > 0) {
            bool warm = now - s.started < grace;
            bool bad = !warm && (now - s.last_out > max_age || s.last_hb_age > hb_age);
            if (!bad) s.bad_since = -1;
            else if (s.bad_since < 0) {
                s.bad_since = now;
                std::printf("[watchdog] mon_scheduler unhealthy (silent %.0fs, scan-thread age %.1fs) - watching\n",
                            now - s.last_out, s.last_hb_age);
                std::fflush(stdout);
            } else if (now - s.bad_since >= stall) {
                std::printf("[watchdog] mon_scheduler stalled %.0fs -> RESTART\n", now - s.bad_since);
                std::fflush(stdout);
                s.stop();
                s.restarts++;
                s.next_start = now + 1.0;
            }
        } else if (now >= s.next_start) {
            s.start(true);
        }
        if (with_dash && !d.alive() && now >= d.next_start) {
            d.restarts++;
            d.start(false);
            d.next_start = now + 3.0;
        }
    }
    std::printf("[watchdog] stopping all components\n");
    d.stop();
    s.stop();
    if (logf) std::fclose(logf);
    std::printf("[watchdog] stopped.\n");
    return 0;
}
