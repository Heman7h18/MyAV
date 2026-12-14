// TEST ONLY - synthetic IQ. Runs the real MonScheduler (plan, retune/dwell timing, look verdict, module buffers, dashboard
// feed, control lines) against a SyntheticRadio that generates noise + DC offset + a retune transient + emitters that
// switch on 1 s after start. It proves the scheduler logic; it says nothing about the X310 itself.
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <sys/socket.h>
#include <thread>
#include <vector>

#include "net.hpp"
#include "plan.hpp"
#include "scheduler.hpp"

using namespace mon;
using clk = std::chrono::steady_clock;

static int g_fail = 0;
#define CHECK(cond, ...) do { bool ok_ = (cond); std::printf("  [%s] ", ok_ ? "PASS" : "FAIL"); std::printf(__VA_ARGS__); std::printf("\n"); if (!ok_) g_fail++; } while (0)

// ------------------------------------------------------------------------------------------------ synthetic radio
class SyntheticRadio : public Radio {
public:
    struct Emitter { int lane; double rf_hz, amp; };
    SyntheticRadio() {
        for (int i = 0; i < NLANES; i++) { cf_[i] = 0; gain_[i] = 0; ph_[i] = 0; tune_ns_[i] = 0; }
    }
    // the old UhdRadio layout: stream 0 = lanes 0, 2, 3 at 1 MS/s; stream 1 = lane 1 at 2 MS/s
    double rate(int lane) const override { return lane == 1 ? 2e6 : 1e6; }
    int groups() const override { return 2; }
    std::vector<int> group_lanes(int g) const override { return g == 0 ? std::vector<int>{0, 2, 3} : std::vector<int>{1}; }
    void start() override { t0_ = clk::now(); n_[0] = n_[1] = 0; on_ = true; }
    void stop() override { on_ = false; }
    // lane 1's tune() blocks 12 ms like the TwinRX waiting for the LO lock; the transient (below) starts when the command is issued, so it flows
    // through the stream while tune() is still blocking, i.e. BEFORE the scheduler could mark the next look (the real radio did exactly this)
    void tune(int lane, double cf) override {
        cf_[lane] = cf; tune_ns_[lane] = clk::now().time_since_epoch().count(); tunes_[lane]++;
        if (lane == 1) std::this_thread::sleep_for(std::chrono::milliseconds(12));
    }
    double set_gain(int lane, double db) override { gain_[lane] = db; gain_calls_[lane]++; return db; }
    void gain_range(int, double* lo, double* hi) override { *lo = 0; *hi = 60; }
    double set_bandwidth(int lane, double bw) override { bw_calls_++; last_bw_[lane] = bw; return rate(lane); }
    int lo_locked(int) override { return 1; }
    long recv(int g, cf32* const* bufs, size_t n, bool*, int64_t* t0_ns) override {
        const std::vector<int> lane_ids = group_lanes(g);
        const double fs = rate(lane_ids[0]);
        auto due = t0_ + std::chrono::duration_cast<clk::duration>(std::chrono::duration<double>((n_[g] + n) / fs));   // pace the stream at its sample rate
        std::this_thread::sleep_until(due);
        double t = std::chrono::duration<double>(clk::now() - t0_).count();
        std::normal_distribution<float> gn(0.f, 0.01f);
        for (size_t k = 0; k < lane_ids.size(); k++) {
            const int lane = lane_ids[k];
            double since = (clk::now().time_since_epoch().count() - tune_ns_[lane].load()) * 1e-9;
            bool transient = since < 0.006;                          // the LO is settling: big garbage
            double amp = 0, off = 0;
            for (const Emitter& e : em_)
                if (e.lane == lane && t > 1.0 && std::fabs(e.rf_hz - cf_[lane]) < 400e3) { amp = e.amp; off = e.rf_hz - cf_[lane]; }
            for (size_t i = 0; i < n; i++) {
                cf32 s(gn(rng_[g]) + 0.30f, gn(rng_[g]) + 0.20f);      // constant DC offset like the TwinRX RX1 ports
                if (transient) s += cf32(gn(rng_[g]) * 50, gn(rng_[g]) * 50);
                if (amp > 0) { ph_[lane] += 2 * M_PI * off / fs; s += cf32((float)(amp * std::cos(ph_[lane])), (float)(amp * std::sin(ph_[lane]))); }
                bufs[k][i] = s;
            }
        }
        *t0_ns = (int64_t)std::llround(n_[g] * 1e9 / fs);              // the synthetic stream's sample clock
        n_[g] += n;
        return (long)n;
    }
    std::vector<Emitter> em_;
    std::atomic<double> cf_[NLANES], gain_[NLANES];
    std::atomic<int> gain_calls_[NLANES] = {}, tunes_[NLANES] = {};
    std::atomic<int> bw_calls_{0};
    std::atomic<double> last_bw_[NLANES] = {};
private:
    std::mt19937 rng_[2] = {std::mt19937(42), std::mt19937(43)};     // one generator per stream thread
    double ph_[NLANES];
    clk::time_point t0_;
    std::atomic<long long> tune_ns_[NLANES];
    uint64_t n_[2] = {0, 0};
    std::atomic<bool> on_{false};
};

