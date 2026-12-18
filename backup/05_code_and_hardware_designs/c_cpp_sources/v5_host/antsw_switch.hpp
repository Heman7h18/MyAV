// antsw_switch.hpp -- the antenna switch (SN74LV8153 on DB-15 pin 3) inside the v5 host. Copy of the
// Switch in fp_uart/host/antsw_host.cpp (left byte-identical, D4) with two changes for v5:
//  * the PAIR write can be TIMED (a radio setting executed at device time t0), so the chip output
//    changes at a known device time;
//  * sending is split into begin_pair() / pair_done(), so the coherent restart can confirm the two
//    frames while every stream is stopped (no readback race with UHD on Radio_0).
// Registers (fp_uart_x300 in x300_core.v, radio 0 port 0): CTRL 248, PAIR 250, CLEAR 251; readback 24
// = {"FPUA", status}. RAW 249 is never written. Pure C++14 behind Backend: tested with a fake device.
// Local only (HemP / Avgarde Systems), 2026-10-14.
#pragma once
#include "../../fp_uart/host/antsw.hpp"
#include <cstdio>
#include <stdexcept>
#include <string>

namespace v5 {

struct SwBackend {
    virtual ~SwBackend() {}
    virtual void     write(uint32_t addr, uint32_t data) = 0;
    virtual void     write_at(uint32_t addr, uint32_t data, double t0) = 0;   // timed setting
    virtual uint64_t read(uint32_t addr) = 0;
    virtual double   rate() = 0;                                              // radio clock, Hz
};

struct Switch {
    SwBackend& be; int chip = 0, baud = 9600;
    uint32_t cpb = 0; bool known = false; uint8_t cur_byte = 0;     // known: something sent since start
    bool pending = false; uint8_t pend_byte = 0; uint32_t before = 0;
    uint32_t last_status = 0;                                       // cached for "status" while streaming
    Switch(SwBackend& b, int c = 0, int bd = 9600) : be(b), chip(c), baud(bd) {}

    uint32_t status() { last_status = uint32_t(be.read(antsw::RB_STATUS)); return last_status; }
    // radio clocks from the PAIR strobe to the end of the second frame (start bit 3 clocks after it)
    double pair_seconds() const { return (3.0 + 20.0 * double(cpb)) / be.rate(); }

    void bring_up() {
        const uint64_t rb = be.read(antsw::RB_STATUS);
        if (uint32_t(rb >> 32) != antsw::MARKER) {
            char e[220]; std::snprintf(e, sizeof e, "readback 24 is %016llx, not the fp_uart marker FPUA: "
                "this FPGA image has no front-panel UART (flash the v5 image)", (unsigned long long)rb);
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

    // t0 < 0: untimed write
    std::string begin_pair(uint8_t byte, double t0) {
        const uint32_t st0 = status();
        if (!(st0 & antsw::ST_ENABLE) || (st0 & (antsw::ST_OVF | antsw::ST_REJ)))
            return "UART not ready (status " + antsw::hex32(st0) + ")";
        if ((st0 & antsw::ST_BUSY) || antsw::queue(st0)) return "UART busy (status " + antsw::hex32(st0) + ")";
        before = st0 & 0xFFFF;
        const uint32_t w = antsw::pair_word(chip, byte);
        if (t0 < 0) be.write(antsw::SR_PAIR, w); else be.write_at(antsw::SR_PAIR, w, t0);
        pending = true; pend_byte = byte;
        return "";
    }
    // "" = both frames left the FPGA; "WAIT" = not yet; anything else = error
    std::string pair_done() {
        if (!pending) return "no pair pending";
        const uint32_t st = status();
        const uint32_t sent = ((st & 0xFFFF) - before) & 0xFFFF;
        if (st & (antsw::ST_OVF | antsw::ST_REJ)) { pending = false; return "uart flag set (status " + antsw::hex32(st) + ")"; }
        if (!(st & antsw::ST_ENABLE)) { pending = false; return "UART disabled while sending (status " + antsw::hex32(st) + ")"; }
        if (sent >= 2 && !(st & antsw::ST_BUSY) && antsw::queue(st) == 0) {
            pending = false; known = true; cur_byte = pend_byte; return "";
        }
        return "WAIT";
    }
    std::string describe() const {
        char b[200];
        std::snprintf(b, sizeof b, "ant=%s byte=%s db15=%d baud=%d cpb=%u frames=%u busy=%d queue=%u enable=%d flags=%s%s (cached)",
            known ? antsw::mask_name(cur_byte).c_str() : "unknown", known ? antsw::hex32(cur_byte).substr(6).c_str() : "--",
            antsw::DATA_PIN + 2, baud, cpb, last_status & 0xFFFF, (last_status & antsw::ST_BUSY) ? 1 : 0,
            antsw::queue(last_status), (last_status & antsw::ST_ENABLE) ? 1 : 0,
            (last_status & antsw::ST_OVF) ? "O" : "-", (last_status & antsw::ST_REJ) ? "R" : "-");
        return b;
    }
};

} // namespace v5
