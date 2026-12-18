// rx_v45_capture -- first-light tool for the v4.5 activity-gated channelizer image.
// Local only (HemP / Avgarde Systems), 2026-09-28. Written before the v4.5 bitstream exists.
//
// What it does (one channelizer instance = one antenna):
//   1. register check: NUM_TAPS 512, FFT_MAX 16, INST_ID == --inst, RB 130 == 0, RB 141 == 0,
//      STATUS (RB 131) decoded, FRAME_COUNT (RB 134) sampled twice -> frame rate
//   2. optional writes: --thresh-db (SR 137), --fcap (SR 138), --win-half (SR 140), --soft-reset (SR 139)
//   3. live capture: Radio -> DDC -> pfbchannelizer_<inst> -> host, ONE CHDR packet per recv(),
//      every packet checked (W0 marker/ant/mode/ver, W2, length = 3 + F*k, seq, W1 continuity),
//      per-second line with RB 131 / RB 134 / RB 141, per-channel power of the payload
//   4. --out FILE: raw packets for offline re-check (--decode FILE)
// Pure-silence test on a 2942: use a REAL antenna (0 or 2) with nothing keyed -> 0 packets while
// FRAME_COUNT advances ~ rate/8 per second. Instances 1 and 3 get NO input on a 2942 (their radio
// ports have no RF frontend), so they cannot show that.
// --selftest FILE runs the same packet checker on simulation output ("<hex> <last>" lines, "H" =
// hard reset), e.g. v45_simbuild/lockstep/run_bp1/gd_out.txt with --inst 1.
//
// It does NOT reconstruct the 16-channel stream for GNU Radio -- that is host v4 (FROZEN_DESIGN E).
//
// Build (rfnoc3 / UHD 3.15, explicit paths -- never activate one conda env on top of another):
//   R=/home/avgarde/miniconda3/envs/rfnoc3
//   g++ -std=c++14 -O2 rx_v45_capture.cpp -o rx_v45_capture -I$R/include -L$R/lib -luhd
//       -lboost_system -lpthread -Wl,-rpath,$R/lib        (one line)
#include <uhd/device3.hpp>
#include <uhd/rfnoc/block_ctrl_base.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/rfnoc/ddc_block_ctrl.hpp>
#include <uhd/rfnoc/graph.hpp>
#include <uhd/stream.hpp>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

// ---------------------------------------------------------------- register map (wrapper v4.5)
static const uint32_t RB_NUM_TAPS = 128, RB_AVG_LEN = 130, RB_STATUS = 131, RB_FRAME_COUNT = 134,
                      RB_INST_ID = 136, RB_FFT_MAX = 137, RB_OVERFLOW = 141;
static const uint32_t SR_THRESH_T = 137, SR_FCAP = 138, SR_SOFT_RESET = 139, SR_WIN_HALF = 140;
static const double MASTER_CLOCK = 200e6;

struct AntMap { const char* radio; size_t rport; const char* ddc; };
static const AntMap ANT[4] = {                      // same map as rx_channelize_multi
    { "0/Radio_0", 0, "0/DDC_0" }, { "0/Radio_0", 1, "0/DDC_1" },
    { "0/Radio_1", 0, "0/DDC_2" }, { "0/Radio_1", 1, "0/DDC_3" } };

static int popc(uint32_t m) { int n = 0; for (int b = 0; b < 16; ++b) n += (m >> b) & 1; return n; }

// ---------------------------------------------------------------- packet checker
// Same rules as chk_v4_core.py / chk_gate_unit.py, applied to one packet at a time.
struct Checker {
    int ant = -1;                 // expected antenna id in W0 (-1: do not check)
    uint64_t pkts = 0, words = 0, bad_hdr = 0, bad_len = 0, short_pkts = 0, seq_err = 0,
             w1_gap_unflagged = 0, flag_order = 0, flag_drop = 0, flag_disc = 0, flag_cap = 0,
             frames_sent = 0, frames_skipped = 0;
    bool have_prev = false; uint32_t prev_seq = 0, prev_ep = 0, prev_w1 = 0, prev_F = 0;
    uint32_t last_mask = 0;
    std::map<uint32_t, uint64_t> mask_pkts;        // mask -> packets
    double pw[16] = {0}; uint64_t pn[16] = {0};    // payload power per channel
    std::vector<std::string> notes;
    void note(const std::string& s) { if (notes.size() < 12) notes.push_back(s); }

