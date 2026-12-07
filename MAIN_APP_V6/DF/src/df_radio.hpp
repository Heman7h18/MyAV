// df_radio.hpp - what the Freq Scheduler needs from the radio part.
//
// P1 never goes on the wire to the X310 (it does not take custom packets). The Freq
// Scheduler hands P1 to a Radio, which turns it into UHD calls. Stage 3 adds the
// real UHD/X310 implementation; the scheduler only ever sees this interface.
#pragma once
#include "df_packets.hpp"

#include <stdexcept>
#include <string>
#include <vector>

namespace df {

struct RadioError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// One coherent block from all active antennas.
struct Capture {
    uint64_t          time_ns      = 0;   // radio time of the first sample
    double            samp_rate_hz = 0;   // actual rate the radio runs at
    uint8_t           ant_mask     = 0;   // antennas in iq, bit 0..3 = antenna 1..4
    uint32_t          n_samples    = 0;   // per antenna
    std::vector<cf32> iq;                 // antenna by antenna, ant_mask order
};

class Radio {
public:
    virtual ~Radio() = default;
    virtual std::string name() const = 0;
    // True if the radio can tune to this centre frequency at all.
    virtual bool supports(double cf_hz) const = 0;
    // Apply P1: centre frequency, bandwidth, gain. Threshold and cycles are the
    // scheduler's business. Throws RadioError.
    virtual void tune(const P1& p1) = 0;
    // Capture n_samples per antenna on all antennas in ant_mask, coherently.
    // Blocks until the data is in. Throws RadioError.
    virtual Capture capture(uint8_t ant_mask, uint32_t n_samples) = 0;
};

}  // namespace df
