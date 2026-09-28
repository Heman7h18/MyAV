#!/usr/bin/env python3
"""chk_v3burst.py -- burst-mode experiment checker (2026-09-28). Local only.

Compares the downselect records of the two ungated v3 cores in tb_v3burst:
  ref_ds.txt : u_ref, input offered continuously
  gd_ds.txt  : u_gd, same samples in bursts of BURST with GAP idle cycles between
Line format of both: "<data hex> <channel> <epoch>".

Reports: record counts, channel round-robin integrity, mismatched records, runs of
consecutive mismatches (length and frame), and the phase of each mismatched frame
relative to the 364-sample packet grid (a gap-triggered effect clusters at one phase).
If the streams desynchronise, it looks for a small record offset that re-aligns them.

usage: chk_v3burst.py <run dir> [--burst 364] [--gaps N] [--records N] [--expect-diff] [--vs <other run dir>]
  --gaps N      : n_gaps in the summary must equal N (proves the GAP plusarg took effect)
  --records N   : both cores must deliver exactly N downselect records
  --vs DIR      : also compare this run's gd_ds.txt with DIR's gd_ds.txt (gap-length saturation)
  --expect-diff : positive control; the verdict is PASS only if differences ARE found
"""
import sys, re, collections

def load(p):
    out = []
    with open(p) as f:
        for ln in f:
            t = ln.split()
            if len(t) >= 2: out.append((t[0], int(t[1])))
    return out

def main():
    a = sys.argv[1:]
    if not a: print(__doc__); sys.exit(2)
    d = a[0].rstrip("/"); burst = 364; expect = "--expect-diff" in a
    if "--burst" in a: burst = int(a[a.index("--burst") + 1])
    ngaps = int(a[a.index("--gaps") + 1]) if "--gaps" in a else None
    nrec = int(a[a.index("--records") + 1]) if "--records" in a else None
    vs = a[a.index("--vs") + 1].rstrip("/") if "--vs" in a else None
    ref, gd = load(d + "/ref_ds.txt"), load(d + "/gd_ds.txt")
    ev = open(d + "/ev.txt").read()
    fails = []
    print(f"== {d}")
    m = re.search(r"^S .*$", ev, re.M)
    if not m: print("FAIL no summary line (timeout or deadlock):", ev.strip().splitlines()[-1:]); sys.exit(1)
    S = dict(kv.split("=", 1) for kv in m.group(0).split()[1:] if "=" in kv)
    print("summary: " + " ".join(f"{k}={S.get(k)}" for k in ("cyc", "r_idx", "g_idx", "hold_cyc", "n_gaps", "af_ref", "af_gd", "fifo_peak", "r_ovf", "g_ovf")))
    for k in ("af_ref", "af_gd", "r_ovf", "g_ovf"):
        if S.get(k) not in ("0", None): fails.append(f"{k}={S[k]}")
    if not expect and S.get("hold_cyc") != "0": fails.append(f"hold_cyc={S['hold_cyc']} (a hold, not a plain gap, occurred)")
    print(f"records: ref {len(ref)}  gd {len(gd)}")
    if ngaps is not None and S.get("n_gaps") != str(ngaps): fails.append(f"n_gaps={S.get('n_gaps')} expected {ngaps} (GAP plusarg not in effect?)")
    if nrec is not None:
        for name, s_ in (("ref", ref), ("gd", gd)):
            if len(s_) != nrec: fails.append(f"{name} delivered {len(s_)} records, expected {nrec}")
    # stimulus sanity: an unloaded $readmemh gives all-X data, which would compare 'equal'
    for name, s_ in (("ref", ref), ("gd", gd)):
        xz = sum(1 for dat, _ in s_ if re.search(r"[xzXZ]", dat))
        if xz: fails.append(f"{name}: {xz} records contain x/z")
        if len({dat for dat, _ in s_}) < 100: fails.append(f"{name}: only {len({dat for dat, _ in s_})} distinct values (stimulus not loaded?)")
    for name, s in (("ref", ref), ("gd", gd)):
        bad = sum(1 for i, (_, ch) in enumerate(s) if ch != i % 16)
        if bad: fails.append(f"{name} channel round-robin broken at {bad} records")
    if len(ref) != len(gd): fails.append(f"record counts differ ({len(ref)} vs {len(gd)})")
    n = min(len(ref), len(gd))
    mis = [i for i in range(n) if ref[i][0] != gd[i][0]]
    print(f"mismatched records: {len(mis)} of {n}")
    if mis:
        runs, st, pv = [], mis[0], mis[0]
        for i in mis[1:]:
            if i != pv + 1: runs.append((st, pv)); st = i
            pv = i
        runs.append((st, pv))
        lens = collections.Counter(e - s + 1 for s, e in runs)
        print(f"runs: {len(runs)}  lengths {dict(sorted(lens.items()))}")
        frames = sorted({i // 16 for i in mis})
        print("first frames:", frames[:20])
        # 8 input samples per frame (M/2 hop): frame f ~ input sample 8f (+ fixed latency)
        ph = collections.Counter((f * 8) % burst for f in frames)
        top = ph.most_common(5)
        print(f"frame phase vs {burst}-sample packet grid (8f mod {burst}), top: {top}  distinct: {len(ph)}")
        if S.get("n_gaps") not in (None, "0"):
            print(f"mismatch runs per gap: {len(runs)} / {S['n_gaps']} = {len(runs) / int(S['n_gaps']):.2f}")
        # desync: the tail still differs 2,000 records after the first mismatch -> try whole-frame shifts
        tail = [i for i in mis if i >= mis[0] + 2000]
        if len(tail) > 1000:
            print("NOTE differences persist >2,000 records after the first one -> possible desync; trying record shifts of +/-128")
            j0 = mis[0] + 2000
            for off in [k for k in range(-128, 129) if k]:
                seg = [(i, i + off) for i in range(j0, min(n, j0 + 4000)) if 0 <= i + off < len(gd)]
                if seg and sum(ref[i][0] == gd[k][0] for i, k in seg) > 0.99 * len(seg): print(f"  re-aligns at gd offset {off:+d} records (records dropped/added)"); break
            else: print("  no shift in +/-128 records re-aligns the streams")
    if vs:
        o = load(vs + "/gd_ds.txt"); k = min(len(o), len(gd))
        d2 = sum(1 for i in range(k) if o[i][0] != gd[i][0])
        print(f"vs {vs}: gd records {len(gd)} vs {len(o)}, {d2} differ")
    found = bool(mis) or len(ref) != len(gd)
    if expect:
        verdict = "PASS" if found and not [f for f in fails if not (f.startswith("record counts") or "delivered" in f)] else "FAIL"
        print(f"positive control: differences {'FOUND' if found else 'NOT found'} (must be found)")
    else:
        if mis: fails.append(f"{len(mis)} mismatched records")
        verdict = "FAIL" if fails else "PASS"
    for f in fails: print("FAIL", f)
    print("VERDICT", verdict)
    sys.exit(0 if verdict == "PASS" else 1)

if __name__ == "__main__":
    main()
