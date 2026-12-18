// mon_scheduler (MAIN_APP_V6): the monitoring scheduler on the v6 channelizer image (USRP-2945, 2 x TwinRX, 2 x 10 GbE).
// The USRP is owned by rx_channelize_v6 --mainapp (MyAV/v6/host); this program talks to it through V6Radio (v6_radio.cpp).
// Options: see app.cpp, plus (taken out here before app.cpp sees the rest)
//   [--v6-ctl tcp://127.0.0.1:5590] [--v6-meta tcp://127.0.0.1:5591] [--v6-iq-base 5600]
//   [--v6-decim 2]           lane BW = 2 x decim x the lane rate; channel 0 is decimated by this to the lane rate
//   [--v6-raw-lanes 3]       lanes rx_channelize_v6 runs with --raw-lanes (same list): no decimation, lane BW = rate, not in DF
//   [--v6-mon-raw-lanes 0123] v6.1: lanes rx_channelize_v6 runs with --mon-raw-lanes: raw in MON (lane BW = rate), channelizer in DF
//   [--v6-ant-mon 1,2,3,4]   antenna switch selection while monitoring (antennas 1..7, all, none; default: never sent)
//   [--v6-ant-df 5,6,7]      antenna switch selection while DF has the radio (default: never sent)
// --addr is accepted and ignored (the USRP address is rx_channelize_v6's --addr / --addr2).
#include <cstdlib>
#include <cstring>
#include <vector>

#include "app.hpp"
#include "v6_radio.hpp"

int main(int argc, char** argv) {
    mon::V6Options o;
    std::vector<char*> rest{argv[0]};
    for (int i = 1; i < argc; i++) {
        auto arg = [&](const char* n) { return !std::strcmp(argv[i], n) && i + 1 < argc; };
        if (arg("--v6-ctl")) o.ctl = argv[++i];
        else if (arg("--v6-meta")) o.meta = argv[++i];
        else if (arg("--v6-iq-base")) o.iq_base = std::atoi(argv[++i]);
        else if (arg("--v6-decim")) o.decim = std::atoi(argv[++i]);
        else if (arg("--v6-raw-lanes")) {
            for (const char* p = argv[++i]; *p; p++) if (*p >= '0' && *p <= '3') o.raw_mask |= 1u << (*p - '0');
        }
        else if (arg("--v6-mon-raw-lanes")) {
            for (const char* p = argv[++i]; *p; p++) if (*p >= '0' && *p <= '3') o.mon_raw_mask |= 1u << (*p - '0');
        }
        else if (arg("--v6-ant-mon")) o.ant_mon = argv[++i];
        else if (arg("--v6-ant-df")) o.ant_df = argv[++i];
        else rest.push_back(argv[i]);
    }
    rest.push_back(nullptr);
    return run_app((int)rest.size() - 1, rest.data(), [o](const std::string&, const double* rates, const bool* off) {
        return mon::make_v6_radio(o, rates, off);
    });
}
