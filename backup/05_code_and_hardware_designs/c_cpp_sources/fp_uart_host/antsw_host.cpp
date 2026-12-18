// antsw_host -- live antenna selection through the X310 front-panel UART (fp_uart image).
// Local work (HemP / Avgardesystems), never published. UHD 3.15 (conda env rfnoc3), RFNoC 3.
//
// GNU Radio (or anything) says which antenna; this program owns the USRP and tells the FPGA UART,
// which sends the two SN74LV8153 frames on the front-panel line Data[1] = DB-15 pin 3 (fixed in
// the image). No GPIO register is written by this program.
//   REQ/REP tcp://127.0.0.1:5570   ping | status | ant <1..8 list|all|none>   [until=<unix ms>]
// Antenna map (HemP): Y0 = ant 1, Y1 = ant 2, ... Y7 = ant 8, "none" = all lines low; any combination
// at once ("ant 2,3" -> byte 06 -> Y1 and Y2 high), each command replaces the whole byte.
// Each "ant" reply comes after the FPGA reports both frames sent (readback 24: marker "FPUA",
// frames counter +2, not busy, queue empty). What the chip latched is not read back.
//
//   antsw_host [--addr 192.168.10.2] [--baud 9600] [--chip-addr 0] [--ctl-port 5570]
//   antsw_host --sim TRACE [--rate 200e6] ...   no device: writes every register write it would
//              make (and the expected chip output after each selection) to TRACE for the xsim
//              testbench fp_uart/tb/tb_fp_uart_x300.v
// Exit: 0 normal stop (Ctrl-C), 2 bad arguments, 3 image without fp_uart / device problem,
//       4 ZMQ port already in use.
#include <uhd/device3.hpp>
#include <uhd/rfnoc/radio_ctrl.hpp>
#include <uhd/utils/safe_main.hpp>
#include <zmq.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <memory>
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
    std::FILE* f; double r; uint32_t frames = 0, ctrl = 0; int phase = 0;
    SimBackend(const std::string& path, double rate_hz) : r(rate_hz) {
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
        if (a == antsw::SR_PAIR) phase = 1;
    }
    uint64_t read(uint32_t a) override {
        if (a != antsw::RB_STATUS) return 0x0BADC0DE0BADC0DEull;
        uint32_t st = (ctrl >> 31) ? antsw::ST_ENABLE : 0;
        if (phase == 1) { phase = 2; st |= antsw::ST_BUSY; }
        else if (phase == 2) { phase = 0; frames += 2; }
        return (uint64_t(antsw::MARKER) << 32) | st | (frames & 0xFFFF);
    }
    double rate() override { return r; }
    void expect(uint8_t b) override { std::fprintf(f, "X %02x\n", b); std::fflush(f); }
    std::string name() const override { return "simulation trace"; }
};

// ---------------------------------------------------------------- the switch
struct Switch {
    Backend& be; int chip, baud;
    uint32_t cpb = 0; bool known = false; uint8_t cur_byte = 0;   // known: something sent since start
    Switch(Backend& b, int c, int bd) : be(b), chip(c), baud(bd) {}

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
        be.write(antsw::SR_CTRL, antsw::ctrl_word(true, 0, cpb));     // UART on, baud set
        be.write(antsw::SR_CLEAR, 0);                                 // clear the sticky flags
        const uint32_t st = status();
        if (!(st & antsw::ST_ENABLE) || (st & (antsw::ST_OVF | antsw::ST_REJ)))
            throw std::runtime_error("UART not enabled after bring-up (status " + antsw::hex32(st) + ")");
    }

    // send the byte to the chip and wait until both frames have left the FPGA
    std::string send(uint8_t byte) {
        const uint32_t st0 = status();
        if (!(st0 & antsw::ST_ENABLE) || (st0 & (antsw::ST_OVF | antsw::ST_REJ)))
            return "ERR UART not ready (status " + antsw::hex32(st0) + "); restart antsw_host";
        const uint32_t before = st0 & 0xFFFF;
        be.write(antsw::SR_PAIR, antsw::pair_word(chip, byte));
        const double frame_s = 10.0 * cpb / be.rate();
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::duration<double>(4 * frame_s + 0.25);
        uint32_t st = 0;
        for (;;) {
            st = status();
            const uint32_t sent = ((st & 0xFFFF) - before) & 0xFFFF;
            if (st & (antsw::ST_OVF | antsw::ST_REJ)) return "ERR uart flag set (status " + antsw::hex32(st) + ")";
            if (!(st & antsw::ST_ENABLE)) return "ERR UART disabled while sending (status " + antsw::hex32(st) + ")";
            if (sent >= 2 && !(st & antsw::ST_BUSY) && antsw::queue(st) == 0) break;
            if (std::chrono::steady_clock::now() > deadline) return "ERR timeout: pair not sent (status " + antsw::hex32(st) + ")";
            std::this_thread::sleep_for(std::chrono::microseconds(500));
        }
        be.expect(byte);
        known = true; cur_byte = byte;
        char b[160]; std::snprintf(b, sizeof b, "ant=%s byte=%02x frames=%u", antsw::mask_name(byte).c_str(), byte, st & 0xFFFF);
        return std::string("OK ") + b;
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
        char byte[4]; if (!sw.known) std::snprintf(byte, sizeof byte, "--"); else std::snprintf(byte, sizeof byte, "%02x", sw.cur_byte);
        char b[240]; std::snprintf(b, sizeof b, "OK ant=%s byte=%s db15=%d baud=%d cpb=%u frames=%u busy=%d queue=%u enable=%d flags=%s%s",
            sw.known ? antsw::mask_name(sw.cur_byte).c_str() : "unknown", byte, antsw::DATA_PIN + 2, sw.baud, sw.cpb, st & 0xFFFF,
            (st & antsw::ST_BUSY) ? 1 : 0, antsw::queue(st), (st & antsw::ST_ENABLE) ? 1 : 0,
            (st & antsw::ST_OVF) ? "O" : "-", (st & antsw::ST_REJ) ? "R" : "-");
        return b;
    }
    return sw.send(c.mask);
}

