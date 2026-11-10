# v6 block 2 -- PFB phase-tag fix (C20 / C21 root cause)

## The defect (unmodified theseus `pfb_2x_2048Mmax_16iw_16ow_32tps.v`)

Every PFB output word leaves with a phase tag (`phase_out = phase_d[38]`); circ_buffer files the word by that tag.
For a sample taken at clock edge T:

| edge | what happens | signal / line |
|---|---|---|
| T+3 | read/write addresses advance (`tvalid_d[2]`) | `rd_addr`, `wr_addr`, `:303-335` |
| T+6 | tag chain shifts (`tvalid_d[5]`) | `phase_d[3..38]`, `:287` (original) |
| T+7 | MAC data advances (`tvalid_d[6]` = ce of every dsp48) | `:432`, `:452-472`; `tvalid_pipe`, `tlast_d` also here (`:235`, `:246`) |
| T+8 | FIFO writes data + tag held after edge T+7 (`tvalid_d[7]`) | `fifo_tvalid`, `fifo_tdata`, `:104-106` |

If the next sample was taken at T+1 (back-to-back), its tag shift lands at T+7, inside the window the FIFO
samples, so the tag already carries one shift more than the data. After a gap that shift does not come and the tag
is one sample behind. **Every last word before an input gap leaves with the previous word's phase.** circ_buffer then
misfiles it: one bad frame per gap at M=16 (= C21, parked 2026-09-28) and, at 3+ clocks per sample, a wrong tag at
the end of every input burst (= C20). At M=4 the same error also inserts frames and flips the circular-shift parity
(S2, `v6/sim/s2_pfb4/README.md`).

## The fix (`src/v6_pfb_2x.v`)

Shift `phase_d[3..38]` on `tvalid_d[6]`, the edge the data uses. `phase_d[3]` then loads `phase_d[2]` = `rd_addr[3:0]`
held during T+3 = this sample's own read address, whatever the cadence -- the value the back-to-back pipeline
produced. One token; module renamed `v6_pfb_2x`. Second change (2026-11-10, names only, CONSTRAINTS v6 floor rule):
the tap memory controller instance is `v6_mem_ctrl_pfb` (renamed copy of theseus `mem_ctrl`, reads the M=4 ROM
`v6_tap_rom_m4`), so the file differs from theseus in exactly two lines. Gate re-run with the renamed set:
`results/20261110_134903` ALL EXPECTATIONS MET 65/0 (same numbers).

## How it was found (`diag/`)

`diag/tb_pfb_stages.v` (copy of the S2 testbench) records every accepted beat at input_buffer -> PFB -> circ_buffer;
`diag/cmp_stages.py` compares each stage against the back-to-back run. Result `diag/results/20261110_105453`:
input_buffer identical at every cadence; the PFB output differs first in the TAG field (M=4 beat 4: ref phase 0 /
run 3; M=16 beat 12: 12 / 11), exactly one tag per input burst (3,990 of 15,965 at M=4, 997 at M=16, cad 3).

## Folder

| path | what |
|---|---|
| `src/v6_pfb_2x.v` | the fixed PFB |
| `src/v6_mem_ctrl_pfb.v`, `src/v6_tap_rom_m4.v` | tap memory controller (renamed theseus copy) and the M=4 tap ROM |
| `constr/v6_pfb_ooc.xdc` | ce_clk 214.286 MHz, every port timed |
| `diag/` | stage-recording testbench, comparator, first diagnostic runner + results |
| `scripts/run_pfb.sh` | the gate (below) |
| `scripts/create_project.tcl`, `run_ooc.tcl`, `wave_pfb.tcl` | Vivado project `project/v6_pfb.xpr`, OOC runs, waveform set |
| `scripts/mk_mutants.py` | negative control d7 (tag shifted one edge late) |

## Gate (`bash scripts/run_pfb.sh`)

