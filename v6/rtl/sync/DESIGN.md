# v6 block 6 -- sync release: per-lane sync gate + group controller (design, revision 5: the RTL follows it)

Lane: wrapper input (CHDR payload + header per beat) -> **time gate** -> v6_resampler -> **hold FIFO** -> v6_chan_top
(1:4 core, GATING = 1). The time gate, the hold FIFO and the lane state machine are **v6_sync_lane** (one per lane);
**v6_sync_ctrl** (one) owns the group release, the timeout and the 64-bit counter. Plan: BUILD_PLAN.md A rows "sync",
"sync timeout", "hold FIFO", "restart flush", "groups", "proof readback", D row 6, and the obligations of blocks 2-5.
Everything on ce_clk (214.286 MHz). Reviews before any RTL (fresh context, single model; cross-model skipped --
HemP's standing preference): revision 1 (`DESIGN.rev1.md`) 3 blockers + 10 should-fix, revision 2 (`DESIGN.rev2.md`)
1 blocker + 7 should-fix, revision 3 (`DESIGN.rev3.md`) 2 blockers + 4 should-fix (the third and last design cycle);
record in section 6.

## 1. Inputs a lane sees, and what the radio really stamps

From the wrapper (block 7 obligation W1), per input beat: `in_data[31:0]`, `in_valid` / `in_ready`, `in_last` (CHDR
packet end), and, held for the whole packet (`axi_wrapper.v:21,53`; `chdr_deframer_2clk.v:119-122`): `in_has_time`
(header bit 125), `in_eob` (bit 124), `in_time[63:0]` (the packet's vita_time). Also `in_sof_clr`: the wrapper's
`clear_tx_seqnum` (it resets the deframer mid-packet, `axi_wrapper.v:81`). Start of packet (sof) = the first beat
after `in_last`, after ce_rst, or after in_sof_clr.

Ettus behaviour this design relies on (UHD-3.15 tree, read, and the project's own sim):
- Radio: the timed command fires on the clock where vita_time == T (`time_compare.v:49`, combinational `now`), the
  state becomes RUNNING one edge later, and the first strobe latches `start_time <= vita_time` = **T + 1**
  (`rx_control_gen3.v:178-204`); measured in `manual_sim/coherent_start_sim/results/20261023_171936/run_transcript.txt:14-16`
  (T = 1004001, packet timestamp 1004002 on all 4 channels). Header has_time = use_timestamps (`:139`). On overflow
  the radio ends the packet with EOB and stops (`:236-241,279`).
- DDC: copies the first input packet's time to its first output packet, then + N per output sample (N = decimation),
  back to VT_INIT after the last word of a burst (`axi_rate_change.v:388-412`). So a lane's first packet after a timed
  start carries T + 1, every packet left over from before carries less, and lanes with the same N carry equal times.
- Known Ettus corner (`axi_rate_change.v:240-241`): a burst shorter than N input samples can leave the DDC's time
  state stuck; the next burst then carries an old time -> `stale_pkts` climbs with no ready (named readback
  condition "stale with no ready", host action: restart the DDC with a stop / EOB).

Host registers (block 7 maps them; latched by the lane at `arm`): `t_start[63:0]` (T of the coherent timed start),
`gmask[3:0]` (reset value = 1 << i), `load` (1 = a tap load follows), `n_tick[15:0]` (ticks per lane input sample = the
DDC decimation N; for the time-continuity check), `lo_half[31:0]`, `ant[7:0]` (presented to the core, held stable
from the arm, so the core's latch on `sync_release` always takes this run's values; finding 2.14). Global
(controller): `K` (5..10, reset 8, clamped), `TMO` (20 bit, reset 65,536 clocks = 306 us, 0 and 1 -> 2). Pulses: `arm_i`,
`halt_i`, `taps_done_i`.

## 2. What a lane does

States IDLE -> ARMED -> RUN. Same-clock priorities: wrapper reset (soft or ce_rst) > halt > arm > release.
- **halt**: any state -> IDLE; the core input stops at a sample boundary; the gate closes.
- **arm is accepted only in IDLE, and only after 1024 clocks in IDLE with the core output idle** (`quiet`; findings
  2.4, 3.6: the gate's committed packets survive the core soft reset, `v6_chan_pkt_gate.v:188`, so an undrained lane
  would let old-run packets with the old LO out after the new start). Any arm that is not accepted -- outside IDLE,
  not quiet, or lost to a reset / halt on the same clock -- sets sticky `arm_refused` (cleared by the next accepted
  arm). Host order per lane: halt, read until the lane's packets stop, then arm (re-arm if arm_refused).
- **wrapper reset in ARMED / RUN** -> IDLE + sticky `rst_seen` (wrapper soft reset; ce_rst is the full reset: it clears
  every readback, rst_seen and arm_refused included, and an arm during it is not flagged); also `in_sof_clr` outside IDLE (finding 3.7: the
  deframer's two sides reset at different times, `axi_wrapper.v:66,81`; host obligation H4: clear only while IDLE).
  rst_seen comes from the WRAPPER's sources only, never from the lane's own arm pulse (finding 2.7a).

- **IDLE**: every input beat is accepted and discarded; the core gets nothing; the hold FIFO is empty.
- **arm** (1 clock, IDLE only): latches the host registers; clears the proof latches, the counters and the hold FIFO;
  closes the time gate; ONE pulse to the core's soft reset and ONE `clear` to the resampler. The core's `sync_reset`
  pin is asynchronous (`v6_chan_top.v:215`), so the OR of the lane pulse, the wrapper soft reset and ce_rst (the core
  needs one reset after power-up, `v6_chan_top.v:216-222`) is registered once before the pin (finding 2.7b; v5 the
  same, `chan_top_2x_gated.v:87-89`). The resampler's `rst` is ce_rst only. `t_start` resets to all ones (finding
  3.8: nothing can pass before a real arm).
- **time gate** (a lane flag `open`, independent of the state; finding 2.2): closed at arm and at halt. While closed,
  the decision is taken at sof only (finding 2.5): a packet whose has_time is 0 or whose time < t_start is discarded
  whole (`stale_pkts` / `notime_pkts`, 16-bit saturating); the tail of a packet that began before the arm is discarded
  too. The first packet with has_time and time >= t_start opens the gate -- **at most once per arm** (latch `ended`
  after the EOB, finding 3.1); its time is latched as `vita_first` (`vita_ok` = has_time, always 1 when opened); its
  first sample is x[0] of the resampler. While open, every beat passes in order, and two checks run (finding 2.3):
  - the EOB packet (in_eob is held for the whole packet) passes WHOLE; after its last beat the gate closes and never
    reopens until the next arm; sticky `eob_seen`. A normal stop ends this way; an overflow too, so a radio that
    overflows and is restarted by UHD (a later timed burst) can never be spliced into the stream.
  - time continuity (finding 3.3): at each packet start, time must equal the PREVIOUS packet's time + n_tick x the
    PREVIOUS packet's sample count (what `axi_rate_change.v:400-407` produces: + n per output word); a packet with
    has_time 0 while open is also an error; the EOB packet is checked like any other. Otherwise sticky `time_err`
    (data keeps flowing). Within a stock DDC burst the times are regenerated by counting, so time_err catches what
    the DDC cannot produce: lost / duplicated packets between the DDC and the lane (crossbar, wrapper, deframer) and
    a wrong n_tick (finding 3.4).
- **resampler input hold** (block 5 O1): no beat reaches the resampler on the arm clock and the 2 clocks after it,
  whatever `load` is. This is defensive only (finding 3.5 corrects revision 2's finding 10): the resampler keeps a
  sample taken while its registered clear acts (arm + 1) as x[0] (`v6_resampler.v:102-104`) and on the arm clock the
  lane is still IDLE, so no test can tell the hold from its absence; it costs 3 clocks per arm. With load = 1, a
  packet that passes the time test while `taps_done` has not yet come is held (back-pressure) and `early_data` is set
  (host order error: T must lie after the load, ~77 ms); packets that fail the test are still discarded.
- **clear window** (output side): resampler output is taken and discarded until the clear has acted (arm + 2).
- **ARMED**: resampler output -> hold FIFO (2048 x 32, 2 RAMB36). `ready` = ARMED AND the FIFO is not empty AND the
  core is settled. `t_first` = counter value on the clock the first sample is written. `fill_half` = ARMED AND FIFO
  >= 1024. Nothing goes to the core.
- **release** (a pulse from the controller; ignored unless ARMED): `t_rel` latched, `late` = not ready on that edge.
  The lane STARTS on the first clock AFTER its release clock on which it is settled (`t_go` = max(t_rel + 1, the
  first settled clock), latched): `sync_release` to
  the core on that clock, then **128 zero samples**, then the hold FIFO in order. State RUN. A late lane's gate may
  still be closed: it opens on the first timed packet, as above (nothing stale can enter in RUN).
- **RUN**: core input = FIFO head; held while `gate_hold` (block 4 obligation) or the core is not settled. FIFO full ->
  the resampler is back-pressured, then the time gate, then the DDC (never a silent loss in the lane; upstream the
  Ettus radio stops on overflow with EOB -> eob_seen). Limit: at 100 MS/s (0.467 / clk in) the core drains at most
  0.5 / clk: a backlog of B samples clears in B / 0.033 clocks (1,024: 31,000 clk = 145 us); after a fill_half release
  1,024 free entries last 2,193 clk (10.2 us) of total stall.

**Core settled / never send in reset** (blocks 2 / 3 obligations): `in_reset` = the registered sync_reset pin net OR
the wrapper's raw soft reset OR raw hard_reset OR a 1-clock-delayed copy of each; `settled` = 1024 clocks with
`in_reset` low (power-up: not settled). The core's s_axis_tvalid and the lane's take are both gated by
`settled & ~in_reset` on the same clock (v5 `chan_top_2x_gated.v:99`), so no sample is offered on the first reset
clock. Valid and ready are gated together (accepted v5 practice inside the block).

## 3. The controller (v6_sync_ctrl)

- Effective group of lane i: G_i = gmask_i | (1 << i) (finding 2.6: a mask without self, or 0, can never deadlock the
  lane); `mask_err_i` = gmask_i lacks bit i, or an ARMED lane j in G_i has G_j != G_i. Only ARMED lanes take part; a
  stale mask on a RUN / IDLE lane is ignored (DF -> MON needs nothing in the FPGA: a MON hop arms one lane with
  G = itself). `member_missing_i` = a lane of G_i was not ARMED on the release edge.
- `all_i` = for every j in G_i: ARMED_j and ready_j (registered). `trig_i` = `all_i` high for K consecutive clocks
  (a halt / arm / reset of a member inside the window restarts it), OR the timeout of G_i expired.
- **Timeout (HemP 2026-11-07): starts on the first ready of ANY ARMED lane of G_i** (OR over G_i of ready_j; ready
  requires ARMED), never at arm, never tied to one lane; with the time gate a ready cannot occur before T + 1. Runs TMO
  clocks, or ends at once when any ARMED lane of G_i reports fill_half. Per-lane counter, cleared when the OR falls or
  the lane leaves ARMED.
- **One edge, one shot**: lane i is released on the first clock where trig_j is high for some ARMED j with i in G_j.
  With consistent masks every member computes the same trig on the same clock, the first trigger releases every
  ARMED member at once, and RUN lanes ignore later triggers. A partner halted on the release clock goes IDLE (halt
  wins); it was ARMED and ready on that edge, so the others are released normally (no member_missing; the halted
  lane's own state shows IDLE). Inconsistent masks still release (no deadlock), flagged.
- MON: G_i = 1 << i. DF / COH: all active lanes, the same mask (0101 on the 2942, 1111 on the 2945). K, TMO global.
  K (clamped 5..10) - 1 and TMO (0 -> 1) - 1 are registered inside the controller (gate, 2026-11-11): a change acts
  one clock later, and the release path carries no subtract.
- **v6_sync_group** (added by the gate, 2026-11-11) = NL x v6_lane + v6_sync_ctrl, wired once = the reference wiring:
  the bench verifies it, the OOC run times it (the release loop lane state -> armed -> trig -> release_out -> the
  lane's rel_a -> state is register to register only inside it). In the image each lane is in its own noc_block
  (block 7) and the controller at the top level (block 8), which must connect the same nets the same way.
- **Registered release (revision 5).** The controller decides on clock d (`rel`) and the lanes see `release_out` on
  clock d + 1 = the release edge (one register; in the image the path lane state -> controller -> lane state would
  otherwise cross three modules and two top-level routes in one clock). Triggers compare against K - 2 and TMO - 2, so
  the release edge is unchanged: last first-ready + K, first ready + TMO; TMO is clamped to >= 2 (was 1). A fill
  release comes one clock later (hold level 1024..1027 on the edge). A lane whose release is on its way neither
  triggers nor is released again.
- **Halt inside the K window (revision 5, replaces "a halt inside it cancels" without a bound):** the K trigger needs
  every member ARMED on the decision clock (all_r is registered: review cycle 1). A member halted / reset up to the
  clock before the decision cancels the window; on the decision clock or on the release edge it is too late: the
  others are released; `member_missing` is evaluated on the release edge (a member not ARMED then), so a halt on the
  decision clock sets it, a halt on the release edge does not (that lane was ARMED on the edge; halt wins in the lane).
- On a lane's arm clock its all / any / fill terms restart from 0 (they would be computed from the old mask for one
  clock).
- v6_lane exports for the wrapper (revision 5): `ld_pending`, `arm_quiet`, the core constants.
- **in_sof_clr must be HELD by the wrapper** (block 7 design review S1): the deframer's FIFOs are reset several clocks
  after the pulse (`chdr_deframer_2clk.v:78-96`), so beats of a cut packet follow it and its in_last never comes; with
  a bare pulse the lane's start-of-packet tracker is left wrong and the next packet is dropped whole (gate: `sclr3p`
  FAILS with vita_first one packet late). While in_sof_clr is high the lane drops every beat and keeps sof = 1;
  block 7 holds it 64 clocks (`sclr3`).
- Counter `cnt`: 64-bit, 0 on the clock after ce_rst falls, + 1 per clock, one register; every latch takes `cnt` as it
  is on the latching edge (the value before the increment), the same register for every lane. The testbench keeps the
  same count and compares with equality (finding 2.8: no tunable offset).

## 4. Proof readback (per lane; block 7 maps the registers)

`t_first`, `t_rel`, `t_go` (64-bit), `vita_first` + `vita_ok`, state, `gate_open`, FIFO max level since arm,
`stale_pkts`, `notime_pkts`, sticky: `late`, `early_data`, `mask_err`, `member_missing`, `rst_seen`, `arm_refused`,
`eob_seen`, `time_err`, `fifo_full_seen`. **DF proof** (host, after every start): every lane of the group shows
(1) the same `vita_first` (stock radio: t_start + 1) -- this proves each radio started at T by ITS OWN timekeeper;
(2) **|t_first_i - t_first_j| <= TSKEW** -- the independent check that the timekeepers agree (finding 3.2: the
project's own A6 control, `run_transcript.txt:40-46`, had one core 780 ticks off with identical timestamps; 780 ticks
= ~836 ce_clk of t_first skew; TSKEW is set from the block 9 system sim with the real radio / DDC / crossbar,
provisional 64 clocks); (3) the same `t_rel`; (4) late 0, time_err 0, mask_err 0, member_missing 0, rst_seen 0,
arm_refused 0, early_data 0, fifo_full_seen 0, eob_seen 0 while streaming. The host also guarantees the same n_tick
and resampler step on every lane of a group (finding 3.9: nothing in the FPGA compares them).

## 5. Gate (planned)

Bench: 4 lanes (sync lane + real resampler + real v6_chan_top each) + controller. Block 9 (system sims) drives the
lane from the REAL rx_control_gen3 + axi_rate_change + CHDR framer / deframer (as `manual_sim/coherent_start_sim`
does) and sets TSKEW (finding 3.4: a hand model of Ettus behaviour is how the T versus T + 1 slip happened). Here the
input source models the radio + DDC as section 1 states: packets of S samples, first time T + 1, then + N x S,
has_time from a switch, EOB at stop, overflow = EOB mid-run then (UHD restart) a new burst with a later time; stale
packets queued before the arm; DDC N in {2, 3, 7}.
- One-edge release of a DF group (2 and 4 lanes), arms written 2,000 clocks apart: t_rel identical; vita_first equal
  (= T + 1) on every lane; x[0] = the first sample of the timed packet (bit-exact core data output vs a model of the
  lane: resampler model -> 128 zeros -> core model, tlast excluded explicitly -- count_cycle's tlast depends on the
  rhythm, `v6_chan_top.v:24-28`).
- Stale and untimed packets after the arm, between arms, during the load, a timed packet already in flight at the
  arm, an arm in the middle of a packet: discarded, counted; x[0] still exact; no ready, no timeout before T + 1.
- Timeout with each of the 4 lanes as the first-ready lane (others never / late): release at first-ready + TMO, late on
  the others; fill_half release; arm + 200 ms idle (42.9 M clocks) -> no release, no late; late lane in RUN with a
  closed gate opens on its timed packet only. Negative controls: timeout started at arm FAILS, timeout tied to lane 0
  FAILS, test at every beat (not sof) FAILS, gate tied to ARMED FAILS.
- MON hop (halt + drain + arm one lane, DF mask left on its RUN partner): the RUN lane's data is bit-identical to an
  undisturbed run; arm on a RUN lane refused (arm_refused); two MON lanes armed together; DF pair + MON lane; mask
  without self / mask 0 releases (mask_err); asymmetric masks; member_missing.
- K window: a member halted inside it cancels; timeout expiring inside it gives ONE release (pulse counter); release
  and halt of a partner on the same clock; arm and wrapper soft reset on the same clock; rst_seen 0 after a normal arm.
- **Restart cadence independence**: the same new input after a restart gives bit-identical core data output at 5
  input cadences, with DIFFERENT old content (random / zeros / strong tone) AND different old stream lengths (mod 8 and
  mod 2048 varied), observed at GATING = 0 (data words) and GATING = 1 (gate packets and masks). Negative controls: no
  flush FAILS at GATING = 0; no lane soft reset at arm FAILS.
- EOB in RUN closes the gate (eob_seen); an overflow + restart burst (later timed packets) never enters.
- Never send in reset: a sample offered on the first clock of a soft and a hard reset (mid-RUN and at arm); settle 0
  FAILS; wrapper soft reset in RUN -> IDLE + rst_seen.
- load = 1: a timed packet offered during the load is held (early_data), the 8,224 writes land (tw_cnt, tw_sum,
  tw_err 0); no-load-hold mutant -> tw_err; load = 0 path.
- arm refused outside IDLE, before quiet (undrained core output), and when lost to a soft reset / halt on its clock.
- time_err: a packet dropped between source and lane, and a wrong n_tick.
- gate_hold respected (nothing lost, order kept); halt mid-stream; fifo_full back-pressure counted at the source.
- Proof latches == the testbench's own count (equality); counters saturate.
- OOC of 4 lanes + controller at 214.286 MHz, every port timed. BRAM: +8 RAMB36 for the hold FIFOs (block 10 budget).

## 6. Review record

Revision 1 -> 2 (cycle 1): 1 B stale packets after the arm -> time gate; 2 B ready / release for ARMED lanes only;
3 B masks latched per arm (DF -> MON); 4 mask_err over ARMED lanes, never blocks; 5 one-shot release, K window, K / TMO
global; 6 arm pulses the core soft reset; 7 two observation points; 8 clear window; 9 raw + delayed reset nets;
10 vita_first = the timed packet; 11 fill at 1/2; 12 start only when settled; 13 tests; 14 minor items stated.

Revision 2 -> 3 (cycle 2):

| # | finding | change |
|---|---|---|
| 1 B | the radio stamps T + 1, not T (own sim 20261023 :14-16); a bench stamped T would pass while hardware fails | criterion = vita_first equal across lanes, expected T + 1 with the stock radio; source models rx_control_gen3 |
| 2 | a late lane in RUN with no timed packet seen: gate state undefined | gate = a lane flag, closed until a timed packet, also in RUN |
| 3 | "contiguous after a timed start" false after overflow; in_eob unused | EOB closes the gate (eob_seen); time-continuity check (time_err) with n_tick |
| 4 | re-arm from RUN lets old committed packets out after the new start | arm only in IDLE (arm_refused) |
| 5 | time test must be at sof; tracker vs clear_tx_seqnum | decided at sof only; tail of a pre-arm packet discarded; tracker reset on in_sof_clr |
| 6 | a mask without self (or 0) never releases | G_i = gmask_i OR self; reset value 1 << i |
| 7 | rst_seen from the lane's own pulse; async sync_reset pin | rst_seen from wrapper sources only; OR registered before the pin |
| 8 | tests that cannot fail (no radio model, fixed old length, tlast, counter offset) | radio / DDC source model, old length varied, tlast excluded explicitly, counter equality defined |
| 9 | fill 1/2 changed without the plan | plan updated (H, for HemP); margin 10.2 us recorded |
| 10 | load = 0: a beat at arm + 1 / + 2 wiped by the clear | 3-clock input hold for every arm |
| 11 | radio time set between runs makes stale packets "future" | host obligation H2 (below) |
| 12 | DDC timestamp corner | named readback condition |
| 13 | same-clock priorities | wrapper reset > halt > arm > release; partner halt on the release clock defined |
| 14 | LO / antenna written after the release | latched at arm, held stable to the core |

Host obligations: **H1** radio timestamps on (use_timestamps = 1) on every lane; **H2** never set the radio time
(set_time_now / next_pps) while any lane is ARMED or RUN or has packets in flight -- halt + drain every lane first;
**H3** halt + drain before arm (the FPGA enforces the quiet part); T is written before the arm (the lane latches it on the arm clock) and its VALUE must lie after the tap load
that follows the arm (block 7 design review 2, S6); n_tick = the lane's DDC N; LO / antenna / gmask written before
the arm; same n_tick and step on every lane of a group; check the DF proof (section 4) after every start; **H4**
pulse in_sof_clr (clear_tx_seqnum) only while the lane is IDLE; **H5** write K and TMO only while no lane is ARMED
(the controller compares its counters for equality: a TMO lowered below a running count would never fire; a lane
stuck ARMED is recovered by halt).

Revision 3 -> 4 (cycle 3, the last design cycle): 1 B the gate opens at most once per arm (`ended`); 2 B the t_first
skew bound as the independent timekeeper check; 3 continuity rule = previous packet's count (as the DDC does);
4 what time_err catches + block 9 drives the real Ettus blocks; 5 the 3-clock hold is defensive only; 6 arm needs a
quiet (drained) core output; 7 in_sof_clr outside IDLE breaks the run; 8 t_start resets to all ones; 9 full proof set,
host compares n_tick / step; 10 the EOB packet passes whole; 11 flush reason corrected, plan row fixed; 12 every
dropped arm sets arm_refused, ce_rst reaches the core reset, counter defined by its code.

Detector coupling (recorded): after every start the detector warms up for 256 frames (`v6_chan_activity_det.v:50`):
no decision and no floor update for 256 frames = 512 input samples (5 us at 100 MS/s, 5 ms at 100 kS/s). The 128-zero
flush (64 frames at M = 4) lies inside it, so at GATING = 1 the old PFB content cannot reach a packet even without the
flush. **Corrected by the gate (2026-11-11):** the core reset does not clear the PFB sample memory, so the 64 frames the
flush itself produces still carry the old content as it drains (at GATING = 0 they differ between lanes with different
old streams: measured, words 0-255 of the new run). The flush makes the PFB output old-sample-free from the **first frame
whose window holds a new sample** (frame 64), not from the first frame. **Review cycle 1 on the RTL (2026-11-11):** the
warm-up only blocks decisions and floor updates; the detector's integrator P was seeded from frame 0 and integrated
the drain frames (~4.8 % of P at the first decision, -13 dB of the old power; lanes with different old streams never
converged bit-exactly). Fixed: `v6_chan_activity_det` parameter SKIP_FRAMES (default 0 = v5, cycle for cycle); v6_lane
sets SKIP_FRAMES = 64 and WARM_FRAMES = 256 + 64, so the detector behaves exactly as the v5 one on a stream that
starts at frame 64. Gate: detector state (P, both floor minima) identical across DF lanes after restarts with
different old streams; mutant noskip FAILS.
