# Constraints

Last reviewed: 2026-09-29 (v4.5 build 1 timing FAIL recorded) / 2026-09-28 by HemP (burst experiment: C21 = every input gap; C21 parked, v4.5 build approved; tree is now a local git repo) / Claude Code (drafted). Previous: 2026-09-28 (v4.5 zero-stall gate; lockstep; C21 logged), 2026-09-26 (v4.4 H1-H6; E3; C20)

The quality bar for this project, with numbers. Read this before writing or
changing any RTL, host code, build or flash step. **Do not weaken this file to
make a change pass** -- tightening is silent, loosening needs HemP's explicit
go-ahead and a line in the Exceptions table.

Scope note: since 2026-09-28 `/home/avgarde/MyAV` is a **local-only git repository**
(branch `main`, no remote, a pre-push hook refuses every push; bitstreams, captures,
waveforms and generated simulator/Vivado state are ignored; the three third-party
repositories inside it -- `fpga-uhd-3.15`, `pfb_channelizer_gen`, `dmrforhemanth` -- are
excluded and their local edits are saved under `nested_repos/` by `snapshot_nested.sh`).
The skill's diff-based floor guard
(`.claude/skills/constraint-driven-development/references/floor-guard.md`) can now run
against `git diff`; the floor is still also enforced by reading this file before acting.

## Floor (always enforced, no setup required)

Each rule is here because breaking it has already cost real time on this project.

| Rule | Why (evidence) |
|---|---|
| Flash the `.bin`, **never** the `.bit` | C9: the `.bit` wrote "successfully" and the FPGA fell back to the factory image (2026-09-08) |
| **One flash, one power cycle, nothing in between** | 3 back-to-back flashes left block control unreachable (2026-09-23) |
| Never pass `--taps` or `--mask` | 65,536-word file into a 512-word staging RAM, 9-bit wrapping pointer; unresolved hazard. The core self-configures |
| Never `conda activate` one UHD env on top of the other; never `LD_LIBRARY_PATH` | two libuhd variants in one process = segfault or silent corruption |
| Never disable, replace or MAC-spoof `enp0s25` (`d4:c9:ef:51:72:c9`) | it is the Xilinx licence HOSTID |
| `ethtool enp0s25` must read **1000 Mb/s** before any hardware session or flash | 100 Mb/s negotiations and link drops killed runs on 2026-09-08 |
| Check nothing holds the device first: `check_device_free.sh` (not `pgrep -x`) | `comm` truncation made `pgrep -x` a silent false negative during a flash |
| Every file change gets HemP's explicit go-ahead first | CLAUDE.md working style |
| No new RTL is built before its simulation checks below pass | a 2.5 h build is the most expensive thing in this project |
| `exp_shifter` stays **byte-identical** to the v3 baseline (md5 `3b2851bc04ef86e452cf6f6a96eafd79`) | HemP H6 2026-09-25: mode 0 only; the mode-switching version is shelved in `v4_gating/shelved_exp_modes/` |
| `avg_len` = **0**, tied in `chan_top` RTL (host writes cannot change it) | HemP D1 2026-09-25: absolute scaling; avg_len 128 is a per-antenna AGC that breaks array calibration and wraps at burst onset |
| **C20** -- the core's input must arrive in back-to-back bursts (<= 2 ce_clk cycles per sample inside a burst); never a steady trickle of >= 3 cycles per sample. Any testbench, and any future platform (RFSoC), must respect this until C20 is fixed | full-core sim 2026-09-25: same samples, reference (v3) core -- 1 or 2 cycles/sample give identical output, ch3 tone 31.8 dB above the other channels; 3, 4 or 6 cycles/sample give a different, identical-to-each-other output at 19.5 dB (tone smeared across all 16 channels), persistent, and NOT a start-up/tap-load artefact (same result with input starting at cycle 2000). Live hardware is believed safe because CHDR packets leave the input FIFO back-to-back (inference, not yet proven) |
| **C21** -- **every stop-and-restart of the core's input alters exactly one whole PFB frame** (16 records), in the v3 core itself: a plain gap between packets does it, and so does a wrapper input hold (to the core a hold IS a gap: `chan_top_2x_gated.v:105` `core_s_tvalid = s_axis_tvalid & ~hold & ~in_block`). Independent of where the gap starts in the 8-sample block and of gap length (300 and 2,000 cycles give bit-identical output). Therefore any test that compares two cores must feed them an identical input cadence (lockstep); a comparison against a reference with a different cadence is invalid. "Input-side stalls are safe" (2026-09-17) holds at tone-bin level only. **PARKED by HemP 2026-09-28** (option c): not fixed before the v4.5 build; v4.5 neither causes nor fixes it | v3hold experiment 2026-09-28 (`v45_work_20260926/results/v3hold_20260928/`): holds -> 53 / 59 runs of exactly 16 records. **Burst experiment 2026-09-28** (`results/v3burst_20260928/`, `tb_v3burst.v` + `chk_v3burst.py`, design reviewed adversarially first): no holds, 12,000 samples in 364- or 365-sample bursts with 2,000- or 300-cycle gaps -> **32 gaps, 32 altered frames, every run exactly 16 records**; positive control (1 sample / 3 cycles, the C20 regime) differs as required. Size: difference energy median 5.4 dB below the frame's own signal (2.0 .. 14.7 dB). **Hardware (inference: each 364-sample CHDR packet reaches the core as one burst): the working v3 image corrupts ~550 of 25,000 frames/s (2.2%), one bad sample in ~45.5 per channel.** Not proven: which output is correct (the continuous reference is not a golden model). Lead, unverified: `exp_shifter_2048Mmax_16iw_256avg_len.v:147` samples the CIC output bus on clock time without its valid. Root cause (same family as C20) open |
| This file does not get weakened to make a change pass | -- |

