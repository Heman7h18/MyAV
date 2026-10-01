#!/usr/bin/env python3
"""chk_host_v4.py -- bit-exact check of the host v4 rebuild against a simulation's ungated records.
Local only (HemP / Avgarde Systems), 2026-10-01.

usage: chk_host_v4.py <gated out.txt> <ungated ds.txt> <ant> <test_v4_reconstruct> <work_dir> [replay options]
  replay options are passed to test_v4_reconstruct --replay, e.g. --lenient-short (a run that
  changed fcap mid-way) or --paced SEED --lag-ms 4 --lat-max-ms 2.5 --recv-ms 0.5 (silence pacing
  with random latency: the output must still equal the expected stream exactly).

Independent of the C++ code it checks:
  1. every payload word == the ungated downselect record the gate saw at (epoch, W1 + j//k, channel)
  2. builds the expected v3-format stream itself: per epoch (file order of ds.txt) frames 0..N-1,
     N = number of ch0 records in that epoch (= the gate frame counter at the epoch's end);
     channel c of frame f = the packet word if a packet covered (f, c), else 0
  3. runs test_v4_reconstruct --replay (host Start per epoch, stop flush to N) and compares
     every output frame, word for word, with (2).
ds.txt lines: "<hex> <channel> <epoch>"; out.txt lines: "<hex> <last>", "H" at a ce_rst
(a packet cut by it is dropped, as the output FIFO / framer do)."""
import os, subprocess, sys

out_fn, ds_fn, ant, exe, work = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4], sys.argv[5]
extra = sys.argv[6:]
res = []
def chk(name, ok, det=""): res.append((name, bool(ok), det))

# ---- ungated records: per epoch, frame = ch0 count - 1
order, N, ds, pre = [], {}, {}, 0
for l in open(ds_fn):
    d, c, e = l.split(); d, c, e = int(d, 16), int(c), int(e)
    if e not in N: order.append(e); N[e] = 0
    if c == 0: N[e] += 1
    f = N[e] - 1
    if f < 0: pre += 1; continue
    ds[(e, f, c)] = d

# ---- gated packets
pkts, cur, cut = [], [], 0
for l in open(out_fn):
    s = l.split()
    if not s: continue
    if s[0] == 'H': cut += len(cur); cur = []; continue
    cur.append(int(s[0], 16))
    if s[1] == '1': pkts.append(cur); cur = []

# ---- 1: payload == ungated record; 2: expected stream
exp = {e: [[0] * 16 for _ in range(N[e])] for e in order}
miss = bad = beyond = 0; first_bad = None; covered = 0
for p in pkts:
    w0, w1, w2 = p[0], p[1], p[2]
    m, e = w0 & 0xFFFF, (w2 >> 16) & 255
    chs = [c for c in range(16) if m >> c & 1]; k = len(chs)
    for j, w in enumerate(p[3:]):
        f, c = w1 + j // k, chs[j % k]
        if e not in N or f >= N[e]: beyond += 1; continue
        ref = ds.get((e, f, c))
        if ref is None: miss += 1
        elif ref != w:
            bad += 1
            if first_bad is None: first_bad = (e, f, c, hex(w), hex(ref))
        exp[e][f][c] = w; covered += 1
chk("every payload word == the ungated record at (epoch, W1 + j/k, channel)",
    miss == 0 and bad == 0 and beyond == 0,
    f"{covered} words, missing {miss}, mismatched {bad} {first_bad or ''}, beyond epoch end {beyond}")

# ---- 3: C++ replay vs expected, every frame
tag = "".join(ch for ch in "_".join(extra) if ch.isalnum() or ch in "._-")
recon = os.path.join(work, os.path.basename(os.path.dirname(os.path.abspath(out_fn))) + "_" +
                     os.path.basename(out_fn).replace(".txt", "") + (("_" + tag) if tag else "") + "_recon.txt")
epochs = ",".join(f"{e}:{N[e]}" for e in order)
r = subprocess.run([exe, "--replay", out_fn, "--ant", str(ant), "--epochs", epochs, "--recon", recon] + extra,
                   capture_output=True, text=True)
print("  " + r.stdout.strip())
chk("C++ replay reports no hard errors (header, length, seq, W1, gaps, late, resync, epoch, cap, discard)",
    r.returncode == 0, f"exit {r.returncode}")
got = [list(int(x, 16) for x in l.split()) for l in open(recon)] if os.path.exists(recon) else []
want = [fr for e in order for fr in exp[e]]
diff = [i for i, (a, b) in enumerate(zip(got, want)) if a != b]
chk("rebuilt stream has exactly sum(N) frames (every gate frame of every epoch, nothing extra)",
    len(got) == len(want), f"got {len(got)}, want {len(want)} = " + " + ".join(str(N[e]) for e in order))
chk("every rebuilt frame == expected, word for word (sent channels = payload, all others 0)",
    not diff and len(got) == len(want),
    f"{len(diff)} frames differ" + (f", first at frame {diff[0]}: got {[hex(x) for x in got[diff[0]]][:4]}.."
                                    f" want {[hex(x) for x in want[diff[0]]][:4]}.." if diff else ""))
nz = sum(1 for fr in got for w in fr if w)
chk("non-zero words in the rebuilt stream == payload words placed (no invented data)",
    nz == sum(1 for fr in want for w in fr if w), f"{nz}")

print(f"== {out_fn}  ant {ant}: {len(pkts)} packets, epochs {epochs}, cut words {cut}, "
      f"ds records before the first ch0 {pre}")
for n, ok, d in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {d}")
v = all(ok for _, ok, _ in res)
print(f"  HOST V4 REPLAY VERDICT: {'PASS' if v else 'FAIL'} ({sum(o for _, o, _ in res)}/{len(res)})")
sys.exit(0 if v else 1)
