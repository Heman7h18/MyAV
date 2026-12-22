# Passive radar pulse detector -- test bench (2026-12-21)

Simulation of the planned radar detector on the v6 1:4 channelizer, with every formula checked against Monte Carlo:
80 MS/s lane -> the REAL v6 channelizer taps (`v6/sim/s2_pfb4/gen/taps_m4.npy`) -> per-channel integer detector
(the FPGA golden model) -> stitcher -> features / class -> PRI.

```
python3 run_bench.py     # experiments E1..E7, PASS / FAIL per check, out/results.json + out/*.png   (~1 min)
python3 mk_report.py     # out/report.html: the math + results page (published privately as an Artifact)
```
Needs numpy, scipy, matplotlib (system Python 3 has them).

**Live bench** (change anything while it runs, PyQt6 + pyqtgraph, same `rbt/` code as the checks):
```
python3 live_bench.py
```
Left: 4 emitters (waveform cw / lfm / nlfm / barker13 / p4, centre f, sweep BW, PW, PRI const / stagger / jitter,
per-channel SNR, missed pulses) and the detector registers (L, T_hi, T_lo, C, H, K, min PW, stitch gap, neighbour rule;
presets 'Proposed (bench)' and 'Design notes'; 'Design a_hi / a_lo' from a false-alarm and gate-close target).
Tabs: Overview (spectrogram + detected and true pulse boxes, per-channel PDWs, pulse table, score over the last 30
windows), Channel detector (S, N, T_hi, T_lo, gate per sample), Pulse inspector (click a pulse: envelope, frequency
track, phase steps), PRI / deinterleave, Theory (live Pfa, false starts/s, gate-close probability, SNR for Pd 0.9).
'same noise + pulses every window' repeats one window so a setting change can be compared on identical data.
About 0.2-0.3 s per 0.5 ms window (pure Python detector loop). Offscreen self-test: `QT_QPA_PLATFORM=offscreen python3 live_bench.py --shot /tmp/x`.

| file | what |
|---|---|
| `live_bench.py` | the live GUI (worker thread runs windows back to back with the latest settings) |
| `rbt/chain.py` | one window: continuous emitter schedule -> IQ -> channelizer -> detector (traces) -> stitch -> features |

| file | what |
|---|---|
| `rbt/theory.py` | closed forms: Pfa = exp(-a), Gamma tails, Marcum Pd, CA-CFAR a, IIR M_eff, gating bias, hangover close probability |
| `rbt/waveforms.py` | CW, LFM, NLFM, Barker-13, P4 pulses; constant / stagger / jitter PRI; interleaved emitter scenarios |
| `rbt/channelizer.py` | 1:4 2x-oversampled channelizer, same convention as the RTL checker (`chk_s2.py`); channel map 0 / +20 / +-40 / -20 MHz |
| `rbt/detector.py` | integer detector: P, moving sum, gated IIR floor (shifts), T_hi / T_lo in eighths, confirm, hangover, PDW |
| `rbt/pdw.py` | stitcher (frequency neighbours 3-0, 0-1, 1-2, 2-3), 50 % edge refinement, features, rule classifier, PRI |
| `run_bench.py` | E1 noise / Pfa, E2 Pd, E3 hangover trap + threshold design, E4 channels, E5 timing, E6 4-emitter scenario, E7 data rate |
| `mk_report.py` | builds the report page from the results |

Status: simulation only (AWGN, steady pulses, no DDC / resampler / FPGA output scaling, no real RF). Background and the
design discussion: `../../radar_detector_design_notes_20261219_20261221.md`; what the bench changed in those notes is
section 6 of the report. Method notes from github.com/fahmeddd/radarbench (MIT), cloned read-only to `~/ext_repos/radarbench`.
