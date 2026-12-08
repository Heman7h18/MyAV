#!/usr/bin/env python3
"""proc_live.py -- live view of the running proc_monitor: reads its newest CSV and redraws every 2 s.  Read-only.
   python3 tools/proc_live.py [csv]      Ctrl+C to leave (the monitor keeps running)"""
import csv, glob, os, sys, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from proc_monitor import GKEYS, GLABEL            # same group list the monitor uses
path = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob(os.path.join(ROOT, "run_logs", "proc_monitor_2026*.csv")))[-1]
def tail(n):
    with open(path, "rb") as f:
        f.seek(0, 2); size = f.tell(); f.seek(max(0, size - 400000)); data = f.read().decode(errors="ignore").splitlines()
    hdr = open(path).readline().strip().split(",")
    rows = [dict(zip(hdr, r)) for r in csv.reader(data[1:] if size > 400000 else data[1:])]
    return [r for r in rows if len(r) == len(hdr)][-n:]
try:
    while True:
        rows = tail(60)
        if not rows: time.sleep(2); continue
        r = rows[-1]; F = lambda k, rr=r: float(rr.get(k) or 0)
        out = ["\033[H\033[J proc_live   %s   (%d s window)   %s" % (r["timestamp"][11:], len(rows), os.path.basename(path)), " host cfg: " + r["phase"][:110], "",
               " %-34s %6s %6s %6s %7s %8s %8s" % ("program", "now", "avg60", "max60", "hot thr", "PSS MB", "thr")]
        lines = []
        for k in GKEYS:
            col = [float(x.get(k + "_cores") or 0) for x in rows]
            if max(col) > 0.005 or F(k + "_pss_mb") > 0:
                lines.append((col[-1], " %-34s %6.2f %6.2f %6.2f %7.2f %8.0f %8d" % (GLABEL[k], col[-1], sum(col) / len(col), max(col), F(k + "_hot_cores"), F(k + "_pss_mb"), F(k + "_thr"))))
        out += [l for _, l in sorted(lines, key=lambda x: -x[0])]
        proj = sum(F(k + "_cores") for k in GKEYS if k != "mon")
        out += ["", " project %.2f cores | PC busy %.2f of 32 | kernel softirq %.2f | RAM %.1f / %.1f GiB" % (proj, F("sys_busy_cores"), F("sys_softirq_cores"), F("ram_used_gib"), F("ram_total_gib"))]
        for n in ("enp101s0", "enp180s0", "lo"):
            if n + "_rx_mbps" in r: out.append(" %-9s rx %8.0f Mb/s  tx %7.0f Mb/s  %7.0f pkt/s  loss %s" % (n, F(n + "_rx_mbps"), F(n + "_tx_mbps"), F(n + "_rx_pps"), r.get(n + "_loss")))
        sys.stdout.write("\n".join(out) + "\n"); sys.stdout.flush(); time.sleep(2)
except KeyboardInterrupt:
    pass
