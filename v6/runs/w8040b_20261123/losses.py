#!/usr/bin/env python3
# Per-stage packet accounting for one test (before/after counter files written by run_test.sh):
# wire (NIC InPackets) -> NIC drops (InPackets - InPacketsDma) -> softnet backlog drops / squeezes -> socket drops
# (UdpRcvbufErrors) -> packets the host counted (SUMMARY), plus lane deaths by cause. usage: losses.py <dir> <tag>
import re, sys
D, T = sys.argv[1], sys.argv[2]
def eth(f): return {m[0]: int(m[1]) for m in re.findall(r"^\s*(\S+):\s+(\d+)", open(f"{D}/{T}.{f}").read(), re.M)}
def ns(f): return {l.split()[0]: int(l.split()[1]) for l in open(f"{D}/{T}.{f}") if l[0] != "#" and len(l.split()) > 1}
def sn(f): return [[int(x, 16) for x in l.split()[:3]] for l in open(f"{D}/{T}.{f}")]
e0, e1, n0, n1, s0, s1 = eth("eth0"), eth("eth1"), ns("nstat0"), ns("nstat1"), sn("softnet0"), sn("softnet1")
d = lambda a, b, k: b.get(k, 0) - a.get(k, 0)
wire, dma = d(e0, e1, "InPackets"), d(e0, e1, "InPacketsDma")
sd = [sum(y[i] - x[i] for x, y in zip(s0, s1)) for i in range(3)]
hot = max(range(len(s1)), key=lambda c: s1[c][0] - s0[c][0])
h = open(f"{D}/{T}.host.log", errors="ignore").read()
pk = {int(l): int(p) for l, p in re.findall(r"lane (\d): packets (\d+)", h)}
print(f"packets on the wire (NIC InPackets)      {wire:12,d}")
print(f"  dropped in the NIC (ring full)          {wire - dma:12,d}  {100.0 * (wire - dma) / max(1, wire):5.1f} %")
print(f"  softnet backlog drops / squeezes        {sd[1]:12,d} / {sd[2]:,d}   (busiest CPU {hot}: {100.0 * (s1[hot][0] - s0[hot][0]) / max(1, sd[0]):.0f} % of all packets)")
print(f"  socket drops (UdpRcvbufErrors)          {d(n0, n1, 'UdpRcvbufErrors'):12,d}")
print(f"  host received, per lane                 {pk}")
other = {k: d(e0, e1, k) for k in e1 if re.search('drop|err|miss|fifo|over|discard', k, re.I) and d(e0, e1, k) and k != 'InDroppedDma'}
if other: print(f"  other NIC counters                      {other}")
for L in sorted(pk):
    why = re.findall(rf"lane {L} dead:([^\n]*)", h)
    c = {}
    for w in why:
        k = "fifo_full (radio overflow)" if "fifo_full" in w else ("time_err" if "time_err" in w else ("gate_closed only" if "gate_closed" in w else w.strip()))
        c[k] = c.get(k, 0) + 1
    print(f"  lane {L} deaths {len(why)}: {c}")
