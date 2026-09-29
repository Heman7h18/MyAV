#!/usr/bin/env python3
"""Checker for tb_pcie_rx_pipe (exception E5, 2026-09-29). Local only.
usage: chk_pcie_rx_pipe.py <run_dir> <stim.json> [--expect-fail]
Pass criterion (written before the first run): u_a (PIPELINE NONE, stock) and u_b (PIPELINE IN,
E5) deliver IDENTICAL output word sequences, phase by phase, and both equal an independent model
of the slice (cvita_chunker padding to frame_size with all-ones, data_swapper_64 lane swap,
sample gate dropping everything while disabled, chunker error state discarding the rest of a
phase until the next clear). Coverage must show the back-pressure reached the changed logic.
--expect-fail: negative control -- exit 0 only if the run FAILS the equivalence checks."""
import json, os, sys

d, js = sys.argv[1], sys.argv[2]
expect_fail = "--expect-fail" in sys.argv
st = json.load(open(js))
PAD = 0xFFFFFFFFFFFFFFFF

def swap(w, s):
    if s & 4: w = ((w & 0xFFFFFFFF) << 32) | (w >> 32)
    if s & 2:
        h = [(w >> (16 * i)) & 0xFFFF for i in range(4)]          # h[0] = bits 15:0
        w = h[2] << 48 | h[3] << 32 | h[0] << 16 | h[1]
    if s & 1:
        b = [(w >> (8 * i)) & 0xFF for i in range(8)]
        w = sum(b[i ^ 1] << (8 * i) for i in range(8))
    return w

model = {}
for p, (c, pks) in enumerate(zip(st["phases"], st["packets"])):
    out, err = [], False
    for pk in pks:
        if err: continue
        L = pk["L"]; alen = ((L + 7) & 0xFFFF) >> 3
        if alen > c["fs"] or alen == 0: err = True; continue
        ws = [int(w, 16) for w in pk["words"]]
        ws += [PAD] * (c["fs"] - len(ws))
        if c["en"]: out += [swap(w, c["swap"]) for w in ws]
    model[p] = out

def load(fn):
    r = {}
    for l in open(os.path.join(d, fn)):
        p, w = l.split()
        try: v = int(w, 16)
        except ValueError: v = -1          # x/z in the simulator = corrupted word, never equal to a model word
        r.setdefault(int(p), []).append(v)
    return r
A, B = load("a.txt"), load("b.txt")
ev = [l.split() for l in open(os.path.join(d, "ev.txt"))]
S = next((dict(kv.split("=") for kv in e[1:]) for e in ev if e and e[0] == "S"), None)
P = {int(e[1]): dict(kv.split("=") for kv in e[2:]) for e in ev if e and e[0] == "P"}
nin = st["phases"][-1]["end"]

res = []
def chk(name, ok, det=""): res.append((name, bool(ok), det))
chk("testbench finished (no timeout / deadlock)", S is not None)
first = lambda X, Y: next((i for i in range(min(len(X), len(Y))) if X[i] != Y[i]), None)
eq_ab, det_ab = True, []
for p in sorted(model):
    a, b = A.get(p, []), B.get(p, [])
    if a != b:
        eq_ab = False; det_ab.append(f"ph{p}: len {len(a)}/{len(b)}, first diff at {first(a, b)}")
chk("u_a (NONE, stock) == u_b (IN, E5): identical output word sequence in every phase", eq_ab,
    "; ".join(det_ab) or f"{sum(len(v) for v in A.values())} words each")
for nm, X in (("u_a", A), ("u_b", B)):
    bad = [f"ph{p}: got {len(X.get(p, []))} want {len(model[p])}, first diff {first(X.get(p, []), model[p])}"
           for p in model if X.get(p, []) != model[p]]
    chk(f"{nm} == independent model (pad to frame_size, lane swap, drop when disabled, error discards)", not bad, "; ".join(bad) or "all phases")
chk("no output outside a phase (phase tag -1 or unknown)", set(A) <= set(model) and set(B) <= set(model), f"{sorted(set(A) | set(B))}")
live = [p for p, c in enumerate(st["phases"]) if c["en"]]
chk("every enabled phase delivered words (no vacuous pass)", all(len(model[p]) > 0 and len(A.get(p, [])) > 0 for p in live),
    ", ".join(f"ph{p}:{len(A.get(p, []))}" for p in live))
dis = [p for p, c in enumerate(st["phases"]) if not c["en"]]
chk("disabled phase delivered nothing in either DUT", all(not A.get(p) and not B.get(p) for p in dis), f"phases {dis}")
if S:
    chk("both sources had every input word accepted", int(S["in_a"]) == nin and int(S["in_b"]) == nin, f"in_a {S['in_a']} in_b {S['in_b']} of {nin}")
    chk("coverage: stock FIFO filled (gate stalled) in u_a", int(S["a_full"]) > 0, f"a_full {S['a_full']} cycles")
    chk("coverage: E5 register held a word while the FIFO was full (u_b)", int(S["b_fifo_full"]) > 0, f"b_fifo_full {S['b_fifo_full']} cycles")
    chk("coverage: E5 register completely full, input refused (u_b)", int(S["b_stall"]) > 0, f"b_stall {S['b_stall']} cycles")
    e6 = P.get(6, {})
    chk("coverage: chunker error state reached in both DUTs (phase 6)", int(e6.get("err_a", 0)) > 0 and int(e6.get("err_b", 0)) > 0,
        f"err cycles a {e6.get('err_a')} b {e6.get('err_b')}")

print(f"== {d}  seed {st['seed']}  {('iop ' + S['iop'] + ' ns') if S else ''}")
for n, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {det}")
v = all(ok for _, ok, _ in res)
if expect_fail:
    caught = (S is None) or (not eq_ab)          # a deadlock/timeout of the mutated DUT also counts as caught
    print(f"  NEGATIVE CONTROL: {'CAUGHT (checker failed as required)' if caught else 'NOT CAUGHT -- the test cannot see a broken register'}")
    sys.exit(0 if caught else 1)
print(f"  VERDICT: {'PASS' if v else 'FAIL'}")
sys.exit(0 if v else 1)
