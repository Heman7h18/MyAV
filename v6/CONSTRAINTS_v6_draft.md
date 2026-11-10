# v6 section for CONSTRAINTS.md -- APPROVED by HemP 2026-11-10 and copied into CONSTRAINTS.md (that copy is the one in force)

Drafted 2026-11-07 with block 1. New rules only: nothing in CONSTRAINTS.md is loosened. On approval this text is
appended to `CONSTRAINTS.md` as "Enforced with numbers -- v6 (four 1:4 channelizers)" and the header line is updated.

## Floor additions (v6)

| Rule | Why |
|---|---|
| v6 never writes the theseus tree, `v5/` or `fpga-uhd-3.15/`; copied modules are renamed `v6_*`; the image is built from a separate copy of the Ettus tree (`v6/build/fpga-uhd-3.15-v6/`) | v5 must stay rebuildable; the Ettus build writes `Makefile.OOT.inc`, `rfnoc_ce_auto_inst_x310.v` and the checkpoints v5 depends on |
| C20 / C21 hold for v6 until block 2 passes: **no resampler, and no DDC rate below the core maximum, is connected to an unmodified PFB** | S2 (`v6/sim/s2_pfb4/`): at M=4 the unmodified PFB is wrong at 3-4 clk/sample (every frame) and with gaps (frame insertion + parity flip) |
| `exp_shifter` byte-identical, `avg_len` 0 (existing floor) apply to v6 unchanged; HEAD_ROOM stays 2 | HemP: do not touch the scaling |
| Never pass `--taps` / `--mask`, flash `.bin` only, one flash one power cycle (existing floor) apply to v6 | -- |

## Enforced with numbers -- v6

| Dimension | Rule | Why this number | Checked by | Runs at |
|---|---|---|---|---|
| fft4 unit (block 1) | `v6/rtl/fft4/scripts/run_fft4.sh` ALL EXPECTATIONS MET: model selftest (numpy agreement on 20,000 random frames, rounding ties, overflow-corner exponents); compile with 0 warnings; 12 input-rate x output-stall cases on 2 stimulus seeds, **80,000 words each, 0 differ** from the model; AXI output stable while stalled (axi_err 0); output ready always high -> **in_stall 0, latency constant (6 clk)**; 5 tlast-error cases, each raising exactly its own event, data bit-exact; 4 mid-stream resets with valid held high (output after reset exact from the resumed frame); config ready always, status/halts never; 8 negative controls (round half down, round half up, forward transform, never e = 1, 5 frames into 4 slots, 2 slots, output changing while stalled, counter not reset) each FAIL. OOC synthesis + implementation at 214.286 MHz **with every port timed (2.333 ns in/out)**: WNS >= 0, WHS >= 0, no unconstrained port. **2026-11-07: MET, `results/20261107_202728`, 32/0, WNS +0.920 / WHS +0.111 ns, 888 LUT, 1,004 FF, 0 BRAM, 0 DSP** | fft4 replaces a Xilinx core with hardware history; it is proven bit-exact before anything is built on it | `run_fft4.sh` (includes `run_ooc.tcl`) | offline |
| PFB at M=4 (block 2) | S2 harness: M=4 at 1, 2, 3, 4 clk/sample, random irregular cadence and 364-sample bursts with 200 / 833-clock gaps: 0 bad frames, 0 extra frames, no parity flip, per-channel SNR within 0.5 dB of the gap-free case; M=16 control the same; negative control: the unmodified pfb_2x FAILS | the resampler makes irregular cadence the normal case | `v6/sim/s2_pfb4` (extended) | offline |
| v6 core (block 3) | full-core model incl. exp_shifter and the 16-bit output; bit-exact at 1 sample / 2 clk continuous, bursts and irregular input; idle-channel and low-level SNR at M=4 reported next to the M=16 control; adjacent / far-channel isolation at M=4 measured | the "same quality as the 1:16" claim is decided here | v6 core TB | offline |
| Sync release (blocks 6, 9) | DF group: every lane's first output frame comes from the same ADC sample (first-packet vita_time equal) and release on one ce_clk edge; MON: a lane restart never stops another lane's output; **the timeout starts on the first ready of ANY group lane (each of the 4 lanes tested as the first), never at arm and never tied to one lane** (HemP 2026-11-07); timeout and FIFO-fill release work; a lane forced late is flagged; negative controls "timeout from arm" and "timeout from lane 0 only" FAIL | the DF claim | v6 sync TB + `v6/sim/coherent_v6` | offline |
| Timing, v6 image | every clock >= 0 after implementation; post-route hierarchy shows 4 x fft4, 4 x resampler, 1 sync controller, no xfft | no flash on a failing image | v6 post-build | build |
| Coherent start, v6 HW (pending) | DF, 100 restarts: proof readback ok, same first vita_time on every lane, HackRF NBFM -> lag scan SAME FRAME | the DF claim on hardware | `rx_channelize_v6` + GUI (**external**: HemP) | HW |
| Stream rate, v6 HW (pending) | 80 and 100 MS/s per lane, 60 s, 0 overflow, 0 sequence gaps, with the planned number of open channels (E of the plan) | the bandwidth claim | `rx_channelize_v6` | HW |
