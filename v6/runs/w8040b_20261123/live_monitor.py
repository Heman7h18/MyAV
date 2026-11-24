#!/usr/bin/env python3
# Live one-line-per-second view of a v6 test (runs in a terminal tab so HemP can watch): per lane state / packets/s /
# open mask / new seq gaps / deaths, and on the PC side the busiest CPU's softirq %, NIC drops/s (ethtool
# InDroppedDma), kernel socket drops/s (UdpRcvbufErrors). usage: live_monitor.py <run dir>
import os, re, sys, time, glob, subprocess
D = sys.argv[1]
lane = re.compile(r"lane(\d) (\w+)\s+(\d+) pkt/s\s+[\d.]+ MW/s\s+([\d.]+) Gb/s mask (\w) open%\s+[\d ]+? rej \d+ gap (\d+)")
def nic():
    m = re.search(r"InDroppedDma:\s+(\d+)", subprocess.run(["ethtool", "-S", "enp101s0"], capture_output=True, text=True).stdout)
    return int(m.group(1)) if m else 0
def udp():
    for l in open("/proc/net/snmp"):
        if l.startswith("Udp:") and "RcvbufErrors" not in l: return int(l.split()[5])
    return 0
def cpus():
    return {l.split()[0]: list(map(int, l.split()[1:8])) for l in open("/proc/stat") if re.match(r"cpu\d", l)}
R, B, Y, G, X = "\033[1;31m", "\033[1m", "\033[1;33m", "\033[32m", "\033[0m"
p_nic, p_udp, p_cpu, p_gap, p_dead, n, cur = nic(), udp(), cpus(), {}, {}, 0, None
while True:
    time.sleep(1.0)
    logs = sorted(glob.glob(f"{D}/*.host.log"), key=os.path.getmtime)
    if not logs: print("waiting for a host log ..."); continue
    if logs[-1] != cur: cur = logs[-1]; p_gap, p_dead = {}, {}; print(f"{B}=== {os.path.basename(cur)} ==={X}"); n = 0
    txt = re.sub(r"(?<=\d )[DO]+", "", open(cur, errors="ignore").read())   # UHD prints D / O inline
    rows = [l for l in txt.splitlines() if " t= " in l]
    deaths = {L: len(re.findall(rf"lane {L} dead", txt)) for L in (0, 2)}
    c_nic, c_udp, c_cpu = nic(), udp(), cpus()
    hot = max(((k, 100.0 * (c_cpu[k][5] + c_cpu[k][6] - p_cpu[k][5] - p_cpu[k][6]) / max(1, sum(c_cpu[k]) - sum(p_cpu[k])))
               for k in c_cpu), key=lambda x: x[1])
    if n % 15 == 0:
        print(f"{B}{'time':8} | {'lane 0: state  pkt/s mask gaps+ dead':37} | {'lane 2: state  pkt/s mask gaps+ dead':37} | PC: busiest CPU irq%  NIC drop/s  sock drop/s{X}")
    s = time.strftime("%H:%M:%S") + " |"
    if rows:
        for L in (0, 2):
            m = [x for x in lane.finditer(rows[-1]) if int(x.group(1)) == L]
            if not m: s += f" {'-':37}|"; continue
            x = m[0]; g = int(x.group(6)); dg = max(0, g - p_gap.get(L, g)); p_gap[L] = g
            dd = deaths[L] - p_dead.get(L, deaths[L]); p_dead[L] = deaths[L]
            st = x.group(2); col = R if (dd or st != "run") else (Y if dg else G)
            s += f" {col}{st:5} {int(x.group(3)):7d}   {x.group(5)}  {dg:5d} {deaths[L]:3d}{' DEATH' if dd else '      '}{X}      |"
    dn, du = c_nic - p_nic, c_udp - p_udp
    s += f"  cpu{hot[0][3:]:>2} {hot[1]:5.0f}%   {(R if dn else G)}{dn:8d}{X}   {(R if du else G)}{du:8d}{X}"
    print(s, flush=True)
    p_nic, p_udp, p_cpu, n = c_nic, c_udp, c_cpu, n + 1
