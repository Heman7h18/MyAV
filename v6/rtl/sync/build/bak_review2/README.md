# v6 block 6 -- sync release: per-lane sync gate + group controller

One lane: Ettus DDC (/N) -> **time gate** -> v6_resampler (x r) -> **hold FIFO** (2048) -> **128-zero flush** ->
v6_chan_top (1:4 core, detector + packet gate). One controller for the NL = 4 lanes releases a group on ONE ce_clk
edge. Design and contract: `DESIGN.md` (revision 4; reviewed 3 times before any RTL). `v6_sync_group` is the
verified reference wiring: block 7 puts one `v6_lane` in each noc_block, block 8 the controller at the top level.

| file | what |
|---|---|
| `src/v6_sync_lane.v` | per lane: input FIFO, time gate (decided at start of packet), resampler input hold (arm / tap load), hold FIFO, IDLE / ARMED / RUN, release -> settle -> 128 zeros -> FIFO, core reset + settle guard, proof readbacks |
| `src/v6_sync_ctrl.v` | group release: G_i = gmask_i or self, registered all / any / fill, K window (5..10), timeout from the first ready of ANY group lane, fill-half release, mask_err / member_missing, the 64-bit counter |
| `src/v6_lane.v` | v6_sync_lane + v6_resampler + v6_chan_top (detector: skips the 64 flush frames, warm-up 256 frames after them) |
| `src/v6_sync_group.v` | NL x v6_lane + v6_sync_ctrl, wired once (bench + OOC; the reference for block 8's top-level wiring) |
| `tb/tb_sync.v` | v6_sync_group with 4 real lanes (real resampler + real core), a script-driven packet source per lane (CHDR has_time / eob / vita_time), back-pressure, clock-exact event injection |
| `model/gen_sync.py` | scenario generator + checker: the time-gate decisions, resampler model and flush derived from the queued packets (not from the RTL) |
| `scripts/run_sync.sh` | the gate; `scripts/run_ooc.tcl` + `constr/v6_sync_ooc.xdc` the OOC run (X310 build strategy) |

## Results -- gate `results/STAMP`: RESULT

RESULTS_TABLE

## Findings (for HemP)

1. **DF lanes can split their packet framing (GATING 1) when their input cadence differs** -- not a block 6 defect.
   Two DF lanes fed bit-identical core input at different cadences (1 vs 3 clocks per sample) send different packets:
   one opened only the tone's channel, the others also its neighbours (gate run: df4 at cadence 1,2,3,4 -> packet
   words 1404 / 1404 / 703 / 1404). Cause: the detector's decisions are clock-timed (tick = 2^18 ce_clk), block 4
   findings 3 and 5. Equal cadence -> identical packets (gate); at GATING 0 the core output is identical at every
   cadence. On hardware DF lanes share the DDC rate, so only small jitter applies, but a split near a tick boundary
   remains possible -- and with no frame counter in the packet the host cannot re-match the lanes frame by frame.
   Options: (a) a frame counter back in the packet (one word, gate + host parser); (b) frame-counted detector
   timing (changes the v5 algorithm); (c) one open / close decision for the whole DF group. **HemP decides.**
2. **Block 10 timing warning.** The 4-lane group meets 214.286 MHz OOC only with the X310 build's strategy
   (`build_x300.tcl:16-28`): WNS OOCWNS ns. With Vivado's default directives the same netlist fails at -1.45 ns,
   1,090 register-to-register paths, pure routing (worst: v6_pfb_2x `tvalid_d[2]` -> `rd_addr_d` CE, fanout 164,
   0 logic levels, 5.26 ns of route): the 4 lanes' BRAM / DSP columns spread over the device. The full image adds
   4 DDCs and the rest of the X310; block 10 must keep the X310 strategy and watch the PFB enable nets (a
   max_fanout or a register copy in v6_pfb_2x is the fix if they fail there).
3. **Restart flush, corrected (DESIGN.md):** the core reset does not clear the PFB sample memory; the 128 zeros
   drain the old content into the core's first 64 frames (measured at GATING 0: words 0-255 of a new run differ
   between lanes with different old streams, identical from word 256). The output is old-sample-free from the first
   frame whose window holds a new sample. The detector's integrator now skips those 64 frames (`SKIP_FRAMES` 64,
   v6_lane; before the review it seeded P from frame 0 = old content, ~4.8 % of P at the end of warm-up, -13 dB of
   the old power, and lanes with different old streams never converged bit-exactly). Proven: the detector state
   (P and both floor minima) is identical across DF lanes after a restart with different old streams.
4. Host obligation **H5** (new): write K and TMO only while no lane is ARMED (equality compares; a lowered TMO below
   a running count never fires; recovery = halt). H1-H4 unchanged (DESIGN.md section 6).

## Defensive-only (no observable effect, kept)

- The 3-clock resampler input hold after an arm (the clear acts within it; the arm + 2 v_hold check never fired).
- The input-FIFO flush on in_sof_clr while IDLE (IDLE discards every beat anyway; the start-of-packet reset IS
  observable and tested, `sclr2` + mutant nosofclr).
- The delayed in_reset terms (core_rst_d, wr_soft_d, ce_rst_d) behind the 1024-clock settle.
- Packets after an EOB (`ended`) are discarded without a count; `eob_seen` reports the case.

## How it got here

Design: 3 fresh-context review cycles before any RTL (DESIGN.md section 6). RTL bring-up: every failure of the first
batches was in my test, not the RTL (details in the review record below). Gate run 1 (`results/20261111_094548`):
2 PASS / 7 FAIL, all test-side or methodology except one real RTL improvement (the controller's 20-bit TMO subtract
in the release path, now registered) -- see below.

REVIEW_RECORD
