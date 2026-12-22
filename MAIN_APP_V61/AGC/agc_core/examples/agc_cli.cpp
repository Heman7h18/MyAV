// agc_cli - feed dBFS values by hand (or from a file / pipe) and see what the AGC sends.
//
//   ./build/agc_cli [--comp config/gain_compensation.csv] [--dist-km 0.1]
//   then type lines:  <freq_hz> <dbfs>            e.g.  446e6 -76.5  (dBFS = ADC dBm - 10)
//                     <freq_hz> <dbfs> <G> <2945>  (gains really applied during that capture)
//                     iq16 <freq_hz> <file>   IQ capture file, raw int16 I Q I Q ... (UHD rx_samples_to_file
//                                             --type short)
//                     iq   <freq_hz> <file>   same, raw complex float32, 1.0 = full scale (--type float)
//                     both: dBFS = 10 log10(mean(I^2+Q^2)/2^31) from the IQ
//                     reset                         (forget all frequencies)
// The first line for a frequency gives the lookup command (its dBFS is ignored).
// Each decision is also printed as its 3 packets (6 bytes each, see include/agc/packet.hpp).
#include "agc/agc.hpp"
#include "agc/packet.hpp"
#include "agc/iq_power.hpp"

#include <complex>
#include <cstdio>
#include <fstream>
#include <optional>
#include <vector>
#include <iostream>
#include <sstream>
#include <string>

int main(int argc, char** argv) {
    std::string comp_path = std::string(AGC_PROJECT_ROOT) + "/config/gain_compensation.csv";
    std::string lookup_path = std::string(AGC_PROJECT_ROOT) + "/config/lookup_table.csv";
    agc::Params p;
    for (int i = 1; i + 1 < argc; i += 2) {
        const std::string k = argv[i];
        if (k == "--comp") comp_path = argv[i + 1];
        else if (k == "--lookup") lookup_path = argv[i + 1];
        else if (k == "--dist-km") p.lookup_distance_km = std::stod(argv[i + 1]);
    }
    agc::RffeAgc agc(agc::CompTable::loadCsv(comp_path), agc::LookupTable::loadCsv(lookup_path), p);
    // new frequencies are added to both tables in memory only (the CLI does not rewrite the files)
    std::printf("freq_hz dbfs [G_applied usrp_applied] | action  P  -> LNA DCA(dB/word)  2945 setting\n");
    std::uint8_t seq = 0;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty() || line[0] == '#') continue;
        if (line == "reset") { agc.reset(); std::printf("reset\n"); continue; }
        std::istringstream ss(line);
        if (line.rfind("iq ", 0) == 0 || line.rfind("iq16 ", 0) == 0) {   // iq[16] <freq_hz> <file>
            std::string tag, file;
            double hz = 0;
            ss >> tag >> hz >> file;
            std::ifstream f(file, std::ios::binary);
            if (!f) { std::printf("error: cannot open %s\n", file.c_str()); continue; }
            try {
                agc::IqMeasurement m;
                agc::Command c;
                if (tag == "iq16") {
                    std::vector<std::int16_t> x;
                    std::int16_t v[2];
                    while (f.read(reinterpret_cast<char*>(v), sizeof v)) { x.push_back(v[0]); x.push_back(v[1]); }
                    c = agc::updateWithIqSc16(agc, hz, x.data(), x.size() / 2, &m);
                } else {
                    std::vector<std::complex<float>> x;
                    std::complex<float> v;
                    while (f.read(reinterpret_cast<char*>(&v), sizeof v)) x.push_back(v);
                    c = agc::updateWithIqFc32(agc, hz, x.data(), x.size(), &m);
                }
                std::printf("%zu IQ samples: dBFS %s (peak %.2f)%s\n", m.n,
                            m.dbfs ? std::to_string(*m.dbfs).c_str() : "- (no IQ: AGC not run)", m.peak_dbfs,
                            m.clipped ? "  [ADC clipped]" : "");
                std::printf("%-10s P %s -> LNA %s  DCA %4.1f dB %s  2945 %g\n", agc::toString(c.action),
                            c.input_power_dbm ? std::to_string(*c.input_power_dbm).c_str() : "-", c.lna_word.c_str(),
                            c.dca_db, c.dca_word.c_str(), c.usrp_gain_setting);
            } catch (const std::exception& e) {
                std::printf("error: %s\n", e.what());
            }
            continue;
        }
        double hz = 0, dbfs = 0, g = 0, u = 0;
        if (!(ss >> hz >> dbfs)) { std::printf("? %s\n", line.c_str()); continue; }
        try {
            const bool applied = static_cast<bool>(ss >> g >> u);
            const agc::Command c = applied ? agc.update(hz, dbfs, g, u) : agc.update(hz, dbfs);
            const double pin = c.input_power_dbm ? *c.input_power_dbm : *c.lookup_power_dbm;
            char from[64] = "";
            if (c.comp_calculated) std::snprintf(from, sizeof from, ", comp from nearest %g MHz", c.comp_from_hz / 1e6);
            std::printf("%-10s P %7.2f dBm%s -> G %5.1f: LNA %s  DCA %4.1f dB %s  2945 %g (comp %g + %g%s)%s\n",
                        agc::toString(c.action), pin, c.input_power_dbm ? "" : (c.lookup_from_table ? " (lookup table)" : " (link budget, added)"), c.rffe_gain_db,
                        c.lna_word.c_str(), c.dca_db, c.dca_word.c_str(), c.usrp_gain_setting, c.comp_db,
                        c.usrp_extra_db, from, c.usrp_limit ? "  [2945 limit]" : "");
            seq = agc::nextSeq(seq);
            const agc::DecisionPackets d = agc::encodeDecision(c, seq);
            for (int i = 0; i < 3; ++i)
                std::printf("    %-4s packet  %s\n", agc::toString(d.packets[i].type), agc::toHex(d.bytes[i]).c_str());
        } catch (const std::exception& e) {
            std::printf("error: %s\n", e.what());
        }
    }
}
