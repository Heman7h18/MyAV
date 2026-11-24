#!/usr/bin/env python3
# w8040 analysis: per-phase lane statistics, and for every lane death what the NIC / kernel sockets / host showed just
# before it (sampler.txt: 10 ms sockets + softnet, 100 ms NIC). usage: python3 analyze.py
import re, bisect, os
D = os.path.dirname(os.path.abspath(__file__)) + "/"
ph = {}
for l in open(D + "phases.txt"):
    t, w = l.split(" ", 1); ph.setdefault(w.split(":")[0].split(" (")[0].strip(), float(t))
P = [("P0 idle thr 9", ph["host pid 42995"], ph["phases T0"]),
     ("PA bursts 3 s", ph["B210 on USB 3"], ph["PA end"]),
     ("PB bursts 0.5 s", ph["PB start"] + 13, ph["PB end"])]          # PB: B210 init ~13 s
host = open(D + "host.log").read().replace("D", "").replace("O", "")
rx = re.compile(r"^([\d.]+)\s+t=\s*(\d+)s \| (.*)$", re.M)
lane = re.compile(r"lane(\d) (\w+)\s+(\d+) pkt/s\s+([\d.]+) MW/s\s+([\d.]+) Gb/s mask (\w) open%\s+([\d ]+?) rej \d+ gap (\d+) ovf (\d+) drop (\d+) ring (\d+)")
sec = []
for m in rx.finditer(host):
    d = {}
    for x in lane.finditer(m.group(3)):
        d[int(x.group(1))] = dict(st=x.group(2), pk=int(x.group(3)), gb=float(x.group(5)), mask=x.group(6),
                                  op=list(map(int, x.group(7).split())), gap=int(x.group(8)), ovf=int(x.group(9)), ring=int(x.group(11)))
    sec.append((float(m.group(1)), d))
deaths = [(float(t), int(l)) for t, l in re.findall(r"^([\d.]+).*?lane (\d) dead:", host, re.M)]
held = [float(t) for t in re.findall(r"^([\d.]+).*?restart held", host, re.M)]

print("== per phase (host per-second lines; 'full' = mask f and every open% >= 98) ==")
for name, a, b in P:
    print(f"-- {name}: {b - a:.0f} s")
    for L in (0, 2):
        rows = [(t, d[L]) for t, d in sec if a <= t < b and L in d]
        if not rows: continue
        prev = [r for r in sec if r[0] < a and L in r[1]]; g0 = prev[-1][1][L]["gap"] if prev else 0
        run = [r for t, r in rows if r["st"] == "run"]; full = [r for r in run if r["mask"] == "f" and min(r["op"]) >= 98]
        dn = sum(1 for t, l in deaths if l == L and a <= t < b)
        print(f"   lane {L}: running {len(run)}/{len(rows)} s, full-open {len(full)} s, max {max([r['pk'] for r in run] or [0])} pkt/s "
              f"(full-open mean {sum(r['pk'] for r in full) / max(1, len(full)):.0f}), seq-gap events +{rows[-1][1]['gap'] - g0}, deaths {dn}")
    both = [t for t, d in sec if a <= t < b and all(L in d and d[L]["st"] == "run" and d[L]["mask"] == "f" and min(d[L]["op"]) >= 98 for L in (0, 2))]
    print(f"   both lanes full-open in the same second: {len(both)} s")

# sampler: NIC InDroppedDma (100 ms), per-socket drops and rx_queue (10 ms)
eth_t, eth_v, so_t, so = [], [], [], []
for l in open(D + "sampler.txt"):
    c = l.split()
    if len(c) < 2: continue
    if c[1] == "eth":
        m = re.search(r"InDroppedDma:(\d+)", l); eth_t.append(float(c[0])); eth_v.append(int(m.group(1)) if m else 0)
    elif c[1] == "sn":
        d = {}
        for s in c[5:]:
            p, q, dr = s.split(":"); d[int(p)] = (int(q), int(dr))
        so_t.append(float(c[0])); so.append(d)
busy = sorted({p for d in so for p, (q, dr) in d.items() if dr > 0 or q > 1 << 20})
def at(ts, vs, t): i = bisect.bisect_right(ts, t) - 1; return vs[max(0, i)]
print(f"\n== sockets that queued > 1 MB or dropped: {busy} ==")
def rate(ts, vs, t0, t1): return at(ts, vs, t1) - at(ts, vs, t0)
print("\n== every death: NIC DMA drops and socket drops in the 500 ms / 100 ms before it, host line before it ==")
print(" t(rel PA) lane  NICdrop-500ms NICdrop-100ms  sockdrop-500ms  maxQ(MB)-500ms  lane0 pk/mask  lane2 pk/mask")
for t, L in deaths:
    sd = {p: rate(so_t, [d.get(p, (0, 0))[1] for d in so], t - 0.5, t) for p in busy}
    i0, i1 = bisect.bisect_left(so_t, t - 0.5), bisect.bisect_right(so_t, t)
    mq = max([max([d.get(p, (0, 0))[0] for p in busy] or [0]) for d in so[i0:i1]] or [0]) / 1e6
    hs = [d for ts, d in sec if ts < t][-1:]
    h = hs[0] if hs else {}
    f = lambda k: f"{h[k]['pk']}/{h[k]['mask']}" if k in h else "-"
    print(f" {t - ph['B210 on USB 3']:8.2f}   {L}   {rate(eth_t, eth_v, t - 0.5, t):12d} {rate(eth_t, eth_v, t - 0.1, t):12d}   "
          f"{sum(sd.values()):12d}   {mq:10.1f}   {f(0):>14} {f(2):>14}")
print(f"\nrestart holds at (rel PA): {[round(x - ph['B210 on USB 3'], 1) for x in held]}")
tot = eth_v[-1] - eth_v[0] if eth_v else 0
print(f"NIC InDroppedDma over the run: {tot}")
for name, a, b in P: print(f"   {name}: {rate(eth_t, eth_v, a, b)}")
