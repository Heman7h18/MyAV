#!/usr/bin/env python3
"""Checker for tb_det_unit v4.4. Usage: chk_det_unit.py <H|L|Q> <det_out.txt>
Release model: hang 286 ticks + integrator decay (0.0684 dB/frame, 30 frames/tick) down to
keep = floor + 6 dB, floor ~ 1.2 dB below mean noise -> keep ~ mean + 4.8 dB.
Bar: CONSTRAINTS.md +/-50 ms = +/-41 ticks."""
import sys
scen, path = sys.argv[1], sys.argv[2]
last = {}
for ln in open(path):
    t, m, o = ln.split(); last[int(t)] = int(m, 16)
T = max(last); mk = []; cur = 0
for t in range(T + 1):
    cur = last.get(t, cur); mk.append(cur)
on = lambda t, c: bool(mk[t] >> c & 1)
first = lambda c, a, b: next((t for t in range(a, min(b, T + 1)) if on(t, c)), None)
off_after = lambda c, a: next((t for t in range(a, T + 1) if not on(t, c)), None)
DPT, BAR, KEEP = 0.0684 * 30, 41, 4.8
rel = lambda t_end, sig_db, keep=KEEP: t_end + (sig_db - keep) / DPT + 286
res = []
def chk(n, ok, d=""): res.append((n, bool(ok), d))
def release(c, t_end, sig_db, keep=KEEP):
    o = off_after(c, t_end); ex = rel(t_end, sig_db, keep)
    chk(f"release ch{c} within +/-50 ms of model", o is not None and abs(o - ex) <= BAR,
        f"off {o}, model {ex:.1f}, error {(o - ex) if o is not None else float('nan'):+.1f} ticks")
def only(allowed, a, b, name):
    stray = sorted({c for t in range(a, min(b, T + 1)) for c in range(16) if on(t, c) and c not in allowed})
    chk(name, not stray, f"stray {stray}")
if scen == "H":
    chk("A  ticks 150-195 mask == 0 (spur absorbed; carrier present from reset absorbed BY DESIGN)",
        all(mk[t] == 0 for t in range(150, 196)), f"mask@150={mk[150]:04x}")
    f4 = first(4, 195, 700); chk("B1 ch4 +50 dB on within 5 ticks of 200", f4 is not None and f4 <= 205, f"first {f4}")
    chk("B2 ch3/ch5 leakage and ch12 image never on", not any(on(t, c) for t in range(200, 950) for c in (3, 5, 12)))
    release(4, 600, 50)
    f9 = first(9, 995, 1100); gaps = [t for t in range(f9 or 1000, 2055) if not on(t, 9)] if f9 else ["never"]
    chk("D1 ch9 DMR 25/25 held through every gap", f9 is not None and f9 <= 1005 and not gaps, f"first {f9}, gaps {gaps[:4]}")
    release(9, 1775, 25, keep=10.4 - 1.2 + 6)          # floor lifted by the ch7 image (+10.4 dB)
    release(2, 1800, 25)
    chk("E1 ch11 (+5 dB) never on", not any(on(t, 11) for t in range(T + 1)))
    chk("E2 ch0 spur never on", not any(on(t, 0) for t in range(T + 1)))
    chk("E3 ch7 carrier present from reset never on (absorbed BY DESIGN)", not any(on(t, 7) for t in range(T + 1)))
    only({4, 9, 2}, 0, T + 1, "F  no other channel ever on")
else:
    f6 = first(6, 195, 400); chk("B1 ch6 +96 dB bursts on within 5 ticks of 200", f6 is not None and f6 <= 205, f"first {f6}")
    gaps = [t for t in range(f6 or 200, min(1690, T + 1)) if not on(t, 6)] if f6 else ["never"]
    chk("D1 ch6 held through every burst gap", f6 is not None and not gaps, f"gaps {gaps[:4]}")
    only({6, 13}, 0, T + 1, "F  no other channel EVER on (leakage/image at every burst onset" +
         (", ideal-isolation quantisation case)" if scen == "Q" else ", realistic -31..-49 dBc profile)"))
    if scen == "L":
        release(6, 1375, 96)
        chk("T1 thr=24 dB (1800-2100): ch13 +20 dB NOT on", not any(on(t, 13) for t in range(1800, 2100)))   # stimulus: 24 dB for 1800 <= tick < 2100
        f13 = first(13, 2100, 2400); chk("T2 thr back to 9 dB: ch13 on within 5 ticks", f13 is not None and f13 <= 2105, f"first {f13}")
        chk("T3 thr=0 written (1500-1800): clamped to 6 dB, no noise channel on", not any(on(t, c) for t in range(1500, 1800) for c in range(16) if c != 6))
        release(13, 2400, 20)
    else:
        chk("Q2 ch6 still held at end (release due ~1705 > end 1499)", on(T, 6))
for n, ok, d in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {d}")
print("  VERDICT:", "PASS" if all(ok for _, ok, _ in res) else "FAIL")
