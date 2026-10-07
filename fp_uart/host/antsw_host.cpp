// antsw_host -- live antenna selection through the X310 front-panel GPIO UART (fp_uart image).
// Local work (HemP / Avgardesystems), never published. UHD 3.15 (conda env rfnoc3), RFNoC 3.
//
// Owns the USRP (one UHD process at a time), tells the FPGA which front-panel pin the UART owns
// (register 252; the FPGA drives that pin itself, after the stock GPIO, so UHD's GPIO writes cannot
// touch it -- no stock GPIO register is written by this program), and serves live commands from
// GNU Radio (or anything) over ZMQ:
//   REQ/REP tcp://127.0.0.1:5570   ping | status | ant <1..8|none> | out <hex byte>   [until=<unix ms>]
//   PUB     tcp://127.0.0.1:5571   "W sel ant=<n|none> byte=<hh> frames=<n>" after the chip was driven,
//                                  "W err <text>" on failures
// Antenna map (HemP 2026-10-07): LV8153 output Y(n-1) = antenna n, one line per antenna, "none" =
// all lines low. "out" sends a raw byte (bench/diagnostics: it can raise several lines at once).
// Every selection is CONFIRMED before the reply: the host reads the UART status (readback 24:
// marker "FPUA", busy, queue, frames sent) until both frames of the pair have left the FPGA. (What
// the chip latched is not read back: no feedback line yet -- HemP: to be discussed.)
// If the UART is found disabled or flagged (e.g. after a radio reset), bring-up runs again first.
// The last selection is kept in a state file and sent again at start (the chip's outputs are not
// known after a power cycle of the board or an FPGA load).
//
//   antsw_host [--addr 192.168.10.2] [--pin 3] [--baud 9600] [--chip-addr 0] [--ctl-port 5570]
//              [--meta-port 5571] [--state ~/.antsw_state] [--no-resend]
//   antsw_host --sim TRACE [--rate 200e6] [--sim-reset-after N] ...   no device: writes every register write it would
//              make (and the expected chip output after each selection) to TRACE for the xsim
//              testbench fp_uart/tb/tb_fp_uart_x300.v
// Exit: 0 normal stop (Ctrl-C), 2 bad arguments, 3 image without fp_uart / device problem,
//       4 ZMQ port already in use.
#include <uhd/device3.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/utils/safe_main.hpp>
#include <zmq.h>
#include <atomic>
#include <chrono>
#include <cmath>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <memory>
#include <sstream>
#include <string>
#include <thread>
#include "antsw.hpp"

static std::atomic<bool> g_stop{false};
static void on_signal(int) { g_stop = true; }

// ---------------------------------------------------------------- register access backends
struct Backend {
    virtual ~Backend() {}
    virtual void     write(uint32_t addr, uint32_t data) = 0;
    virtual uint64_t read(uint32_t addr) = 0;
    virtual double   rate() = 0;
    virtual void     expect(uint8_t) {}
    virtual std::string name() const = 0;
};

struct UhdBackend : Backend {
    uhd::device3::sptr dev;
    uhd::rfnoc::radio_ctrl::sptr radio;
    explicit UhdBackend(const std::string& args) {
        dev = uhd::device3::make(uhd::device_addr_t(args));
        radio = dev->get_block_ctrl<uhd::rfnoc::radio_ctrl>(uhd::rfnoc::block_id_t("0/Radio_0"));
        if (!radio) throw std::runtime_error("no 0/Radio_0 on this device");
    }
    void     write(uint32_t a, uint32_t d) override { radio->sr_write(a, d, 0); }
    uint64_t read(uint32_t a) override { return radio->user_reg_read64(a, 0); }
    double   rate() override { return radio->get_rate(); }
    std::string name() const override { return "USRP 0/Radio_0 port 0"; }
};

