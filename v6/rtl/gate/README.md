# v6 block 4 -- M = 4 activity detector + packet gate

The v5 detector and packet gate at M = 4, inside the 1:4 core (`v6/rtl/core/src/v6_chan_top.v`, `GATING = 1`, the
default):

    ... fft4 -> exp_shifter -> downselect -> v6_chan_pkt_gate -> packets
              \-> v6_chan_activity_det (observer) -> mask ----^

| file | what |
|---|---|
| `src/v6_chan_activity_det.v` | v5 `chan_activity_det.v` (md5 ba4d70ad) with the channel count a parameter M; nothing else changed (header lists every changed line) |
| `src/v6_chan_pkt_gate.v` | v5 `chan_pkt_gate.v` (md5 895c3b33) at M = 4 with the v6 packet (header lists every change) |
| `../core/src/v6_chan_top.v` | `GATING = 1`: detector + gate (both inside the generate); `GATING = 0` = exactly the block 3 core |
| | `GATING = 1` registers the six control inputs once (`thr_t`, `fcap`, `win_half`, `sync_release`, `lo_half`, `ant`): straight from a port, `win_half` -> `u_det/wcnt` failed OOC with every port timed (8 levels, WNS -0.525 ns, gate run 20261110_175421); every host setting now takes effect one clock later |
| `tb/tb_v6_gate.v`, `model/gate_model.py` | gate unit test, schedule keyed to the true frame index; reference model written from the packet spec |
| `tb/tb_det16.v` | v6 detector at M = 16 next to the unmodified v5 detector, every clock |
| `tb/tb_det4.v`, `model/gen_det4_stim.py`, `model/chk_det4.py` | detector at M = 4: scenarios H4 / L4 / Q4 / P4 (the v5 unit test on 4 channels) |
| `tb/tb_core_gated.v`, `model/gen_core4_stim.py`, `model/chk_core4_mask.py` | the whole core: lockstep against the gate model, mask behaviour, forced-mask rhythm invariance |
| `scripts/run_gate4.sh` | the gate (all of the above + 10 negative controls + OOC) |
| `scripts/create_project.tcl`, `open_gui.tcl`, `wave_gate.tcl` | Vivado project `project/v6_gate.xpr` (sim_1 = whole core, sim_unit = gate alone) |

## The packet (BUILD_PLAN.md section B)

| word | content |
|---|---|
| W0 | `{8'hA5, ant[7:0], 16'd0}` |
| W1 | LO / 2 in Hz |
| W2 | the packet's channel numbers ascending in [31:24], [23:16], [15:8], [7:0]; `FF` = empty (mask 1010 -> `01 03 FF FF`) |
| payload | F frames x k records (the open channels, ascending), data unchanged (I [31:16], Q [15:0]); tlast on the last word |

k = popcount(mask) 1..4, F = min(clamp(fcap, 1, 349), floor(349 / k)) = 349 / 174 / 116 / 87 at fcap 349 -> at most
352 words. lo / ant are latched on the one-clock `sync_release` pulse (block 6) and each packet carries the values in
effect when it OPENED. `release` is a Verilog keyword, hence the port name `sync_release`.

## Results

**2026-11-10, `results/20261110_185154`: ALL EXPECTATIONS MET, 50 PASS / 0 FAIL** (`bash scripts/run_gate4.sh`, ~1.5 h).

