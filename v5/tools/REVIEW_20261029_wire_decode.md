# v5_wire_decode.py -- doubt-driven review record (2026-10-29)

HemP's request: a terminal tool showing every bit of what the X310 puts on the Ethernet cable
(like `tcpdump ... | python3 host_v4/v45_wire_decode.py` on the old laptop). Single model, 3 adversarial cycles;
cross-model skipped (HemP's standing preference). host_v4/v45_wire_decode.py unchanged.

## Cycle 1 (first version) -- 3 blockers, all fixed
- lag indicator could never fire; capture drops reported as gate-rule failures; help claimed it "cannot affect the host".
- print budget: normal packets crowded out problem packets -> separate budgets.

## Cycle 2 -- 2 blockers + 6 should-fix + 10 minor, all fixed (checked against chan_pkt_gate.v / v4_reconstruct.hpp)
- B1 unflagged W1 jump with continuous seqs (an FPGA rule break) was a GAP + PASS -> RULE; flag X discard explains a jump.
- B2 a lost D-flag packet inflated "missing" (225,281 for 1) -> missing comes from the CHDR seq only.
- S1 the CHDR seq does NOT restart at an epoch change (framer seq, cleared only by a new streamer) -> tracked across.
- S2 early close on a whole frame (F < min(fcap, floor(349/k))) must be followed by O -> `--fcap` (default 22).
- S3 live: libpcap batches -> `--immediate-mode` in the commands + 1.5 s grace on the silence timer.
- S4 non-A5 data no longer fails GATE RULES (NOT GATE DATA line); S5 help text; S6 corrupt pcap length bounded.
- minor: truncated packets, per-antenna silence, short partial seconds, --rate check, --bits IPv4/UDP fields,
  non-IPv4 / fragments counted, duplicates, ce_rst W1 reset, empty input exit 2, VLAN bytes.

## Cycle 3 -- 1 blocker + 6 should-fix + 2 minor, all fixed, NOT re-reviewed (3-cycle bound)
- B: a 4095 -> 0 CHDR wrap early in an epoch was taken as a restart -> restart needs cseq 0 AND gate seq 0 AND
  (new epoch OR W1 went back).
- gate seq must agree with the CHDR gap (mod 256), else RULE "lost INSIDE the FPGA".
- W1 jump with continuous seqs: RULE if < 4096 x min(fcap, 21) frames; otherwise "cannot tell" (>= 4096 lost OR unflagged
  skip), counted as 4096, named in the GATE RULES line.
- missing is a LOWER bound everywhere ("at least", "coverage <="): each gap can hide 4096 x n more.
- truncated / non-A5 packets in a gate stream book their CHDR seq (no false wire loss after them); non-A5 there = RULE.
- reorder in the capture is not a RULE; a duplicated flagged packet counts its flag once.

## Accepted trade-offs
- A restart (new epoch, gate seq 0) whose first packet happens to carry CHDR seq 0 hides a loss right before it (1/4096).
- Missing packets cannot be attributed to wire vs NIC vs capture by this tool; tcpdump's counters on exit do that.
- Speed ~60 k one-channel / ~50 k all-open packets/s (i5-12400F); 40-50 MS/s sends 230-600 k/s -> live coverage < 100 %.

## Evidence
- `--selftest` 28/28 PASS; all 25 reviewer captures (scratchpad review2/ review3/) give the right verdicts.
- Live-pipe test with a fake tcpdump stream (packets, 3 s silence, packets): per-second lines kept coming.
- NOT yet run on a real capture (needs HemP's sudo).