// No device: log the writes; model the UART status: after a PAIR the next read shows the pair on
// the wire (busy, frames not yet counted), the read after that shows it done.
struct SimBackend : Backend {
    std::FILE* f; double r; uint32_t frames = 0, ctrl = 0, pin = 0x13; int phase = 0;
    int reset_after = 0, done_pairs = 0; bool pending_reset = false;   // fault injection (tests)
    SimBackend(const std::string& path, double rate_hz, int rst_after) : r(rate_hz), reset_after(rst_after) {
        f = std::fopen(path.c_str(), "w");
        if (!f) throw std::runtime_error("cannot write trace " + path);
        std::fprintf(f, "# antsw_host --sim trace: W <addr> <data> (hex) = settings write on radio 0 port 0, "
                        "X <byte> = expected chip output\n");
        std::fflush(f);
    }
    ~SimBackend() { std::fclose(f); }
    void write(uint32_t a, uint32_t d) override {
        std::fprintf(f, "W %02x %08x\n", a, d); std::fflush(f);
        if (a == antsw::SR_CTRL) ctrl = d;
        if (a == antsw::SR_PIN) pin = d & 0x1F;
        if (a == antsw::SR_PAIR) phase = 1;
    }
    uint64_t read(uint32_t a) override {
        if (a == antsw::RB_PIN) return (uint64_t(antsw::MARKER) << 32) | pin;
        if (a != antsw::RB_STATUS) return 0x0BADC0DE0BADC0DEull;
        if (pending_reset && phase == 0) {           // emulated radio reset: UART registers to defaults
            pending_reset = false; ctrl = 0;          // (the pin register is NOT cleared by radio_rst)
            std::fprintf(f, "R\n"); std::fflush(f);
        }
        uint32_t st = (ctrl >> 31) ? antsw::ST_ENABLE : 0;
        if (phase == 1) { phase = 2; st |= antsw::ST_BUSY; }
        else if (phase == 2) {
            phase = 0; frames += 2;
            if (reset_after > 0 && ++done_pairs == reset_after) pending_reset = true;
        }
        return (uint64_t(antsw::MARKER) << 32) | st | (frames & 0xFFFF);
    }
    double rate() override { return r; }
    void expect(uint8_t b) override { std::fprintf(f, "X %02x\n", b); std::fflush(f); }
    std::string name() const override { return "simulation trace"; }
};

// ---------------------------------------------------------------- the switch
struct Switch {
    Backend& be; int pin, chip, baud; std::string state_path;
    uint32_t cpb = 0; int cur = -1; uint8_t cur_byte = 0; uint32_t frames = 0;
    Switch(Backend& b, int p, int c, int bd, std::string st) : be(b), pin(p), chip(c), baud(bd), state_path(std::move(st)) {}

    uint32_t status() { return uint32_t(be.read(antsw::RB_STATUS)); }

    void bring_up() {
        const uint64_t rb = be.read(antsw::RB_STATUS);
        if (uint32_t(rb >> 32) != antsw::MARKER) {
            char e[200]; std::snprintf(e, sizeof e, "readback 24 is %016llx, not the fp_uart marker FPUA: "
                "this FPGA image has no front-panel UART", (unsigned long long)rb);
            throw std::runtime_error(e);
        }
        cpb = antsw::clks_per_bit(be.rate(), baud);
        be.write(antsw::SR_CTRL, 0);                                  // flush anything queued
        // a pair already on the wire still completes; wait for it: a pin move takes effect at once,
        // even mid-frame (it would cut the frame on the old pin and start mid-frame on the new one)
        const auto idle_by = std::chrono::steady_clock::now() + std::chrono::milliseconds(500);
        for (;;) {
            const uint32_t s = status();
            if (!(s & antsw::ST_BUSY) && antsw::queue(s) == 0) break;
            if (std::chrono::steady_clock::now() > idle_by)
                throw std::runtime_error("UART still busy 0.5 s after disable (status " + antsw::hex32(s) + ")");
            std::this_thread::sleep_for(std::chrono::microseconds(500));
        }
        be.write(antsw::SR_CTRL, antsw::ctrl_word(true, 0, cpb));     // UART on (line idle high)
        be.write(antsw::SR_CLEAR, 0);
        be.write(antsw::SR_PIN, antsw::pin_word(pin));                // the FPGA drives this pin
        const uint64_t pr = be.read(antsw::RB_PIN);
        if (uint32_t(pr >> 32) != antsw::MARKER || (pr & 0x1F) != antsw::pin_word(pin)) {
            char e[160]; std::snprintf(e, sizeof e, "pin register reads %016llx, wrote %02x", (unsigned long long)pr, antsw::pin_word(pin));
            throw std::runtime_error(e);
        }
        const uint32_t st = status();
        if (!(st & antsw::ST_ENABLE) || (st & (antsw::ST_OVF | antsw::ST_REJ)))
            throw std::runtime_error("UART not enabled after bring-up (status " + antsw::hex32(st) + ")");
        frames = st & 0xFFFF;
    }

