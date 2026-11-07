# v6 block 1 -- fft4 (4-point inverse DFT with block floating point)

Replaces the 16-point Xilinx xfft of the v5 core at M = 4. Same ports and tuser layout as that xfft, so the
v5 `chan_top` remap stays. Spec: header of `src/fft4.v` and `model/fft4_model.py`.

## Folder

| path | what |
|---|---|
| `src/fft4.v` | the RTL |
| `constr/fft4_ooc.xdc` | ce_clk 214.286 MHz (period 4.667 ns), out-of-context |
| `tb/tb_fft4.v` | testbench: hex stimulus in, every accepted output beat to a text file; input-rate and output-stall patterns |
| `model/fft4_model.py` | bit-exact reference model (`selftest`, `stim`, `check`) |
| `scripts/run_fft4.sh` | unit gate: selftest, 10 cases, 2 tlast cases, 4 negative controls -> `results/<stamp>/ALL.txt` |
| `scripts/create_project.tcl` | makes the Vivado project `project/v6_fft4.xpr` |
| `scripts/run_ooc.tcl` | runs synth_1 + impl_1 in that project, reports -> `results/ooc_<stamp>/` |
| `scripts/wave_fft4.tcl` | waveform set for the project's simulation |
| `data/` | stimulus (made by run_fft4.sh) |
| `build/` | xsim snapshots, mutants, logs (generated) |

## Pipeline (clock edges after the edge that accepts word 3 of a frame)

| edge | stage | registers |
|---|---|---|
| 0 | S1 collect | `xr[0..3]`, `xi[0..3]`, `in_cnt`, `s1_v` |
| +1 | S2 butterflies (17 bit) | `ar ai br bi cr ci dr di` |
| +2 | S3 X0..X3 (18 bit) | `v[0..7]` (v[2k] = re Xk, v[2k+1] = im Xk) |
| +3 | S4 rounding e = 0..3 + fit flags | `q0..q3[0..7]`, `f0 f1 f2` |
| +4 | S5 choose e, write buffer slot | `bank0..3[slot]`, `bexp[slot]` (`e_sel`) |
| +5 | bin 0 in the output register | `o_data`, `o_exp`, `o_idx`, `o_valid` |

The testbench measures 6 clocks from "word 3 taken" to "bin 0 taken" (output ready always high).

## Run it

Batch (about 30 s):

    bash ~/MyAV/v6/rtl/fft4/scripts/run_fft4.sh

Vivado GUI (the project already exists after the first run; to re-create it):

    source ~/xilinx_shim/Vivado/2018.3/settings64.sh
    vivado -mode gui -source ~/MyAV/v6/rtl/fft4/scripts/create_project.tcl

Then Flow Navigator > SIMULATION > Run Simulation > Run Behavioral Simulation (1000 frames, random output stalls;
capture in `results/gui/out.txt`), and check it:

    ~/miniforge3/envs/sdr_env/bin/python -I ~/MyAV/v6/rtl/fft4/model/fft4_model.py check --stim ~/MyAV/v6/rtl/fft4/data/stim_gui.hex --out ~/MyAV/v6/rtl/fft4/results/gui/out.txt

PASS = `RESULT PASS`, 4000 words compared, 0 differ.

## Results

**2026-11-07, `results/20261107_202728`: ALL EXPECTATIONS MET, 32 PASS / 0 FAIL** (fft4.v md5 `60eaae3a...`).

| check | result |
|---|---|
| 12 rate x stall cases, 2 seeds, 80,000 words each | 0 differ; BLK_EXP e0..e3 = 5029 / 5308 / 8465 / 1198 (seed 1) |
| output always ready | in_stall 0, latency 6 clk (word 3 taken -> bin 0 taken) |
| output stalls (random, 37 of 100) | latency 6..47 clk, data bit-exact, AXI output stable |
| 5 tlast-error cases | each raises exactly its own event, data bit-exact |
| 4 mid-stream resets (valid held high) | output after reset exact from the resumed frame |
| 8 negative controls | all caught (model mismatch, in_stall, axi_err, watchdog) |
| OOC, every port timed | WNS +0.920 ns, WHS +0.111 ns at 214.286 MHz; 888 LUT, 1,004 FF, 0 BRAM, 0 DSP |

Two fresh-context reviews: no RTL defect. The second found that the first OOC run timed internal paths only;
with port delays a real input-to-output path failed (aresetn -> s_axis_data_tready, -1.151 ns), fixed by
registering s_axis_data_tready. Event outputs (tlast, frame_started) come one clock after the beat.
Not doable: comparison with the real xfft at 4 points (its smallest length is 8).
