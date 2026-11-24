#!/usr/bin/env python3
# Live terminal view for a run_cores.sh step (for HemP to watch): once per second one line with the host's own
# per-second status per lane (state, pkt/s, mask, open % per channel, CHDR gaps) and the 10 GbE use measured at the NIC
# (enp101s0 /sys statistics: rx bytes + 24 B per frame for preamble, inter-frame gap and FCS = wire bits; % of
# 10 Gb/s), plus the host's own link estimate, the fullest host socket and socket drops (sampler file), and every lane
# death / restart line as it appears. Read-only. Ends when the host exits.
# usage: live_view.py <host pid> <host.log> <sampler.txt>
import os, re, sys, time
pid, hlog, slog = int(sys.argv[1]), sys.argv[2], sys.argv[3]
N = "/sys/class/net/enp101s0/statistics/"
def nic(): return int(open(N + "rx_bytes").read()), int(open(N + "rx_packets").read())
lane_re = re.compile(r"lane(\d) (run|STOP)\s+(\d+) pkt/s.*? mask (\w+) open%\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+) rej \d+ gap (\d+)")
link_re = re.compile(r"link ([\d.]+) Gb/s = (\d+) %")
def last_sampler():
    try:
        with open(slog, "rb") as f:
            f.seek(max(0, os.path.getsize(slog) - 4096)); ls = f.read().decode(errors="ignore").splitlines()
        for l in reversed(ls):
            c = l.split()
            if len(c) > 4 and c[1] == "sn":
                s = [x.split(":") for x in c[5:]]
                return max([int(x[1]) for x in s] or [0]) / 1e6, sum(int(x[2]) for x in s)
    except (OSError, ValueError): pass
    return 0.0, 0
print(f"{'time':8s} {'lane: state pkt/s mask open% ch0-3 gaps':58s} {'NIC wire Gb/s':>13s} {'% 10GbE':>7s} {'host est.':>9s} {'socket MB':>9s} {'sock drops':>10s}", flush=True)
b0, p0 = nic(); t0 = time.time(); pos = 0; d_first = None
while os.path.exists(f"/proc/{pid}"):
    time.sleep(1.0)
    b1, p1 = nic(); t1 = time.time(); dt = t1 - t0
    gbps = ((b1 - b0) + 24 * (p1 - p0)) * 8 / dt / 1e9
    b0, p0, t0 = b1, p1, t1
    st, est = "", ""
    try:
        with open(hlog, errors="ignore") as f:
            f.seek(pos); new = f.read(); pos = f.tell()
    except OSError: new = ""
    for l in new.splitlines():
        if "*** lane" in l or " T " in l[:20] or "restart" in l or "VERDICT" in l:
            print("   >>> " + l[15:].strip()[:150], flush=True)
        if re.search(r" t=\s*\d+s", l):
            st = "  ".join(f"L{m.group(1)}:{m.group(2)} {int(m.group(3)):6d} {m.group(4):>1s} {m.group(5):>3s}{m.group(6):>4s}{m.group(7):>4s}{m.group(8):>4s} g{m.group(9)}"
                           for m in lane_re.finditer(l))
            m = link_re.search(l); est = f"{m.group(2)} %" if m else ""
    q, dr = last_sampler()
    if d_first is None: d_first = dr
    print(f"{time.strftime('%H:%M:%S')} {st:58s} {gbps:13.2f} {100 * gbps / 10:6.1f}% {est:>9s} {q:9.1f} {dr - d_first:10d}", flush=True)