    // drive the chip and wait until both frames have left the FPGA
    std::string send(uint8_t byte, int ant) {
        uint32_t st0 = status();
        if (!(st0 & antsw::ST_ENABLE) || (st0 & (antsw::ST_OVF | antsw::ST_REJ))) {
            std::printf("  UART not ready (status %s: radio reset?) -> bring-up again\n", antsw::hex32(st0).c_str());
            bring_up();
            st0 = status();
        }
        const uint32_t before = st0 & 0xFFFF;
        be.write(antsw::SR_PAIR, antsw::pair_word(chip, byte));
        const double frame_s = 10.0 * cpb / be.rate();
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::duration<double>(4 * frame_s + 0.25);
        uint32_t st = 0;
        for (;;) {
            st = status();
            const uint32_t sent = ((st & 0xFFFF) - before) & 0xFFFF;
            if (st & (antsw::ST_OVF | antsw::ST_REJ)) return "ERR uart flag set (status " + antsw::hex32(st) + ")";
            if (sent >= 2 && !(st & antsw::ST_BUSY) && antsw::queue(st) == 0) break;
            if (std::chrono::steady_clock::now() > deadline) return "ERR timeout: pair not sent (status " + antsw::hex32(st) + ")";
            std::this_thread::sleep_for(std::chrono::microseconds(500));
        }
        be.expect(byte);
        cur = ant; cur_byte = byte; frames = st & 0xFFFF;
        save();
        char b[160]; std::snprintf(b, sizeof b, "ant=%s byte=%02x frames=%u", antsw::ant_name(ant).c_str(), byte, frames);
        return std::string("OK ") + b;
    }

    void save() {
        if (state_path.empty()) return;
        const std::string tmp = state_path + ".tmp";
        bool ok;
        { std::ofstream o(tmp); o << cur << " " << int(cur_byte) << "\n"; o.flush(); ok = bool(o); }
        if (!ok || std::rename(tmp.c_str(), state_path.c_str()) != 0)
            std::printf("  WARNING: could not save the selection to %s\n", state_path.c_str());
    }
    // "<ant> <byte>": ant 0..8 with its own byte, or -2 (raw "out") with any byte
    bool load(int& ant, uint8_t& byte) const {
        if (state_path.empty()) return false;
        std::ifstream i(state_path); int a = -9, bb = -1;
        if (!(i >> a >> bb) || bb < 0 || bb > 255) return false;
        if (!((a >= 0 && a <= antsw::ANT_MAX && antsw::ant_byte(a) == bb) || a == -2)) return false;
        ant = a; byte = uint8_t(bb); return true;
    }
};

