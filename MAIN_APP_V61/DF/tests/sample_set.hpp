// sample_set.hpp - fixed, known packets used by the tests and by the C++ <-> Python
// cross-check. python/tests/test_df_packets.py builds the very same set; the bytes
// of both must match exactly.
#pragma once
#include "df_packets.hpp"

#include <string>
#include <utility>
#include <vector>

namespace df_test {

struct Sample {
    std::string    name;
    df::Body       body;
    df::HeaderInfo hdr;
};

inline std::vector<Sample> sample_set() {
    std::vector<Sample> s;

    df::ModuleRequest mr;
    mr.cf_hz = 2.437e9;
    mr.src   = df::SRC_DRONE;
    mr.velocity = 27.5f;
    s.push_back({"modreq", mr, {0, 1, 1000}});

    df::P1 p1;
    p1.cf_hz        = 2.437e9;
    p1.bw_hz        = 5e6;
    p1.gain_db      = 30.5f;
    p1.cycles       = 3;
    p1.threshold_db = 10.25f;
    s.push_back({"p1", p1, {42, 2, 2000}});

    df::P2 p2;
    p2.cf_hz        = 2.437e9;
    p2.src          = df::SRC_DRONE;
    p2.cycle        = 2;
    p2.ant_mask     = 0b1011;   // antennas 1, 2, 4
    p2.n_ant        = 3;
    p2.samp_rate_hz = 6.25e6;
    p2.n_samples    = 5;
    p2.velocity     = 12.5f;
    for (int a = 0; a < 3; ++a)
        for (int k = 0; k < 5; ++k)
            p2.iq.push_back({float(a * 100 + k), -float(a * 100 + k) - 0.5f});
    s.push_back({"p2", p2, {42, 3, 1234567890123456789ull}});

    df::P3 p3;
    p3.cf_hz     = 2.437e9;
    p3.source_no = {1, 2, 3, 7};
    s.push_back({"p3", p3, {42, 4, 4000}});

    df::P3 p3e;
    p3e.cf_hz = 915e6;
    s.push_back({"p3_empty", p3e, {43, 5, 4500}});

    df::P4 p4n;   // scheduler -> AoA: AZ/EL null
    p4n.cf_hz        = 2.437e9;
    p4n.src          = df::SRC_DRONE;
    p4n.source_no    = 2;
    p4n.ant_mask     = 0xF;
    p4n.n_ant        = 4;
    p4n.samp_rate_hz = 6.25e6;
    p4n.n_samples    = 4;
    p4n.velocity     = -3.75f;
    for (int a = 0; a < 4; ++a)
        for (int k = 0; k < 4; ++k) p4n.iq.push_back({float(a * 10 + k), float(k)});
    s.push_back({"p4_null", p4n, {42, 6, 5000}});

    df::P4 p4f;   // AoA -> modules: AZ/EL filled, no IQ
    p4f.cf_hz        = 2.437e9;
    p4f.src          = df::SRC_DRONE;
    p4f.source_no    = 2;
    p4f.ant_mask     = 0xF;
    p4f.n_ant        = 4;
    p4f.samp_rate_hz = 6.25e6;
    p4f.n_samples    = 0;
    p4f.velocity     = -3.75f;
    p4f.az_deg       = 123.5f;
    p4f.el_deg       = 7.25f;
    s.push_back({"p4_filled", p4f, {42, 7, 6000}});

    df::ModuleRequest mrn;   // velocity unknown: null (NaN)
    mrn.cf_hz = 915e6;
    mrn.src   = df::SRC_TERRESTRIAL;
    s.push_back({"modreq_null", mrn, {0, 8, 7000}});

    df::CycleStart cs;
    cs.cycle_no = 7;
    cs.cf_hz    = {3.1e9, 4.1e9};
    s.push_back({"cycle", cs, {0, 9, 8000}});

    s.push_back({"cycle_empty", df::CycleStart{}, {0, 10, 9000}});

    return s;
}

}  // namespace df_test