int UHD_SAFE_MAIN(int argc, char* argv[])
{
    std::string addr = "addr=192.168.10.2", sim;
    int baud = 9600, chip = 0, ctl = 5570; double sim_rate = 200e6;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        auto nx = [&]() -> std::string { if (i + 1 >= argc) { std::fprintf(stderr, "%s needs a value\n", a.c_str()); std::exit(2); } return argv[++i]; };
        try {
            if (a == "--addr") addr = "addr=" + nx();
            else if (a == "--baud") baud = std::stoi(nx());
            else if (a == "--chip-addr") chip = std::stoi(nx());
            else if (a == "--ctl-port") ctl = std::stoi(nx());
            else if (a == "--sim") sim = nx();
            else if (a == "--rate") sim_rate = std::stod(nx());
            else { std::fprintf(stderr, "unknown option %s\n", a.c_str()); return 2; }
        } catch (const std::exception&) { std::fprintf(stderr, "bad value for %s\n", a.c_str()); return 2; }
    }
    if (baud < 2000 || baud > 24000) { std::fprintf(stderr, "--baud must be 2000..24000 (SN74LV8153 range)\n"); return 2; }
    if (chip < 0 || chip > 7) { std::fprintf(stderr, "--chip-addr must be 0..7\n"); return 2; }
    if (ctl < 1024 || ctl > 65535) { std::fprintf(stderr, "--ctl-port must be 1024..65535\n"); return 2; }
    std::setvbuf(stdout, nullptr, _IOLBF, 0);

    // ZMQ first: a port clash must not happen after the device is open
    void* zctx = zmq_ctx_new();
    void* zc = zmq_socket(zctx, ZMQ_REP);
    int lin = 0; zmq_setsockopt(zc, ZMQ_LINGER, &lin, sizeof lin);
    const std::string ce = "tcp://127.0.0.1:" + std::to_string(ctl);
    if (zmq_bind(zc, ce.c_str()) != 0) {
        std::fprintf(stderr, "zmq_bind failed on %s (another antsw_host running?)\n", ce.c_str());
        zmq_close(zc); zmq_ctx_term(zctx); return 4;
    }

    std::unique_ptr<Backend> be;
    try {
        if (sim.empty()) be.reset(new UhdBackend(addr));
        else             be.reset(new SimBackend(sim, sim_rate));
    } catch (const std::exception& e) {
        std::fprintf(stderr, "device: %s\n", e.what()); zmq_close(zc); zmq_ctx_term(zctx); return 3;
    }
    Switch sw(*be, chip, baud);
    try { sw.bring_up(); }
    catch (const std::exception& e) { std::fprintf(stderr, "bring-up: %s\n", e.what()); zmq_close(zc); zmq_ctx_term(zctx); return 3; }
    std::printf("antsw_host: %s, radio rate %.2f MHz, %d baud (clks_per_bit %u), data on DB-15 pin %d "
                "(front-panel Data[%d]), chip address %d, control REP %s\n", be->name().c_str(), be->rate() / 1e6,
                baud, sw.cpb, antsw::DATA_PIN + 2, antsw::DATA_PIN, chip, ce.c_str());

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
        try { rep = exec(sw, antsw::parse_cmd(buf)); }
        catch (const std::exception& e) { rep = std::string("ERR exception: ") + e.what(); }
        zmq_send(zc, rep.data(), rep.size(), 0);
        std::printf("  [%s] -> %s\n", buf, rep.c_str());
    }
    zmq_close(zc); zmq_ctx_term(zctx);
    std::printf("antsw_host: stopped (last selection %s, byte %02x)\n",
                sw.known ? antsw::mask_name(sw.cur_byte).c_str() : "unknown", sw.cur_byte);
    return 0;
}