    void packet(const std::vector<uint32_t>& p) {
        ++pkts; words += p.size();
        if (p.size() < 4) { ++bad_len; note("runt packet, " + std::to_string(p.size()) + " words"); return; }
        const uint32_t w0 = p[0], w1 = p[1], w2 = p[2];
        const uint32_t mark = w0 >> 24, a = (w0 >> 20) & 15, mode = (w0 >> 18) & 3, ver = (w0 >> 16) & 3,
                       m = w0 & 0xFFFF, seq = w2 >> 24, ep = (w2 >> 16) & 255, fl = (w2 >> 8) & 255;
        char b[160];
        if (mark != 0xA5 || mode != 0 || ver != 1 || m == 0 || (w2 & 0xFF) || (fl & 0xF0) ||
            (ant >= 0 && int(a) != ant)) {
            ++bad_hdr; std::snprintf(b, sizeof b, "bad header W0=%08x W2=%08x (pkt %llu)", w0, w2,
                                     (unsigned long long)pkts); note(b);
        }
        if (fl & 1) ++flag_cap;
        if (fl & 2) ++flag_order;
        if (fl & 4) ++flag_drop;
        if (fl & 8) { ++flag_disc; note("W2 flag [3]: a packet was DISCARDED (must never happen)"); }
        // seq: +1 per delivered packet, restarts at 0 in a new epoch
        if (have_prev) {
            const uint32_t exp = (ep == prev_ep) ? ((prev_seq + 1) & 255) : 0;
            if (seq != exp) { ++seq_err; std::snprintf(b, sizeof b, "seq %u, expected %u (epoch %u)", seq, exp, ep); note(b); }
        } else if (seq != 0) { note("first packet seq " + std::to_string(seq) + " (capture started mid-epoch: OK)"); }
        // length = 3 + F*k (short only after a channel-order error, flagged in the NEXT packet)
        const int k = popc(m); const size_t L = p.size() - 3;
        uint32_t F = 0;
        if (k && L % k == 0 && L / k >= 1 && L / k <= 22 && L / k <= size_t(349 / k)) F = uint32_t(L / k);
        else { ++short_pkts; F = k ? uint32_t(L / k) : 0;
               std::snprintf(b, sizeof b, "short/partial packet: %zu payload words, k=%d (W1=%u)", L, k, w1); note(b); }
        // W1 continuity within an epoch: next W1 = prev W1 + prev F unless frames were skipped,
        // which must be explained by flag [2] (mask was 0) or [1] (order error) in THIS W2.
        if (have_prev && ep == prev_ep) {
            const int64_t gap = int64_t(w1) - int64_t(prev_w1) - int64_t(prev_F);
            if (gap > 0) { frames_skipped += uint64_t(gap);
                if (!(fl & 0x06)) { ++w1_gap_unflagged;
                    std::snprintf(b, sizeof b, "W1 jumped %lld frames with no drop/order flag", (long long)gap); note(b); } }
            else if (gap < 0) { ++w1_gap_unflagged; note("W1 went backwards within an epoch"); }
        }
        frames_sent += F; ++mask_pkts[m]; last_mask = m;
        // payload power per channel (channels ascending, k per frame)
        int ch[16], n = 0; for (int c = 0; c < 16; ++c) if (m >> c & 1) ch[n++] = c;
        for (size_t j = 0; k && j < L; ++j) {
            const int16_t I = int16_t(p[3 + j] >> 16), Q = int16_t(p[3 + j] & 0xFFFF);
            const int c = ch[j % k]; pw[c] += double(I) * I + double(Q) * Q; ++pn[c];
        }
        have_prev = true; prev_seq = seq; prev_ep = ep; prev_w1 = w1; prev_F = F;
    }
    bool ok() const { return pkts == 0 || (!bad_hdr && !bad_len && !seq_err && !w1_gap_unflagged && !flag_disc && !flag_cap); }
    void report() const {
        std::printf("  packets %llu, words %llu, frames sent %llu, frames skipped (not streamed) %llu\n",
                    (unsigned long long)pkts, (unsigned long long)words, (unsigned long long)frames_sent,
                    (unsigned long long)frames_skipped);
        std::printf("  header errors %llu, runt %llu, short (order-error closes) %llu, seq errors %llu, "
                    "unexplained W1 gaps %llu\n", (unsigned long long)bad_hdr, (unsigned long long)bad_len,
                    (unsigned long long)short_pkts, (unsigned long long)seq_err, (unsigned long long)w1_gap_unflagged);
        std::printf("  W2 flags seen: cap %llu, order %llu, mask-0 drop %llu, DISCARD %llu\n",
                    (unsigned long long)flag_cap, (unsigned long long)flag_order,
                    (unsigned long long)flag_drop, (unsigned long long)flag_disc);
        for (auto& kv : mask_pkts) std::printf("  mask %04x : %llu packets\n", kv.first, (unsigned long long)kv.second);
        for (int c = 0; c < 16; ++c) if (pn[c])
            std::printf("  ch%-2d  %8llu samples  mean power %6.1f dBFS\n", c, (unsigned long long)pn[c],
                        10.0 * std::log10(pw[c] / pn[c] / (32768.0 * 32768.0) + 1e-30));
        for (auto& s : notes) std::printf("   note: %s\n", s.c_str());
        std::printf("  PACKET VERDICT: %s\n", ok() ? "PASS" : "FAIL");
    }
};