// ------------------------------------------------------------------------------------------------ helpers
static double num(const std::string& l, const char* key, double dflt = NAN) {
    std::string k = std::string("\"") + key + "\":";
    size_t p = l.find(k);
    if (p == std::string::npos) return dflt;
    p += k.size();
    if (l.compare(p, 4, "null") == 0) return NAN;
    return std::atof(l.c_str() + p);
}
static std::string str(const std::string& l, const char* key) {
    std::string k = std::string("\"") + key + "\":\"";
    size_t p = l.find(k);
    if (p == std::string::npos) return "";
    p += k.size();
    return l.substr(p, l.find('"', p) - p);
}
static bool flag(const std::string& l, const char* key) { return l.find(std::string("\"") + key + "\":true") != std::string::npos; }

struct Entry { double cf; std::vector<cf32> iq; };
struct ModClient {
    int lane; std::string name; int hold_ms;
    ModClient(int c, const std::string& n, int h) : lane(c), name(n), hold_ms(h) {}
    std::vector<Entry> got; double rate = 0; std::atomic<bool> stop{false}; std::thread th;
    void run(int base) {
        int fd = tcp_connect_local("127.0.0.1", base + lane_port_offset(lane));
        if (fd < 0) return;
        ModuleHello mh; std::strncpy(mh.name, name.c_str(), sizeof mh.name - 1);
        StreamHello sh;
        if (!send_all(fd, &mh, sizeof mh) || !recv_all(fd, &sh, sizeof sh)) { close_fd(fd); return; }
        rate = sh.samp_rate;
        while (!stop) {
            if (!send_all(fd, &RECV_READY, 1)) break;
            EntryHeader h;
            if (!recv_all(fd, &h, sizeof h)) break;
            Entry e; e.cf = h.cf_hz; e.iq.resize(h.n);
            if (!recv_all(fd, e.iq.data(), h.n * sizeof(cf32))) break;
            got.push_back(std::move(e));
            if (hold_ms) std::this_thread::sleep_for(std::chrono::milliseconds(hold_ms));
        }
        close_fd(fd);
    }
};