static std::string exec(Switch& sw, const antsw::Cmd& c)
{
    using antsw::Cmd;
    if (c.t == Cmd::BAD) return "ERR " + c.err;
    if (c.until_ms) {
        const long long now = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        if (now > c.until_ms) {
            char e[120]; std::snprintf(e, sizeof e, "ERR expired: read %.1f s after the sender's deadline; ignored",
                                       double(now - c.until_ms) / 1000.0);
            return e;
        }
    }
    if (c.t == Cmd::PING) return "OK pong";
    if (c.t == Cmd::STATUS) {
        const uint32_t st = sw.status();
        char b[240]; std::snprintf(b, sizeof b, "OK ant=%s byte=%02x pin=%d db15=%d baud=%d cpb=%u frames=%u busy=%d queue=%u enable=%d flags=%s%s",
            antsw::ant_name(sw.cur).c_str(), sw.cur_byte, sw.pin, sw.pin + 2, sw.baud, sw.cpb, st & 0xFFFF,
            (st & antsw::ST_BUSY) ? 1 : 0, antsw::queue(st), (st & antsw::ST_ENABLE) ? 1 : 0,
            (st & antsw::ST_OVF) ? "O" : "-", (st & antsw::ST_REJ) ? "R" : "-");
        return b;
    }
    if (c.t == Cmd::ANT) return sw.send(antsw::ant_byte(c.ant), c.ant);
    return sw.send(uint8_t(c.val), -2);        // OUT: raw byte
}

