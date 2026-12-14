// df_x310_radio.hpp - the DF radio part on the USRP-2945 (X310 + 2x TwinRX), UHD 3.15.
// Implements df::Radio: P1 -> UHD calls, coherent 4-antenna captures.
#pragma once
#include "df_radio.hpp"

#include <memory>
#include <string>

namespace df {

struct X310Settings {
    std::string args          = "addr=192.168.10.2";
    double max_samp_rate_hz   = 6.25e6;   // 4 channels x sc16 must fit the 1 GbE link
    double cmd_lead_s         = 0.05;     // timed tune is scheduled this far ahead
    double lock_check_s       = 0.007;    // read lo_locked this long after the tune time
    double capture_lead_s     = 0.02;     // a capture starts this far ahead (timed burst)
};

// Opens the X310 and sets it up for DF. Throws RadioError (or a UHD exception) if
// the device is not there or refuses the setup.
std::unique_ptr<Radio> make_x310_radio(const X310Settings& s);

// TwinRX tuning range.
constexpr double kTwinRxMinHz = 10e6;
constexpr double kTwinRxMaxHz = 6e9;

}  // namespace df