## Enforced with numbers -- activity-gated streaming (Tier 1)

Every row names what produces the verdict. "pending" = the checker is built as
part of the Tier 1 work; until it exists the row is an aspiration, not a gate.

| Dimension | Rule | Why this number | Checked by | Runs at |
|---|---|---|---|---|
| Detector behaviour | 3 scenario runs (high noise; low-noise realistic leakage; low-noise ideal isolation) all PASS: spur absorbed, strong tone only, leakage/image never on at any onset, DMR held through gaps, weak signal never on, threshold change + clamp, release within +/-50 ms of the hang+decay model | a false channel streams wasted data; a dropped one loses voice | `v4_gating/tb_det_unit.v` + `gen_det_stim.py` + `chk_det_unit.py` | sim, before build |
| Gate framing | every packet header valid, every payload word bit-exact at its (frame, channel), F within 1..min(22,349/k), a packet at every active frame and none when quiet, W1 = gate frame count, no fragment after a reset, **input stall = 0 (v4.5; was <= 5)**, no buffer overflow / discard (W2 flag bit 3 never set), run finishes with the gate fully drained (timeout or deadlock = FAIL) | a malformed packet desynchronises the host | `v4_gating/tb_gate_unit.v` + `chk_gate_unit.py`, run **BP=0, 1, 2 with HOLD=0 and HOLD=1** (HOLD=1: 100% input obeying backlog_hold 200 cycles late). Exception by design: HOLD=0 BP=2 must show whole-packet discard + flags, no fragment. Negative control: `v45_work_20260926/chan_pkt_gate_BUGGY_pocc.v` must DEADLOCK. v4.5 status 2026-09-26: all PASS | sim, before build |
| (shelved) exp_shifter modes, exhaustive | Mode 1: every 16-bit I/Q x BLK_EXP 0..7 identical to the original wherever it does not wrap, correct-sign clamp where it does, `sat_event` exactly on clamps. Mode 2: output == raw mantissa exactly. Negative control: the original must show wraps | any single wrong sample corrupts IQ for AoA/AI downstream | `v4_gating/tb_exp_unit.v` + `chk_exp_unit.py` | sim, before build |
| No upstream stall (v4.4 FAILED at max rate 2026-09-25. **v4.5 zero-stall gate: PASS 2026-09-28, lockstep, all 5 BP modes, 55,265 records each, 0 mismatched, lock_miss 0, flags 00; forced-stall control FAILED as required** -- evidence `v45_work_20260926/results/lockstep_20260928/`) | `downselect` `almost_full` never asserts, any pattern, at the core's MAX input rate; the gate never refuses a record; sticky `up_stall` (gate_flags[4]: circ_buffer / xfft / downselect refused) never set, OR-accumulated over the whole run; **LOCKSTEP: the gated core's downselect records == a GATING=0 reference fed exactly the samples the gated core accepted, on the same cycles, with the same resets -- record for record, ALL epochs, NO post-reset transient excluded, equal epoch lengths, lock_miss = 0** (HemP 2026-09-28; replaces the old non-lockstep comparison with a 64-frame exclusion, which C21 makes fail even for v3); forced-stall control (`+FSTALL=30000`) MUST set up_stall and fail | circ_buffer drops samples when its output stalls (known theseus defect) -- round 1 of the full-core sim hit exactly this | `v4_gating/tb_v4_core.v` + `chk_v4_core.py` (lockstep since 2026-09-28), BP 0-4 + FSTALL control | sim, before build |
| Pure silence, sim | After every signal is off and its hang has expired: **0 packets** until the next signal; the gate counts frames (RB 134) throughout | same rule as the HW rows, proven before the build | `v4_gating/tb_v4_core.v` + `chk_v4_core.py` | sim, before build |
| Packet size | Every packet <= 352 records | 4*PL+8 <= 1472 B MTU (PL <= 366); 352 = today | TB assertion + sticky RB flag | sim, HW |
| Timing | `ce_clk` and `bus_clk` WNS >= 0 ns (and the global WNS/WHS; a failing path in logic we do not use still fails the rule) | "All user specified timing constraints are met" or no flash. v4.5 build 1 (2026-09-28) FAILED: bus_clk -0.094 ns -> not flashed | Vivado timing report (**external**); also check every report is newer than the launch and `build/` holds a fresh .bin (the builder copies stale outputs and exits 0 on failure) | build |
| HW regression, en=0 | Both streams **400,109 rec/s**, 0 overflow, 0 timeout, 20 s | the v3 measured result | `rx_channelize_multi_v4 --inst 0,1 --ant 0,2` (pending) | HW |
| Empty band (**pure silence**) | **0 packets** on the stream -- no heartbeat, no header-only packet, nothing -- AND RB 134 FRAME_COUNT advancing at 2 x fs / 16 frames/s | HemP H3 2026-09-25: nothing is sent when no channel is active; FRAME_COUNT is how an idle band is told apart from a dead link | v4 per-second log: packets/s and FRAME_COUNT delta (pending) | HW |
| Single transmitter | Mask == keyed channel only; release after hang +/- 50 ms | hang default 350 ms is HemP's proven GRC value | v4 per-second log (pending) | HW |
| No-RF instances (**pure silence**) | Inst 1 and 3 (no RF on the 2942): **0 packets** for the whole run, FRAME_COUNT advancing | negative control -- a detector that fires here is detecting nothing | v4 per-second log (pending) | HW |
| DMR voice | Intelligible audio through the **on-disk** `chan16_voice_decoder_dsd.grc` (md5 ad1d01d4) | the project deliverable | HemP listening (**external**) | HW |

