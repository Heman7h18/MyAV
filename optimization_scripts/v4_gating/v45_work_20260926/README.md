# v4.5 zero-stall gate -- work folder (2026-09-26, paused by HemP, resume Monday)

Everything here was copied out of the /tmp scratchpad before power-off. Local only.

## What v4.5 is (HemP chose option (b) on 2026-09-26)
The v4.4 gate wrote its 3 header words through the payload RAM's single write port, so it paused
its input 4+1 cycles per packet. On long full-rate bursts (e.g. the input FIFO draining after an
input hold) those pauses reached circ_buffer (known theseus defect) at ANY fcap. v4.5:
- `s_ready` constant 1; only payload uses the RAM write port; headers go to a 64-entry header
  queue (LUTRAM) and the reader merges them in (reader back-pressure is safe).
- seq assigned at commit (delivered packets always consecutive); commit lands one edge after
  the last word's write (no read-before-write); order-error early close rewrites the last word
  with tlast (keeps v4.4's short-packet behaviour).
- `backlog_hold` -> wrapper input hold, on COMMITTED occupancy (cp - rp >= 448 or header queue
  >= 40; release <= 256 and <= 16).
- 64-deep skid in chan_top REMOVED (downselect -> gate direct).
- New sticky `up_stall` = gate_flags[4] (RB 131), ORed into RB 141: set if circ_buffer's output,
  xfft's output or downselect's input is ever refused outside reset.
- Precomputed compares (lf, pcx, fits_r, hq_ok, f_r1/f_r2, mask_nz) for timing.

## Reviews (fresh-context, adversarial; cross-model skipped per HemP)
- Design review: 11 findings, 9 fixed before coding (consecutive-close rewind bug, lost flags,
  seq gaps, pkt_bad clear, open+close same cycle, power-up values, idle m_valid, hold coupling).
- RTL review 2: **real deadlock** (hold counted the open packet; it can only finish with more
  input). Fixed (committed occupancy). up_stall watched a boundary that could no longer fail;
  moved to circ_buffer's output.
- Review 3: no RTL defect; 6 test blind spots, all fixed (flags accumulated over whole run,
  timeout = FAIL, end waits for empty gate, residue 200 cycles, BP=2 1500-cycle stall,
  forced-stall negative control).

## Results (files in results/)
| test | result |
|---|---|
| unit, 6 runs (BP 0/1/2 x HOLD 0/1) | PASS except n_bp2 = **designed demonstration**: hold ignored + 1500-cycle output stop -> buffer full -> whole packets discarded + flagged, no fragment, all delivered words bit-exact |
| unit, buggy `pocc` gate (negative control) | DEADLOCK caught (watchdog) |
| worst case h_bp2 | hold 17,723 cycles, total buffer peak 940/1019, header queue 52/62, 413 packets bit-exact, 0 discards |
| OOC gate (clock XDC) | 1 RAMB36, WNS +0.552 ns, 543 LUT (92 LUTRAM), 538 FF |
| full-core round 6, max input rate | **almost_full 0 in all 5 BP modes (v4.4: 132-162)**, gate refusals 0, flags 00 whole run, epoch lengths == reference. BP0 **PASS 52,193 records bit-exact** |
| full-core BP1-4 | **1-2 whole frames (16-32 records) differ from the reference**, epoch 1 frames 825-885, all else identical -- OPEN, see below |
| forced-stall control (circ_tready low 8 cycles) | up_stall set (flags 10), 3,578 records corrupted -> monitor works, defect real |
| rounds 4 and 5 | **INVALID** -- compiled into `work`, xelab read stale `xil_defaultlib` = old v4.4. Ignore. |

## OPEN -- first thing Monday
1. **v3hold experiment** (`bash run_v45_sims.sh build` then `v3hold`): same TB but the second DUT
   is ungated v3 (GATING=0) with output back-pressure -> the wrapper's input hold engages like on
   hardware. If v3 ALSO shows isolated 1-frame differences, the round-6 BP1-4 frames are
   pre-existing core behaviour under input hold (C20 family), not v4.5. Stopped at ~50% on
   2026-09-26 (power-off), no result. Hypothesis only until this runs.
2. Then: FROZEN_DESIGN_v4.md section C rewrite for v4.5, CONSTRAINTS rows, report addendum.
3. Build still gated on a green full-core sim.
