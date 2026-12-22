// agc_scheduler_demo - how a scheduler calls the AGC. The "hardware" here is a MODEL (FakeHardware),
// so the loop runs without the FPGA / RFFE / 2945: replace its functions with the real FPGA register
// reads/writes, the FPGA's v6.1 packets and the UHD set_rx_gain call.
//
//   ./build/agc_scheduler_demo
//
// Input: the FPGA -> scheduler v6.1 packet (A6, lane 0, one channel, 347 IQ words). The AGC takes the IQ
// from it: dBFS = 10 log10(mean(I^2+Q^2)/2^31), ADC dBm = dBFS + 10 (the model's "ADC dBm" is on that same
// scale). W4 (the FPGA's own dBFS) is decoded but not used.
#include "agc/agc.hpp"
#include "agc/packet.hpp"
#include "agc/iq_power.hpp"
#include "agc/v61_packet.hpp"

#include <algorithm>
#include <cmath>
#include <complex>
#include <cstdio>
#include <map>
#include <vector>

namespace {
// ---- replace these with the real I/O ----
struct FakeHardware {
    std::map<double, double> p_true;                 // input power per frequency (dBm) - unknown to the AGC
    double g = 0, usrp = 0, comp = 0;                // what is applied right now (current dwell)

    void writeRffe(std::uint8_t lna_bits, std::uint8_t dca_code, double g_db) {   // FPGA -> RFFE
        (void)lna_bits; (void)dca_code; g = g_db;
    }
    void setUsrpGain(double setting, double comp_db) { usrp = setting; comp = comp_db; }   // UHD set_rx_gain

    double adcDbm(double hz) const { return p_true.at(hz) - 3.0 + g + (usrp - comp); }

    // capture -> v6.1 packet: A6, lane 0, channel 0, frame counter, W4 code, 347 int16 IQ words (I[31:16] Q[15:0]).
    // Complex tone, ADC clips at +/-32767; amplitude so that 10 log10(mean(I^2+Q^2)/2^31) + 10 = adcDbm().
    std::uint32_t frame = 0;
    std::vector<std::uint32_t> readPacket(double hz) {
        const double amp = 32768.0 * std::pow(10.0, (adcDbm(hz) - 10.0 + 3.0103) / 20.0);
        std::vector<std::int16_t> iq(2 * 347);
        for (std::size_t m = 0; m < 347; ++m) {
            const double a = 2.0 * 3.14159265358979323846 * 0.0195 * double(m);
            iq[2 * m] = std::int16_t(std::lround(std::clamp(amp * std::cos(a), -32768.0, 32767.0)));
            iq[2 * m + 1] = std::int16_t(std::lround(std::clamp(amp * std::sin(a), -32768.0, 32767.0)));
        }
        frame += 347;
        return agc::buildV61(agc::kMagicDf, 0, hz, {0}, frame, {adcDbm(hz) - 10.0, std::nullopt, std::nullopt, std::nullopt},
                             {iq});
    }
};
}  // namespace

int main() {
    agc::RffeAgc agc(agc::CompTable::loadCsv(std::string(AGC_PROJECT_ROOT) + "/config/gain_compensation.csv"),
                     agc::LookupTable::loadCsv(std::string(AGC_PROJECT_ROOT) + "/config/lookup_table.csv"));
    FakeHardware hw;
    hw.p_true = {{446e6, -90.0}, {2.4415e9, -19.0}, {5.795e9, -100.0}};

    // Per visit of a frequency (one dwell):
    //   a) tune, apply the command decided for this frequency (lookup on the first visit)
    //   b) capture; the FPGA sends a v6.1 packet (W0..W4 + IQ)
    //   c) parse it; dBFS from its IQ = 10 log10(mean(I^2+Q^2)/2^31)
    //   d) agc.update() with that dBFS -> the command for the next dwell of this frequency
    //   e) send it as 3 packets (LNA, DCA, GAIN), one seq counter for all frequencies
    std::map<double, agc::Command> pending;
    std::uint8_t seq = 0;
    for (int visit = 0; visit < 3; ++visit) {
        for (const auto& [hz, _] : hw.p_true) {
            if (!pending.count(hz)) pending[hz] = agc.firstFrame(hz);           // a) first visit: lookup
            const agc::Command& now = pending[hz];
            hw.writeRffe(now.lna_bits, now.dca_code, now.rffe_gain_db);
            hw.setUsrpGain(now.usrp_gain_setting, now.comp_db);
            const std::vector<std::uint32_t> words = hw.readPacket(hz);        // b)
            const agc::V61Parse r = agc::parseV61(words.data(), words.size());  // c)
            if (!r.packet) { std::printf("packet rejected: %s\n", r.error.c_str()); continue; }
            agc::AgcInput in;                                                   // c) + d)
            const agc::Command next = agc::updateFromV61(agc, *r.packet, agc::SlotPolicy::Strongest, &in);
            std::printf("visit %d %9.4f MHz | pkt A6 lane %u frame %6u, %zu IQ | IQ dBFS %6.1f%s | P %7.1f -> %-10s LNA %s DCA %4.1f 2945 %4.1f\n",
                        visit, in.lo_hz / 1e6, in.lane, *in.index, in.level.n, *in.level.dbfs,
                        in.level.clipped ? " clip" : "     ", *next.input_power_dbm, agc::toString(next.action),
                        next.lna_word.c_str(), next.dca_db, next.usrp_gain_setting);
            pending[hz] = next;
            seq = agc::nextSeq(seq);                                            // e)
            const agc::DecisionPackets pk = agc::encodeDecision(next, seq);
            std::printf("          packets seq %2u:  LNA %s   DCA %s   GAIN %s\n", seq, agc::toHex(pk.bytes[0]).c_str(),
                        agc::toHex(pk.bytes[1]).c_str(), agc::toHex(pk.bytes[2]).c_str());
        }
    }
}