int UHD_SAFE_MAIN(int argc, char* argv[])
{
    std::string addr = "addr=192.168.10.2", sim, state; bool state_given = false; int sim_reset_after = 0;
    int pin = 3, baud = 9600, chip = 0, ctl = 5570, meta = 5571; double sim_rate = 200e6; bool resend = true;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto nx = [&]() -> std::string { if (i + 1 >= argc) { std::fprintf(stderr, "%s needs a value\n", a.c_str()); std::exit(2); } return argv[++i]; };
        try {
            if (a == "--addr") addr = "addr=" + nx();
            else if (a == "--pin") pin = std::stoi(nx());
            else if (a == "--baud") baud = std::stoi(nx());
            else if (a == "--chip-addr") chip = std::stoi(nx());
            else if (a == "--ctl-port") ctl = std::stoi(nx());
            else if (a == "--meta-port") meta = std::stoi(nx());
            else if (a == "--state") { state = nx(); state_given = true; }
            else if (a == "--no-resend") resend = false;
            else if (a == "--sim") sim = nx();
            else if (a == "--rate") sim_rate = std::stod(nx());
            else if (a == "--sim-reset-after") sim_reset_after = std::stoi(nx());   // tests only
            else { std::fprintf(stderr, "unknown option %s\n", a.c_str()); return 2; }
        } catch (const std::exception&) { std::fprintf(stderr, "bad value for %s\n", a.c_str()); return 2; }
    }
    if (pin < 0 || pin > 11) { std::fprintf(stderr, "--pin must be 0..11 (front-panel Data[n] = DB-15 pin n+2)\n"); return 2; }
    if (baud < 2000 || baud > 24000) { std::fprintf(stderr, "--baud must be 2000..24000 (SN74LV8153 range)\n"); return 2; }
    if (chip < 0 || chip > 7) { std::fprintf(stderr, "--chip-addr must be 0..7\n"); return 2; }
    if (ctl == meta || ctl < 1024 || meta < 1024 || ctl > 65535 || meta > 65535) { std::fprintf(stderr, "bad ports\n"); return 2; }
    // the state file: given, or ~/.antsw_state for the real device; none in simulation unless given
    if (!state_given && sim.empty()) { if (const char* h = std::getenv("HOME")) state = std::string(h) + "/.antsw_state"; }
    std::setvbuf(stdout, nullptr, _IOLBF, 0);

    // ZMQ first: a port clash must not happen after the device is open
    void* zctx = zmq_ctx_new();
    void* zc = zmq_socket(zctx, ZMQ_REP); void* zm = zmq_socket(zctx, ZMQ_PUB);
    int lin = 0; zmq_setsockopt(zc, ZMQ_LINGER, &lin, sizeof lin); zmq_setsockopt(zm, ZMQ_LINGER, &lin, sizeof lin);
    const std::string ce = "tcp://127.0.0.1:" + std::to_string(ctl), me = "tcp://127.0.0.1:" + std::to_string(meta);
    if (zmq_bind(zc, ce.c_str()) != 0 || zmq_bind(zm, me.c_str()) != 0) {
        std::fprintf(stderr, "zmq_bind failed on %s or %s (another antsw_host running?)\n", ce.c_str(), me.c_str());
        zmq_close(zc); zmq_close(zm); zmq_ctx_term(zctx); return 4;
    }

    std::unique_ptr<Backend> be;
    try {
        if (sim.empty()) be.reset(new UhdBackend(addr));
        else             be.reset(new SimBackend(sim, sim_rate, sim_reset_after));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "device: %s\n", e.what()); zmq_close(zc); zmq_close(zm); zmq_ctx_term(zctx); return 3;
    }
    Switch sw(*be, pin, chip, baud, state);
    try { sw.bring_up(); }
    catch (const std::exception& e) { std::fprintf(stderr, "bring-up: %s\n", e.what()); zmq_close(zc); zmq_close(zm); zmq_ctx_term(zctx); return 3; }
    std::printf("antsw_host: %s, radio rate %.2f MHz, %d baud (clks_per_bit %u), data pin FP GPIO Data[%d] = DB-15 pin %d, "
                "chip address %d\n", be->name().c_str(), be->rate() / 1e6, baud, sw.cpb, pin, pin + 2, chip);
    std::printf("  control REP %s   events PUB %s   state %s\n", ce.c_str(), me.c_str(), state.empty() ? "(none)" : state.c_str());

    int ant0; uint8_t b0;
    if (resend && sw.load(ant0, b0)) {
        std::string r;
        try { r = sw.send(b0, ant0); } catch (const std::exception& e) { r = std::string("ERR exception: ") + e.what(); }
        std::printf("  resent the last selection: %s\n", r.c_str());
        const std::string ev = (r.compare(0, 3, "OK ") == 0 ? "W sel " + r.substr(3) : "W err resend: " + r);
        zmq_send(zm, ev.data(), ev.size(), ZMQ_DONTWAIT);
    } else if (resend && !state.empty()) {
        std::printf("  nothing to resend (no valid saved selection in %s)\n", state.c_str());
    }
    std::signal(SIGINT, on_signal); std::signal(SIGTERM, on_signal);
    char buf[512];
    while (!g_stop) {
        zmq_pollitem_t it{ zc, 0, ZMQ_POLLIN, 0 };
        if (zmq_poll(&it, 1, 200) <= 0) continue;
        const int n = zmq_recv(zc, buf, sizeof buf - 1, 0);
        if (n < 0) continue;
        buf[std::min(n, int(sizeof buf - 1))] = 0;
        int more = 0; size_t ml = sizeof more;
        zmq_getsockopt(zc, ZMQ_RCVMORE, &more, &ml);
        if (more) {                                   // multipart request: drain it, refuse it
            char junk[512];
            do { zmq_recv(zc, junk, sizeof junk, 0); zmq_getsockopt(zc, ZMQ_RCVMORE, &more, &ml); } while (more);
            const std::string rep = "ERR multipart requests are not supported";
            zmq_send(zc, rep.data(), rep.size(), 0);
            continue;
        }
        std::string rep;
        const antsw::Cmd cmd = antsw::parse_cmd(buf);
        try { rep = exec(sw, cmd); }
        catch (const std::exception& e) { rep = std::string("ERR exception: ") + e.what(); }
        zmq_send(zc, rep.data(), rep.size(), 0);
        std::printf("  [%s] -> %s\n", buf, rep.c_str());
        const bool drives = cmd.t == antsw::Cmd::ANT || cmd.t == antsw::Cmd::OUT;
        if (drives && rep.compare(0, 3, "OK ") == 0) {
            const std::string ev = "W sel " + rep.substr(3);
            zmq_send(zm, ev.data(), ev.size(), ZMQ_DONTWAIT);
        } else if (rep.compare(0, 4, "ERR ") == 0) {
            const std::string ev = "W err " + rep.substr(4);
            zmq_send(zm, ev.data(), ev.size(), ZMQ_DONTWAIT);
        }
    }
    zmq_close(zc); zmq_close(zm); zmq_ctx_term(zctx);
    std::printf("antsw_host: stopped (last selection %s, byte %02x)\n", antsw::ant_name(sw.cur).c_str(), sw.cur_byte);
    return 0;
}
