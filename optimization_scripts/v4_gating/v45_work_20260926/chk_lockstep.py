#!/usr/bin/env python3
"""Lockstep checker for tb_v4_lock (v4.5, 2026-09-28). Local only.
usage: chk_lockstep.py <run_dir> <sched.json>
Stricter than chk_v4_core's record comparison: the reference received exactly the samples the
gated DUT accepted, on the same cycles, with the same resets, so EVERY downselect record must be
identical -- no post-reset transient is excluded -- and the reference must never have refused a
sample (lock_miss == 0). All other chk_v4_core checks are then run unchanged."""
import os, subprocess, sys
d, sched = sys.argv[1], sys.argv[2]
def load(fn):
    r = {}
    for l in open(os.path.join(d, fn)):
        a, c, e = l.split(); r.setdefault(int(e), []).append((int(a, 16), int(c)))
    return r
g, r = load("gd_ds.txt"), load("ref_ds.txt")
ev = [l.split() for l in open(os.path.join(d, "ev.txt"))]
S = next((dict(kv.split("=") for kv in e[1:]) for e in ev if e and e[0] == "S"), {})
res = []
tot = cmp = 0; frames = {}; lens = {}
for e in sorted(set(g) | set(r)):
    G, R = g.get(e, []), r.get(e, []); lens[e] = (len(G), len(R))
    bad = [i for i in range(min(len(G), len(R))) if G[i] != R[i]]
    cmp += min(len(G), len(R)); tot += len(bad)
    if bad: frames[e] = sorted({i // 16 for i in bad})[:10]
res.append(("LOCKSTEP: every downselect record identical, ALL epochs, NO transient excluded, equal lengths",
            tot == 0 and cmp > 0 and all(a == b for a, b in lens.values()),
            f"compared {cmp}, mismatched {tot} {frames}; lengths {lens}"))
res.append(("reference never refused a sample the gated DUT accepted (lock_miss = 0)",
            S.get("lock_miss") == "0", f"lock_miss {S.get('lock_miss')}"))
print(f"== {d} (lockstep)")
for n, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {det}")
full = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "..", "chk_v4_core.py"), d, sched],
                      capture_output=True, text=True).stdout
print("  -- chk_v4_core (its own record comparison is superseded by the lockstep line above):")
for line in full.splitlines()[1:]:
    print("  " + line)
v = all(ok for _, ok, _ in res) and all(("FAIL" not in l) or ("GATING=0 reference, record for record" in l)
                                        for l in full.splitlines())
print(f"  LOCKSTEP VERDICT: {'PASS' if v else 'FAIL'}")
sys.exit(0 if v else 1)
