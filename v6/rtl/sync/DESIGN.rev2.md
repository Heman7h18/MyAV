# v6 block 6 -- sync release: per-lane sync gate + group controller (design, revision 2, before any RTL)

Lane: wrapper input (CHDR payload + header per beat) -> **time gate** -> v6_resampler -> **hold FIFO** -> v6_chan_top
(1:4 core, GATING = 1). The time gate, the hold FIFO and the lane state machine are **v6_sync_lane** (one per lane);
**v6_sync_ctrl** (one) owns the group release, the timeout and the 64-bit counter. Plan: BUILD_PLAN.md A rows "sync",
"sync timeout", "hold FIFO", "restart flush", "groups", "proof readback", D row 6, and the obligations of blocks 2-5.
Everything on ce_clk (214.286 MHz). Revision 1 (`DESIGN.rev1.md`) was reviewed before any RTL (fresh context, single
model; cross-model skipped -- HemP's standing preference): 3 blockers + 10 should-fix, record in section 6.

## 1. Inputs a lane sees

From the wrapper (block 7 obligation W1), per input beat: `in_data[31:0]`, `in_valid` / `in_ready`, `in_last` (CHDR
packet end), and, held for the whole packet (`axi_wrapper.v:21,53`: m_axis_data_tuser = {CHDR header, vita_time}):
`in_has_time` (header bit 125), `in_eob` (bit 124), `in_time[63:0]` (the packet's vita_time = radio_clk tick of its
first sample). The first beat of a packet is the beat after `in_last` (or the first beat after ce_rst).
Source check (Ettus UHD-3.15 tree): the radio's header is {.., has_time = use_timestamps, eob, .., start_time} with
start_time = the tick of the packet's first sample (`rx_control_gen3.v:139,204`); the DDC copies the first input
packet's vita_time to its first output packet and advances it per output sample, back to VT_INIT at the end of a burst
(`axi_rate_change.v:388-412`). So after a timed start at T the first DDC packet carries exactly T, and every packet left
over from before the stop carries a time below it. Host obligation H1: radio timestamps on (use_timestamps = 1) for
every lane; otherwise `notime_pkts` counts and the lane never becomes ready.

Host registers (block 7 maps them; latched by the lane at `arm`): `t_start[63:0]` (the tick T of the coherent timed
start), `gmask[3:0]` (group), `load` (1 = a tap load follows this arm). Global (controller): `K` (5..10, reset 8,
values outside clamp to the range), `TMO` (20 bit, reset 65,536 clocks = 306 us, 0 -> 1). Pulses: `arm_i`, `halt_i`,
`taps_done_i`.

## 2. What a lane does

States IDLE -> ARMED -> RUN. **halt** has priority over arm on the same clock; halt -> IDLE from any state. **arm** in
any state (also ARMED / RUN) restarts the lane (a re-arm = a fresh start). A core reset from the wrapper (soft or
ce_rst) while ARMED / RUN -> IDLE + sticky `rst_seen` (the run is broken; the host re-arms).

- **IDLE**: every input beat is accepted and discarded (upstream drains); the core gets nothing; the hold FIFO is empty.
- **arm** (1 clock): latches t_start / gmask / load; clears the proof latches and the hold FIFO; issues ONE pulse to
  the core's `sync_reset` (so every start has a fresh core: PFB tail #6, input_buffer phase, open packet, detector
  warm-up -- revision 1 assumed the host did this, finding 6) and ONE `clear` to the resampler (block 5: delay line,
  phase, FIFOs; taps writable until its first input sample). The resampler's `rst` is ce_rst only (its rst sets the
  step to 0; a soft reset must never reach it). State ARMED.
- **time gate** (in front of the resampler; this replaces "upstream must be drained", finding 1): in ARMED, a packet
  whose `in_has_time` is 0 or whose `in_time` < t_start is discarded whole (counted: `stale_pkts`, `notime_pkts`); the
  first packet with has_time and time >= t_start opens the gate, and from then on every beat passes in order (the
  stream after a timed start is contiguous; later packets are not tested). Its time is latched as `vita_first`, and its
  first sample is x[0] of the resampler (offset 0). Stale packets still in the DDC / crossbar / wrapper FIFO when the
  arm lands (ms-scale at low rates) can therefore never enter the resampler or start the timeout. A timed start is
  required: with has_time 0 the lane never becomes ready and `notime_pkts` says why.
- **resampler input hold (block 5 obligation O1)**: if the arm had load = 1, a packet that passes the time test while
  `taps_done` has not yet come is held (in_ready 0, back-pressure) and `early_data` is set (host order error: T must
  lie after the load; ~77 ms per load). Packets that fail the time test are still discarded during the load (no
  back-pressure from stale data). load = 0: no hold. The hold also covers the clock on which the resampler's
  registered clear acts.
