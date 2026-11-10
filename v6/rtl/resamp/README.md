# v6 block 5 -- `v6_resampler`, the x r rate converter

One per lane: Ettus DDC (/N) -> **v6_resampler (x r, r in (2/3, 1])** -> sync gate (block 6) -> 1:4 core.
Design and contract: `DESIGN.md` (revision 3). Bit-exact model + tap designer: `model/resamp_model.py`.

| file | what |
|---|---|
| `src/v6_resampler.v` | the RTL: 257 x 32 polyphase rows, 25-bit taps, linear interpolation between neighbouring phases, 1 output per 2 clocks, 70 DSP + 16 RAMB36 |
| `model/resamp_model.py` | bit-exact model (`resample`), reference taps (`design_taps`, Kaiser beta 8.6, fc 0.485 r), `step_of` |
| `model/chk_resamp.py` | stimuli, tap files (design / tie / random), bit-exact check (incl. hot-clear split), quality on the RTL output |
| `tb/tb_resamp.v` | two lanes, same input, own rhythm + back-pressure each; taps through the tap port; clears; timed 100 MS/s source |
| `scripts/run_resamp.sh` | the gate; `scripts/run_ooc.tcl` + `constr/v6_resamp_ooc.xdc` the OOC run |

## Results -- gate `results/20261110_213206`: ALL EXPECTATIONS MET, 54 PASS / 0 FAIL

md5 v6_resampler.v ccba1ce4, tb_resamp.v e60271e0, resamp_model.py aa503cd2, chk_resamp.py b4bb75cf.

| check | result |
|---|---|
| bit-exact matrix | r 2/3+, 0.70, 0.765, 0.8, 0.9, 0.95, 0.99, 1.0, 0.8137: both lanes == model and identical in 3 rhythm / back-pressure pairs each (27 runs, all with different clock counts); tw_cnt 8224, tw_sum == host checksum, tw_err 0 every run |
| directed | identity out[m] == in[m-16]; power-up INIT (no load) passes through; ties round half up; random full-range taps with small and full-range input; extreme taps and input (A = 2^44, B - A near 2^45, every w) incl. sat_cnt; step 3514064151 >= 2^31 (r 0.55) |
| tap port | writes on every clock across the first sample: lane A accepted 2, lane B 3, output == model with exactly those writes, tw_err set; row 300 rejected (not counted, checksum unchanged); write while running ignored |
| clear | drained clear == fresh model from sample 3,001; hot clear with both handshakes busy (old stream = model prefix, new stream == model); step change without clear has no effect; clear resets tw_err / tw_cnt / sat_cnt |
| saturation | sat_cnt == model (2,770 of 2,800 at taps x 1.9); stops at 65535 (model 69,999), never wraps |
| throughput | 1 sample / 2 clk never refused at r 1 and 2/3; 1 / clk stalls but stays exact; 100 MS/s bursts (364 / 779 clk) with output ready every other clock: source queue max < 364 |
| quality (RTL output, 50 % FS) | error 0.331 .. 0.503 LSB rms per component, SNR 87.3 .. 90.9 dB, fitted gain -0.020 .. 0.000 dB; stopband at r 0.70 -85.3 dBc (the 0.50 fin tone: output exactly 0, reported -200) |
| ideal-float floor (INFO) | r 0.99 / 3/8 fout: filter 0.274 -> + input quantisation 0.390 -> + output rounding 0.512 LSB; r 0.70: 0.100 / 0.234 / 0.313 (3/8), 0.140 / 0.281 / 0.421 (0.05) |
| negative controls | 23 mutants, each caught by a real check failure: phase bits, no interpolation, no carry, window hold, wrap instead of saturate, delay line not cleared, live step, round half down, row p for p+1, row wrap, writes always accepted, clear drops the input FIFO, m_valid on the clear clock, one bit short at t4 / tot / B - A / product, loadable held too long, credit 34, input ready ignored, starts on consecutive clocks, clear not resetting tw_err, clear not resetting sat |
| OOC 214.286 MHz, every port timed | WNS +0.569 ns, WHS +0.065 ns; 3,771 LUT, 6,166 FF, 16 BRAM tiles, 70 DSP |