1. `v6_pfb_2x.v` differs from the original in exactly one line.
2. Compiles; no warning points into `v6_pfb_2x.v`.
3. Fixed PFB, M=4 and M=16, 8 cadences (1, 2, 3, 4 clk/sample, 364-sample bursts with 200 / 833-clock gaps,
   random 1-in-4 and 1-in-8): all three stage sequences identical to the back-to-back run.
4. Independent model (`v6/sim/s2_pfb4/chk_s2.py`) on every fixed run: 0 repeated / skipped / bad frames,
   SNR >= 80.0 dB (M=4) / 79.5 dB (M=16).
5. Back-to-back: fixed == original (only the very last PFB word differs: end of input is a gap, the original
   mis-tags it).
6. Negative controls: the original (tvalid_d[5]) and mutant d7 (tvalid_d[7]) must break at cad 3, bursts, random.
7. OOC synthesis + implementation at 214.286 MHz, all ports timed.

## Results

**2026-11-10, `results/20261110_112838`: ALL EXPECTATIONS MET, 65 PASS / 0 FAIL** (v6_pfb_2x.v md5 `ce66f29a...`).

| check | result |
|---|---|
| diff against the original | exactly one line (`tvalid_d[5]` -> `tvalid_d[6]`) |
| compile | same 100 warnings as the original build (names/lines normalised), none new |
| full chain, 8 cadences x M=4/16 | input_buffer, PFB and circ_buffer sequences identical to the back-to-back run; bad_len_frames 0, circ_refused_pfb 0 |
| model (`chk_s2.py`), 9 cadences x M=4/16 | M=4: 3,925 frames OK, 80.6 dB; M=16: 931 OK, 79.7 dB; 0 repeated / skipped / bad at every cadence |
| model rejects the original under bursts | M=4 2,028 bad frames; M=16 20 bad frames (= C21) |
| back-to-back vs original | identical except the last PFB word (end of input = a gap; the original mis-tags it and at M=4 releases one extra corrupt frame) |
| PFB alone, gaps at any position + output stalls | 4 patterns x M=4/16: all 15,965 beats identical; up to 13,143 gaps inside frames, up to 48,355 refused input clocks |
| negative controls | original and d7 mutant break every gapped case (full chain and PFB alone) |
| OOC 214.286 MHz, all ports timed | WNS +0.104 ns, WHS +0.033 ns; 426 LUT, 2,114 FF, 34 BRAM tiles, 66 DSP. Worst path = unchanged theseus tap-load path (`pfb_taps` `dia_d_reg` -> tap RAM, 0 logic levels) |

Review (fresh context, 2026-11-10): no defect in the change (its own cycle-by-cycle trace agrees); 11 findings on the
evidence. Fixed in the gate: warning comparison, exact end-of-input check, gaps inside frames + output stalls
(PFB-alone bench), circ_buffer flags asserted, relative model bar + model must reject the original, second random
seed, header line numbers. Moved on: soft-reset history and end-of-input tail -> block 6 (the 128-zero flush must
make a restart cadence-independent; tested there), circ_buffer must never be stalled -> block 3, tvalid_d[6] fanout
-> block 10 full-chip timing. Accepted: the model skips start-up/tail frames and its index convention was fitted
on back-to-back output -- cadence invariance (bit-exact) is the primary criterion.

**Consequence for v5 (not changed):** the 1:16 core in the v5 image has this defect. It is the root cause of C21
(one bad frame per input gap, ~2.2 % of frames on hardware) and of C20. A v5 rebuild with `v6_pfb_2x` would fix it
-- HemP's decision; nothing in `v5/` or the theseus tree was touched.

## Run it in Vivado

    source ~/xilinx_shim/Vivado/2018.3/settings64.sh
    cd ~/MyAV/v6/rtl/pfb/build && vivado -mode gui ../project/v6_pfb.xpr

Flow Navigator > SIMULATION > Run Behavioral Simulation: M=4, 364-sample bursts with 200-clock gaps, the case
that broke the original. In the waveform, at the end of each burst: `tvalid_d[6]` and the `phase_d[3]` step move
together, and `pfb_phase` counts 0,1,2,3 in every frame.
