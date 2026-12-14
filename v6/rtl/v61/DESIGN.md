# v6.1 RTL -- frame / sample index, per-channel dBFS, live channelizer <-> raw switch

Rev 1, 2026-12-12 (rev 0 = the plan in chat; rev 1 = after fresh-context review 1, 17 findings, section 9).
HemP decisions (chat 2026-12-12): index (#2) yes; raw marker = Claude's choice; dBFS of each active channel in
every packet; DF = channelizer only; power-up = MON, every lane on the channelizer. #1 / #3 of the 3-row table
and "raw DF" are dropped.

Scope: v6 sources stay untouched. Changed modules are COPIES in `v6/rtl/v61/src/` with the SAME module names
(drop-in; a v6.1 file list picks these instead of the v6 ones). Unchanged v6 blocks are used as they are.

## 1. Packet formats (all <= 352 words = 4 x 352 + 8 = 1416 B CHDR, 1472 B frame limit)

| word | channelizer packet (v6.1) | raw packet (v6.1) |
|---|---|---|
| W0 | `{8'hA6, ant[7:0], 16'd0}` | `{8'hA7, ant[7:0], 16'd0}` |
| W1 | LO / 2 Hz (as v6) | LO / 2 Hz |
| W2 | channel slots, ascending, FF empty (as v6) | `{8'hFE, FF, FF, FF}` (slot 0 = the whole band) |
| W3 | FRAME index of the packet's first frame (32 bit) | SAMPLE index of the packet's first sample (32 bit) |
| W4 | dBFS code per slot, byte i <-> slot i of W2, FF = empty slot | `{band code, FF, FF, FF}` |
| IQ | F frames x k records, F k <= 347 | 1..347 samples |

- New magic bytes: v6.0 hosts accept only A5 (`v6/host/v6_packet.hpp:49`) -> they refuse v6.1 packets instead of
  reading W3 / W4 as IQ. W0[15:0] stays 0 (HemP 2026-11-10). RB_VERSION (142) is bumped so a host can refuse a
  mismatched image before streaming.
- Payload cap 349 -> 347 everywhere (review B3): fmax k = 1..4 = 347 / 173 / 115 / 86 (all F k <= 347), fcap clamp
  1..347, `pcx` at ePc >= 345, wrapper fcap reset 347, host parser.

## 2. Index (W3)

- Channelizer: W3 = the gate's `fcnt` on the clock the packet's first ch0 is accepted (the value BEFORE that ch0's
  increment, `v6_chan_pkt_gate.v:195`) = number of ch0s since the core reset of the arm. Frames 0..63 carry the
  128 flush zeros. NO arithmetic in RTL: the frame -> sample constant (64 or 65, review finding 7) and the filter
  delays (resampler 16 samples, PFB group delay) are measured in simulation and documented for the host. They are
  the same on every lane of one BW, so DF does not need them.
- Raw: W3 = count of core-feed samples accepted after the 128 flush zeros. Sample 0 is NOT x[0]: the resampler's
  output starts with its cleared history, so at r = 1 (y[m] = x[m - 16]) raw indexes 0..15 are zeros and index 16 =
  x[0], the first sample of the first packet with time >= T (review 2, finding 8). The offset is the same on every
  lane of one BW, so DF alignment is unaffected; the host subtracts it for absolute time.
- 32 bit. Wrap: frame index 2^32 / (lane rate / 2) = 85.9 s at 100 MS/s, 107.4 s at 80; sample index 2^32 / rate
  = 42.9 s at 100 MS/s (40.1 s at the resampler's own ceiling 107.14 MS/s, never used: lane rate <= 100 MS/s).
  16 bit would wrap in 0.66-1.6 ms at these rates: shorter than one DF capture.
- No epoch in the packet (W0[15:0] = 0): the index restarts at 0 on every arm. The host separates runs by its own
  start sequence (halt + drain before every re-arm, existing host obligation H5) -- review finding 11.
- Valid for DF only while the lane's start proof passed (vita_first == T + 1) and the sticky flags time_err,
  up_stall, frame_err, fifo_full_seen are 0; the host checks these per DF start (review finding 6).

## 3. dBFS (W4)

- Per committed packet, per open channel c: S_c = sum of I^2 + Q^2 over channel c's samples in the packet's WHOLE
  frames (the partial frame of an early-closed packet is excluded, as the host does: `v6_stream.hpp:90-100`), Fw =
  number of whole frames. dBFS = 10 log10(S_c / Fw / 2^30); 2^30 = 32768^2 = a full-scale complex tone = 0 dBFS
  (host `rx_channelize_v6.cpp:483`).
- Code byte = clamp(round(-2 x dBFS), 0, 254), 0.5 dB steps, 0 = at or above 0 dBFS (max +3.01 dBFS at I = Q =
  -32768), 254 = -127 dBFS or below, S = 0 or Fw = 0 -> 254. Smallest non-zero mean over 347 frames = -115.7 dBFS.
- Accumulators 40 bit: 347 x 2^31 = 7.45e11 < 2^40 = 1.10e12.
- log2 = leading-one position + 8-bit mantissa table (mantissa truncated: worst L(x) error 1.87 Q8 units = 0.022 dB; code within +-1 of float, review 2 finding 5) for S and Fw; code from a constant multiply
  6.0206 x (30 - log2(S / Fw)), round, clamp. A bit-exact Python model defines the code; the host float value must
  agree within +-1 code (review finding 8).
- Raw: the band code over the raw packet's samples, same formula with Fw = sample count. Raw and channel codes are on
  different scales (PFB + exp_shifter gain between them): not comparable without a constant (review finding 14).

### 3.1 How dBFS is fitted without touching the commit path (review B1)

The gate keeps its one-edge commit (`cm`, `cm_p`, `cm_h`, `cpe`, `hq_ok` unchanged). A side pipeline sees delayed
copies of the gate's own per-record events (payload word + channel, frame end, packet open, commit) -- all delayed by
the same number of clocks, so their order is kept: squares (2 clk) -> per-channel frame-pending + whole-frame sums
-> on a delayed COMMIT: snapshot {S_0..S_3, Fw} -> log pipeline -> 32-bit code written into a 64-entry code table
in commit order (pointer `cw`). Discarded packets never commit, so they never write a code. A soft reset does not
touch the side pipeline (a commit already issued must still get its code); hard_rst clears it.
The reader waits in a new state before W4 until the code of the packet it is sending has been written (`cw` past
its slot): `c_rdy = (cw - hslot) in 1..64` (64 = the reader's slot + 63 queued, its code still intact; review 2
finding 1: the first version refused 64 and could stop the reader for good). Every packet that reaches an idle
reader waits about 6 clocks before W4 (commit n+1, pop n+2, W4 state n+5, code written n+10): a gap inside the
header, legal on AXI, no throughput cost (review 2 finding 4).
**Timing rev 2026-12-14** (the routed v6.1 image missed ce_clk by 1.07 ns; the gate had grown from 342 to 1,564
LUT per lane): the sums add a registered operand one clock later (snapshot at cm + 5); each snapshot {S_0..S_3, Fw}
goes into a 64-entry snapshot table in commit order (commits can be back to back after an order error; snapshot k
is overwritten only by commit k + 64, which needs the reader past packet k's W4, so code k was already computed);
ONE log lane takes the four values of the oldest snapshot one per clock (4 clocks per packet; the reader needs >= 6
clocks per packet, so the lane never falls behind on average); round + clamp is a register after the DSP, then the
code table write. Same arithmetic, same codes; the idle reader now waits about 15 clocks before W4 (still far
below the 1024-clock QUIET window).

## 4. Live switch (per lane)

- New `v6_raw_pkt` packs the core feed (`core_valid & core_ready` in `v6_sync_lane`, after the 128 zeros) into raw
  packets in its own RAMB36, zero-stall input, whole-packet discard on overflow (own sticky flag), its own
  backlog hold. Both paths run all the time (the detector stays warm).
- Feed hold = gate hold OR raw hold, in both modes (review finding 4): in raw mode the unselected gate output is
  drained at 1 word / clock, so with sane fcap its hold never rises; in channelizer mode the raw buffer is drained the
  same way (raw <= 0.5 word / clock in). The gate's discard flag keeps its meaning (design fault).
- Output mux in `v6_lane`: forwards the ACTIVE path, drains the other at 1 word / clock, flips only between
  packets: after the active path's tlast, and starts the new path at the next packet whose W0 it has not yet passed
  (the new path's packet in progress is drained, not cut). Drained packets and overflow discards are counted
  SEPARATELY (review finding 16). Mux output registered (review finding 10).
- Arm / restart (review B2): the raw packer drops its uncommitted packet on the core reset (core_rst); the lane's
  `core_out_valid` (arm quiet check, `v6_sync_lane.v:16`) = mux output valid OR either path's output valid OR the raw
  packer busy (buffer, header queue, reader, pending commit). For the gate only its output valid is seen: it is low
  in the ~6-clock W4 wait and on read bubbles while it still holds data; safe because QUIET needs 1024 idle clocks
  (review 2 finding 3, accepted trade-off).
- `mode_raw` is registered in the wrapper (review 2 finding 2: cuts the sync_mask_err / gmask -> switch -> ready ->
  BRAM-reader path at 214.286 MHz); a switch request takes effect one clock later.
- Registers: SR_MODE = 160 (per lane, 1 bit, 0 = channelizer, reset 0 -> power-up MON + channelizer). RB_MODE = 160
  = {g_drained[63:48], raw_discards[47:32], sw_cnt[31:16], 12'd0, raw_discard_seen[3], refused[2], active[1],
  requested[0]} (the RTL, `noc_block_channelizer_v6.v`; the host and the UHD XML follow this).
  Raw is REFUSED (channelizer kept, `refused` = 1) while the live SR_GMASK or the arm-latched `u_gmask` names
  another lane, or `mask_err` is set (review finding 5). The host writes SR_MODE = 0 at its start (SR_MODE survives
  a host restart, review finding 15) and refuses raw in DF itself too. UHD block XML gets SR_MODE / RB_MODE.
- Switch time: one control write (~7 us) + the active path's current packet + (raw) the start of the next raw packet.
  Lane rate R: raw packet 347 / R, channelizer k = 1 packet up to 2 x 347 / R. R = 80 MS/s ~ 15 us;
  R = 0.8 MS/s ~ 1.3 ms; R = 25 kS/s ~ 40 ms (review finding 13).

## 5. Resampler in both modes (HemP 2026-12-12: "resampler always works with channelizer mode for each lane")

- Every lane: `v6_sync_lane` -> `v6_resampler u_rs` -> back into the sync lane hold FIFO -> core feed
  (`v6_lane.v:79-99`). The split to raw is AFTER the core feed, so channelizer mode is wired exactly as v6 and the
  switch never touches the resampler's step, taps or clear.
- Raw now also passes the resampler (review finding 9). r = 1 (step 0, lane rate = DDC rate 100 / N MS/s): identity
  rows, y[m] = x[m - 16] (`resamp/DESIGN.md:34-36`) -> bit-identical to today's raw apart from the 16-sample delay.
  r < 1: windowed sinc fc 0.485 r, flat to 3/8 fout, aliases kept out from 5/8 fout; for r < 0.8 aliases can fold
  into 3/8..1/2 fout -> raw at r < 1 has a usable band of about 3/4 of its rate. Host default: raw at DDC rates (r = 1).
- The r < 2/3 bit-exact gap (`resamp/DESIGN.md:141`) is closed in the v6.1 sim gate (steps >= 2^31).

## 6. Index and AoA (what it fixes, what it does not)

Fixes: which sample is which on every DF lane, exactly, for every signal (CW, narrowband, a carrier at DC), with
holds, discards and closed periods in between -- `v6_align` cross-correlation becomes a cross-check only.
Does not fix: LO / RF phase between boards (calibration; ~180 deg board A vs B shift at every host restart,
HANDOFF 2026-12-11), fixed RF path delays (calibration), DF data availability (each lane's detector opens channels
on its own: HemP accepted), amplitude comparison of W4 across lanes (different frame ranges).

## 7. Files

| file | change |
|---|---|
| v61/src/v6_chan_pkt_gate.v | W0 A6, W3 index, W4 dBFS side pipeline + reader wait state, cap 347 |
| v61/src/v6_raw_pkt.v (new) | raw packer |
| v61/src/v6_lane.v | raw tap, mux, hold OR, core_out_valid, mode in / status out |
| v61/src/v6_sync_lane.v | export the "flush done" point for the raw tap (if not derivable outside) |
| v61/src/v6_chan_top.v | pass the new gate ports through (if needed) |
| v61/src/noc_block_channelizer_v6.v | SR_MODE / RB_MODE, VERSION bump, fcap reset 347, refusal rule |

## 8. Gates (each must pass before the next step)

1. Gate bench (block 4, `gate/scripts/run_gate4.sh` re-pointed): all old checks with the 347 cap; index == model;
   dBFS code == bit-exact model, and within +-1 code of float; tiny packets (fcap 1) + back-pressure + resets.
2. Raw bench: raw == core feed samples exactly, index continuous, discards whole, reset mid-packet.
3. Lane bench: switch every N packets under back-pressure: no cut packet, both indexes continuous, drained count.
4. Block 7 wrapper bench + block 9 system bench: same index = same ADC sample on all 4 lanes; raw refused in DF;
   frame -> sample constant measured; resampler steps >= 2^31.
5. OOC 4-lane group (X310 strategy) then the image build; verifier; fresh-context review of the RTL.

## 9. Review 1 record (fresh context, single model; cross-model: no Gemini / Codex CLI on this PC)

B1 commit wait -> section 3.1 (commit untouched). B2 raw / mux not in the arm quiet check -> section 4.
B3 cap tables -> section 1. 4 raw-mode hold -> OR of holds. 5 live vs latched gmask -> section 4. 6 index
preconditions -> section 2 (host). 7 frame -> sample constant -> measured in sim, RTL sends the raw count.
8 divisor / partial frames / zero -> section 3. 9 raw through resampler -> section 5 (trade-off, r = 1 identity).
10 timing -> gate 5 (no claim before OOC). 11 epoch -> host sequencing (W0[15:0] stays 0). 12 107.14 MS/s ->
section 2. 13 low-rate switch time -> section 4. 14 raw W2 / scales -> section 1 + 3. 15 SR_MODE persistence +
VERSION -> section 4. 16 separate counters -> section 4. 17 availability -> section 6 (scope, accepted).

## 10. Review 2 record (fresh context on the RTL, 2026-12-13, single model)
2 should-fix + 8 minor, no blocker in normal operation. Fixed in the RTL: 1 gate reader stuck at W4 when 63 headers are
queued (`c_rdy` now accepts dcw 64; the case needs two commits on consecutive edges with 61 queued and was NOT
reproduced in simulation: u_ovl3 stress peaked at 62, reported as INFO by the gate); 2 `mode_raw` registered (timing).
Documented: 3 QUIET sees only the gate's output valid (section 4), 4 the W4 wait of every packet (3.1), 5 log error
0.022 dB (3), 6 RB_MODE layout (4), 8 raw index offset 16 (2). Host rule from 7: in raw mode the inactive gate is still
drained at 1 word / clock; a very small fcap (channelizer words per sample 2 + 2.5 / fcap with 4 channels open) can
throttle the raw feed -> keep fcap >= 18 at 100 MS/s (default 347 is fine). 9 (bench assertions for the zero-margin
alignments) and 10 (stale comments / fcap_r 349 initial value in the unchanged v6 core files) accepted, no effect.
