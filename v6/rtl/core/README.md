# v6 block 3 -- `v6_chan_top`, the 1:4 channelizer core

The v5 1:16 core top (theseus `chan_top_2x_2048M_16iw_16ow_32tps.v`, GATING=0 path) at M = 4:

    input_buffer -> v6_pfb_2x (block 2) -> circ_buffer -> fft4 (block 1) -> exp_shifter -> downselect -> count_cycle

## What changed against the v5 top (all in `src/v6_chan_top.v`, header)

| item | v5 | v6 |
|---|---|---|
| FFT | `xfft` 16-point Xilinx IP (`:364`) | `fft4` (same ports and tuser layout) |
| PFB | theseus `pfb_2x` (`:307`) | `v6_pfb_2x` (phase tag on `tvalid_d[6]`) |
| `nfft` (`:232, :253`) | `5'b00100` (16-point) | `5'b00010` (fft4 ignores it) |
| `fft_size_s` (`:254`) | 16 | 4 |
| `FFT_MAX`, `NUM_TAPS` (`:213-214`) | 16, 512 | 4, 128 |
| tap ROM | theseus M=16 ROM | `v6_tap_rom_m4` (M=4 taps from the S2 generator), read by `v6_mem_ctrl_pfb`, both inside `v6_pfb_2x` (`v6/rtl/pfb/src/`) |
| detector + packet gate (`:449-528`) | 16-channel | not yet: block 4 (until then the v3 `count_cycle` path, tlast every 352 = 88 frames) |

Unchanged on purpose: reset sequencing, FFT config handshake, the I/Q half swaps, the tuser remap, input_buffer,
circ_buffer, exp_shifter (HEAD_ROOM 2, avg_len 0), downselect (mask FFFF), the sticky `up_stall` monitor.

**Names (CONSTRAINTS v6 floor rule).** Every v6 module has a `v6_*` name. The tap ROM was first kept under the
theseus module name; review cycle 1 rejected that, so the ROM is `v6_tap_rom_m4`, read by `v6_mem_ctrl_pfb` (a renamed
copy of theseus `mem_ctrl`), and `v6_pfb_2x` differs from theseus `pfb_2x` in two lines (the phase-tag edge, block 2, and
this instance name). `scripts/files_theseus.txt` lists exactly the unchanged theseus files a v6 core uses.

**Block 4 (2026-11-10):** `v6_chan_top` now has `GATING` (default 1 = detector + packet gate, `v6/rtl/gate/`). This block's
testbench and project use `GATING = 0`, which is exactly the core above; regression `results/20261110_193720` 34/0.

**New output `frame_err`**: sticky, fft4 saw a frame from circ_buffer that was not exactly 4 words. Cleared by
hard_reset only, like `up_stall`.

## Results

**2026-11-10, `results/20261110_151850`: ALL EXPECTATIONS MET, 34 PASS / 0 FAIL** (`bash scripts/run_core.sh`).

| check | v6 (M = 4) | v5 control (M = 16, unmodified, xfft IP) |
|---|---|---|
| fft4 in place vs its bit-exact model | 0 of 15,964 words differ, every rhythm | -- |
| exp_shifter vs transcribed model | 0 differ | 0 differ |
| exp_shifter vs INDEPENDENT exact transform / 4 | all OK, 0 wraps (also loud: BLK_EXP up to 2) | loud: 972 wraps, all where X/4 > 16 bit (C19) |
| 7 input rhythms (1-4 clk/sample, bursts, 2 random) | circ, fft, shift and output data identical to back-to-back | -- |
| output error vs filter model (s2, weak) | <= 0.49 LSB rms per component, gated <= v5 + 0.05 | 0.51 / 0.57 LSB |
| SNR, noise channels (s2) | 63.8-70.3 dB | 69.0-70.2 dB |
| weak input (noise 6 LSB + 60-LSB tone): tone channel | SNR 38.8 dB | 49.9 dB |
| weak input: noise-only channels | SNR 15.7 dB | 20.6 dB |
| tone at 0 / 1/4 / 1/2 channel, 12 % FS | per-channel power agrees with the model; leakage <= -75 dBc (= the output LSB) | leakage <= -76..-90 dBc |
| 50 % FS tone | no wrap, SNR 95.2 dB, identical with bursts; isolation vs model AGREE, other channels below one LSB (-84.3 dBc) | 964 words wrap (C19), SNR 0 dB |
| 0.97 FS steady tone (no noise) | no wrap, 0.00 LSB error, 0 bad frames, BLK_EXP up to 2 | -- |
| 0.97 FS tone + noise (limit measurement) | 26.6 dB, 8 of 3,925 frames destroyed (PFB output wrap, finding 2); rhythm-invariant | -1.2 dB, all frames bad (PFB wrap + C19) |
| soft reset mid-stream | both segments pass, restarts at ch0 with whole frames | -- |
| flags | output stalled -> up_stall 1; forced misframe + fft4 stall -> frame_err 1 + up_stall 1, a soft reset keeps them, hard reset alone clears both | -- |
| negative controls | theseus PFB (identical back-to-back except its known end-of-input frame, different at 3 clk/sample), forward fft4, HEAD_ROOM 1 (caught by the transcribed AND the independent check) | -- |
| OOC 214.286 MHz, every port timed | WNS +0.151 ns, WHS +0.049 ns; 2,100 LUT, 4,480 FF, 38 BRAM, 69 DSP | (v5 per core: 2,787 LUT, 6,283 FF, 40 BRAM, 75 DSP) |