// ---------------------------------------------------------------- offline modes
static int selftest(const std::string& fn, int ant) {       // simulation text: "<hex> <last>", "H"
    std::ifstream f(fn); if (!f) { std::printf("cannot open %s\n", fn.c_str()); return 1; }
    Checker ck; ck.ant = ant; std::vector<uint32_t> cur; std::string line; uint64_t cut = 0;
    while (std::getline(f, line)) {
        if (line.empty()) continue;
        if (line[0] == 'H') { if (!cur.empty()) { cut += cur.size(); cur.clear(); } ck.have_prev = false; continue; }
        std::istringstream is(line); std::string hx; int last = 0; is >> hx >> last;
        cur.push_back(uint32_t(std::stoul(hx, nullptr, 16)));
        if (last) { ck.packet(cur); cur.clear(); }
    }
    std::printf("== selftest %s (ant %d)%s\n", fn.c_str(), ant,
                cut ? "  (words cut by a hard reset discarded, as the FIFO/framer do)" : "");
    ck.report();
    if (!cur.empty()) std::printf("  trailing fragment: %zu words -> FAIL\n", cur.size());
    return (ck.ok() && cur.empty()) ? 0 : 1;
}
static int decode(const std::string& fn, int ant) {         // --out capture: "V45CAP1\n" + records
    std::ifstream f(fn, std::ios::binary); char magic[8];
    if (!f.read(magic, 8) || std::memcmp(magic, "V45CAP1\n", 8)) { std::printf("not a v45 capture\n"); return 1; }
    Checker ck; ck.ant = ant; uint32_t n; uint64_t t;
    while (f.read((char*)&n, 4) && f.read((char*)&t, 8)) {
        std::vector<uint32_t> p(n); if (!f.read((char*)p.data(), 4 * n)) break; ck.packet(p);
    }
    std::printf("== decode %s\n", fn.c_str()); ck.report(); return ck.ok() ? 0 : 1;
}

