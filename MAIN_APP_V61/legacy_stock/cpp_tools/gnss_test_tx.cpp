// TEST ONLY (lab). A USRP B210 as a signal source for validating the GNSS module end to end: it transmits a low-power test signal on a GNSS band
// so the MON core's CH2 looks (L1 1575.42 / L2 1227.60 / L5 1176.45 MHz) and the GNSS module's Sweep detector have something real to find.
//   gnss_test_tx --seconds N [--band L1|L2|L5 | --freq HZ] [--mode cw|sweep] [--offset HZ] [--gain DB] [--span HZ] [--period S] [--args UHD_ARGS]
//                --cabled [--atten-db N]   |   --closed-env
// SAFETY: GNSS bands are protected spectrum and every GNSS receiver nearby hears this. The tool refuses to run without --cabled or --closed-env.
// --closed-env is the user's statement that this is a licensed test in a closed environment (2026-11-04, defence company); the TX gain cap is 40 dB (25 dB until 2026-11-04).
// --cabled, which is the user's
// statement that the B210 TX goes through a CABLE and an ATTENUATOR to the X310 RX input (not an antenna). TX gain starts at 0 dB and is capped at
// 25 dB; with --atten-db N (the attenuation the user says is in the cable, >= 20) the cap is N + 20 dB, at most 55: the B210 gives about
// 10 - (89.8 - gain) dBm, so the X310 input stays below about -60 dBm. The run length is limited to 300 s, and the transmission always ends with the program (Ctrl-C / SIGTERM stop it at once).
//   cw     a single tone at CF + offset (default +100 kHz): the narrowband line the core's detector and the IQ spectrum show
//   sweep  a saw-tooth frequency sweep of +-span (default 800 kHz) with the given period (default 2 ms): the swept-signal pattern of a chirp jammer
//          (slope 2 * span / period = 8e8 Hz/s at the defaults); the Sweep detector must report ramps for it
#include <uhd/usrp/multi_usrp.hpp>
#include <uhd/types/tune_request.hpp>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <complex>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

static std::atomic<bool> g_stop{false};
static void on_sig(int) { g_stop = true; }

