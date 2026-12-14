// df_radio_check - hardware check of the DF radio part (USRP-2945), before the full chain.
//
//   df_radio_check --cf HZ [--bw 5e6] [--gain 30] [--n 65536] [--count 5]
//                  [--retune HZ] [--save FILE] [--config FILE]
//
// For every capture it prints per channel: RMS level (dBFS), peak, clipping, and - when a
// tone is present - the tone's SNR and its phase relative to ch0. A phase is printed ONLY
// when that channel sees the tone (> 6 dB over its noise floor): a dead channel still gives a
// steady phase through crosstalk, so a steady phase alone proves nothing.
// --retune HZ tunes away to HZ and back before every capture (checks phase repeats over retunes).
// --save FILE writes every capture as a P2 packet (real recorded IQ for the AoA team).
#include "df_config.hpp"
#include "df_packets.hpp"
#include "df_x310_radio.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>

namespace df {
void log(const char* fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    std::vfprintf(stderr, fmt, ap);
    va_end(ap);
    std::fputc('\n', stderr);
}
}  // namespace df

namespace {

using cd = std::complex<double>;

void fft(std::vector<cd>& a) {   // radix-2, in place
    const size_t n = a.size();
    for (size_t i = 1, j = 0; i < n; ++i) {
        size_t bit = n >> 1;
        for (; j & bit; bit >>= 1) j ^= bit;
        j ^= bit;
        if (i < j) std::swap(a[i], a[j]);
    }
    for (size_t len = 2; len <= n; len <<= 1) {
        const cd w = std::polar(1.0, -2 * M_PI / double(len));
        for (size_t i = 0; i < n; i += len) {
            cd wk = 1;
            for (size_t k = 0; k < len / 2; ++k) {
                cd u = a[i + k], v = a[i + k + len / 2] * wk;
                a[i + k] = u + v;
                a[i + k + len / 2] = u - v;
                wk *= w;
            }
        }
    }
}

struct ChanResult {
    double rms_dbfs, peak, clip_frac, snr_db, phase_deg;
    bool tone;
};

double wrap180(double d) {
    while (d > 180) d -= 360;
    while (d <= -180) d += 360;
    return d;
}

}  // namespace