// ---------------------------------------------------------------- hardware
static void print_status(uint64_t s) {
    std::printf("epoch %3llu  seq %3llu  flags %02llx%s  occupancy %2llu  mask_open %04llx  det_mask %04llx",
        (unsigned long long)(s >> 56), (unsigned long long)((s >> 48) & 255), (unsigned long long)((s >> 40) & 255),
        ((s >> 40) & 0x18) ? " (FAULT bit)" : "", (unsigned long long)((s >> 32) & 31),
        (unsigned long long)((s >> 16) & 0xFFFF), (unsigned long long)(s & 0xFFFF));
}

int main(int argc, char** argv) {
    int inst = 0, ant = -1, fcap = -1, win = -1; double freq = 446.10625e6, rate = 200e3, gain = 30.0,
    secs = 20.0, thr_db = -1; bool regs_only = false, soft = false; std::string out, sfile, dfile;
    for (int i = 1; i < argc; ++i) { std::string a = argv[i]; auto nx = [&] { return std::string(argv[++i]); };
        if (a == "--inst") inst = std::stoi(nx());      else if (a == "--ant") ant = std::stoi(nx());
        else if (a == "--freq") freq = std::stod(nx()); else if (a == "--rate") rate = std::stod(nx());
        else if (a == "--gain") gain = std::stod(nx()); else if (a == "--secs") secs = std::stod(nx());
        else if (a == "--thresh-db") thr_db = std::stod(nx()); else if (a == "--fcap") fcap = std::stoi(nx());
        else if (a == "--win-half") win = std::stoi(nx()); else if (a == "--soft-reset") soft = true;
        else if (a == "--regs-only") regs_only = true;  else if (a == "--out") out = nx();
        else if (a == "--selftest") sfile = nx();       else if (a == "--decode") dfile = nx();
        else { std::printf("unknown option %s\n", a.c_str()); return 2; } }
    if (inst < 0 || inst > 3) { std::printf("--inst must be 0..3\n"); return 2; }
    if (!sfile.empty()) return selftest(sfile, inst);
    if (!dfile.empty()) return decode(dfile, inst);
    if (ant < 0) ant = inst;                               // INST_ID n is wired to antenna n
    if (ant > 3) { std::printf("--ant must be 0..3\n"); return 2; }
    if (fcap != -1 && (fcap < 1 || fcap > 22)) { std::printf("--fcap must be 1..22 (SR 138 is 5 bits: 32 -> 0)\n"); return 2; }
    if (thr_db != -1 && (thr_db < 6.0 || thr_db > 24.0)) { std::printf("--thresh-db must be 6..24 (RTL clamps below 6 dB)\n"); return 2; }
    if (win != -1 && (win < 1 || win > 4095)) { std::printf("--win-half must be 1..4095 ticks\n"); return 2; }

    auto dev = uhd::device3::make(uhd::device_addr_t("type=x300,addr=192.168.10.2"));
    const uhd::rfnoc::block_id_t CHAN("0/pfbchannelizer_" + std::to_string(inst));
    auto chan = dev->get_block_ctrl(CHAN);
    // ---- 1. register check
    const uint64_t taps = chan->user_reg_read64(RB_NUM_TAPS), fmax = chan->user_reg_read64(RB_FFT_MAX),
                   iid = chan->user_reg_read64(RB_INST_ID), avg = chan->user_reg_read64(RB_AVG_LEN),
                   ovf = chan->user_reg_read64(RB_OVERFLOW);
    bool regs_ok = (taps == 512 && fmax == 16 && iid == uint64_t(inst) && avg == 0 && ovf == 0);
    std::printf("\n=== rx_v45_capture: %s ===\n", CHAN.to_string().c_str());
    std::printf("  NUM_TAPS %llu (512)  FFT_MAX %llu (16)  INST_ID %llu (%d)  AVG_LEN %llu (0)  RB141 %llu (0)  -> %s\n",
        (unsigned long long)taps, (unsigned long long)fmax, (unsigned long long)iid, inst,
        (unsigned long long)avg, (unsigned long long)ovf, regs_ok ? "OK" : "*** MISMATCH ***");
    if (iid != uint64_t(inst)) std::printf("  *** INST_ID mismatch: this is not a v4.5 image, or the CE order changed ***\n");
    // ---- 2. optional writes (before streaming; a soft reset only while stopped, H5)
    if (thr_db != -1) { const uint32_t t = uint32_t(std::lround(std::pow(10.0, thr_db / 10.0) * 256.0));
        chan->sr_write(SR_THRESH_T, t); std::printf("  SR 137 THRESH_T <- %u (%.2f dB)\n", t, thr_db); }
    if (fcap != -1) { chan->sr_write(SR_FCAP, uint32_t(fcap)); std::printf("  SR 138 FCAP <- %d\n", fcap); }
    if (win != -1)  { chan->sr_write(SR_WIN_HALF, uint32_t(win)); std::printf("  SR 140 WIN_HALF <- %d ticks\n", win); }
    if (soft)       { chan->sr_write(SR_SOFT_RESET, 1); std::printf("  SR 139 SOFT_RESET pulsed\n"); }
    std::printf("  STATUS  "); print_status(chan->user_reg_read64(RB_STATUS)); std::printf("\n");
    if (regs_only) {
        const uint64_t f0 = chan->user_reg_read64(RB_FRAME_COUNT);
        std::printf("  FRAME_COUNT %llu (not streaming: it only advances while samples flow)\n", (unsigned long long)f0);
        return regs_ok ? 0 : 1;
    }
    // ---- 3. graph + stream (same pattern as rx_channelize_multi: graph first, streamer last)
    const uhd::rfnoc::block_id_t RADIO(ANT[ant].radio), DDCB(ANT[ant].ddc); const size_t RPORT = ANT[ant].rport;
    auto radio = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(RADIO);
    auto ddc = dev->get_block_ctrl<uhd::rfnoc::ddc_block_ctrl>(DDCB);
    radio->set_rate(MASTER_CLOCK); radio->set_rx_antenna("RX2", RPORT);
    const double af = radio->set_rx_frequency(freq, RPORT), ag = radio->set_rx_gain(gain, RPORT);
    ddc->set_arg<double>("input_rate", MASTER_CLOCK, 0); ddc->set_arg<double>("output_rate", rate, 0);
    ddc->set_arg<double>("freq", 0.0, 0);
    const double rb_out = ddc->get_arg<double>("output_rate", 0);
    std::printf("  ant%d %s:%zu LO %.6f MHz gain %.1f -> %s out %.6f MS/s%s -> %s\n", ant, RADIO.to_string().c_str(),
                RPORT, af / 1e6, ag, DDCB.to_string().c_str(), rb_out / 1e6,
                std::fabs(rb_out - rate) > 1.0 ? "  *** RATE DID NOT TAKE ***" : "", CHAN.to_string().c_str());
    auto graph = dev->create_graph("v45_capture");
    graph->connect(RADIO, RPORT, DDCB, 0); graph->connect(DDCB, 0, CHAN, 0);
    uhd::stream_args_t sa("sc16", "sc16"); sa.args["block_id"] = CHAN.to_string(); sa.args["block_port"] = "0";
    auto rx = dev->get_rx_stream(sa);
    std::vector<std::complex<int16_t>> buf(rx->get_max_num_samps());
    std::ofstream of; if (!out.empty()) { of.open(out, std::ios::binary); of.write("V45CAP1\n", 8); }
    Checker ck; ck.ant = ant; int mapping = 0;            // 0 unknown, 1 = I in [31:16], 2 = swapped
    uint64_t tmo = 0, ovfl = 0, sec_pk = 0, sec_w = 0;
    uhd::stream_cmd_t cmd(uhd::stream_cmd_t::STREAM_MODE_START_CONTINUOUS); cmd.stream_now = true;
    rx->issue_stream_cmd(cmd);
    const auto t0 = std::chrono::steady_clock::now(); auto tsec = t0;
    uint64_t fc_prev = chan->user_reg_read64(RB_FRAME_COUNT);
    std::printf("  streaming %.0f s; one line per second:\n", secs);
    while (std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count() < secs) {
        uhd::rx_metadata_t md;
        const size_t n = rx->recv(&buf.front(), buf.size(), md, 0.2, true);   // ONE packet
        if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_TIMEOUT) ++tmo;   // silence is normal
        else if (md.error_code == uhd::rx_metadata_t::ERROR_CODE_OVERFLOW) ++ovfl;
        else if (md.error_code != uhd::rx_metadata_t::ERROR_CODE_NONE)
            std::printf("  recv error: %s\n", md.strerror().c_str());
        if (n) {
            // sc16 item -> 32-bit word. The gate writes {I[15:0], Q[15:0]}; the first packet's A5 marker
            // decides (and proves) which half UHD delivers as real().
            std::vector<uint32_t> p(n);
            for (size_t i = 0; i < n; ++i) {
                const uint32_t re = uint16_t(buf[i].real()), im = uint16_t(buf[i].imag());
                p[i] = (mapping == 2) ? ((im << 16) | re) : ((re << 16) | im);
            }
            if (mapping == 0) {
                if ((p[0] >> 24) == 0xA5) { mapping = 1; std::printf("  word mapping: real() = bits [31:16] (A5 marker found)\n"); }
                else if ((uint16_t(buf[0].imag()) >> 8) == 0xA5) { mapping = 2; std::printf("  word mapping: SWAPPED (imag = [31:16])\n");
                    for (size_t i = 0; i < n; ++i) p[i] = (uint32_t(uint16_t(buf[i].imag())) << 16) | uint16_t(buf[i].real()); }
                else std::printf("  *** first packet has no A5 marker: W0=%08x -- not a v4.5 packet? ***\n", p[0]);
            }
            ck.packet(p); ++sec_pk; sec_w += n;
            if (of) { const uint32_t nw = uint32_t(n);
                const uint64_t tn = uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(
                                        std::chrono::steady_clock::now() - t0).count());
                of.write((const char*)&nw, 4); of.write((const char*)&tn, 8); of.write((const char*)p.data(), 4 * n); }
        }
        const auto now = std::chrono::steady_clock::now();
        if (now - tsec >= std::chrono::seconds(1)) {
            const double dt = std::chrono::duration<double>(now - tsec).count(); tsec = now;
            const uint64_t fc = chan->user_reg_read64(RB_FRAME_COUNT), st = chan->user_reg_read64(RB_STATUS),
                           o = chan->user_reg_read64(RB_OVERFLOW);
            std::printf("  t=%5.1f  pkts %5llu  words %7llu  frames/s %8.0f (expect %.0f)  RB141 %llu  ",
                std::chrono::duration<double>(now - t0).count(), (unsigned long long)sec_pk,
                (unsigned long long)sec_w, double(fc - fc_prev) / dt, rate / 8.0, (unsigned long long)o);
            print_status(st); std::printf("%s\n", sec_pk ? "" : "   <- SILENT (no packets)");
            fc_prev = fc; sec_pk = sec_w = 0;
        }
    }
    uhd::stream_cmd_t stop(uhd::stream_cmd_t::STREAM_MODE_STOP_CONTINUOUS); rx->issue_stream_cmd(stop);
    const uint64_t ovf_end = chan->user_reg_read64(RB_OVERFLOW);
    std::printf("\n  recv timeouts %llu (normal while silent), UHD overflows %llu, RB141 at end %llu\n",
                (unsigned long long)tmo, (unsigned long long)ovfl, (unsigned long long)ovf_end);
    ck.report();
    const bool pass = regs_ok && ck.ok() && ovf_end == 0 && ovfl == 0;
    std::printf("  OVERALL: %s\n", pass ? "PASS" : "FAIL");
    return pass ? 0 : 1;
}