int main(int argc, char** argv) {
    std::string args, mode = "cw", band;
    double freq = 1575.42e6, offset = 100e3, gain = 0.0, span = 800e3, period = 2e-3, secs = 0, rate = 2e6;
    bool cabled = false, closedEnv = false;
    double atten = 0;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        auto next = [&]() -> std::string { return i + 1 < argc ? std::string(argv[++i]) : std::string(); };
        if (a == "--seconds") secs = std::atof(next().c_str());
        else if (a == "--band") band = next();
        else if (a == "--freq") freq = std::atof(next().c_str());
        else if (a == "--mode") mode = next();
        else if (a == "--offset") offset = std::atof(next().c_str());
        else if (a == "--gain") gain = std::atof(next().c_str());
        else if (a == "--span") span = std::atof(next().c_str());
        else if (a == "--period") period = std::atof(next().c_str());
        else if (a == "--args") args = next();
        else if (a == "--cabled") cabled = true;
        else if (a == "--closed-env") closedEnv = true;
        else if (a == "--atten-db") atten = std::atof(next().c_str());
        else { std::fprintf(stderr, "unknown option %s\n", a.c_str()); return 2; }
    }
    if (band == "L1") freq = 1575.42e6; else if (band == "L2") freq = 1227.60e6; else if (band == "L5") freq = 1176.45e6;
    else if (!band.empty()) { std::fprintf(stderr, "--band must be L1, L2 or L5\n"); return 2; }
    if (!cabled && !closedEnv) { std::fprintf(stderr, "refused: this transmits on a GNSS band. Use a cable + attenuator and add --cabled, or (licensed test, closed environment) add --closed-env.\n"); return 2; }
    if (secs <= 0 || secs > 300) { std::fprintf(stderr, "--seconds must be in (0, 300]\n"); return 2; }
    const double gcap = (cabled && atten >= 20) ? std::min(55.0, atten + 20.0) : closedEnv ? 40.0 : 25.0;      // closed-env cap raised 25 -> 40 dB on 2026-11-04 (antennas within 1 m, user)
    if (gain < 0 || gain > gcap) { std::fprintf(stderr, "--gain must be 0..%.0f dB (lab limit of this tool; --atten-db raises it)\n", gcap); return 2; }
    if (mode != "cw" && mode != "sweep") { std::fprintf(stderr, "--mode must be cw or sweep\n"); return 2; }
    if (span <= 0 || span > 900e3 || period < 2e-4 || period > 0.1) { std::fprintf(stderr, "--span <= 900 kHz, --period 0.2 ms .. 100 ms\n"); return 2; }
    std::signal(SIGINT, on_sig);
    std::signal(SIGTERM, on_sig);

    auto usrp = uhd::usrp::multi_usrp::make(args.empty() ? std::string("type=b200") : args);
    usrp->set_tx_rate(rate);
    usrp->set_tx_freq(uhd::tune_request_t(freq));
    usrp->set_tx_gain(gain);
    usrp->set_tx_antenna("TX/RX");
    {   // wait for the TX LO to lock and report it (a TX that never locks radiates nothing at the wanted frequency)
        bool locked = false;
        for (int i = 0; i < 20 && !locked; i++) {
            try { locked = usrp->get_tx_sensor("lo_locked").to_bool(); } catch (...) { locked = true; break; }
            if (!locked) std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
        std::printf("[gnss_test_tx] TX LO %s\n", locked ? "locked" : "NOT LOCKED");
    }
    uhd::stream_args_t sa("fc32", "sc16");
    auto tx = usrp->get_tx_stream(sa);
    std::printf("[gnss_test_tx] %s: %s  CF %.3f MHz (actual %.6f)  rate %.0f S/s  gain %.1f dB  %s  for %.0f s\n", usrp->get_mboard_name().c_str(), mode.c_str(),
                freq / 1e6, usrp->get_tx_freq() / 1e6, usrp->get_tx_rate(), usrp->get_tx_gain(),
                mode == "cw" ? ("tone at " + std::to_string(offset / 1e3) + " kHz").c_str() : ("sweep +-" + std::to_string(span / 1e3) + " kHz, period " + std::to_string(period * 1e3) + " ms").c_str(), secs);

    // one period of the waveform, repeated; amplitude 0.3 of full scale (the output level is set by the TX gain and the attenuator)
    const double fs = usrp->get_tx_rate();
    const size_t n = mode == "cw" ? (size_t)(fs / 1000.0) : (size_t)std::llround(period * fs);          // cw: 1 ms (a whole number of cycles is not needed: phase carried)
    std::vector<std::complex<float>> buf(n);
    double ph = 0;
    for (size_t i = 0; i < n; i++) {
        double f = mode == "cw" ? offset : -span + 2 * span * ((double)i / (double)n);
        ph += 2 * M_PI * f / fs;
        buf[i] = std::complex<float>((float)(0.3 * std::cos(ph)), (float)(0.3 * std::sin(ph)));
    }
    const double cw_step = 2 * M_PI * offset / fs;
    uhd::tx_metadata_t md;
    md.start_of_burst = true;
    md.end_of_burst = false;
    size_t sent = 0, underflows = 0;
    auto t0 = std::chrono::steady_clock::now();
    double cwph = 0;
    while (!g_stop && std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count() < secs) {
        if (mode == "cw") {                                           // continuous phase across buffers
            for (size_t i = 0; i < n; i++) { cwph += cw_step; buf[i] = std::complex<float>((float)(0.3 * std::cos(cwph)), (float)(0.3 * std::sin(cwph))); }
        }
        const size_t k = tx->send(buf.data(), buf.size(), md, 1.0);
        sent += k;
        if (k != buf.size()) underflows++;
        md.start_of_burst = false;
    }
    md.end_of_burst = true;
    tx->send("", 0, md);
    uhd::async_metadata_t am;                                         // underflows reported by the radio
    size_t uf = 0;
    while (tx->recv_async_msg(am, 0.0)) if (am.event_code == uhd::async_metadata_t::EVENT_CODE_UNDERFLOW || am.event_code == uhd::async_metadata_t::EVENT_CODE_UNDERFLOW_IN_PACKET) uf++;
    std::printf("[gnss_test_tx] stopped: %.2f Msamples sent, %zu short sends, %zu radio underflows\n", sent / 1e6, underflows, uf);
    return 0;
}
