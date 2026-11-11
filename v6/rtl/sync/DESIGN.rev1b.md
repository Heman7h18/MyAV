# v6 block 6 -- sync release: per-lane sync gate + group controller (design, revision 1, before any RTL)

Lane: DDC (/N) -> v6_resampler -> **v6_sync_lane** -> v6_chan_top (1:4 core, GATING = 1). One **v6_sync_ctrl** for
the 4 lanes. Plan: BUILD_PLAN.md A rows "sync", "sync timeout", "hold FIFO", "restart flush", "groups", "proof
readback", and D row 6 (obligations from blocks 2-5 included). Everything on ce_clk (214.286 MHz).

## 1. What a lane does

States: IDLE -> (arm) ARMED -> (release) RUN; `halt` -> IDLE from any state.

- **IDLE**: input from the resampler is accepted and discarded (upstream drains); nothing goes to the core.
- **arm** (1-clock pulse from the controller, the host's arm command, with a 1-bit `load` flag): hold FIFO emptied,
  proof latches cleared, one `rs_clear` pulse to the lane's resampler (block 5: its delay line / phase / FIFOs
  restart, taps become writable until its first input sample). State ARMED.
- **resampler input hold (block 5 obligation O1)**: `rs_hold` = 1 from the arm until the host's `taps_done` pulse when
  the arm had `load` = 1 (r changed: 8,224 tap writes must all land before the resampler takes its first sample); with
  `load` = 0 it is 0 at once. `rs_hold` rises on the arm clock itself, so it already covers the clock on which the
  resampler's (registered) clear acts: a sample handed over on that clock would be x[0] and end the load window. While `rs_hold` is 1 the lane wrapper gives the resampler s_valid = 0 and the DDC sees
  s_ready = 0 (back-pressure, nothing lost or reordered). In IDLE there is no hold (the resampler runs, its output is
  discarded, upstream drains). The radio must not stream while a lane is held: the host order is the v5 coherent
  restart (stop all radios -> arm + load -> taps_done -> timed start at one tick); a radio streaming into a held
  lane would overflow (the Ettus radio core stops on overflow -- recovered by the host's restart, never silent).
- **ARMED**: resampler output is written into the hold FIFO (2048 x 32, 2 RAMB36). `ready` = the FIFO holds at least
  one sample AND the core is settled (below). `t_first` = the 64-bit counter on the clock the first sample is written.
  `fill34` = the FIFO holds >= 1536 samples. Nothing goes to the core.
- **release** (1-clock pulse, the same edge for every lane of a group): `t_rel` latched; `late` = not ready at that
  edge; `sync_release` pulse to the core (block 4: latches LO / antenna for the packets that open after it).
  State RUN: the core input first gets **128 zero samples** (the PFB history = 32 taps x 4 phases: after them the
  output no longer depends on anything before the release -- block 2 review #4: reset does not clear the PFB RAMs),
  then the hold FIFO's samples in order, then the live stream through the FIFO.
- **RUN**: core input = FIFO head (valid / ready); the input is held (no sample to the core) while `gate_hold` from
  the core's packet gate is high (block 4 obligation) or while the core is not settled; the FIFO absorbs, and when it
  is full the resampler is back-pressured (never a silent loss inside the lane).
- **halt** (1-clock pulse): state IDLE; the FIFO is emptied; the core input stops at a sample boundary.

**Core settled** (blocks 2 / 3 obligations): the lane sees the core's reset level `core_rst` (the wrapper's soft /
hard reset). After it falls, the lane waits `SETTLE` = 1024 clocks before it may send (the core's reset_int lasts
~32 clocks after the reset; the PFB tap ROM load S_CONFIG ~512 clocks follows; input_buffer's s_axis_tready is not
gated by reset, so a sample on a reset clock could be acknowledged and dropped -- block 3 finding 4). While
`core_rst` is high or the settle count runs, core s_axis_tvalid = 0 (valid AND ready both gated: the two sides never
disagree on a transfer, as in v5 chan_top_2x_gated).

## 2. The controller (v6_sync_ctrl)

Per lane i: `arm_i`, `halt_i` (pulses from the host registers), group mask `g_i` (4 bits; lane i must be in g_i),
`K` (release delay, 5..10 clocks), `TMO` (timeout, clocks, default 65,536 = 306 us), a 64-bit free-running counter.

- Lane i's release condition: every lane j in g_i is ARMED and ready (registered AND). Then exactly K clocks later one
  release pulse to every lane of g_i. Lanes with the same mask compute the same signals from the same registers, so a
  group releases on one edge.
- **Timeout (HemP 2026-11-07): it starts on the first ready of ANY lane of g_i** (OR over the group's ready bits),
  never at arm and never tied to one lane. It runs TMO clocks, or ends early when any group lane reports fill34;
  then the group is released anyway and every lane not ready gets `late`. If all lanes become ready first, the normal
  release (K clocks later) happens and the timeout is cleared. The timeout never runs before a ready (an arm followed
  by silence releases nothing and flags nothing).
- MON: each lane is its own group (g_i = 1 << i): several MON lanes can be armed together without waiting for each
  other. DF / COH: all active lanes share one mask (0101 on the 2942, 1111 on the 2945).
- `mask_err` (readback): a mask that does not contain its own lane, or lanes whose masks include each other but
  differ. A group with mask_err does not release (host error, visible).

## 3. Proof readback (per lane; block 7 maps the registers)

`t_first`, `t_rel` (64-bit counter values), `late`, `vita_first` (64-bit vita_time of the lane's first input packet
after arm -- the wrapper passes the CHDR time of every packet start; block 7), state, FIFO level max since arm, and
the sticky errors: `fifo_full_seen` (back-pressure reached the resampler), `core_busy_at_release` (released while the
core was not settled -> late).

## 4. Gate (planned)

One-edge release of a DF group; the timeout case with each of the 4 lanes as the first-ready lane; the timeout never
runs before a ready (arm + long silence -> no release, no late); fill34 release; two MON lanes armed together release
independently; a DF group + a MON lane at once; **restart cadence independence: soft reset in mid-stream + arm + flush
-> the core output after the release is bit-identical across input cadences** (the full lane: resampler + sync lane +
v6_chan_top); never send while the core is in reset or settling; gate_hold respected (nothing lost, core input held);
halt mid-stream; proof latches == the testbench's own clock count; negative controls: a lane forced late is caught,
a timeout started at arm FAILS, a timeout tied to lane 0 only FAILS, no flush FAILS the cadence check, settle 0 FAILS
the reset check. OOC of 4 lanes + controller at 214.286 MHz, every port timed.
