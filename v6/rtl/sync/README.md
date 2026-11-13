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

## Results -- gate `results/20261113_095533`: ALL EXPECTATIONS MET, 13 PASS / 0 FAIL

Re-run after the arm-skew fix (`DET_START_AT_RELEASE` 1, below). md5 v6_sync_lane.v 2dd82ba4, v6_sync_ctrl.v ed4bd501,
v6_lane.v f56d773e, v6_sync_group.v 7d5102c7, tb_sync.v cf33fd0a, gen_sync.py 1849c9d3, tb_dfx.v 6ebf228a, gen_dfx.py
7bf332cf; with v6_resampler ccba1ce4, v6_chan_top d650cc46, v6_chan_activity_det 0f145eea, v6_chan_pkt_gate 76c02dbe,
v6_pfb_2x ba6abc28. Every run: 4 real lanes (real resampler, real 1:4 core) in `v6_sync_group`. Previous gate
`results/20261111_150935` (11/0, before the fix and without the arm-skew step).

| check | result |
|---|---|
| scenarios, GATING 1 | 37 scenarios, 1,117 checks: core input == 128 zeros + the resampler model of exactly the samples the time gate must pass (exact, or prefix after a break), vita_first, stale / untimed counts (saturating), guards on every clock (no core input in reset, in the 1,024-clock settle, during the PFB tap config; no resampler input in the arm hold; X in the detector state or a core beat), release clocks (K edge = last first-ready + K; timeout = first ready + TMO; fill = fill rise + 2), t_go, gate_open, lvl_max vs the bench's own max, flags incl. the gate's discard / order flags, core reset count, tap load, identical packets + detector state across DF lanes, packet headers |
| scenarios, GATING 0 | 33 scenarios, 987 checks (the packet-gate-only scenarios run at GATING 1) |
| cadence | DF of 4 lanes at 1,1,1,1 / 1,2,3,4 / 2,2,2,2 / 4,1,3,2 / 3,3,3,3: GATING 0 output identical across all 5; GATING 1 identical inside equal-cadence runs (finding 1 for unequal ones) |
| restart | old streams of 5 lengths + one of zeros, different per lane, halted, drained, re-armed: identical new runs at GATING 0 (from the first frame with a new sample) and 1 (packets AND detector state); 5 cadences identical |
| N / r | DF pair at N 2 / 7 and r 0.70 / 0.90 / 1.0 |
| DF arm skew (`tb/tb_dfx.v`, `model/gen_dfx.py`) | 4 lanes, identical input, the arms written 0 / 777 / 2,000 clocks apart (the host writes them one after another): each run PASS, core output (69,508 words per lane) and detector state identical on all 4 lanes |
| negative controls | 41 mutants, each caught by a real check: noended noflush nosoft settle0 noldhold noquiet anystate nolate notimeerr tgt rdynoset nostale nosclr nosof nohflush fullfill gatearmed noarmrst armhalt nodrain noghold nohtchk nosofclr nosat noskip tmoarm tmolane0 relany kwin1 noclamp nomiss noasym nofill noself selfonly nokrecheck noarmclr relcomb missdec nopend tmoclamp1; plus a 1-clock in_sof_clr with a packet in flight (FAILS), no restart flush at GATING 0 (FAILS), the detector started at the arm (`DET_START_AT_RELEASE` 0) with arms 2,000 apart (FAILS: 68,807 / 68,807 / 69,508 / 69,859 words) |
| OOC 214.286 MHz, every port timed, X310 strategy | `v6_sync_group` (4 lanes + controller): WNS +0.065 ns, WHS +0.044 ns; 33,499 LUT, 56,172 FF, 228 BRAM tiles, 580 DSP (before the fix: +0.121 / +0.049 ns -- same netlist size, less margin; block 10 warning 2) |
| Vivado project | `scripts/create_project.tcl` -> `project/v6_sync.xpr` (v6_sync_group, OOC, X310 strategy; sim_1 = the DF pair, `scripts/wave_sync.tcl`) |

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
   **Fixed in block 6 (2026-11-12/13): the same split from ARM timing.** At equal cadence the lanes still split when
   their arms arrived at different clocks: the arm soft-resets the core, so each lane's detector tick counter started
   at its own arm. `v6_chan_top` parameter `DET_START_AT_RELEASE` (default 0 = blocks 3 / 4 / v5; `v6_lane` sets 1)
   also restarts the detector and its tick counter on the release pulse (`v6_chan_top.v:419-424`), which every DF lane
   gets on one ce_clk edge. Proven by the arm-skew step (arms 0 / 777 / 2,000 clocks apart -> identical) and its
   negative control (parameter 0 -> different packets). The cadence split above stays open.
