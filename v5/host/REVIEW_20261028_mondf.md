# Review record — MON / DF modes + start telemetry + option D (2026-10-28)

HemP's decisions on 2026-10-28:
- "go with D + MON + DF using your defaults".
- "base on _indiv".
- "skip cross-model".
- Option C (C1 + C2 + C3, plus a simulation and a common release) comes later.

Defaults used:
- MON dwell of 1 s or more, with the FPGA detector left on.
- Look lists taken from `monitoring_sim.html`, filtered to the SBX range (400–4400 MHz) and to a 1 GbE budget.
- On the 2942, DF gives only the timing check; angle of arrival waits for the 2945.

The changes were reviewed with doubt-driven development: a fresh-context, single-model adversarial reviewer. Cross-model review was skipped on HemP's instruction.

## Cycle 1: 2 blockers, 7 should-fix, 10 minor

| # | Finding | Action |
|---|---|---|
| B1 | The GUI verdict said PASS when a chain's start was never seen. The T line was sent even when observe() failed, and the GUI defaulted a missing offset to 0. | **Fixed.** The T line now carries `ok=`. The verdict needs ok=1, a non-zero frame counter on every chain, and an offset when there is more than one chain. Negative control added. |
| B2 | The link budget summed the *requested* BW, but the DDC runs at 200 MHz / round(200 MHz / BW), up to 16.7 % more. | **Fixed.** `v5::ddc_rate()` is now used in every sum (look, bw, mode df, --rate). Unit test + CLI case `--rate 57.2e6` x 2 on 10G is refused. |
| S1 | `mode df` switched the mode before the restart and kept it when the restart failed. | **Fixed.** On a failed or expired restart the previous mode and look lists come back. |
| S2 | Race: the main loop read MON, then `mode df` won the lock, then `hop()` restarted one chain alone in DF. | **Fixed.** `hop_locked` refuses unless MON and asks for a coherent restart instead. |
| S3 | A long look list was cut at 511 bytes (the deadline was lost and the last item could be wrong). | **Fixed.** 8 kB buffer; a truncated command is refused. |
| S4 | Re-alignment after MON (rates far apart) could pad millions of frames, i.e. GBs of memory. | **Fixed.** The pad is capped at 262,144 frames; above that the existing WARN path is used and A-B pairs are unaffected. |
| S5 | A failed look hop advanced the index; a single look was never retried; the L line said ok=1 with START_NOT_SEEN. | **Fixed.** The same look is retried after 1 s, and ok reflects whether the start was seen. |
| S6 | The verdict kept showing PASS after a MON single-chain hop. | **Fixed.** An L line, or an R line with `chain=`, after the T line makes the verdict "n/a"; a silent host also makes it "n/a". Test added. |
| S7 | The delay block called `np.roll` on an uncapped buffer on every call (33M samples at 66.67 MS/s). | **Fixed.** Ring buffer capped at 2^18; reset after a 0.5 s input gap. |
| minor | late_err counted the aborted tries. | **Fixed.** Ignored when tries > 1, and shown as "(incl. N aborted tries)". Test added. |
| minor | `bw` read the look lists without the group lock. | **Fixed.** |
| minor | Dead `return` in `alerts()`. | **Fixed.** |
| minor | DF: chain B's plots use BW B. | **Fixed.** Alert "set BW B = BW A". |
| minor | DF → MON did not re-send B's LO/BW or the look lists. | **Fixed.** Test added. |
| minor | `lo=` / `rate=` in the T line are UHD host values, not device reads. | **Accepted.** The GUI does not show them as [FPGA]. |
| minor | `in_radio_by` on a 2945 with two ports per radio. | **Accepted, unverified.** One read per radio. |
| minor | Group lock held across back-to-back hops. | **Accepted.** Dwell of 1 s or more, at most 4 chains. |
| minor | A look that keeps failing uses up --auto-max and stops the group. | **Accepted.** Same budget as before. |
| minor | Any MON hop stops the A-B pairs until the next coherent start. | **Accepted.** Pairs are meaningless in MON. |
| minor | No fake-device test of Group::hop / scan_tick. | **Accepted.** To be covered by the hardware test. |

## Cycle 2 (fixes reviewed): 0 blockers, 5 should-fix, 9 minor

| # | Finding | Action |
|---|---|---|
| S-A | A failed `mode df` had already set the DF rate on every chain, so the restored look lists could exceed the link. | **Fixed.** Look lists come back only if they still fit at the CURRENT rates, otherwise they are dropped. The reply warns that LO/BW may already be DF's. |
| S-B | The auto-restart budget was counted once per main-loop pass, not once per MON hop; a refused hop also counted. | **Fixed.** One budget entry per hop; a refused hop is not counted. |
| S-C | The verdict relied on R/L lines, which the metadata queue / PUB high-water mark can drop. | **Fixed.** Every chain's live S line must still show this start's T (in ticks), be running, and have no fault; otherwise "n/a". Test with a lost hop line. |
| S-D | The verdict stayed PASS after STOP, a failed restart or a FAULT. | **Fixed** by the S-C check (test: STOP gives "n/a"). |
| S-E | The delay estimate was fitted across restarts and channel changes. | **Fixed.** The block resets on an xch change (new `xch` parameter) and on an 80 ms gap in the pair stream. |
| M1 | DF verdict never compared LO/rate between chains. | **Fixed.** Different LOs or rates in DF give NOT PROVEN (test). |
| M4 | The delay block's fs used the requested BW. | **Fixed.** fs = the real DDC rate x 2 / 16. |
| M5 | A pad is quadratic to emit. | **Fixed.** Cap lowered to 16,384 frames. |
| M6 | A late MON hop doubled the group's start margin. | **Fixed.** Hops use their own Timing. |
| M2 | A failed look hop is retried by the main loop without tune/lock. | **Accepted.** The next scheduler pass re-hops to the look in 1 s. |
| M3 | late_err is ignored when tries > 1. | **Accepted.** A late final start is refused by the radio, so ok=0 catches it; unverified for two ports on one radio (2945). |
| M7 | A MON group start at different rates gives a meaningless fc offset. | **Accepted.** The verdict then reads NOT PROVEN, which is honest for MON. |
| M8 | A fast MON/DF toggle can send stray per-chain commands. | **Accepted.** The host refuses them in DF. |
| M9 | Test gaps (S1-S3, R-line half of S6, OneIo index mapping). | **Accepted.** Covered by the hardware test. |

Cycle-2 fixes are covered by tests but were not re-reviewed (stopped after 2 cycles; no blocker in cycle 2).

## Evidence
- Final offline gate `v5/host/results/20261028_142629`: ALL EXPECTATIONS MET (after cycle 1: `20261028_140808`).
  - Unit: 151 checks, also under ASan + UBSan.
  - CLI cases, including `--mode` and the 57.2e6 budget case.
  - Old operator GUI test: 32/32.
  - Delay self-test: PASS.
  - MON/DF GUI test: 43/43.
- **Not yet run on hardware.**
