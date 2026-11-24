#!/usr/bin/env python3
# Per-test, per-lane statistics for the w8040b runs: running time, deaths, deaths per running minute, time from each
# (re)start to the next death, max pkt/s, and for every death the PC-side drops in the 500 ms before it (NIC from the
# 100 ms ethtool samples, sockets from the 10 ms samples) + the fullest socket queue. usage: analyze2.py <tag>...
import re, sys, os, bisect
D = os.path.dirname(os.path.abspath(__file__)) + "/"
lane = re.compile(r"lane(\d) (\w+)\s+(\d+) pkt/s\s+[\d.]+ MW/s\s+([\d.]+) Gb/s mask (\w) open%\s+([\d ]+?) rej \d+ gap (\d+)")
def load(tag):
    h = re.sub(r"(?<=\d )[DO]+", "", open(D + tag + ".host.log", errors="ignore").read())
    sec = []
    for l in h.splitlines():
        if " t= " in l:
            t = float(l.split()[0]); sec.append((t, {int(x.group(1)): (x.group(2), int(x.group(3)), x.group(5)) for x in lane.finditer(l)}))
    deaths = [(float(t), int(L)) for t, L in re.findall(r"^([\d.]+)\s+\*\*\* lane (\d) dead", h, re.M)]
    starts = [(float(t), int(L)) for t, L in re.findall(r"^([\d.]+)\s+T (\d) why=", h, re.M)]
    eth_t, eth_v, so_t, so_d, so_q = [], [], [], [], []
    for l in open(D + tag + ".sampler.txt"):
        c = l.split()
        if len(c) < 2: continue
        if c[1] == "eth":
            m = re.search(r"InDroppedDma:(\d+)", l); eth_t.append(float(c[0])); eth_v.append(int(m.group(1)) if m else 0)
        elif c[1] == "sn":
            s = [x.split(":") for x in c[5:]]
            so_t.append(float(c[0])); so_d.append(sum(int(x[2]) for x in s)); so_q.append(max([int(x[1]) for x in s] or [0]))
    return sec, deaths, starts, (eth_t, eth_v), (so_t, so_d, so_q)
def at(ts, vs, t): i = bisect.bisect_right(ts, t) - 1; return vs[max(0, i)] if vs else 0
for tag in sys.argv[1:]:
    sec, deaths, starts, (et, ev), (st, sd, sq) = load(tag)
    print(f"== {tag}: {len(sec)} s of host lines")
    for L in sorted({L for _, d in sec for L in d}):
        run = [d[L] for _, d in sec if L in d and d[L][0] == "run"]
        dl = [t for t, l in deaths if l == L]
        ttd = []
        for t in dl:
            s = [x for x, l in starts if l == L and x < t]
            if s: ttd.append(t - s[-1])
        ttd.sort()
        med = ttd[len(ttd) // 2] if ttd else 0
        print(f"   lane {L}: running {len(run)} s, deaths {len(dl)} = {60.0 * len(dl) / max(1, len(run)):.0f} per running minute, "
              f"max {max([r[1] for r in run] or [0])} pkt/s, start->death median {med:.2f} s (min {min(ttd or [0]):.2f})")
    quiet = 0
    for t, L in deaths:
        nd = at(et, ev, t) - at(et, ev, t - 0.5); sk = at(st, sd, t) - at(st, sd, t - 0.5)
        i0, i1 = bisect.bisect_left(st, t - 0.5), bisect.bisect_right(st, t)
        q = max(sq[i0:i1] or [0]) / 1e6
        quiet += (nd == 0 and sk == 0)
        print(f"      death lane {L} at {t:.2f}: NIC drops {nd:6d}, socket drops {sk:6d} in the 500 ms before; fullest socket {q:5.1f} MB")
    print(f"   deaths with NO PC-side drop in the 500 ms before: {quiet} of {len(deaths)}")
