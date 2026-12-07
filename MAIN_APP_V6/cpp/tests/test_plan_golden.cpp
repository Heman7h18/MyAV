// TEST: the C++ plan must equal the Python original (tests/golden/plan.txt, produced from scan_plan.py): every look's
// band name, CF and dwell, in order, and the frame times.
#include <cstdio>
#include <fstream>
#include <string>
#include <vector>
#include "plan.hpp"
int main() {
    std::ifstream in(std::string(GOLDEN_DIR) + "/plan.txt");
    if (!in) { std::printf("cannot open golden/plan.txt\n"); return 1; }
    std::vector<std::string> want, got;
    std::string l;
    // CH3 / CH4 are the Python plan (CH1: the new drone's own bands, below). CH2 is deliberately NOT (user, 2026-11-03): the frequencies of the terrestrial module's band
    // table, DMR 10 s and every other terrestrial protocol 1 s dwell, 8 cycles of 8 terrestrial protocols + AIS 162.0 + ADS-B 1090 + GNSS L1 / L2 / L5.
    struct B2 { const char* name; const char* cf; const char* dwell; };
    static const B2 lane1_terr[] = {
        {"D-STAR 439.4125", "439412500.0", "1000.0"}, {"TETRA 420.0", "420000000.0", "1000.0"}, {"DMR 446.118528", "446118528.0", "10000.0"},
        {"P25 450.09375", "450093750.0", "1000.0"}, {"NXDN 451.09375", "451093750.0", "1000.0"}, {"NXDN48 451.00625", "451006250.0", "1000.0"},
        {"X2-TDMA 452.0", "452000000.0", "1000.0"}, {"ProVoice 453.0", "453000000.0", "1000.0"}};
    // CH1 (user 2026-12-01: "remove the old drone completely, adopt only the new drone work") is NOT the Python plan any more: it is the new
    // drone module's own 38 coordinated-schedule centres at 20 MS/s (recorded from the running module), 256 ms each, 10 ms switch.
    static const char* lane0_drone[] = {
        "Sub-GHz ISM 865.5|865500000.0",
        "DroneID 2401.0|2401000000.0",
        "WiFi2.4 ch1 2413.5|2413500000.0",
        "WiFi2.4 ch2 2418.5|2418500000.0",
        "WiFi2.4 ch3 2423.5|2423500000.0",
        "WiFi2.4 ch4 2428.5|2428500000.0",
        "WiFi2.4 ch5 2433.5|2433500000.0",
        "WiFi2.4 ch6 2438.5|2438500000.0",
        "WiFi2.4 ch7 2443.5|2443500000.0",
        "WiFi2.4 ch8 2448.5|2448500000.0",
        "WiFi2.4 ch9 2453.5|2453500000.0",
        "WiFi2.4 ch10 2458.5|2458500000.0",
        "WiFi2.4 ch11 2463.5|2463500000.0",
        "WiFi2.4 ch12 2468.5|2468500000.0",
        "WiFi2.4 ch13 2473.5|2473500000.0",
        "Gap 2482.3|2482300000.0",
        "Gap 5156.0|5155975000.0",
        "Gap 5167.9|5167925000.0",
        "WiFi5 ch36 5181.5|5181500000.0",
        "Gap 5191.5|5191500000.0",
        "WiFi5 ch40 5201.5|5201500000.0",
        "Gap 5211.5|5211500000.0",
        "WiFi5 ch44 5221.5|5221500000.0",
        "Gap 5231.5|5231500000.0",
        "WiFi5 ch48 5241.5|5241500000.0",
        "Gap 5249.6|5249550000.0",
        "Gap 5731.9|5731950000.0",
        "WiFi5 ch149 5746.5|5746500000.0",
        "DroneID 5758.0|5758000000.0",
        "WiFi5 ch153 5766.5|5766500000.0",
        "DroneID 5778.0|5778000000.0",
        "WiFi5 ch157 5786.5|5786500000.0",
        "Gap 5796.5|5796500000.0",
        "WiFi5 ch161 5806.5|5806500000.0",
        "Gap 5816.5|5816500000.0",
        "WiFi5 ch165 5826.5|5826500000.0",
        "Gap 5838.1|5838075000.0",
        "Gap 5846.0|5846025000.0"};
    bool lane1_done = false;
    // golden/plan.txt is the Python original and keeps its CH1..CH4 names. The C++ plan is indexed by the FPGA lane (docs/NAMING.md):
    // Python CH1 -> lane 0, CH2 -> lane 1, CH3 (radar) -> lane 2, CH4 (cellular) -> lane 3.
    std::vector<std::string> py_cell, py_radar;
    while (std::getline(in, l)) {
        if (l.empty() || l[0] == '#') continue;
        if (l.rfind("CH1 looks=", 0) == 0) { want.push_back("lane 0 looks=38 frame_ms=10108.0"); continue; }   // 38 x (256 + 10) ms
        if (l.rfind("CH1|", 0) == 0) continue;                                                                // the old Python CH1 bands: gone
        if (l.rfind("CH2", 0) == 0) {
            if (lane1_done) continue;
            lane1_done = true;
            for (const char* e : lane0_drone) want.push_back(std::string("lane 0|") + e + "|256.0");
            // 8 x (10000 + 7 x 1000 + 2 x 1000) dwell + 80 looks x 10 ms switch (air 1 s since 2026-11-05; GNSS out of the CH2 frame
            // since 2026-11-26, user: "don't search for the GNSS bands")
            want.push_back("lane 1 looks=80 frame_ms=152800.0");
            for (int c = 0; c < 8; c++) {
                for (const B2& tb : lane1_terr) want.push_back(std::string("lane 1|") + tb.name + "|" + tb.cf + "|" + tb.dwell);
                want.push_back("lane 1|AIS 162.0|162000000.0|1000.0");               // air and GNSS bands in every cycle (user 2026-11-04)
                want.push_back("lane 1|ADS-B 1090|1090000000.0|1000.0");
            }
            continue;
        }
        if (l.rfind("CH3", 0) == 0) { py_radar.push_back("lane 2" + l.substr(3)); continue; }
        if (l.rfind("CH4", 0) == 0) {
            // user 2026-12-01: "dwell time for each band should be 40 seconds, currently 10 ms" - the cellular bands (lane 3) are 40 s each, so the frame is 16 x (40000 + 10) ms
            std::string x = "lane 3" + l.substr(3);
            const std::string tail = "|10.0";
            if (x.rfind("lane 3 looks=", 0) == 0) x = "lane 3 looks=16 frame_ms=640160.0";
            else if (x.size() >= tail.size() && x.compare(x.size() - tail.size(), tail.size(), tail) == 0) x = x.substr(0, x.size() - tail.size()) + "|40000.0";
            py_cell.push_back(x);
            continue;
        }
        want.push_back(l);
    }
    want.insert(want.end(), py_radar.begin(), py_radar.end());
    want.insert(want.end(), py_cell.begin(), py_cell.end());
    char b[512];
    for (int lane = 0; lane < 4; lane++) {
        auto f = mon::frame_for(lane, 25.0);
        std::snprintf(b, sizeof b, "lane %d looks=%zu frame_ms=%.1f", lane, f.size(), mon::frame_ms(f));
        got.push_back(b);
        for (const auto& k : f) {
            std::snprintf(b, sizeof b, "lane %d|%s|%.1f|%.1f", lane, k.name.c_str(), k.cf_hz, k.dwell_ms);
            got.push_back(b);
        }
    }
    int bad = 0;
    for (size_t i = 0; i < std::max(want.size(), got.size()); i++) {
        const std::string w = i < want.size() ? want[i] : "<missing>", g = i < got.size() ? got[i] : "<missing>";
        if (w != g) { std::printf("line %zu differs:\n  python: %s\n  c++:    %s\n", i + 1, w.c_str(), g.c_str()); bad++; }
    }
    std::printf("plan: %zu lines compared with the Python original, %d differences\n", want.size(), bad);
    return bad ? 1 : 0;
}
