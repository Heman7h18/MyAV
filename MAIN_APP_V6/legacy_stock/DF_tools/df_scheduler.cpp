// df_scheduler - the DF Freq Scheduler with the real radio (USRP-2945, UHD 3.15).
//   df_scheduler --config config/df_scheduler.cfg
// Stop with Ctrl-C or SIGTERM (never SIGKILL while the radio is busy).
#include "df_scheduler.hpp"
#include "df_x310_radio.hpp"

#include <csignal>
#include <cstdio>
#include <cstring>

namespace {
df::Scheduler* g_sched = nullptr;
void on_signal(int) { if (g_sched) g_sched->stop(); }
}  // namespace

int main(int argc, char** argv) {
    std::string cfg_path = "config/df_scheduler.cfg";
    for (int i = 1; i < argc; ++i) {
        if (!std::strcmp(argv[i], "--config") && i + 1 < argc) cfg_path = argv[++i];
        else { std::fprintf(stderr, "usage: %s [--config FILE]\n", argv[0]); return 2; }
    }
    df::Config cfg;
    try {
        cfg = df::load_config(cfg_path);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "config: %s\n", e.what());
        return 2;
    }
    df::X310Settings xs;
    xs.args = cfg.radio_args;
    xs.max_samp_rate_hz = cfg.max_samp_rate_hz;
    xs.cmd_lead_s = cfg.cmd_lead_s;
    xs.lock_check_s = cfg.lock_check_s;
    xs.capture_lead_s = cfg.capture_lead_s;
    std::unique_ptr<df::Radio> radio;
    try {
        df::log("opening the X310 (%s)", xs.args.c_str());
        radio = df::make_x310_radio(xs);
    } catch (const std::exception& e) {
        df::log("X310 not available: %s", e.what());
        return 1;
    }
    df::Scheduler sched(cfg, *radio);
    try {
        sched.start();
    } catch (const std::exception& e) {
        df::log("start failed: %s", e.what());
        return 1;
    }
    g_sched = &sched;
    std::signal(SIGINT, on_signal);
    std::signal(SIGTERM, on_signal);
    sched.run();
    return 0;
}