Worst timing path: `u_pfb/sample_ram_0/wea_d_reg` -> RAM write enable (0 logic levels, 94 % route) -- the same
theseus path that is the v5 worst path.

### Findings (recorded, not changed)

1. **Weak signals: 12 dB fewer output codes than the 1:16** (HEAD_ROOM 2 kept by HemP; 4-point instead of 16-point
   FFT gain). Same 16-bit output floor (<= 0.5 LSB error in both), but a weak tone comes out 12 dB closer to it.
   Options for HemP: keep (no wrap up to full scale), HEAD_ROOM 1 (+6 dB codes, wraps above ~50 % FS), HEAD_ROOM 0
   (= v5 level, wraps above ~25 % FS like C19).
2. **PFB output wraps near full scale** (theseus `dsp48_pfb_rnd.v:10`: `p = p_s[39:24]`, no saturation; v5 identical).
   From the taps: a steady tone is safe up to full scale (arm gain 1.0002); any input is guaranteed safe only below
   14,205 = 43.4 % FS (-7.3 dBFS) (worst-case arm gain 2.307). A saturating copy is possible (HemP decides).
3. **count_cycle rhythm defect** (`count_cycle_cw16_65.v:159-160` clears the high count digit on clock time): after
   an input pause a packet can be 256 records instead of 352 (still whole frames). Temporary output path; block 4's
   gate replaces it. Also the root cause of the 2026-09-18 "256-record packets" note.
4. **Input during reset**: input_buffer's `s_axis_tready` is not gated by reset (`count_cycle_cw16_8.v:91-92`) while
   `take_data` excludes `sync_reset` -> a sample can be acknowledged and dropped on the first reset clock. Measured 0
   in the gate run (1 in an earlier run). Obligation for block 6/7: the sync gate must not send during reset.
5. **The old -31 dBc isolation does not reproduce** in today's cores: with a 12 % FS tone at 1/4 channel, every other
   channel is at or below one output LSB (v6 -75 dBc, v5 -87 dBc). The -31 dBc (2026-09-07) was measured on the old
   2048-point core with run-time-loaded taps and avg_len 128 -- that configuration is the likely cause, NOT proven.

### Reviews

Cycle 1 (fresh context): 3 blockers -- count_cycle rhythm tlast (accepted as temporary, excluded from the rhythm
comparison, finding 3); the origpfb negative control could not build yet "passed" (fixed: built from the theseus PFB
renamed, check needs both files and a real difference); the ROM kept a theseus name (fixed: v6 names, block 2 re-run
65/0) -- and 8 should-fix / minor items (BLK_EXP 2 exercised by a loud stimulus; independent scale check added;
filter-model error gated; tone sweep vs model; soft + hard reset tests; frame_err; pfb almost_full; fresh OOC
project per run). Cycle 2 (fresh context): 0 blockers; fixed: the loud-input wrap was hidden behind PASS lines (now
an explicit limit measurement + a gated steady-tone case), frame_err never shown to fire (forced misframe / stall
test: soft reset keeps the flags, hard reset alone clears them), checks passing on empty files (minimum-data guard),
stale GUI projects (regenerated; the block 2 one when its window is closed), v5 comparison not gated (relative bar),
the "input not paused" reset run at cad1 tested nothing (now cad3), origpfb control only "differs" (now also valid at
back-to-back), isolation blind below -62 dBc (now also at 50 % FS, LSB -84 dBc), header texts. Accepted: BLK_EXP 3 is
reachable at the core only at the corner (the fft4 unit gate covers it). Stopped after cycle 2 (bounded).
