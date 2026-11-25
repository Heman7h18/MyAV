#!/usr/bin/env python3
# Per-onset result of one run_cores.sh step (rev 3). Onset = a gain UP command that the host answered OK (onset_v6.py,
# PC time it was sent); window = from it to the next up command (last one: + up + down of the run).
# Per onset:
#   valid    the lane was "run" in the last host status line before the onset AND the reply was OK (a dead / held lane
#            cannot die again: such onsets are listed but not counted)
#   opened   how many of the 4 channels showed open% > 0 in any status line of the window (the stimulus check)
#   deaths   host "*** lane L dead" lines in the window (seconds after the onset)
#   per lane largest pkt/s, CHDR sequence gaps (+), host ring drops (+) in the window
#   socket drops (all host UDP sockets) / softnet backlog drops / NIC InDroppedDma, fullest socket queue
#   per hot thread (pin map): max ms on CPU per sample, samples >= 90 % of the interval (saturated), ms waiting for a
#   CPU, max voluntary switches per second (hand-offs), max softirq % on the CPU it ran on
# Run summary: valid onsets with a death, onsets that did not open all 4 channels, NIC queues that carried the run.
# usage: onsets.py <dir> <tag>
import re, sys, bisect
D, T = sys.argv[1], sys.argv[2]
P = f"{D}/{T}."
def lines(x):
    try: return open(P + x, errors="ignore").read().splitlines()
    except OSError: return []
cmd = [l.split(None, 4) for l in lines("onsets.txt")]
ups = [(float(c[0]), int(c[2]), c[4] if len(c) > 4 else "") for c in cmd if len(c) > 2 and c[1] == "up"]
downs = sorted(float(c[0]) for c in cmd if len(c) > 2 and c[1] == "down")
h = [re.sub(r"(?<=\d )[DO]+", "", l) for l in lines("host.log")]
st_re = re.compile(r"lane(\d) (run|STOP)\s+(\d+) pkt/s.*? mask (\w+) open%\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+) rej \d+ gap (\d+) ovf \d+ drop (\d+)")
sec = []   # (t, {lane: (run, pkt/s, open[4], gap, drop)})
for l in h:
    if re.search(r" t=\s*\d+s", l):
        sec.append((float(l.split()[0]), {int(m.group(1)): (m.group(2) == "run", int(m.group(3)), [int(m.group(i)) for i in range(5, 9)],
                                                             int(m.group(9)), int(m.group(10))) for m in st_re.finditer(l)}))
deaths = [(float(m.group(1)), int(m.group(2))) for l in h for m in [re.match(r"^([\d.]+)\s+\*\*\* lane (\d) dead", l)] if m]
so_t, so_d, so_q, sn_d, et, ev = [], [], [], [], [], []
for l in lines("sampler.txt"):
    c = l.split()
    if len(c) < 2: continue
    if c[1] == "sn":
        s = [x.split(":") for x in c[5:]]
        so_t.append(float(c[0])); so_d.append(sum(int(x[2]) for x in s)); so_q.append(max([int(x[1]) for x in s] or [0])); sn_d.append(int(c[2]))
    elif c[1] == "eth":
        m = re.search(r"InDroppedDma:(\d+)", l); et.append(float(c[0])); ev.append(int(m.group(1)) if m else 0)
role = {}
for l in lines("pin.txt"):
    m = re.match(r"\s*tid\s+(\d+)\s+(uhd_recv|rx|work)\s+lane-index\s+(\d+)", l)
    if m: role[int(m.group(1))] = f"{m.group(2)}{m.group(3)}"
th, cpu = [], []   # (t, dt, {tid: (cpu, on, wait, vol)}), (t, {cpu: softirq%})
for l in lines("threads.txt"):
    c = l.split()
    if len(c) > 2 and c[1] == "th" and c[2].startswith("dt:"):
        d = {}
        for x in c[3:]:
            f = x.split(":"); d[int(f[0])] = (int(f[1]), float(f[2]), float(f[3]), int(f[5]))
        th.append((float(c[0]), float(c[2][3:]), d))
    elif len(c) > 1 and c[1] == "cpu":
        cpu.append((float(c[0]), {int(x.split(":")[0]): int(x.split(":")[2]) for x in c[2:]}))
def at(ts, vs, t): i = bisect.bisect_right(ts, t) - 1; return vs[max(0, i)] if vs else 0
def incr(ts, vs, t0, t1):   # sum of increases only (a counter set can shrink when sockets close)
    i0, i1 = bisect.bisect_left(ts, t0), bisect.bisect_right(ts, t1)
    return sum(max(0, vs[j] - vs[j - 1]) for j in range(max(1, i0), i1))