int main() {
    // Lanes = the v6 FPGA lanes (docs/NAMING.md): 0 drone, 1 terrestrial, 2 radar, 3 cellular (old names lane 0, lane 1, lane 2, lane 3)
    const int MBASE = 5701, FPORT = 5710;     // not the 5301.. of the product and not the 5402/5403 the module tools use
    SyntheticRadio radio;
    // emitters that switch on at t = 1 s: a tone in lane 2 "S 2700-3100" (CF 2.9 GHz) and a strong one in lane 3 "LTE 3576 937.6"
    radio.em_.push_back({LANE_RADAR, 2900e6 + 100e3, 0.05});
    radio.em_.push_back({LANE_CELLULAR, 937.6e6 - 50e3, 0.3});
    radio.em_.push_back({1, 1090e6 + 100e3, 0.05});          // lane 1 ADS-B look: a tone in the 2 MS/s view
    {   // refusals: a bad --bands file or --pin must stop the scheduler from starting (nothing is silently ignored)
        const char* bad = "bands_bad.csv";
        FILE* bf = std::fopen(bad, "w"); std::fputs("3,No Such Band,10\n", bf); std::fclose(bf);
        SchedConfig c0; c0.bands_file = bad; c0.verbose = false;
        bool threw = false; try { MonScheduler m(radio, c0); } catch (const std::exception& e) { threw = std::strstr(e.what(), "no band") != nullptr; }
        CHECK(threw, "an unknown band in the --bands file is refused");
        SchedConfig c1; c1.pins.emplace_back(1, "Nope 1.0"); c1.verbose = false;
        threw = false; try { MonScheduler m(radio, c1); } catch (const std::exception&) { threw = true; }
        CHECK(threw, "--pin on an unknown band is refused");
        SchedConfig c2; c2.only.emplace_back(1, "No such band"); c2.verbose = false;
        threw = false; try { MonScheduler m(radio, c2); } catch (const std::exception&) { threw = true; }
        CHECK(threw, "--only that matches no band is refused");
    }
    {
        FILE* bf = std::fopen("bands_ok.csv", "w");
        std::fputs("# per-band gain\n2,S 3000-3500,18\n1, DMR 446.118528 ,8\n", bf); std::fclose(bf);
    }
    SchedConfig cfg;
    cfg.bands_file = "bands_ok.csv";
    cfg.module_base_port = MBASE;
    cfg.feed_port = FPORT;
    cfg.results_dir = "test_results";
    cfg.verbose = false;
    MonScheduler sched(radio, cfg);
    if (!sched.start()) { std::printf("cannot start the scheduler\n"); return 1; }

    // dashboard client
    int fd = tcp_connect_local("127.0.0.1", FPORT);
    CHECK(fd >= 0, "dashboard feed connects");
    std::vector<std::string> lines;
    std::atomic<bool> fstop{false};
    std::thread rd([&] {
        std::string buf; char tmp[4096];
        while (!fstop) {
            ssize_t k = ::recv(fd, tmp, sizeof tmp, 0);
            if (k <= 0) break;
            buf.append(tmp, k);
            size_t nl;
            while ((nl = buf.find('\n')) != std::string::npos) { lines.push_back(buf.substr(0, nl)); buf.erase(0, nl + 1); }
        }
    });
    // modules: fast and slow on lane 2, one on lane 1, one on lane 3
    ModClient fast{2, "fast", 0}, slow{2, "slow", 600}, c2{1, "lane1mod", 0}, cell{3, "cellmod", 0};
    for (ModClient* m : {&fast, &slow, &c2, &cell}) m->th = std::thread([m, MBASE] { m->run(MBASE); });
    std::this_thread::sleep_for(std::chrono::milliseconds(2500));
    // control lines
    { const std::string c1 = "GAIN 0 30\nPIN 3 LTE 3576 937.6\nPIN 1 ADS-B 1090\nGARBAGE LINE\nGAIN 9 5\n"; send_all(fd, c1.data(), c1.size()); }   // lane 1 locked on ADS-B: the pin applies when the running look ends (lane 1 starts with D-STAR 1 s, TETRA 1 s, DMR 10 s)
    std::this_thread::sleep_for(std::chrono::milliseconds(11500));
    { const std::string c2s = "UNPIN 3\nUNPIN 1\nGAIN 0 AUTO\n"; send_all(fd, c2s.data(), c2s.size()); }
    std::this_thread::sleep_for(std::chrono::milliseconds(100));         // lane 1 restarts the plan: D-STAR 1 s, TETRA 1 s, then DMR 10 s (no hold can start during that look)
    // a module asks the core to hold a lane 1 band (buffer protocol 'H' / 'U'); a request for a CF that is no band of the lane is refused
    double ref_t0 = 0, hold_t0 = 0, rel_t = 0;
    auto now_s = [] { return std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count(); };
    {
        int hfd = tcp_connect_local("127.0.0.1", MBASE + 1);
        ModuleHello mh; std::strncpy(mh.name, "holder", sizeof mh.name - 1);
        StreamHello sh;
        bool ok = hfd >= 0 && send_all(hfd, &mh, sizeof mh) && recv_all(hfd, &sh, sizeof sh);
        auto request = [&](double cf, uint32_t ms) { char m[1 + sizeof(HoldRequest)]; m[0] = HOLD_REQUEST; HoldRequest h{cf, ms}; std::memcpy(m + 1, &h, sizeof h); send_all(hfd, m, sizeof m); };
        if (ok) {
            ref_t0 = now_s() - 0.6;                                      // the looks of the pinned ADS-B band end up to 0.4 s after the UNPIN: they count as "meanwhile" too
            request(7e6, 3000);                                          // no lane 1 band at 7 MHz: refused
            std::this_thread::sleep_for(std::chrono::milliseconds(1500));      // inside the 1 s TETRA look: the hold applies when it ends, before the 10 s DMR look starts
            hold_t0 = now_s();
            request(450.09375e6, 6000);                                    // P25 450.09375 (1 s looks; a held DMR look would last 10 s)
            std::this_thread::sleep_for(std::chrono::milliseconds(5000));
            send_all(hfd, &HOLD_RELEASE, 1);
            rel_t = now_s();
            std::this_thread::sleep_for(std::chrono::milliseconds(3500));
        }
        CHECK(ok, "a module connects to the lane 1 buffer and sends hold requests");
        close_fd(hfd);
    }
    // stop everything BEFORE analysing, so the collected data is not read while a thread is still writing it
    sched.stop();                                  // closes the module + feed sockets: the client threads end
    fstop = true; ::shutdown(fd, SHUT_RDWR); rd.join(); close_fd(fd);
    for (ModClient* m : {&fast, &slow, &c2, &cell}) { m->stop = true; if (m->th.joinable()) m->th.join(); }

    std::printf("-- plan / feed\n");
    int plans = 0, hellos = 0;
    for (auto& l : lines) { if (str(l, "type") == "plan") plans++; if (str(l, "type") == "hello") hellos++; }
    CHECK(hellos == 1 && plans == 4, "hello + 4 plan messages (got %d / %d)", hellos, plans);

    {   // per-band gain from the file reaches the plan message, the looks and the radio; the radio's real gain range is announced
        bool plan_ok = false, range_ok = false;
        for (auto& l : lines) if (str(l, "type") == "plan" && (int)num(l, "lane") == 2) {
            size_t p = l.find("\"S 3000-3500\""); plan_ok = p != std::string::npos && num(l.substr(p), "gain") == 18.0;
            range_ok = num(l, "gain_min") == 0.0 && num(l, "gain_max") == 60.0;
        }
        bool lane1g = false;
        for (auto& l : lines) if (str(l, "type") == "plan" && (int)num(l, "lane") == 1) {
            size_t p = l.find("\"D-STAR 439.4125\""); lane1g = p != std::string::npos && num(l.substr(p), "gain") == 10.0;
            p = l.find("\"DMR 446.118528\""); lane1g &= p != std::string::npos && num(l.substr(p), "gain") == 8.0;
        }
        CHECK(lane1g, "lane 1 plan: 10 dB default, DMR 446.118528 at 8 dB from the file (spaces around the name are trimmed)");
        CHECK(plan_ok, "per-band gain (--bands) is in the plan message");
        CHECK(range_ok, "the plan message carries the radio's gain range (0..60)");
        bool g18 = false, others25 = true;
        for (auto& l : lines) if (str(l, "type") == "look" && (int)num(l, "lane") == 2) {
            if (str(l, "band") == "S 3000-3500") g18 |= num(l, "gain") == 18.0;
            else others25 &= num(l, "gain") == 25.0;
        }
        CHECK(g18 && others25, "lane 2 looks of that band run at 18 dB, the other lane 2 bands at 25 dB");
    }
    std::printf("-- scheduling (same plan, 10 ms switch + dwell)\n");
    std::map<int, std::vector<std::string>> lk;
    for (auto& l : lines) if (str(l, "type") == "look") lk[(int)num(l, "lane")].push_back(l);
    for (int lane = 0; lane < 4; lane++) CHECK(lk[lane].size() > 3, "lane %d produced %zu looks", lane, lk[lane].size());
    // lane 3: unpinned looks follow the plan order with ~20 ms per look; lane 2: ~160 ms per look
    auto spacing = [&](int lane, double from_s, double to_s) {
        std::vector<double> d; double prev = NAN;
        for (auto& l : lk[lane]) { double t = num(l, "time"); if (t < from_s || t > to_s) { prev = NAN; continue; } if (std::isfinite(prev)) d.push_back(t - prev); prev = t; }
        double s = 0; for (double x : d) s += x;
        return d.empty() ? NAN : s / d.size();
    };
    double tstart = num(lk[2].front(), "time");
    double m3 = spacing(2, tstart, tstart + 2.4);
    CHECK(std::fabs(m3 - 0.160) < 0.012, "lane 2 look spacing %.1f ms (want 160)", m3 * 1e3);
    double m4 = spacing(3, tstart, tstart + 2.4);          // before the PIN at ~2.5 s: still the 9-band plan
    CHECK(std::fabs(m4 - 0.020) < 0.004, "lane 3 look spacing %.1f ms (want 20)", m4 * 1e3);
    {   // lane 2 order = plan order
        auto f = frame_for(LANE_RADAR, 25); bool ok = true;
        for (size_t i = 1; i < lk[2].size() && i < 12; i++) {
            int a = (int)num(lk[2][i - 1], "idx"), b = (int)num(lk[2][i], "idx");
            ok &= (b == (a + 1) % (int)f.size()) && str(lk[2][i], "band") == f[b].name;
        }
        CHECK(ok, "lane 2 looks follow the plan order, band names and indexes");
    }

    std::printf("-- look verdict (MAIN_APP_V6: the FPGA's detector decides, the core has none)\n");
    // The synthetic radio is not gated like the v6 FPGA: it sends every sample, so every look that got samples is ACTIVE with a
    // finite peak, and the core reports no floor and no narrowband line of its own.
    bool all_active = true, no_core_det = true; int n4 = 0;
    for (auto& l : lk[2]) {
        if (num(l, "time") < tstart + 1.2) continue;
        n4++;
        all_active &= flag(l, "active") && std::isfinite(num(l, "peak"));
        no_core_det &= !flag(l, "nb_active") && !std::isfinite(num(l, "floor"));
    }
    CHECK(n4 > 10 && all_active, "every lane 2 look that received samples is ACTIVE with a peak (%d looks)", n4);
    CHECK(no_core_det, "no floor and no narrowband line from the core on any lane 2 look");
    double tone = -200, noise = -200;
    for (auto& l : lk[2]) if (num(l, "time") > tstart + 1.2) { double v = num(l, "peak"); if (str(l, "band") == "S 2700-3100") tone = std::max(tone, v); else noise = std::max(noise, v); }
    CHECK(tone > noise, "the lane 2 tone band's peak (%.1f dBFS) is above the noise-only bands (%.1f dBFS)", tone, noise);
    int c4act = 0, c4bad = 0;
    for (auto& l : lk[3]) if (num(l, "time") > tstart + 1.2) { if (str(l, "band") == "LTE 3576 937.6") { if (flag(l, "active")) c4act++; } else if (flag(l, "active")) c4bad++; }
    CHECK(c4act >= 1 && c4bad == 0, "lane 3 B8 ACTIVE by power, no other lane 3 band (active=%d, false=%d)", c4act, c4bad);
    { bool sp = !lk[3].empty(); for (auto& l : lk[3]) sp &= num(l, "span_hz") == 500e3; CHECK(sp, "lane 3 look messages carry span 500 kHz (%zu looks)", lk[3].size()); }

    std::printf("-- gain / bandwidth sent per look\n");
    CHECK(radio.bw_calls_ > 100 && radio.last_bw_[0] == 1e6 && radio.last_bw_[2] == 1e6 && radio.last_bw_[1] == 2e6, "bandwidth sent with every look: 1 MHz on lane 0/lane 2/lane 3, 2 MHz on lane 1 (%d calls)", radio.bw_calls_.load());
    CHECK(radio.gain_calls_[LANE_RADAR] > 10 && radio.gain_[LANE_CELLULAR] == 25.0, "gain is re-sent when a look needs another gain (lane 2: %d set_gain calls), lane 3 stays at %.0f dB", radio.gain_calls_[LANE_RADAR].load(), radio.gain_[LANE_CELLULAR].load());

    std::printf("-- control lines from the dashboard\n");
    bool g30 = false, back = false;
    for (auto& l : lines) if (str(l, "type") == "look" && (int)num(l, "lane") == 0) { if (num(l, "gain") == 30.0) g30 = true; else if (g30 && num(l, "gain") == 25.0) back = true; }
    CHECK(g30 && back, "GAIN 0 30 reached the radio, GAIN 0 AUTO returned to the plan gain");
    {
        int pinned = 0, other = 0; double pin_from = 1e18, pin_to = 0;
        for (auto& l : lk[3]) { double t = num(l, "time"); if (t > tstart + 2.7 && t < tstart + 4.3) { if (str(l, "band") == "LTE 3576 937.6") pinned++; else other++; } }
        (void)pin_from; (void)pin_to;
        int pinned_valid = 0;
        for (auto& l : lk[3]) { double t = num(l, "time"); if (t > tstart + 2.7 && t < tstart + 4.3 && std::isfinite(num(l, "peak"))) pinned_valid++; }
        CHECK(pinned_valid >= pinned - 2, "locked band: every look has a verdict (%d of %d), no settle skip without a retune", pinned_valid, pinned);
        CHECK(pinned > 20 && other == 0, "PIN 3 held lane 3 on one band (%d looks in the pinned window, %d on others)", pinned, other);
        bool resumed = false;
        for (auto& l : lk[3]) if (num(l, "time") > tstart + 4.5 && str(l, "band") != "LTE 3576 937.6") resumed = true;
        CHECK(resumed, "UNPIN 3 returned lane 3 to the MON plan");
    }

    std::printf("-- module buffers (IQ + CF, ready-to-send / ready-to-receive)\n");
    CHECK(fast.rate == 1e6 && c2.rate == 200e3 && cell.rate == 500e3, "StreamHello sample rates: lane 2 %.0f, lane 1 %.0f, lane 3 %.0f", fast.rate, c2.rate, cell.rate);
    CHECK(fast.got.size() > 8, "fast module on lane 2 received %zu entries", fast.got.size());
    std::set<double> plan_cf; for (auto& l : frame_for(LANE_RADAR, 25)) plan_cf.insert(l.cf_hz);
    bool cf_ok = true, n_ok = true, dc_ok = true; double meanabs = 0;
    for (auto& e : fast.got) {
        cf_ok &= plan_cf.count(e.cf) > 0;
        n_ok &= (e.iq.size() > 100000 && e.iq.size() < 160000);              // 150 ms + 10 ms - 14 ms settle ~ 146k samples
        cf32 m(0, 0); for (auto& s : e.iq) m += s; m /= (float)e.iq.size();
        meanabs = std::max(meanabs, (double)std::abs(m));
    }
    dc_ok = meanabs < 0.02;
    CHECK(cf_ok, "every lane 2 entry carries a CF from the plan");
    CHECK(n_ok, "lane 2 entries hold the settled part of one look (~146k samples)");
    CHECK(dc_ok, "entries are DC-free (worst |mean| %.4f, the radio had 0.36)", meanabs);
    double tone_pwr = 0, noise_pwr = 0; int tn = 0, nn = 0;
    for (auto& e : fast.got) { double p = 0; for (auto& s : e.iq) p += std::norm(s); p /= e.iq.size(); if (e.cf == 2900e6) { if (p > 1e-3) { tone_pwr += p; tn++; } } else { noise_pwr += p; nn++; } }
    CHECK(tn >= 1 && nn >= 1 && (tone_pwr / tn) > 5 * (noise_pwr / nn), "the entry of the band with the tone shows the tone (%.2e vs noise %.2e)", tn ? tone_pwr / tn : 0, nn ? noise_pwr / nn : 0);
    CHECK(!c2.got.empty(), "lane 1 module received %zu entries at 200 kS/s", c2.got.size());
    bool c2n = true, adsb_seen = false, adsb_size = true;
    for (auto& e : c2.got) {
        if (e.cf == 1090e6) { adsb_seen = true; adsb_size &= e.iq.size() > 1000 && e.iq.size() <= 504096; }      // 2 MS/s, cut at 250 ms (500000 samples)
        else c2n &= e.iq.size() > 0 && e.iq.size() < 60000;                                                   // 200 kS/s, <= 250 ms
    }
    CHECK(c2n, "lane 1 entries of every band except ADS-B are 200 kS/s sized (<= 250 ms)");
    {   // the retune transient (samples of +-0.5 and more, the normal level is +-0.05 around the removed DC) must be in no entry, tail entries included
        double worst = 0; size_t worst_n = 0;
        for (auto& e : c2.got) { double m = 0; for (auto& s : e.iq) m = std::max(m, (double)std::max(std::fabs(s.real()), std::fabs(s.imag()))); if (m > worst) { worst = m; worst_n = e.iq.size(); } }
        CHECK(!c2.got.empty() && worst < 0.2, "no retune transient in any lane 1 entry, tail entries included (largest sample %.3f, in an entry of %zu samples)", worst, worst_n);
    }
    CHECK(adsb_seen && adsb_size, "the ADS-B look is delivered at 2 MS/s: entries of up to 500000 samples");
    {
        int adsb_active = 0, adsb_span_ok = 1, other_span_ok = 1;
        for (auto& l : lk[1]) {
            bool adsb = str(l, "band") == "ADS-B 1090";
            if (adsb) { if (flag(l, "active")) adsb_active++; adsb_span_ok &= num(l, "span_hz") == 2e6; }
            else other_span_ok &= num(l, "span_hz") == 200e3;
        }
        CHECK(adsb_active >= 1, "the 2 MS/s ADS-B look detects the tone (ACTIVE %d times)", adsb_active);
        CHECK(adsb_span_ok && other_span_ok, "look messages carry span 2 MHz for ADS-B and 200 kHz for the other lane 1 bands");
    }
    CHECK(!cell.got.empty() && cell.got.front().iq.size() > 2500 && cell.got.front().iq.size() < 3500, "lane 3 module got %zu entries, 6 ms of settled IQ at 500 kS/s each (%zu samples)", cell.got.size(), cell.got.empty() ? 0 : cell.got.front().iq.size());
    // drop-and-count: the slow module must have drops, the fast one none; nothing blocked the scan (spacing checked above)
    double fast_drops = -1, slow_drops = -1, slow_sent = 0, fast_sent = 0;
    for (auto& l : lines) if (str(l, "type") == "modules" && (int)num(l, "lane") == 2) {
        size_t p = l.find("\"name\":\"fast\""); if (p != std::string::npos) { fast_sent = num(l.substr(p), "sent"); fast_drops = num(l.substr(p), "drops"); }
        p = l.find("\"name\":\"slow\""); if (p != std::string::npos) { slow_sent = num(l.substr(p), "sent"); slow_drops = num(l.substr(p), "drops"); }
    }
    CHECK(fast_drops == 0, "fast module: %.0f entries sent, %.0f drops", fast_sent, fast_drops);
    CHECK(slow_drops > 0 && slow_sent >= 1, "slow module: %.0f sent, %.0f dropped and counted (the scan never waited)", slow_sent, slow_drops);

    std::printf("-- module hold request (the SRC, CF line of the diagram)\n");
    if (std::getenv("TEST_DUMP_LANE1")) for (auto& l : lk[1]) std::printf("   lane 1 %.2f %s\n", num(l, "time") - ref_t0, str(l, "band").c_str());
    {
        int held = 0, held_other = 0, ref_bands = 0, after_other = 0;
        std::set<std::string> ref;
        double t_hold = 1e18;                                   // the hold applies when the look in progress ends: from the first P25 look on lane 1 must stay there
        for (auto& l : lk[1]) { double t = num(l, "time"); if (t > hold_t0 && str(l, "band") == "P25 450.09375") t_hold = std::min(t_hold, t); }
        for (auto& l : lk[1]) {
            double t = num(l, "time");
            std::string b = str(l, "band");
            if (t > t_hold - 0.05 && t < rel_t - 0.15) { if (b == "P25 450.09375") held++; else held_other++; }
            if (t > ref_t0 + 0.2 && t < hold_t0 - 0.1) ref.insert(b);
            if (t > rel_t + 0.4) { if (b != "P25 450.09375") after_other++; }
        }
        ref_bands = (int)ref.size();
        CHECK(held >= 4 && held_other == 0, "while a module holds P25 450.09375, lane 1 stays on it (%d looks there, %d elsewhere)", held, held_other);
        CHECK(ref_bands >= 2, "a request for a CF that is no lane 1 band changes nothing (%d different bands scanned meanwhile)", ref_bands);
        CHECK(after_other >= 2, "after the release lane 1 is back on the MON plan (%d looks of other bands)", after_other);
        bool st_hold = false;
        for (auto& l : lines) if (str(l, "type") == "status" && l.find("\"hold\":[\"\",\"P25 450.09375\"") != std::string::npos) st_hold = true;
        CHECK(st_hold, "the status message shows the held band");
    }
    std::printf("%s (%d failed)\n", g_fail ? "FAILED" : "ALL PASSED", g_fail);
    return g_fail ? 1 : 0;
}
