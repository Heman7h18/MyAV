// The product radio of MAIN_APP_V6 (2026-12-02): the v6 channelizer image on the USRP-2945 (2 x TwinRX, 2 x 10 GbE).
// The USRP is owned by rx_channelize_v6 (MyAV/v6/host, run with --mainapp); this class never opens it. It talks to that
// program only through its ports: control REP 5590, status PUB 5591, IQ XPUB 5600 + 4 x lane + channel.
// Lane = one v6 FPGA channelizer = one antenna input (lane 0 A/RX1, 1 A/RX2, 2 B/RX1, 3 B/RX2); the core's index IS the lane.
// Channel = one of the 4 outputs of the lane's 1:4 channelizer; this radio reads channel 0 (the
// lane's LO at DC), so a tune to cf puts cf at DC as the modules expect.
#pragma once
#include <memory>
#include <string>

#include "radio.hpp"

namespace mon {

struct V6Options {
    std::string ctl = "tcp://127.0.0.1:5590";     // rx_channelize_v6 control (REP)
    std::string meta = "tcp://127.0.0.1:5591";    // rx_channelize_v6 status lines (PUB)
    std::string iq_host = "tcp://127.0.0.1";      // IQ XPUB ports iq_base + 4 x lane + channel
    int iq_base = 5600;
    int decim = 2;                                // lane BW = 2 x decim x rate: channel 0 runs at decim x rate, this
                                                  // radio low-passes and decimates it to rate (decim 2 keeps the flat +-BW/8 band)
    unsigned raw_mask = 0;                        // bit l: lane l is RAW in rx_channelize_v6 (--raw-lanes): DDC -> host, no
                                                  // channelizer; the lane's IQ comes at the lane rate itself (no decimation here,
                                                  // lane BW = rate) and the lane is not part of DF captures (own LO / rate)
    unsigned mon_raw_mask = 0;                    // 2026-12-15, v6.1 image: bit l = lane l runs RAW in MON (host --mon-raw-lanes, the live
                                                  // SR_MODE path): the lane rate given = the delivered raw rate = lane BW (no decimation),
                                                  // channel 0 would be rate / 2 if the lane is switched to the channelizer; in DF the host
                                                  // puts it on the channelizer (it IS in DF captures) and back to raw at "mode mon"
    std::string ant_mon, ant_df;                  // antenna switch selections ("" = never sent), e.g. "1,2,3,4" / "5,6,7"
};

// rates[lane]: the IQ rate each lane delivers to the core; off[lane]: no monitoring stream for that lane (DF still uses it).
std::unique_ptr<Radio> make_v6_radio(const V6Options& o, const double* rates, const bool* off);   // throws on failure

}  // namespace mon
