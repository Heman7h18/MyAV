#!/usr/bin/env python3
"""Checker for tb_v4_core (full-core v4.5 integration, LOCKSTEP reference since 2026-09-28).
Local only. Negative control: a run with +FSTALL=30000 MUST fail (stall flag + mismatches).

usage: chk_v4_core.py <run_dir> <sched.json>
Reads gd_out.txt, gd_ds.txt, ref_ds.txt, ev.txt from <run_dir>.
"""
import json, sys, os
d, sched = sys.argv[1], json.load(open(sys.argv[2]))
FMAX = {k: 349 // k for k in range(1, 17)}
res = []
def chk(name, ok, detail=""): res.append((name, bool(ok), detail))

# ---------------------------------------------------------------- downselect streams
def load_ds(fn):
    """-> {epoch: [(data, ch), ...]} and {(epoch, frame, ch): data}; frame = ch0 count - 1"""
    recs, idx, fr = {}, {}, {}
    for line in open(os.path.join(d, fn)):
        a, c, e = line.split(); a, c, e = int(a, 16), int(c), int(e)
        recs.setdefault(e, []).append((a, c))
        if c == 0: fr[e] = fr.get(e, -1) + 1
        idx[(e, fr.get(e, -1), c)] = a
    return recs, idx
gds, gidx = load_ds("gd_ds.txt")
rds, _ = load_ds("ref_ds.txt")

# LOCKSTEP reference equivalence (adopted 2026-09-28, HemP): u_ref was fed exactly the samples
# u_gd accepted, on the same cycles, with the same resets, so EVERY record must be identical --
# no post-reset transient is excluded (the old 64-frame exclusion is gone: both cores now share
# identical history) -- and every epoch must have the same length. A non-lockstep reference
# cannot be used: C20/C21 make the core's output depend on input cadence and input holds.
neq, ncmp, shortest, badf = 0, 0, {}, {}
for e in sorted(set(gds) | set(rds)):
    g, r = gds.get(e, []), rds.get(e, [])
    n = min(len(g), len(r)); shortest[e] = (len(g), len(r))
    ncmp += n
    bad = [i for i in range(n) if g[i] != r[i]]
    neq += len(bad)
    if bad: badf[e] = sorted({i // 16 for i in bad})[:8]
chk("LOCKSTEP: gated DUT's downselect records == GATING=0 reference fed the same accepted samples "
    "on the same cycles, record for record, ALL epochs, NO transient excluded, equal lengths",
    neq == 0 and ncmp > 0 and all(a == b for a, b in shortest.values()),
    f"compared {ncmp}, mismatched {neq} {badf}; per-epoch (gd, ref) lengths {shortest}")
rr = 0
for e, g in gds.items():
    first = next((i for i, (_, c) in enumerate(g) if c == 0), len(g))
    rr += sum(1 for i in range(first, len(g)) if g[i][1] != (g[first][1] + i - first) % 16)
chk("downselect channel order is a clean 0..15 round robin in every epoch", rr == 0, f"errors {rr}")

# ---------------------------------------------------------------- events
ev = [l.split() for l in open(os.path.join(d, "ev.txt"))]
summ = next((e for e in ev if e[0] == "S"), None)
chk("testbench finished (no timeout)", summ is not None and not any(e[0] == "T" for e in ev))
S = dict(kv.split("=") for kv in summ[1:]) if summ else {}
chk("LOCKSTEP: reference never refused a sample the gated DUT accepted (lock_miss = 0)",
    S.get("lock_miss") == "0", f"lock_miss {S.get('lock_miss')}")
chk("downselect almost_full NEVER asserted (gated DUT)", S.get("af_gd") == "0", f"cycles {S.get('af_gd')}")
chk("downselect almost_full NEVER asserted (reference)", S.get("af_ref") == "0", f"cycles {S.get('af_ref')}")
chk("output FIFO never overflowed (u_gd overflow_sticky = 0)", S.get("g_ovf") == "0")
chk("no packet discarded, no order error, no cap hit, no upstream stall, EVER in the run (gate_flags OR-accumulated = 00)",
    S.get("g_flags") == "00", f"flags {S.get('g_flags')}")
chk("output FIFO peak stays below its ready threshold (<= 510 of 512)",
    int(S.get("fifo_peak", 999)) <= 510, f"peak {S.get('fifo_peak')}")
# v4.5: the gate is fed by downselect directly and never refuses a record (skid removed)
chk("gate NEVER refused a downselect record (s_ready constant 1, zero input stalls)",
    S.get("ds_refused") == "0" and S.get("gate_stall_max") == "0",
    f"refused cycles {S.get('ds_refused')}, longest {S.get('gate_stall_max')}")
chk("upstream-stall flag gate_flags[4] stays 0 in the reference DUT too (r_flags = 00)",
    S.get("r_flags") == "00", f"r_flags {S.get('r_flags')}")
chk("core constants unaffected by UHD init writes (FFT_MAX 16, NUM_TAPS 512, PFB_MSB 39)",
    S.get("consts") == "16,512,39", S.get("consts"))
resets = [e for e in ev if e[0] in "RH"]
chk("all three resets fired (2 soft, 1 ce_rst)", len(resets) == 3,
    " | ".join(" ".join(r) for r in resets))

# epoch start sample per gd epoch: 0, then each reset's input index, in order
starts = [0] + [int(r[2]) for r in resets]

# ---------------------------------------------------------------- gated output packets
words, pkts, cur, frag = [], [], [], 0
for line in open(os.path.join(d, "gd_out.txt")):
    t = line.split()
    if t[0] == "H":
        cur = []; continue          # ce_rst also clears FIFO + framer: a cut packet is discarded there
    w, last = int(t[0], 16), int(t[1])
    cur.append(w)
    if last: pkts.append(cur); cur = []
chk("no trailing fragment after the run (every word belongs to a tlast-closed packet)", not cur,
    f"{len(cur)} words")
bad_hdr = bad_len = bad_word = bad_ep = over = 0; seq_exp = {}; notes = []
opened = {}                          # (abs_frame) -> mask, for timeline checks
for p in pkts:
    if len(p) < 4: bad_len += 1; notes.append(f"runt len {len(p)}"); continue
    w0, w1, w2 = p[0], p[1], p[2]
    mark, ant, mode, ver, m = w0 >> 24, (w0 >> 20) & 15, (w0 >> 18) & 3, (w0 >> 16) & 3, w0 & 0xFFFF
    seq, ep, fl = w2 >> 24, (w2 >> 16) & 255, (w2 >> 8) & 255
    if (mark, ant, mode, ver) != (0xA5, 1, 0, 1) or m == 0 or (w2 & 0xFF) or (fl & 0x0B):
        bad_hdr += 1; notes.append(f"hdr {w0:08x} {w2:08x}")
    se = seq_exp.get(ep, 0)
    if seq != se: bad_hdr += 1; notes.append(f"seq {seq} expected {se} ep {ep}")
    seq_exp[ep] = (seq + 1) & 255
    chs = [c for c in range(16) if m >> c & 1]; k = len(chs); L = len(p) - 3
    if len(p) > 352: over += 1
    if L % k or not (1 <= L // k <= min(22, FMAX[k])): bad_len += 1; notes.append(f"len {L} k {k}")
    if ep >= len(gds) and ep not in gds: bad_ep += 1
    for j, w in enumerate(p[3:]):
        key = (ep, w1 + j // k, chs[j % k])
        if gidx.get(key) != w: bad_word += 1
    for f in range(L // k):
        opened[starts[ep] // 8 + w1 + f] = opened.get(starts[ep] // 8 + w1 + f, 0) | m
chk("every header: A5, ant 1, mode 0, ver 1, mask != 0, seq +1 per packet from 0 each epoch, "
    "no order/cap flag", bad_hdr == 0, f"bad {bad_hdr} {notes[:3]}")
chk("every length = 3 + F*k with 1 <= F <= min(22, 349/k); every packet <= 352 words",
    bad_len == 0 and over == 0, f"bad {bad_len}, over 352: {over}")
chk("every payload word bit-exact vs the record the gate saw at (epoch, W1 + j/k, channel)",
    bad_word == 0 and pkts, f"packets {len(pkts)}, words {sum(len(p) for p in pkts)}, bad {bad_word}")
eps = sorted({(p[2] >> 16) & 255 for p in pkts})
chk("W2 epoch field follows the resets (packets seen in epochs 0, 1 and 3)",
    {0, 1, 3} <= set(eps), f"epochs {eps}")

# ---------------------------------------------------------------- detector behaviour (timeline)
def frames_with(ch): return sorted(f for f, m in opened.items() if m >> ch & 1)
for ch, f0, f1 in sched["must"]:
    hit = [f for f in frames_with(ch) if f0 <= f < f1]
    chk(f"ch{ch} streamed during frames {f0}-{f1} (signal on)", len(hit) >= (f1 - f0) // 2,
        f"{len(hit)} of {f1 - f0} frames")
for ch, f0, f1 in sched["never"]:
    hit = [f for f in frames_with(ch) if f0 <= f < f1]
    chk(f"ch{ch} (weak, ~5 dB over noise) never streamed in frames {f0}-{f1}", not hit,
        f"{len(hit)} frames, first {hit[:3]}")
for f0, f1 in sched["silence"]:
    hit = sorted(f for f in opened if f0 <= f < f1)
    chk(f"PURE SILENCE frames {f0}-{f1}: 0 packets", not hit, f"{len(hit)} frames, first {hit[:3]}")
allowed = {}
for ch, a, f0, f1 in sched["tones"]:
    for f in range(f0, f1 + 500): allowed.setdefault(f, set()).add(ch)
anyok = lambda f: any(a <= f < b for a, b in sched["any_ok"])
stray = sorted((f, c) for f, m in opened.items() if not anyok(f)
               for c in range(16) if m >> c & 1 and c not in allowed.get(f, ()))
chk("outside the multi-tone burst, only channels carrying a tone (or in its release) are streamed",
    not stray, f"{len(stray)} stray (frame, ch), first {stray[:4]}")

# ---------------------------------------------------------------- report
print(f"== {d}")
print("  summary:", " ".join(summ[1:]) if summ else "none")
print(f"  packets {len(pkts)}, words {sum(len(p) for p in pkts)}, epochs {eps}")
for n, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {det}")
v = all(ok for _, ok, _ in res)
print(f"  VERDICT: {'PASS' if v else 'FAIL'}")
sys.exit(0 if v else 1)