2. **Block 10 timing warning.** The 4-lane group meets 214.286 MHz OOC only with the X310 build's strategy
   (`build_x300.tcl:16-28`): WNS +0.121 ns (with the registered release). With Vivado's default directives the same netlist fails at -1.45 ns,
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

Design: 3 fresh-context review cycles before any RTL (DESIGN.md section 6; cross-model skipped -- HemP's standing
preference). RTL bring-up: every failure of the first batches was in my test, not the RTL (wrong release formula
without the settle wait, timeouts longer than the fill time, identical-output checks on pure noise, serial tap loads,
an unreachable halt point, one wrong expectation each for asymmetric masks and a release before a soft reset).

Gate run 1 (`results/20261111_094548`): 2 PASS / 7 FAIL. Test-side: the kcancel checker counted a halted lane's
release time; "5 distinct run lengths" was wrong (the slowest lane sets the end: replaced by a per-lane lvl_max
proof); three mutants not caught (relhalt is EQUIVALENT -- `rel_a` is only used after `halt_a` already won, the term
is redundant, removed from the list; anystate needs an arm on the clock right after an accepted arm; selfonly needs
a fill release). Real: the restart output differs across lanes in the 64 flush frames (finding 3); the OOC of the
controller alone failed at -4.41 ns -- mostly a port-budget artefact, but the 20-bit TMO subtract sat in the release
path: registered; `v6_sync_group` added so the release loop is timed register to register.

Review cycle 1 on the RTL + gate (fresh context): no blocker; 5 should-fix + 13 minor, acted on:

| # | finding | done |
|---|---|---|
| S1 | K window: a member halted on the clock before the release was still counted (all_r registered) | K trigger also needs every member ARMED on the decision clock; scenarios khalt / khalt2; mutant nokrecheck |
| S2 | gate_hold obligation never verified | gate discard / order flags checked in every scenario; mutant noghold (bp) |
| S3 | drain half of the arm's quiet rule untested | scenario qdrain (output held, halt, arm refused); mutant nodrain |
| S4 | two contract negative controls missing | mutants gatearmed, noarmrst |
| S5 | the detector integrated the flush-drain frames (old content in P) | SKIP_FRAMES 64 + warm-up 256 after them; detector state equal across DF lanes after restarts; mutant noskip |
| M1 | first ARMED clock used the old mask | all / any / fill restart at the arm; scenario armfill; mutant noarmclr |
| M2 | equality compares vs a TMO lowered while counting | host obligation H5 |
| M3, M4 | ce_rst clears all readbacks; t_go = release + 1 | contract text corrected |
| M5 | t_go, gate_open, lvl_max unchecked | checked (lvl_max moved to its own always block: exact max since the arm) |
| M6 | arm lost to a halt; untimed packet while open; counter saturation; zero old content; 5 restart cadences; N 2; other r | scenarios / runs added (arms, eob lane 1, sat, --old zero, rsc x5, var) |
| M7 | in_sof_clr sof reset unobservable | scenario sclr2 + mutant nosofclr (the FIFO flush in IDLE stays defensive) |
| M8 | 'none' core input check could not fail | run 0, no beats, fed 0 |
| M9 | post-EOB packets uncounted | documented (eob_seen) |
| M10, M11, M12 | warning grep, queue guard, shared loop variables, rev references | fixed |
| M13 | no OOC evidence | v6_sync_group OOC with the X310 strategy |

Block 7's design review then found (its S1) that a 1-clock in_sof_clr precedes the deframer's FIFO reset: scenario
sclr3 (held 64 clocks) PASS, sclr3p (bare pulse) FAILS as a negative control; and (its S8) that the release loop
crosses three modules in the image: the controller's release is now a register (revision 5: decision on clock d,
release edge d + 1, triggers at K - 2 / TMO - 2, TMO clamped >= 2); scenarios tmoclamp, masym; mutants relcomb,
missdec, nopend, tmoclamp1.

One unexplained event (gate run 4, `results/20261111_123057`): one restart simulation (rs1/s2) ended with lane 2's
detector state X and no packets; seven reruns of the same snapshot and inputs PASS, no other log of any run has an
X, and a second simulation of that run was interrupted by the simulator ("engine not responding"). Treated as a
simulator fault, not proven: the bench now guards every clock (X in the detector state, in a core input or output
beat -> FAIL with the first clock). Soak (`build/soak`, after the gate): the same case 12 times on the gate's
snapshot, 4 at a time: 12 / 12 PASS, X count 0 on every lane.