- **clear window (finding 8)**: from the arm until the resampler's clear has acted (the arm clock + 2), resampler output
  is taken and discarded (an old-stream word can never reach the hold FIFO).
- **ARMED**: resampler output -> hold FIFO (2048 x 32, 2 RAMB36). `ready` = ARMED AND the FIFO is not empty AND the core
  is settled. `t_first` = counter when the first sample is written. `fill_half` = ARMED AND FIFO >= 1024 (finding 11:
  revision 1 used 3/4 = 1536). Nothing goes to the core.
- **release** (a pulse from the controller; ignored unless ARMED): `t_rel` latched, `late` = not ready at that edge.
  The lane STARTS on the first clock that is both at or after its release and settled (a late lane in settle waits;
  finding 12): `sync_release` to the core on that clock (block 4: latches LO / antenna for packets opened after it),
  then **128 zero samples** (PFB history 32 taps x 4 phases), then the hold FIFO in order. State RUN.
- **RUN**: core input = FIFO head; held while `gate_hold` (block 4 obligation) or while the core is not settled. The FIFO
  absorbs; when full, the resampler is back-pressured, then the time gate, then the DDC (never a silent loss inside
  the lane; upstream the Ettus radio stops on overflow -- visible to the host). Limit (finding 11): at 100 MS/s input
  (0.467 / clk) the core drains at most 0.5 / clk: a backlog of B samples clears in B / 0.033 clocks (1,024 in ~31,000
  clk = 145 us); sustained gate_hold (output back-pressure) at that rate ends in a radio overflow.