| check | result |
|---|---|
| gate unit vs the spec model, full schedule (27,000 frames: every mask, every fcap edge value 0..511, mid-packet mask changes, 195 releases, 99 order errors incl. short frames and errors with nothing stored, 6 soft resets, 1 hard reset, changes on the ch3 and ch0 clocks, lo / ant changing without a release) | bit-exact at 12 rhythm / back-pressure runs (1..8 clocks per record, bursts, random, 4 output-stall patterns, full rate 1 record / clock); input log and output identical across them, 12 different clock counts; flags 02 (order errors only) |
| header-queue overload (fcap 1, 4 channels, full rate) | backlog_hold raised, 1,203 whole packets discarded + flag [3], every delivered packet = a model packet, never a fragment |
| payload-buffer overload (fcap 349, 4 channels, full rate, output stalled half the time, errors on) | buffer full (1,020 words), whole packets discarded, never a fragment |
| hard reset with the output busy | exactly one packet cut at the reset, all others = model packets in order |
| gate negative controls (10) | exp_ch wrap 16, fcap clamp 22, W2 order, lo taken at commit, mask not frozen, F max 348, buffer-full check off, soft reset rewinds onto committed data, lo latched every clock, 2-stage mask delay: all caught |
| DET16: v6 detector at M = 16 vs the unmodified v5 detector, v5 stimuli H / L / Q | 0 mismatching clocks in 6.4 M clocks (mask, occupancy, mask_update); v5 checker PASS on the v6 output; mutant caught (65,848 clocks differ) |
| DET4 (M = 4): H4 / L4 / Q4 / P4 / I4 | all PASS: each channel opens alone, leakage (-31 dBc) and image (-20 dB) guards, mirror pairs (1/3; 0 and 2 self), DMR-like bursts held, threshold changes, releases within 1 tick of the model; 3 mutants caught |
| whole core, detector live, ramped tones, 5 rhythms | packets == model word by word (297-321 packets); mask exactly the tone channels in every window, 0 between; up_stall 0, frame_err 0, flags 00 |
| whole core, hard on / off steps | tone channel open from +600 samples, exact after one hang; the step opens the neighbours for one hang (finding 5) |
| whole core, forced mask keyed to the frame index | output identical at all 5 rhythms (34,781 words, 399 packets) = model: tlast is rhythm-invariant |
| core negative controls | mask input tied to 1111, exp_ch wrap 16: caught |
| OOC v6_chan_top GATING = 1, 214.286 MHz, every port timed | WNS +0.149 ns, WHS +0.051 ns; 4,215 LUT, 7,255 FF, 39 BRAM (block 3 + 1 RAMB36 for the gate, no Synth 8-6849), 75 DSP (+6 detector) |

Block 3 regression (GATING = 0): `v6/rtl/core/scripts/run_core.sh` re-run on the changed `v6_chan_top`: `v6/rtl/core/results/20261110_193720` ALL EXPECTATIONS MET 34/0, OOC WNS +0.233 ns, 2,103 LUT, 38 BRAM, 69 DSP.

## Findings and obligations (fresh-context review, recorded)

1. **Header-queue headroom at M = 4.** With fcap 1 and one channel open there is a packet every 4 records; after
   `backlog_hold` rises (40 entries) only 22 entries = 88 records of residue are left before a whole-packet discard
   (v5: ~352 records). The unit overload case shows the behaviour (whole packets discarded, flag [3], never a stall).
   fcap 1 at high rates is not usable on the link anyway (one 84-byte packet per 4 records). Host rule: keep fcap large
   (default 349); a floor is HemP's call.
2. **`gate_hold` needs a consumer** (block 6 / 7): without an input hold, sustained output back-pressure ends in
   discards. **hard_reset** drops the gate's reader mid-packet: the FIFO / framer after the core must be cleared by the
   same reset. **frame_err** is not in `gate_flags`: the wrapper must report it. Written into the `v6_chan_top` header.
3. **Rhythm invariance** holds for a given per-frame mask sequence. With the detector live, the frame on which a
   channel opens or closes depends on clock time (evaluation passes start on frame_done when idle; debounce counts
   evaluations; hang / window count ticks), as in v5. The gate is tested with masks keyed to the frame index, and the
   whole core with a simulation `force` of the gate's mask input (no RTL hook).
4. **Onset / halt loss with fcap 349.** A packet's channel set is frozen when it opens: a channel that opens during a
   k = 1 packet waits up to 348 frames (696 input samples at M = 4; v5 at fcap 22: 22 frames = 176 samples), and the
   open packet is lost at a halt (soft reset). This bears on the CONSTRAINTS row "onset loss <= integration time + 1
   packet": with fcap 349 one packet is long. HemP decides fcap (plan default 349).
