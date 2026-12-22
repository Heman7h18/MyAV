# agc_core

| Path | What |
|---|---|
| `include/agc/agc.hpp`, `src/agc.cpp` | `agc::Params`, `agc::CompTable`, `agc::RffeAgc`, `agc::Command` |
| `include/agc/packet.hpp`, `src/packet.cpp` | The 6-byte output packets: `encodeDecision`, `decode`, seq helpers |
| `include/agc/iq_power.hpp`, `src/iq_power.cpp` | dBFS = 10·log10(mean(I²+Q²)/2^31) from the IQ, `updateWithIqSc16/Fc32` |
| `include/agc/v61_packet.hpp`, `src/v61_packet.cpp` | FPGA → scheduler v6.1 packet: `parseV61`, `buildV61`, `agcInputFromV61`, `updateFromV61` |
| `config/lookup_table.csv` | First-visit lookup table = `config/AGC gain table.xlsx`, sheet "gain table for 100m" (28 of its 35 rows: 145, 161.975, 420, 446, 446.00625, 450, 868.4 MHz taken out) + the 6 Search look centres (calc) = 34 rows; the AGC adds a `calc` row for each new frequency |
| `config/gain_compensation.csv` | 2945 compensation per frequency (same as `../../gain_compensation.csv`): 35 `measured` at −30 dBm + `nearest` rows (6 Search look centres; the AGC adds more for new frequencies) |
| `tests/` | `agc_tests`: hand-checked cases + parity with Python (`fixtures/agc_cases.csv`) |
| `tools/make_fixtures.py` | Writes `tests/fixtures/agc_cases.csv` from `rx_level_monitor.RffeAGC` |
| `examples/agc_cli.cpp` | Type `freq_hz dbfs [G_applied usrp_applied]`, see the command |
| `examples/agc_scheduler_demo.cpp` | The per-dwell loop a scheduler runs (hardware replaced by a model) |

See `../SCHEDULER_INTEGRATION.md`.
