// app.cpp - the body of mon_scheduler (moved out of main.cpp 2026-11-25 so the TEST-RADIO build runs the same code).
// mon_scheduler: the monitoring scheduler (MAIN_APP_V6: the radio is V6Radio, see main.cpp).
//   mon_scheduler [--gain 25] [--lane1-gain 10] [--samp-rate 1e6] [--results DIR]
//                 [--module-port 5301] [--feed-port 5310] [--dc-alpha 0.001]
//                 [--bands FILE.csv]   per-band gain overrides: lines 'lane,band name,gain_db[,bw_hz]' (lane 0..3)
//                 [--pin '1=DMR 446.118528']  start with a lane locked on one band (repeatable)
//                 [--disable L]        lane L (0..3) is not scanned from the start (repeatable; ENABLE L on the control path)
//                 [--off L]            lane L (0..3) has no monitoring radio stream at all (repeatable; DF still uses the input)
//                 [--module-driven L]  lane L follows its module's own schedule (any frequency it holds); [--module-idle-s S] back to the plan after S s
//                 [--only '1=GNSS']   scan only the bands of a lane whose name contains the text (repeatable; a module test)
//                 [--df DF.cfg]   run the DF Freq Scheduler inside (ports 5801-5803); monitoring pauses while DF is active
//                 [--agc-port 5806] the AGC port (2026-12-21): AGC/agc_service connects here like the AoA does; monitoring looks and DF
//                                 captures then run at its decisions (2945 gain + RFFE words); 0 = no AGC port (plan / P1 gains)
//                 [--agc-show]    (2026-12-22) start the AGC in SHOW mode: its decisions are calculated from the looks' IQ and shown
//                                 (look / status lines, dashboard), NOT applied (plan / P1 gains, no RFFE words); control AGC ON / SHOW
//                 [--lane0-rate 20e6] [--lane1-rate 2e6] [--lane2-rate 1e6] [--lane3-rate 1e6]   IQ rate per lane (lanes 2, 3 default
//                                 = --samp-rate)
//                 [--lane1-module-rate 200e3]   lane 1 IQ rate to its modules (0 = the full lane 1 rate, no host decimation; 2026-12-07)
//                 [--lane3-module-rate 500e3]   lane 3 cellular's IQ rate to the IMSI module (0 = the full lane 3 rate, no host decimation)
//                 Lanes = the v6 FPGA lanes (docs/NAMING.md): 0 drone A/RX1, 1 terrestrial A/RX2, 2 radar B/RX1, 3 cellular / IMSI B/RX2.
//                 The old --chN-* options (CH1..CH4) are refused, never mapped: CH3 / CH4 were crossed against the lanes.
// Ctrl-C (or SIGTERM) stops it; it exits non-zero if the radio stream died, so a watchdog can restart it.
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>

#include "scheduler.hpp"
#include "app.hpp"
#include "df_config.hpp"
#include "df_link.hpp"
#include "df_scheduler.hpp"
#include "agc_link.hpp"

namespace {
static volatile std::sig_atomic_t g_stop = 0;
static void on_sig(int) { g_stop = 1; }

}  // namespace