## Measured, not yet enforced (ratchets)

| Metric | Today | Direction |
|---|---|---|
| Soak, 2 streams, v3 image | 6 h pass (reported by HemP 2026-09-23 night; no log on disk) | must not fall when gated |
| Onset loss, gated | not measured | record; must not exceed integration time + 1 packet |
| False detections per hour, empty band | not measured | record from first gated soak; must not rise |
| `bus_clk` slack | +0.055 ns (v3); **-0.094 ns v4.5 build 1 (2026-09-28, FAILED; all 37 endpoints in stock PCIe DMA RX logic)** | has fallen with every addition; now below 0 -- build 2 must recover it without an exception |
| `ce_clk` slack | +0.120 ns (v3); +0.006 ns v4.5 build 1 | watch -- 6 ps left |
| BRAM | 578 tiles, 72.70% (v3) | must not grow for Tier 1 beyond E3 (detector: 0 BRAM; gate: 1 RAMB36 per instance = +4) |

## Exceptions

| ID | Rule | Path | Reason | Owner | Expires |
|---|---|---|---|---|---|
| E2 (SUPERSEDED 2026-09-25 by H6: exp_shifter kept at v3) | en=0 "bit-identical to v3" | exp_shifter left-shift arms | HemP D2 2026-09-25: v4 implements EXP_MODE 1 (saturate) and 2 (raw+exponent) only; mode 0 (wrap) stays in v3 | HemP | permanent for v4 |
| E3 | BRAM ratchet "must not grow for Tier 1" | `chan_pkt_gate` packet buffer, `(* ram_style = "block" *)` | HemP 2026-09-25: BRAM, not LUT memory (704 LUTs/instance), to avoid LUT-memory timing/routing risk; cost 1 RAMB36 x 4 = 578 -> 582 tiles (73.2%) | HemP | permanent for v4 |
| E4 | full-core "records == GATING=0 reference (64-frame post-reset transient excluded)" | `tb_v4_core.v` / `chk_v4_core.py` reference comparison | HemP 2026-09-28: replaced by LOCKSTEP (reference fed exactly the samples the gated core accepted, same cycles, same resets; NO transient excluded; lock_miss = 0). Reason C21: the core's output depends on input holds, so a reference with a different cadence differs even for v3 (v3hold experiment). Lockstep cannot see core faults common to both DUTs -- those are C20/C21, tracked separately. Negative control (+FSTALL) must fail | HemP | permanent for v4 |
| E1 | "RTL changes ruled out, host-side only" (HANDOFF 2026-09-21) | activity-gated streaming only | a masked channel is invisible to the host, so detection must be in the FPGA | HemP (decided 2026-09-24) | 2026-10-18 (licence expiry) |
