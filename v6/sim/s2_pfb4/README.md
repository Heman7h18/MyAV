# v6 S2 -- does the theseus PFB work at 4 phases?

**Question.** v6 = four 1:4 channelizers built exactly like v5's 1:16 core. The theseus
`input_buffer` + `pfb_2x` + `circ_buffer` never ran below 8 phases (original theseus range 8..2048).
Before any v6 RTL is written: do the UNMODIFIED modules give a correct 1:4 filter bank?

**What is simulated.** `tb_s2_pfb.v` wires the three modules exactly as
`chan_top_2x_2048M_16iw_16ow_32tps.v:291-361` (incl. the I/Q swap at `:198`) and captures the
`circ_buffer` output, i.e. what the xfft would receive. Nothing in the theseus tree is edited:
the only M=4 file is the tap ROM, generated into `gen/rom_m4.v` (same module name, sim only).

**How it is judged.** `chk_s2.py check` does the M-point transform in numpy and compares every
channel with an independent direct-form model built from the same integer taps
(per-channel SNR, plus every frame more than 20 dB worse than the median = an isolated corrupt frame).
The model is M-generic; the **M=16 run is the positive control** (the v5 core, proven on hardware).

## Files

| file | what |
|---|---|
| `gen_taps.py` | theseus' own generator; first re-makes M=16 and must equal the v5 ROM (512/512), then writes `gen/rom_m4.v`, `gen/taps_m4.npy` |
| `tb_s2_pfb.v` | testbench (plusargs STIM, OUT, NS, CAD = clocks per sample, BL/GL = burst/gap) |
| `chk_s2.py` | `stim` (noise + 3 tones) and `check` |
| `run_s2.sh` | batch: build, 10 cases (M=16/4 x cadence 1,2,3,4 + 364-sample bursts), check all |
| `create_s2_project.tcl`, `wave_s2.tcl` | Vivado GUI project (sim_m4, sim_m16) with a waveform set |

## Run it yourself in Vivado (GUI)

1. Open a terminal.
2. `source ~/xilinx_shim/Vivado/2018.3/settings64.sh`
3. `vivado -mode gui -source ~/MyAV/v6/sim/s2_pfb4/create_s2_project.tcl`
   (a new Vivado window; the Tcl console ends with "sim_m4 (active) and sim_m16 ready").
4. Flow Navigator (left) > SIMULATION > **Run Simulation** > **Run Behavioral Simulation**.
   It compiles, elaborates, opens the waveform window and runs to the end (about 1-2 minutes).
5. In the Tcl console at the bottom, find the line starting `S2 SUMMARY M=4`.
   Check: `bad_len_frames=0`, `circ_refused_pfb=0`.
6. In the waveform: zoom to the first `circ_tvalid` pulses. `circ_phase` must count 0,1,2,3,
   `circ_tlast` high on the 4th word of every frame; `buffer_phase` shows the commutator.
7. Back in the terminal, check the capture:
   `~/miniforge3/envs/sdr_env/bin/python -I ~/MyAV/v6/sim/s2_pfb4/chk_s2.py check --m 4 --taps ~/MyAV/v6/sim/s2_pfb4/gen/taps_m4.npy --stim ~/MyAV/v6/sim/s2_pfb4/gen/stim.hex --out ~/MyAV/v6/sim/s2_pfb4/results/gui_m4/out.txt --ns 4000`
   PASS = the `RESULT` line shows `REPEAT=0 SKIP=0 BAD=0` and `SNR_OK` about 80 dB
   (the GUI run is continuous input, the case that passes; the failing burst case is `+BL=364 +GL=200`).
8. Positive control: Flow Navigator > SIMULATION > Simulation Settings > Simulation set **sim_m16** > OK,
   Run Behavioral Simulation again, then step 7 with `--m 16 --taps .../taps_m16.npy --out .../gui_m16/out.txt`.

## Results

See `results/<stamp>/ALL.txt` (batch) and the section below, filled after each run.

### 2026-11-06 -- batch results (`results/20261106_135138`, `results/burst_*`), 40,000 samples each

Tap generator: M=16 regenerated == v5 ROM, 0 of 512 words differ. M=4: fil_msb 39 (same output slice),
unity DC gain per phase, 97/128 taps non-zero.

| input | M=16 (v5 core) | M=4 |
|---|---|---|
| 1 sample/clock offered (core takes 1 per 2) | 4,931 frames OK, 79.7 dB | 19,926 frames OK, 80.7 dB |
| 2 clocks/sample | OK, 79.7 dB | OK, 80.7 dB |
| 3 or 4 clocks/sample | every frame bad (C20 reproduced) | every frame bad + 1.5x / 2x too many frames |
| 364-sample bursts, gap 200 or 833 clocks | 1 bad frame per gap (C21 reproduced), count exact | per gap: ~2 bad frames, +1 extra frame, then every later frame has its circular-shift parity flipped (channels x (-1)^k) until the next gap |

Gap length makes no difference (200 and 833 give identical results, as in the 09-28 burst experiment).
Convention proven on both M: frame f <-> input index f*M/2 - 1, gain 2^-24 * exp(-j*2*pi*k/M), s = -1.

**Verdict: the unmodified theseus PFB + circ_buffer work at 4 phases ONLY with gap-free input.
With hardware-style packet input they fail at M=4 (frame insertion + parity flip at every gap). S2 = FAIL.**
Root cause not yet proven; reading of `pfb_2x...v`: part of the pipeline advances every clock
(`wr_addr_d`, `phase_d[0..2]`, `tlast_d[6:0]`), part only on valid (`rd_addr_d`, `phase_d[3..38]`).
