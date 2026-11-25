#!/usr/bin/env python3
# Live packet FLOW for a run_cores.sh step, once per second, from raw counters only (no estimate):
#   NIC      ethtool -S of every NIC given (default enp101s0; dual 10 GbE: both), SUMMED: InPackets (all frames the NICs
#            received), InDroppedDma (frames the NICs dropped); plus each NIC's own rx Gb/s (/sys statistics rx_bytes,
#            the NIC's count, not the host's) and its cumulative InDroppedDma
#   softnet  /proc/net/softnet_stat column 2 summed over CPUs (kernel backlog drops)
#   UDP      /proc/net/snmp Udp: InDatagrams (delivered to sockets), RcvbufErrors (dropped: socket buffer full)
#   host     the host's own per-second line per lane: pkt/s received, CHDR sequence gaps (lost before the host saw
#            them), UHD overflows, ring drops (host-internal), and every lane death line as it happens
# Every loss column is CUMULATIVE since the step started (the NIC refreshes its counters about once per second, so a
# per-second NIC rate can alias; the cumulative counts cannot). Link % = the host's own count (packets x 1478 B wire).
# Read-only. Ends when the host exits. usage: live_flow.py <host pid> <host.log> [nic ...]
import os, re, subprocess, sys, time
pid, hlog = int(sys.argv[1]), sys.argv[2]
NICS = sys.argv[3:] or ["enp101s0"]
def nic1(n):
    o = subprocess.run(["ethtool", "-S", n], capture_output=True, text=True).stdout
    g = lambda k: int(re.search(rf"^\s*{k}: (\d+)", o, re.M).group(1))
    return g("InPackets"), g("InDroppedDma"), int(open(f"/sys/class/net/{n}/statistics/rx_bytes").read())
def nic():
    v = [nic1(n) for n in NICS]; nic.per = v
    return sum(x[0] for x in v), sum(x[1] for x in v)
def udp():
    l = [x.split() for x in open("/proc/net/snmp") if x.startswith("Udp:")]
    d = dict(zip(l[0][1:], map(int, l[1][1:]))); return d["InDatagrams"], d["RcvbufErrors"]
def softnet(): return sum(int(l.split()[1], 16) for l in open("/proc/net/softnet_stat"))
lane_re = re.compile(r"lane(\d) (run|STOP)\s+(\d+) pkt/s.*? mask (\w+) open%.*? gap (\d+) ovf (\d+) drop (\d+)")
link_re = re.compile(r"link ([\d.]+) Gb/s = (\d+) %")
ab_re = re.compile(r"\(A ([\d.]+) Gb/s (\d+) %, B ([\d.]+) Gb/s (\d+) %\)")
n0, u0, s0 = nic(), udp(), softnet(); per0 = nic.per; perp, tp = per0, time.time()
host_cum, pos = 0, 0
print("cumulative since start:  NIC rx = frames into the NIC | NIC drop | softnet drop | UDP in = delivered to sockets |"
      " sock drop = socket full | host = packets the host received | gap = CHDR sequence gaps | ovf = UHD overflows", flush=True)
print(f"{'time':8s} {'lane0 pkt/s m gap ovf':22s} {'lane2 pkt/s m gap ovf':22s} {'link':>9s} | {'NIC rx':>12s} {'NIC drop':>8s} "
      f"{'softnet':>7s} {'UDP in':>12s} {'sock drop':>9s} {'host':>12s}" + ("  | per NIC: rx Gb/s (NIC count) / cum. drop" if len(NICS) > 1 else ""), flush=True)
while os.path.exists(f"/proc/{pid}"):
    time.sleep(1.0)
    try: n, u, s = nic(), udp(), softnet()
    except (OSError, AttributeError, subprocess.SubprocessError): continue
    try:
        with open(hlog, errors="ignore") as f: f.seek(pos); new = f.read(); pos = f.tell()
    except OSError: new = ""
    lanes, link = {}, ""
    for l in new.splitlines():
        if "*** lane" in l or "VERDICT" in l or "restart held" in l:
            print("   >>> " + l[15:].strip()[:160], flush=True)
        if re.search(r" t=\s*\d+s", l):
            for m in lane_re.finditer(l):
                lanes[int(m.group(1))] = f"{int(m.group(3)):7d} {m.group(4):>1s} {m.group(5):>3s} {m.group(6):>3s}"
                host_cum += int(m.group(3))
            m = link_re.search(l); link = f"{m.group(1)}G {m.group(2):>2s}%" if m else ""
            m = ab_re.search(l); link += f" A{m.group(2)}% B{m.group(4)}%" if m else ""
    print(f"{time.strftime('%H:%M:%S')} {lanes.get(0, '-'):22s} {lanes.get(2, '-'):22s} {link:>9s} | {n[0] - n0[0]:12d} "
          f"{n[1] - n0[1]:8d} {s - s0:7d} {u[0] - u0[0]:12d} {u[1] - u0[1]:9d} {host_cum:12d}"
          + ("  | " + "  ".join(f"{NICS[i]} {8e-9 * (nic.per[i][2] - perp[i][2]) / max(1e-3, time.time() - tp):5.2f}G drop {nic.per[i][1] - per0[i][1]}"
                              for i in range(len(NICS))) if len(NICS) > 1 else ""), flush=True)
    perp, tp = nic.per, time.time()