upd = downs[-1] - ups[-1][0] if ups and downs and downs[-1] > ups[-1][0] else 4.0
print(f"== {T}: {len(ups)} onsets, {len(deaths)} deaths in the whole run, thread roles: {role or 'NONE (pin map missing)'}")
valid = died = notopen = 0
for i, (t0, lane, rep) in enumerate(ups):
    t1 = ups[i + 1][0] if i + 1 < len(ups) else t0 + 2 * upd
    before = [d for t, d in sec if t < t0]
    lanes = sorted({L for _, d in sec for L in d}) if lane < 0 else [lane]
    ok = rep.startswith("OK") and bool(before) and all(L in before[-1] and before[-1][L][0] for L in lanes)
    win = [d for t, d in sec if t0 <= t < t1]
    dd = [f"L{L}@{t - t0:.2f}s" for t, L in deaths if t0 <= t < t1 and (lane < 0 or L == lane)]
    per = []
    for L in lanes:
        op = sum(any(d[L][2][c] > 0 for d in win if L in d) for c in range(4))
        pk = max([d[L][1] for d in win if L in d] or [0])
        g = [d[L][3] for d in win if L in d]; r = [d[L][4] for d in win if L in d]
        gp0 = before[-1][L][3] if before and L in before[-1] else (g[0] if g else 0)
        rp0 = before[-1][L][4] if before and L in before[-1] else (r[0] if r else 0)
        per.append((L, op, pk, max(0, max(g or [gp0]) - gp0), max(0, max(r or [rp0]) - rp0)))
    opened_all = all(p[1] == 4 for p in per)
    if ok:
        valid += 1; died += bool(dd); notopen += not opened_all
    sd, nb = incr(so_t, so_d, t0, t1), incr(so_t, sn_d, t0, t1)
    i0, i1 = bisect.bisect_left(so_t, t0), bisect.bisect_right(so_t, t1)
    q = max(so_q[i0:i1] or [0]) / 1e6
    nd = at(et, ev, t1) - at(et, ev, t0)
    tw = [(dt, d) for t, dt, d in th if t0 <= t < t1]; cw = [c for t, c in cpu if t0 <= t < t1]
    tt = []
    for tid, r in sorted(role.items(), key=lambda x: x[1]):
        s = [(dt, d[tid]) for dt, d in tw if tid in d]
        if not s: continue
        cs = {v[0] for _, v in s}
        si = max([c.get(k, 0) for c in cw for k in cs] or [0])
        tt.append(f"{r}:max{max(v[1] for _, v in s):.0f}/sat{sum(v[1] >= 900 * dt for dt, v in s)}/wait{sum(v[2] for _, v in s):.0f}"
                  f"/vol{max(v[3] / dt for dt, v in s):.0f}/si{si}@{','.join(map(str, sorted(cs)))}")
    lp = " ".join(f"L{L}:open{op}/4 {pk}pkt/s gap+{gp} drop+{rd}" for L, op, pk, gp, rd in per)
    print(f"  onset {i + 1:2d} {'valid' if ok else 'NOT COUNTED (' + ('reply ' + rep if not rep.startswith('OK') else 'lane not running') + ')'}: "
          f"deaths {','.join(dd) or 'none'}  {lp}  socket drops {sd} softnet drops {nb} NIC drops {nd} fullest {q:.1f} MB  {' '.join(tt)}")
print(f"  valid onsets: {valid} of {len(ups)}; valid onsets with a death: {died}; valid onsets that did not open all 4 channels: {notopen}")
lk = re.compile(r"link ([\d.]+) Gb/s = (\d+) %")
if ups:                                  # sustained load from the first onset to the last window end (host per-second link figure)
    t_a, t_b = ups[0][0], ups[-1][0] + 2 * upd
    v = [int(m.group(2)) for l in h if re.search(r" t=\s*\d+s", l) and t_a <= float(l.split()[0]) < t_b for m in [lk.search(l)] if m]
    if v: print(f"  link load over the onset period ({len(v)} s, host count): >= 80 % in {sum(x >= 80 for x in v)} s "
                f"({100.0 * sum(x >= 80 for x in v) / len(v):.0f} %), mean {sum(v) / len(v):.0f} %, min {min(v)} %, max {max(v)} %")
    ab = re.compile(r"\(A ([\d.]+) Gb/s (\d+) %, B ([\d.]+) Gb/s (\d+) %\)")      # dual 10 GbE: the % above is of BOTH links
    w = [(float(m.group(1)), float(m.group(3))) for l in h if re.search(r" t=\s*\d+s", l) and t_a <= float(l.split()[0]) < t_b for m in [ab.search(l)] if m]
    for i, nm in ((0, "A"), (1, "B")):
        g = [x[i] for x in w]
        if g: print(f"  link {nm} over the onset period ({len(g)} s, host count): mean {sum(g) / len(g):.2f} Gb/s = {10 * sum(g) / len(g):.0f} %, "
                    f"min {min(g):.2f}, max {max(g):.2f} Gb/s, >= 6.0 Gb/s in {sum(x >= 6.0 for x in g)} s, >= 9.7 Gb/s in {sum(x >= 9.7 for x in g)} s")
def queues(f):
    try: return {int(m.group(1)): int(m.group(2)) for m in re.finditer(r"Queue\[(\d+)\] InPackets: (\d+)", open(P + f).read())}
    except OSError: return {}
q0, q1 = queues("eth0"), queues("eth1")
if q0 and q1:
    tot = sum(q1[k] - q0.get(k, 0) for k in q1) or 1
    print("  NIC queues (share of packets this run; queue q -> CPU q+1): " + " ".join(f"q{k}:{100.0 * (q1[k] - q0.get(k, 0)) / tot:.0f}%" for k in sorted(q1) if q1[k] - q0.get(k, 0) > 0.01 * tot))