**Core settled / never send in reset** (blocks 2 / 3 obligations, finding 9): `in_reset` = the core's `sync_reset`
input (raw, incl. the lane's own pulse) OR `hard_reset` (raw) OR a 1-clock-delayed copy of each; `settled` = 1024
clocks with `in_reset` low (power-up: not settled; the counter starts at 0). The core's s_axis_tvalid AND the lane's
take are both gated by `settled & ~in_reset` on the same clock (the same rule as v5 `chan_top_2x_gated.v:99`), so a
sample can never be offered on the first reset clock. The lane gates valid and ready together (a withdrawn valid on a
reset / hold edge is the accepted v5 practice inside the block; the core never sees a half transfer).

## 3. The controller (v6_sync_ctrl)

- Group of lane i = its latched gmask g_i (i must be in g_i, else `mask_err_i`). Only ARMED lanes take part.
  `mask_err_i` also when an ARMED lane j in g_i has g_j != g_i (asymmetric / inconsistent masks; finding 4).
  `member_missing_i` when a lane in g_i is not ARMED at the release (its arm was lost or it is still RUNning from an old
  group -- a stale mask on a RUN lane is ignored, so DF -> MON needs nothing in the FPGA: each MON hop arms ONE lane
  with g = itself; findings 2, 3).
- `all_i` = for every j in g_i: ARMED_j and ready_j (registered). `trig_i` = `all_i` stayed high for K consecutive
  clocks (a halt / arm of a member inside the window resets it), OR the timeout of g_i expired.
- **Timeout (HemP 2026-11-07): starts on the first ready of ANY ARMED lane of g_i** (OR of ready_j, j in g_i; ready
  already requires ARMED), never at arm, never tied to one lane; with the time gate a ready cannot occur before T. Runs
  TMO clocks, or ends at once when any ARMED lane of g_i reports fill_half. One counter per lane, cleared when the OR
  falls or the lane leaves ARMED.
- **One edge, one shot (finding 5)**: lane i is released on the first clock where trig_j is high for some ARMED j with
  i in g_j. With consistent masks every member computes the same trig on the same clock; whichever trigger fires first
  releases every ARMED member at once; RUN lanes ignore later triggers, so a second pulse cannot happen. With
  inconsistent masks the lanes still release (never a deadlock) and mask_err tells the host.
- MON: g_i = 1 << i (several MON lanes armed together release independently). DF / COH: all active lanes, the same
  mask (0101 on the 2942, 1111 on the 2945). K and TMO are global (finding 5: per-lane values would break one edge).
- Counter: one 64-bit free-running ce_clk counter, registered once, the same register feeds every lane's latches.

## 4. Proof readback (per lane; block 7 maps the registers)

`t_first`, `t_rel`, `t_go` (64-bit counter values at first FIFO write, at release, at the lane's start),
`vita_first` + `vita_ok` (has_time of the packet that opened the gate = x[0]'s packet, offset 0; finding 10), state,
FIFO max level since arm, `stale_pkts`, `notime_pkts` (16-bit saturating), sticky: `late`, `early_data`,
`mask_err`, `member_missing`, `rst_seen`, `fifo_full_seen` (back-pressure reached the resampler). In a DF start every
lane must show the same `vita_first` (= t_start) and `t_rel`, late 0.

## 5. Gate (planned)

Lanes are tested with the real resampler and v6_chan_top behind them (4 lanes + controller), plus a lane-only bench.
- One-edge release of a DF group (2 and 4 lanes), arms written 2,000 clocks apart; t_rel identical; vita_first ==
  t_start on every lane; x[0] = the first sample of the timed packet (bit-exact core output vs a model of the lane).
- **Stale packets after the arm** (finding 1): packets with time < T and has_time 0 arrive after the arm, before and
  between the arms, and (with load) during the load: discarded, counted, no ready, no timeout, output unchanged.
- Timeout: each of the 4 lanes as the first-ready lane in turn (the others never ready / ready late): release at
  first-ready + TMO, late on the others; fill_half release; **arm + 200 ms idle (42.9 M clocks) -> no release, no
  late**; negative controls: timeout started at arm FAILS, timeout tied to lane 0 FAILS.
- Re-arm one lane while its group partner is in RUN with a stale DF mask (MON hop): the RUN lane's output is
  bit-identical to an undisturbed run (no flush inserted, no gap); the hop lane releases alone.
- Two MON lanes armed together; a DF pair + a MON lane at once; mask_err (asymmetric, missing self); member_missing.
- K window: a halt of a member inside the K clocks cancels the release; timeout expiring inside the K window gives ONE
  release (pulse counter).
- **Restart cadence independence**: the same new input after a restart gives bit-identical output at 5 input cadences
  and with DIFFERENT old content before the restart (random vs zeros vs a strong tone), observed at two points: the
  GATING = 0 core output (every frame after the start) and the GATING = 1 gate output (packets, masks). Negative
  controls: no flush FAILS the GATING = 0 comparison; no lane soft reset at arm FAILS (old tail / phase carried over).
- Never send in reset: a sample offered on the first clock of a soft and of a hard reset (mid-RUN and at arm); settle 0
  FAILS; a wrapper soft reset in RUN -> IDLE + rst_seen.
- load = 1: a timed packet offered during the load is held (early_data) and the 8,224 writes all land (tw_cnt 8224,
  tw_sum, tw_err 0); no-hold mutant -> tw_err; load = 0 path; taps_done before / without a load is harmless.
- gate_hold respected (nothing lost, order kept); halt mid-stream (the core input stops at a sample boundary);
  fifo_full back-pressure with the source counting refusals, no loss.
- Proof latches == the testbench's own clock count; counters saturate.
- OOC of 4 lanes + controller at 214.286 MHz, every port timed. BRAM: +8 RAMB36 for the 4 hold FIFOs (block 10 budget).

## 6. Review record (revision 1 -> 2)

| # | finding | change |
|---|---|---|
| 1 B | stale upstream packets enter ARMED (no epoch in v6), start the timeout, become x[0] | time gate before the resampler: drop has_time 0 / time < T, x[0] = first timed packet, vita_first exact |
| 2 B | ready / fill not limited to ARMED; a RUN partner starts a timeout at arm and gets a second flush | ready, fill, AND, OR over ARMED lanes only; release ignored outside ARMED |
| 3 B | "DF -> MON nothing in the FPGA" vs stale masks | masks latched per arm; MON hop arms one lane with g = itself; stale masks on RUN lanes ignored |
| 4 | mask_err ambiguous; blocks every release (FIFO fills) | rule over ARMED lanes; inconsistent masks still release, flagged; member_missing |
| 5 | second release pulse (late arm, timeout inside K) | one shot: first trigger releases every ARMED member; K window = consecutive clocks, cancelled by halt / arm; K / TMO global |
| 6 | soft reset between halt and arm assumed | the arm itself pulses the core's sync_reset; wrapper reset in ARMED / RUN -> IDLE + rst_seen |
| 7 | flush test vacuous behind the detector warm-up | two observation points, varied old content, negative controls stated |
| 8 | rs_clear timing | clear window: resampler output discarded until the clear has acted |
| 9 | which reset net gates valid | raw + delayed sync_reset / hard_reset, as v5 |
| 10 | vita_first = "first packet after arm" | = the timed packet that opened the gate (x[0], offset 0), with has_time |
| 11 | 3/4 fill leaves 512 headroom at 100 MS/s | fill at 1/2 (1024); drain-margin limit recorded |
| 12 | release lost in reset / settle | the lane starts (and pulses sync_release) only when settled |
| 13 | missing tests | added (section 5) |
| 14 | minor (TMO width / clamp, K default, power-up settle, priorities, counter latency, AXI note, resampler rst, BRAM) | all stated |

Detector coupling (finding 7, recorded): after every start the detector warms up for 256 frames (v5 behaviour,
`v6_chan_activity_det.v:50`): no channel opens for 256 frames = 512 input samples (5 us at 100 MS/s, 5 ms at 100 kS/s).
The 128-zero flush (64 frames at M = 4) sits inside that window; the flush is still needed because the detector learns
its floor from those frames (old content would change its state).