## How it got here (design review before RTL, then the gate)

Revision 1 (Q2.16 18-bit taps, combinational s_ready) was reviewed BEFORE any RTL ran (fresh context, single model;
cross-model skipped -- HemP's standing preference). No blocker; the derivations (recurrence, polyphase direction,
row 256, widths, alias boundary through the real core taps) re-checked correct. Should-fix, all acted on:

| # | finding | done |
|---|---|---|
| S1 | Q2.16 taps set the error floor (0.93 LSB rms at high level, worse than the core's 0.49) | 25-bit taps (unit 2^-22) on the DSP's 25-bit port, RAMB36: error 0.33-0.50 LSB at 50 % FS = the floor of an ideal float implementation of the same filter; worst-row stopband -76 -> -83 .. -89 dB |
| S2 | quality metric undefined (a fitted gain hides a wrong delay) | metric defined (one fitted complex gain per tone, gated separately as ripple; delay proven bit-exact) |
| S3 | alias -76 dBc for r < 0.8 looser than the core | with 25-bit taps -83 .. -85 dB worst row; recorded (DDC: odd N has no halfband) |
| S4 | worst-case gain 2.24 lowers the lane's safe input level | recorded: -14.2 dBFS at r 0.99 (plan A) |
| S5 | tap writes collide with compute reads | writes accepted only from a clear until the first input sample; otherwise ignored + sticky tw_err |
| S6 | power-up taps all zero, silent | bitstream INIT = identity rows, step 0 after rst; tw_cnt / tw_sum readback |
| S7 | handshakes on the clear clock undefined | exact rule, m_valid low while the clear acts, hot-clear test with both handshakes busy |
| S8 | round-half-down mutant could not fail; width / tap-order errors invisible | directed tie case; random full-range taps (small and full-range input) |
| S9 | tap load ~77 ms per lane | recorded; broadcast write = block 7 obligation |
| S10 | sustained throughput untested | timed 100 MS/s source with the output ready every other clock: bounded queue |

Gate findings on the way (mine): the first OOC failed at -1.555 ns (rst -> s_ready combinational, clear driving 1,024
resets straight from the port) -> control inputs registered, input FIFO; with 25-bit taps the port paths had only
+0.016 ns -> s_ready, m_valid, m_data are flip-flops. Two of my test-design holes: mutants at r = 0.8 (step 2^30:
the interpolation weight is always 0, so "no interpolation" passed) -> mutants run at r = 0.8137; and the testbench
drove clear with force/release on a reg, which made a "1-clock" clear 2 clocks wide (caught by the hot-clear check
once the trigger forced traffic on the clear clocks) -> wires. My 0.45 LSB quality bar was below the physical floor
at r 0.99 (an ideal float implementation measures 0.51) -> 0.55, with the decomposition in DESIGN.md.

Review cycle 2 (fresh context, on the RTL + gate; cross-model skipped): no blocker; should-fix + minor, all acted on:
writes accepted on the clear's own clock and rows > 256 rejected; order-sensitive checksum (rotate); power-up INIT
path, extreme-width, write-boundary, bad-address, r < 2/3 and clear-resets-flags runs; 10 more mutants; obligations
O1-O3 written into DESIGN.md 5. Gate findings on the way (mine): the tap designer refuses r < 2/3, so the r 0.55 run
uses existing taps (exactness does not depend on them); the checker capped the model's saturation count at 65535, so
"model > 65535" could never be shown -> an uncapped count; two width mutants first narrowed declarations, which left
out-of-range bit selects -> X output -> the checker crashed and the gate counted that as a catch -> a crash is now a
gate FAIL, and the mutants truncate the value instead; the testbench printed the step as a signed integer.