int main(int argc, char** argv) {
    double cf = 0, bw = 5e6, gain = 30, retune = 0;
    uint32_t n = 65536;
    int count = 5;
    std::string save, cfg_path = "config/df_scheduler.cfg";
    for (int i = 1; i < argc; ++i) {
        auto next = [&] { if (i + 1 >= argc) { std::fprintf(stderr, "missing value\n"); std::exit(2); } return argv[++i]; };
        if (!std::strcmp(argv[i], "--cf")) cf = std::atof(next());
        else if (!std::strcmp(argv[i], "--bw")) bw = std::atof(next());
        else if (!std::strcmp(argv[i], "--gain")) gain = std::atof(next());
        else if (!std::strcmp(argv[i], "--n")) n = uint32_t(std::atol(next()));
        else if (!std::strcmp(argv[i], "--count")) count = std::atoi(next());
        else if (!std::strcmp(argv[i], "--retune")) retune = std::atof(next());
        else if (!std::strcmp(argv[i], "--save")) save = next();
        else if (!std::strcmp(argv[i], "--config")) cfg_path = next();
        else { std::fprintf(stderr, "unknown option %s\n", argv[i]); return 2; }
    }
    if (cf <= 0 || n < 1024 || (n & (n - 1)) || count < 1) {
        std::fprintf(stderr, "usage: %s --cf HZ [--bw 5e6] [--gain 30] [--n 65536 (power of 2)] "
                             "[--count 5] [--retune HZ] [--save FILE] [--config FILE]\n", argv[0]);
        return 2;
    }
    df::Config cfg;
    try { cfg = df::load_config(cfg_path); }
    catch (const std::exception& e) { std::fprintf(stderr, "config: %s\n", e.what()); return 2; }
    df::X310Settings xs;
    xs.args = cfg.radio_args;
    xs.max_samp_rate_hz = cfg.max_samp_rate_hz;
    xs.cmd_lead_s = cfg.cmd_lead_s;
    xs.lock_check_s = cfg.lock_check_s;
    xs.capture_lead_s = cfg.capture_lead_s;

    std::unique_ptr<df::Radio> radio;
    try { radio = df::make_x310_radio(xs); }
    catch (const std::exception& e) { std::fprintf(stderr, "X310 not available: %s\n", e.what()); return 1; }

    std::ofstream out;
    if (!save.empty()) {
        out.open(save, std::ios::binary);
        if (!out) { std::perror(save.c_str()); return 1; }
    }
    df::P1 p1{cf, bw, float(gain), 1, 0};
    df::P1 away = p1;
    away.cf_hz = retune;
    std::vector<std::vector<double>> phases(4);
    int failures = 0;
    try {
        radio->tune(p1);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "tune failed: %s\n", e.what());
        return 1;
    }
    std::printf("CF %.6f MHz  BW %.3f MHz  gain %.1f dB  %u samples x %d captures%s\n", cf / 1e6,
                bw / 1e6, gain, n, count, retune > 0 ? "  (retune away and back each time)" : "");
    for (int k = 0; k < count; ++k) {
        df::Capture c;
        double t_tune = 0, t_cap = 0;
        try {
            auto a = std::chrono::steady_clock::now();
            if (retune > 0 && k > 0) { radio->tune(away); radio->tune(p1); }
            auto b = std::chrono::steady_clock::now();
            c = radio->capture(0xF, n);
            auto d = std::chrono::steady_clock::now();
            t_tune = std::chrono::duration<double, std::milli>(b - a).count();
            t_cap = std::chrono::duration<double, std::milli>(d - b).count();
        } catch (const std::exception& e) {
            std::printf("capture %d FAILED: %s\n", k + 1, e.what());
            ++failures;
            continue;
        }
        std::vector<std::vector<cd>> spec(4, std::vector<cd>(n));
        std::vector<ChanResult> r(4);
        for (int ch = 0; ch < 4; ++ch) {
            double pw = 0, pk = 0;
            size_t clip = 0;
            for (uint32_t i = 0; i < n; ++i) {
                auto v = c.iq[size_t(ch) * n + i];
                pw += std::norm(v);
                pk = std::max<double>(pk, std::max(std::fabs(v.real()), std::fabs(v.imag())));
                if (std::fabs(v.real()) > 0.99f || std::fabs(v.imag()) > 0.99f) ++clip;
                // Hann window
                spec[ch][i] = cd(v) * (0.5 - 0.5 * std::cos(2 * M_PI * i / n));
            }
            fft(spec[ch]);
            r[ch].rms_dbfs = 10 * std::log10(pw / n + 1e-30);
            r[ch].peak = pk;
            r[ch].clip_frac = double(clip) / n;
        }
        // tone = strongest bin of ch0, skipping DC (+/- 3 bins)
        size_t kb = 0;
        double best = -1;
        for (size_t i = 0; i < n; ++i) {
            size_t dist = std::min(i, n - i);
            if (dist <= 3) continue;
            if (std::norm(spec[0][i]) > best) { best = std::norm(spec[0][i]); kb = i; }
        }
        for (int ch = 0; ch < 4; ++ch) {
            std::vector<double> p(n);
            for (size_t i = 0; i < n; ++i) p[i] = std::norm(spec[ch][i]);
            std::nth_element(p.begin(), p.begin() + n / 2, p.end());
            double noise = p[n / 2] + 1e-30;
            r[ch].snr_db = 10 * std::log10(std::norm(spec[ch][kb]) / noise);
            r[ch].tone = r[ch].snr_db > 6;
            r[ch].phase_deg = std::arg(spec[ch][kb] * std::conj(spec[0][kb])) * 180 / M_PI;
        }
        double tone_hz = (kb < n / 2 ? double(kb) : double(kb) - n) * c.samp_rate_hz / n;
        std::printf("\ncapture %d: radio time %.6f s, %.3f MS/s, tune %.1f ms, capture %.1f ms, "
                    "strongest tone %+.1f kHz\n", k + 1, c.time_ns / 1e9, c.samp_rate_hz / 1e6,
                    t_tune, t_cap, tone_hz / 1e3);
        for (int ch = 0; ch < 4; ++ch) {
            std::printf("  ch%d  %7.1f dBFS  peak %.3f  clip %5.2f%%  tone SNR %5.1f dB  ", ch,
                        r[ch].rms_dbfs, r[ch].peak, 100 * r[ch].clip_frac, r[ch].snr_db);
            if (ch == 0) std::printf("%s\n", r[0].tone ? "reference" : "NO TONE");
            else if (!r[0].tone || !r[ch].tone) std::printf("phase vs ch0: NO TONE - nothing measured\n");
            else {
                std::printf("phase vs ch0: %+7.2f deg\n", r[ch].phase_deg);
                phases[ch].push_back(r[ch].phase_deg);
            }
        }
        if (out) {
            df::P2 p;
            p.cf_hz = cf; p.src = df::SRC_SCHEDULER; p.cycle = uint8_t(k + 1); p.ant_mask = 0xF;
            p.n_ant = 4; p.samp_rate_hz = c.samp_rate_hz; p.n_samples = n;
            p.velocity = std::nanf(""); p.iq = std::move(c.iq);
            auto b = df::encode(p, {0, uint32_t(k + 1), c.time_ns});
            out.write(reinterpret_cast<const char*>(b.data()), long(b.size()));
        }
    }
    std::printf("\nsummary: %d of %d captures OK\n", count - failures, count);
    for (int ch = 1; ch < 4; ++ch) {
        auto& v = phases[ch];
        if (v.size() < 2) { std::printf("  ch%d - ch0: not enough captures with a tone\n", ch); continue; }
        double lo = 0, hi = 0;
        for (double d : v) { double e = wrap180(d - v[0]); lo = std::min(lo, e); hi = std::max(hi, e); }
        std::printf("  ch%d - ch0: %zu captures, phase spread %.2f deg (first %+.2f deg)\n", ch,
                    v.size(), hi - lo, v[0]);
    }
    if (out) std::printf("saved %d P2 packets to %s (read with build/df_decode or df_packets.py)\n",
                         count - failures, save.c_str());
    return failures ? 1 : 0;
}