5. **A hard switch-on opens neighbouring channels for one hang (v5 does the same, worse).** Measured in the whole core
   (shortened timing, hang 4 ticks): a tone switched on in one step opens its spectral neighbours as well (ch1 step ->
   mask 0111, then 0010 after one hang, about 1,200 samples); with a 400-sample raised-cosine ramp only the tone's own
   channel ever opens. The unmodified v5 1:16 core on the same kind of stimulus (`tb/tb_v5_onset.v`): a step in ch4 opens
   ch1..ch7 (mask 00fe), which close one by one to 0010 after about 3,200 samples; a step in ch9 opens ch8..ch12 and ch4.
   Cause: a step splatters into every channel for about one filter length, and the turn-on guard compares with Emax of
   the same evaluation pass, which is still small while the main channel's integrator rises. On hardware (hang 350 ms)
   a hard key-up costs the neighbours one hang of bandwidth. Not changed (v5 algorithm); a fix would be an onset rule
   in the detector -- HemP's call.
6. **Detector absolute terms.** FLOOR_MIN and the BFP quantisation term are absolute power; the FFT noise gain is M,
   so an idle bin sits 6 dB lower at M = 4 for the same input noise (matters only near 1 LSB rms input noise).
7. Minor, written into the headers: M must be a power of two (CW / OW derived); a release on the hard-reset clock is
   lost; the order check uses tuser[1:0] only; `frame_count` wraps after 86 s at 100 MS/s.

## Reviews (fresh context, single model; cross-model skipped -- HemP's standing preference)

**Cycle 1 (RTL):** 1 blocker -- the block 3 regression no longer built (GATING defaulted to 1, block 3's testbench /
project had no detector or gate files) -> block 3's testbench passes `GATING(0)`, its project sets the generic
`GATING=0`, and its gate is re-run. Should-fix: header-queue headroom at M = 4 (finding 1), the `gate_hold` /
hard-reset / `frame_err` obligations (finding 2, now in the `v6_chan_top` header), rhythm invariance only for a given
mask sequence (finding 3), fcap 349 onset / halt loss (finding 4), the detector's absolute terms (finding 6, header
text corrected). Minor: parameter guards (comment), reset width of `ek`, release-edge cases, tuser[3:2], frame_count
wrap (all written into the headers).

**Cycle 2 (evidence):** 2 blockers, both fixed:
1. The whole-core lockstep took its mask from the gate's own `mask_r`, so a broken detector-to-gate link could pass.
   Now the testbench logs the detector's output port, one clock earlier. A new negative control ties the gate's mask
   input to 1111 and must fail.
2. The payload-buffer-full discard path, the one that could make a fragment, was never reached. New run `u_ovl2`
   (fcap 349, 4 channels, 1 record/clk, output stalled 1500 of 3000 clocks, order errors on) fills the buffer to
   1,020 words. A new negative control (`fits_r` forced 1) must fail.

Should-fix items, all fixed:
- **The plusargs did not take effect.** It happened in the first gate run (declaration initialisers raced the
  initial block): every rhythm run used the defaults, and the rhythm and overload checks tested nothing. The
  testbenches now print a CONFIG line, the gate checks every plusarg against it, and the runs must take different
  clock counts. FMASK runs must show the force reaching the gate.
- **Hard reset only on a drained gate.** New run `u_hr` resets with the output busy and must cut exactly one packet.
- **When the gate samples was never pinned.** Schedule section E changes the mask / fcap / release on the ch3 offer
  and on the ch0 offer. lo_in / ant_in also change without a release pulse. Two new negative controls: a 2-stage mask
  delay, and lo latched every clock.
- **No full-rate coverage.** The whole schedule now runs at 1 record/clk, with sections B and C steady.
- **Missing order-error cases.** Added a short frame (ch0 early) and an error in an open packet that holds no word.
- **L4/Q4 let ch2 open anywhere.** Fixed.
- **Mirror map for ch0 and ch2 untested.** New scenario I4 and a new negative control (mirror map k xor 2).

Minor, fixed: mutant runs must finish (SUMMARY, no timeout); stimuli regenerated every run, with md5 recorded; OOC
fails on a missing `check_timing.rpt` and on unconstrained pins. A soft reset that rewinds onto committed data is a
new negative control.

Accepted:
- `s_ready` is constant 1 by design, so "s_ready stays 1" is a tautology. The real evidence is `up_stall` 0 and the
  model match.
- Occupancy and `seq` / `mask_open` read-backs are not checked at M = 4 (`frame_count` is).
- Two commits on consecutive clocks are not forced (same logic as v5).
- Core-level soft / hard reset of the whole core is not exercised here. Block 3 tested the core's soft reset, and
  block 6 owns reset sequencing.

Stopped after cycle 2 (bounded).