int run_app(int argc, char** argv, const RadioFactory& make_radio) {
    std::string addr = "addr=192.168.10.2";
    double rate = mon::LOOK_BW_HZ;
    double lane_rate[4] = {mon::LANE0_BW_HZ, mon::LANE1_STREAM_HZ, -1, -1};   // -1 = --samp-rate
    mon::SchedConfig cfg;
    std::string df_cfg;
    int agc_port = agcw::DEFAULT_PORT;
    bool agc_show = false;                 // --agc-show (2026-12-22)
    for (int i = 1; i < argc; i++) {
        auto arg = [&](const char* n) { return !std::strcmp(argv[i], n) && i + 1 < argc; };
        if (arg("--addr")) addr = argv[++i];
        else if (arg("--gain")) cfg.gain = std::atof(argv[++i]);
        else if (arg("--lane1-gain")) cfg.lane1_gain = std::atof(argv[++i]);
        else if (arg("--samp-rate")) rate = std::atof(argv[++i]);
        else if (arg("--lane0-rate")) lane_rate[0] = std::atof(argv[++i]);
        else if (arg("--lane1-rate")) lane_rate[1] = std::atof(argv[++i]);
        else if (arg("--lane2-rate")) lane_rate[2] = std::atof(argv[++i]);
        else if (arg("--lane3-rate")) lane_rate[3] = std::atof(argv[++i]);
        else if (arg("--lane3-module-rate")) cfg.cell_module_hz = std::atof(argv[++i]);
        else if (arg("--lane1-module-rate")) cfg.lane1_module_hz = std::atof(argv[++i]);
        else if (!std::strncmp(argv[i], "--ch", 4)) {   // the old CH1..CH4 names: refused, never mapped (CH3 / CH4 were crossed against the lanes)
            std::fprintf(stderr, "%s: the CH1..CH4 options are gone (2026-12-03); use the lane ones: --lane0-rate (CH1), --lane1-rate (CH2), "
                                 "--lane3-rate (CH3), --lane2-rate (CH4), --lane1-gain (--ch2-gain), --lane3-module-rate (--ch3-module-rate)\n", argv[i]);
            return 2;
        }
        else if (arg("--dc-alpha")) cfg.dc_alpha = std::atof(argv[++i]);
        else if (arg("--results")) cfg.results_dir = argv[++i];
        else if (arg("--module-port")) cfg.module_base_port = std::atoi(argv[++i]);
        else if (arg("--feed-port")) cfg.feed_port = std::atoi(argv[++i]);
        else if (arg("--bands")) cfg.bands_file = argv[++i];
        else if (arg("--pin")) {
            std::string v = argv[++i];
            size_t eq = v.find('=');
            if (eq == std::string::npos) { std::fprintf(stderr, "--pin expects LANE=band name\n"); return 2; }
            cfg.pins.emplace_back(std::atoi(v.substr(0, eq).c_str()), v.substr(eq + 1));
        }
        else if (arg("--only")) {
            std::string v = argv[++i];
            size_t eq = v.find('=');
            if (eq == std::string::npos) { std::fprintf(stderr, "--only expects LANE=text\n"); return 2; }
            cfg.only.emplace_back(std::atoi(v.substr(0, eq).c_str()), v.substr(eq + 1));
        }
        else if (arg("--disable")) cfg.disabled.push_back(std::atoi(argv[++i]));
        else if (arg("--off")) cfg.off.push_back(std::atoi(argv[++i]));
        else if (arg("--module-driven")) cfg.module_driven.push_back(std::atoi(argv[++i]));
        else if (arg("--module-idle-s")) cfg.module_idle_s = std::atof(argv[++i]);
        else if (arg("--entry-ms")) {                       // L:MS (2026-12-16)
            const std::string v = argv[++i];
            const size_t c = v.find(':');
            if (c == std::string::npos) throw std::runtime_error("--entry-ms L:MS");
            cfg.entry_ms.push_back({std::atoi(v.substr(0, c).c_str()), std::atof(v.c_str() + c + 1)});
        }
        else if (arg("--df")) df_cfg = argv[++i];
        else if (arg("--agc-port")) agc_port = std::atoi(argv[++i]);
        else if (std::strcmp(argv[i], "--agc-show") == 0) agc_show = true;
        else { std::fprintf(stderr, "unknown or incomplete option: %s\n", argv[i]); return 2; }
    }
    df::Config dfc;
    if (!df_cfg.empty()) {
        try { dfc = df::load_config(df_cfg); }
        catch (const std::exception& e) { std::fprintf(stderr, "DF config: %s\n", e.what()); return 2; }
    }
    std::signal(SIGINT, on_sig);
    std::signal(SIGTERM, on_sig);
    try {
        double rates[4];
        for (int l = 0; l < 4; l++) rates[l] = lane_rate[l] > 0 ? lane_rate[l] : rate;
        for (double r : rates)
            if (!(r > 0) || r > 100e6) { std::fprintf(stderr, "bad lane rate %g\n", r); return 2; }
        bool off[4] = {false, false, false, false};
        for (int d : cfg.off)
            if (d >= 0 && d < 4) off[d] = true;
        if (off[0] && off[1] && off[2] && off[3]) { std::fprintf(stderr, "--off: at least one lane must stay on\n"); return 2; }
        auto radio = make_radio(addr, rates, off);
        mon::MonScheduler sched(*radio, cfg);
        // AGC (2026-12-21): its port opens before the scan starts; no AGC connected = plan gains, exactly as before
        std::unique_ptr<mon::AgcLink> agc;
        if (agc_port > 0) {
            agc.reset(new mon::AgcLink(agc_port));
            if (agc_show) agc->set_show(true);
            if (agc->start()) sched.set_agc(agc.get());
            else agc.reset();
        }
        if (!sched.start()) return 1;
        std::printf("[server] scanning. Ctrl-C to stop.\n");
        // DF inside the main application: the DF Freq Scheduler shares the radio through DfLink
        std::unique_ptr<mon::DfLink> link;
        std::unique_ptr<df::Scheduler> dfs;
        std::thread df_thread;
        if (!df_cfg.empty()) {
            link.reset(new mon::DfLink(*radio, sched, dfc.max_samp_rate_hz));
            link->set_agc(agc.get());
            dfs.reset(new df::Scheduler(dfc, *link));
            mon::DfLink* lk = link.get();
            dfs->on_activity = [lk](bool on) {
                try { lk->set_active(on); }
                catch (const std::exception& e) { std::printf("[df] %s DF mode failed: %s\n", on ? "entering" : "leaving", e.what()); }
            };
            try { dfs->start(); }
            catch (const std::exception& e) {
                std::fprintf(stderr, "[server] DF scheduler did not start: %s\n", e.what());
                sched.stop();
                return 1;
            }
            df_thread = std::thread([&] { dfs->run(); });
            std::printf("[server] DF Freq Scheduler running inside (modules %d, AoA %d, sub %d); monitoring pauses while DF is active\n",
                        dfs->module_port(), dfs->aoa_port(), dfs->sub_port());
        }
        std::fflush(stdout);
        double hb = 0;
        while (!g_stop && sched.running()) {
            std::this_thread::sleep_for(std::chrono::milliseconds(200));
            hb += 0.2;
            if (hb >= 5.0) {
                hb = 0;
                int lane = 0;
                double age = sched.oldest_tick_age(&lane);
                std::printf("[hb] alive  oldest=lane %d %.1fs  overflows=%llu%s\n", lane, age,
                            (unsigned long long)sched.overflows(), sched.mon_paused() ? "  (monitoring paused: DF active)" : "");
                std::fflush(stdout);
            }
        }
        if (dfs) {                                       // DF first: its exit gives the radio back to monitoring
            dfs->stop();
            if (df_thread.joinable()) df_thread.join();
        }
        sched.stop();
        if (agc) agc->stop();
        if (sched.failed()) {
            // the radio link failed (a lost control reply / stream packet): leave at once with exit code 3 for the supervisor. Running the UHD
            // destructors now would talk to the radio again and throw from a destructor (seen 2026-11-05: "terminate called ... uhd::io_error", SIGABRT)
            std::printf("\n[server] stopped: radio link failed (exit 3, the supervisor restarts the scheduler)\n");
            std::fflush(nullptr);
            std::_Exit(3);
        }
        std::printf("\n[server] stopped.\n");
        return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "[server] fatal: %s\n", e.what());
        return 1;
    }
}
