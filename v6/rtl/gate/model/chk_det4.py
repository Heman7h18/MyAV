"""v6 block 4 -- checker for tb_det4 (detector at M = 4). Usage: chk_det4.py <H4|L4|Q4|P4> <det4_out.txt> [FPT]
The v5 checker's rules (optimization_scripts/v4_gating/chk_det_unit.py) on 4 channels. Release model as v5: hang 286
ticks + integrator decay (0.0684 dB per frame, FPT frames per tick) down to keep = floor + 6 dB, floor ~1.2 dB below
the mean noise -> keep ~ mean + 4.8 dB. Bar: +/-50 ms = +/-41 ticks (CONSTRAINTS.md). Turn-on bar: 5 ticks."""
import sys

scen, path = sys.argv[1], sys.argv[2]
FPT = int(sys.argv[3]) if len(sys.argv) > 3 else 120
last = {}
for ln in open(path):
    t, m, o = ln.split()
    last[int(t)] = int(m, 16)
T = max(last) if last else 0
mk, cur = [], 0
for t in range(T + 1):
    cur = last.get(t, cur)
    mk.append(cur)
on = lambda t, c: bool(mk[t] >> c & 1)
first = lambda c, a, b: next((t for t in range(a, min(b, T + 1)) if on(t, c)), None)
off_after = lambda c, a: next((t for t in range(a, T + 1) if not on(t, c)), None)
DPT, BAR, KEEP = 0.0684 * FPT, 41, 4.8
rel = lambda t_end, sig_db, keep=KEEP: t_end + max(sig_db - keep, 0) / DPT + 286
res = []


def chk(n, ok, d=""):
    res.append((n, bool(ok), d))


def release(c, t_end, sig_db, keep=KEEP):
    o = off_after(c, t_end)
    ex = rel(t_end, sig_db, keep)
    chk("release ch%d within +/-50 ms of model" % c, o is not None and abs(o - ex) <= BAR,
        "off %s, model %.1f, error %s ticks" % (o, ex, ('%+.1f' % (o - ex)) if o is not None else 'nan'))


def only(allowed, a, b, name):
    stray = sorted({c for t in range(a, min(b, T + 1)) for c in range(4) if on(t, c) and c not in allowed})
    chk(name, not stray, "stray %s" % stray)


chk("log covers the run", T >= {"H4": 2100, "L4": 2700, "Q4": 1400, "P4": 2300, "I4": 1750}[scen], "last tick %d" % T)
if scen == "H4":
    chk("A  ticks 150-195 mask == 0 (DC spur in ch0 and ch2 carrier present from reset absorbed BY DESIGN)",
        all(mk[t] == 0 for t in range(150, 196)), "mask@150=%x" % mk[150])
    f1 = first(1, 195, 700)
    chk("B1 ch1 +50 dB on within 5 ticks of 200", f1 is not None and f1 <= 205, "first %s" % f1)
    chk("B2 ch0 / ch2 leakage (-31 dBc) and ch3 image (-20 dB) never on while ch1 is on",
        not any(on(t, c) for t in range(200, 950) for c in (0, 2, 3)))
    release(1, 600, 50)
    f3 = first(3, 995, 1100)
    gaps = [t for t in range(f3 or 1000, 2055) if not on(t, 3)] if f3 else ["never"]
    chk("D1 ch3 DMR 25/25 on within 5 ticks of 1000 and held through every gap", f3 is not None and f3 <= 1005 and not gaps,
        "first %s, gaps %s" % (f3, gaps[:4]))
    release(3, 1775, 25)
    chk("E1 ch1 +5 dB (1000-1800) never on", not any(on(t, 1) for t in range(1000, T + 1)))
    chk("E2 ch0 spur never on", not any(on(t, 0) for t in range(T + 1)))
    chk("E3 ch2 carrier present from reset never on (absorbed BY DESIGN)", not any(on(t, 2) for t in range(T + 1)))
    only({1, 3}, 0, T + 1, "F  no other channel ever on")
elif scen == "I4":
    f0, f2, f3 = first(0, 195, 600), first(2, 195, 600), first(3, 995, 1400)
    chk("I1 ch0 +50 dB on within 5 ticks of 200", f0 is not None and f0 <= 205, "first %s" % f0)
    chk("I2 ch2 +35 dB (15 dB below ch0; ch2 is its own mirror) on within 5 ticks of 200", f2 is not None and f2 <= 205, "first %s" % f2)
    chk("I3 ch3 +50 dB on within 5 ticks of 1000", f3 is not None and f3 <= 1005, "first %s" % f3)
    chk("I4 ch1 (the -20 dB image of ch3) never on", not any(on(t, 1) for t in range(T + 1)))
    release(0, 600, 50)
    release(2, 600, 35)
    release(3, 1400, 50)
    only({0, 2, 3}, 0, T + 1, "F  no other channel ever on")
elif scen == "P4":
    for k in range(4):
        a, b = 200 + 550 * k, 400 + 550 * k
        fk = first(k, a - 5, b)
        chk("P%d ch%d alone: on within 5 ticks of %d" % (k, k, a), fk is not None and fk <= a + 5, "first %s" % fk)
        chk("P%d mask == only ch%d from on to %d" % (k, k, b), fk is not None and all(mk[t] == 1 << k for t in range(fk, b)),
            "masks seen %s" % sorted({mk[t] for t in range(fk or a, b)}))
        release(k, b, 30)
    only({0, 1, 2, 3}, 0, T + 1, "F  (all channels allowed)")
    chk("P  no channel on before tick 195", all(mk[t] == 0 for t in range(0, 195)))
else:
    f1 = first(1, 195, 400)
    chk("B1 ch1 +90 dB bursts on within 5 ticks of 200", f1 is not None and f1 <= 205, "first %s" % f1)
    gaps = [t for t in range(f1 or 200, min(1375 + 286, T + 1)) if not on(t, 1)] if f1 else ["never"]     # end of bursts + hang
    chk("D1 ch1 held through every burst gap (to the last burst end + hang)", f1 is not None and not gaps, "gaps %s" % gaps[:4])
    only({1}, 0, 1800, "F  no other channel on before tick 1800 (leakage / image at every burst onset" +
         (", ideal isolation)" if scen == "Q4" else ", -31..-35 dBc leakage + -20 dB image)"))
    only({1, 2} if scen == "L4" else {1}, 1800, T + 1, "F2 after tick 1800 only the ch2 threshold-test tone (L4) / nothing new (Q4)")
    if scen == "L4":
        release(1, 1375, 90)
        chk("T1 thr = 24 dB (1800-2100): ch2 +20 dB NOT on", not any(on(t, 2) for t in range(1800, 2100)))
        f2 = first(2, 2100, 2400)
        chk("T2 thr back to 9 dB: ch2 on within 5 ticks", f2 is not None and f2 <= 2105, "first %s" % f2)
        chk("T3 thr = 0 written (1500-1800): clamped to 6 dB, no noise channel on",
            not any(on(t, c) for t in range(1500, 1800) for c in range(4) if c != 1))
        release(2, 2400, 20)
    else:
        chk("Q2 ch1 still held at end (release due after the end)", on(T, 1))
for n, ok, d in res:
    print("  %s  %s  %s" % ('PASS' if ok else 'FAIL', n, d))
print("  VERDICT:", "PASS" if all(ok for _, ok, _ in res) else "FAIL")
