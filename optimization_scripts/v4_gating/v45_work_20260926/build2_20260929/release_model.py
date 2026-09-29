#!/usr/bin/env python3
"""Follow-up release analysis for tb_chan_multi runs (2026-09-30). Local only.

WRITTEN AFTER THE FIRST RUN. chk_chan_multi.py's check "only its own tone channels ever streamed" used a
fixed +500-frame release allowance (copied from chk_v4_core.py) and FAILED for ch0 (scenario same) and
ch12 (scenario diff, inst 1), which kept streaming 541 / 515 frames after their tones ended. That verdict
stays on record. This script replaces the guessed allowance with the detector's own rules and checks
the observed releases against them. It does not change the RTL or the original checker.

Rules, from chan_activity_det.v and FROZEN_DESIGN_v4.md section B:
  integrator  P += (|x|^2 - P) >> 6 per record (1 record per channel per frame)
  keep        P > Floor * T / 2, T = 2033/256 (line 269);  release HANG_TICKS ticks after keep drops
  Floor       min(Min_cur, Min_prev); every win_half ticks Min_prev <= Min_cur, Min_cur <= all-ones.
              -> a signal present for a whole half-window becomes the floor at the next roll and its
              channel releases one hang later: the documented trade-off "gap-free signals ... are
              absorbed after 1-2 s" (FROZEN_DESIGN_v4.md:42).
  sim values  TICK = 2^9 cycles, HANG_TICKS 4, win_half 16 -> rolls every 8192 cycles; the core takes
              16 cycles per frame here (from the mask log), so hang = 128 frames, half-window = 256.
Checks, per instance:
  A  strict crosstalk / leakage: every channel that ever streamed is one of that instance's own
     tones (no time allowance at all)
  B  per tone, release (mask bit clears, from ev.txt) is EITHER
       decay:      at or before t_keep + hang + 16 frames, where t_keep = first frame after the tone's
                   end at which the emulated P < Floor*T/2 (Floor = min P over noise-only frames), OR
       absorption: within 4 ticks + 256 cycles after a floor-window roll (cycle = 8192*n + offset,
                   offset measured as the release cycle modulo 512 consistency), with the tone present
                   during the whole half-window before that roll
  C  no packet carries a channel more than 22 frames (one packet) after that channel's release
usage: release_model.py <run_dir> <sched.json>"""
import json, os, sys
import numpy as np
d = sys.argv[1]; S = json.load(open(sys.argv[2]))
T = 2033 / 256.0; TICK = 512; HANG = 4; WIN = 16 * TICK; CPF = 16; LAT = 16
ev = [l.split() for l in open(os.path.join(d, "ev.txt"))]
res = []
def chk(n, ok, det=""): res.append((n, bool(ok), det))
for k in range(4):
    sk = S["inst"][k]
    tones = [t for t in sk["tones"] if t[1] > 100]
    own = {t[0] for t in tones}
    # mask history: [(cycle, frame, mask)]
    M = [(int(e[2]), int(e[3]) // 8, int(e[4], 16)) for e in ev if e[0] == "M" and e[1] == str(k) and e[4] != "xxxx"]
    recs = [l.split() for l in open(os.path.join(d, f"ds{k}.txt"))]
    n = len(recs) // 16; X = np.zeros((n, 16))
    for i in range(16 * n):
        a = int(recs[i][0], 16); re_, im = (a >> 16) & 0xFFFF, a & 0xFFFF
        re_ -= (re_ >> 15) << 16; im -= (im >> 15) << 16
        X[i // 16, int(recs[i][1])] = re_ * re_ + im * im
    P = np.zeros_like(X); p = np.zeros(16)
    for f in range(n): p = p + (X[f] - p) / 64.0; P[f] = p
    opened = {}; cur = []
    for l in open(os.path.join(d, f"out{k}.txt")):
        w, last = l.split(); cur.append(int(w, 16))
        if last == "1":
            m = cur[0] & 0xFFFF; kk = bin(m).count("1")
            for fr in range((len(cur) - 3) // kk): opened[cur[1] + fr] = opened.get(cur[1] + fr, 0) | m
            cur = []
    streamed = {c for m in opened.values() for c in range(16) if m >> c & 1}
    chk(f"A inst {k}: every streamed channel is one of its own tones (strict, no time allowance)", streamed <= own,
        f"streamed {sorted(streamed)}, own tones {sorted(own)}")
    t0 = min([t[2] for t in tones] + [S["NFR"]])
    for ch, a, f0, f1, o in tones:
        floor = P[300:t0, ch].min(); after = np.nonzero(P[f1:, ch] < floor * T / 2)[0]
        t_keep = f1 + int(after[0]) if len(after) else None
        on = [(c, f) for c, f, m in M if m >> ch & 1]; offs = [(c, f) for (c, f, m), (c0, f0_, m0) in zip(M[1:], M[:-1]) if (m0 >> ch & 1) and not (m >> ch & 1)]
        if not offs: chk(f"B inst {k} ch{ch}: released", False, "never released"); continue
        rc, rf = offs[-1]
        decay_ok = t_keep is not None and rf <= t_keep + HANG * TICK // CPF + LAT
        roll = (rc // WIN) * WIN                     # last roll at or before the release (rolls at multiples of WIN)
        absorb_ok = rc - roll <= HANG * TICK + 256 and (f0 * CPF) <= roll - WIN
        how = "decay" if decay_ok else ("floor absorption" if absorb_ok else "NEITHER")
        chk(f"B inst {k} ch{ch} (amp {a}, tone {f0}-{f1}): release explained by the detector rules", decay_ok or absorb_ok,
            f"released at cycle {rc} = frame {rf} (+{rf - f1} after tone end); decay model keep drop {t_keep}, "
            f"allowed <= {t_keep + HANG * TICK // CPF + LAT if t_keep else '?'}; last roll at cycle {roll} (+{rc - roll}) -> {how}")
        late = [f for f, m in opened.items() if m >> ch & 1 and f > rf + 22]
        chk(f"C inst {k} ch{ch}: nothing streamed more than one packet after release", not late, f"{len(late)} frames")
print(f"== {d}  follow-up release analysis (post-hoc, see header)")
for nm, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {nm}  {det}")
v = all(ok for _, ok, _ in res)
print(f"  RELEASE ANALYSIS VERDICT: {'PASS' if v else 'FAIL'}  ({sum(o for _, o, _ in res)}/{len(res)})")
sys.exit(0 if v else 1)
