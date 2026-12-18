#!/usr/bin/env python3
# End-of-step packet accounting from raw counter snapshots taken before / after the step by run_cores.sh
# (<tag>.eth0/1 = ethtool -S enp101s0, <tag>.nstat0/1 = nstat -asz, <tag>.softnet0/1 = /proc/net/softnet_stat) and
# the host's own SUMMARY (per lane: packets, CHDR sequence gaps, UHD overflows, host ring drops, deaths).
# Every number is a counter difference, nothing is estimated. The PC also receives a little other UDP / non-UDP
# traffic on these counters (control replies, flow-control packets), so "other" is the remainder, not a loss.
# usage: flow_summary.py <dir> <tag>
import re, sys
D, T = sys.argv[1], sys.argv[2]
def rd(x):
    try: return open(f"{D}/{T}.{x}", errors="ignore").read()
    except OSError: return ""
def eth(x): return {k: int(v) for k, v in re.findall(r"^\s*(\S+):\s+(\d+)\s*$", rd(x), re.M)}
def ns(x): return {l.split()[0]: int(l.split()[1]) for l in rd(x).splitlines() if l and l[0] != "#" and len(l.split()) > 1}
def sn(x): return sum(int(l.split()[1], 16) for l in rd(x).splitlines() if l.strip())
e0, e1, n0, n1 = eth("eth0"), eth("eth1"), ns("nstat0"), ns("nstat1")
if not (e0 and e1 and n0 and n1): sys.exit(print(f"flow_summary: snapshots missing for {T}") or 0)
d = lambda a, b, k: b.get(k, 0) - a.get(k, 0)
nic_in, nic_drop = d(e0, e1, "InPackets"), d(e0, e1, "InDroppedDma")
soft = sn("softnet1") - sn("softnet0")
def sq(x): return sum(int(l.split()[2], 16) for l in rd(x).splitlines() if l.strip())
squeeze = sq("softnet1") - sq("softnet0")
udp_in, udp_buf, udp_err = d(n0, n1, "UdpInDatagrams"), d(n0, n1, "UdpRcvbufErrors"), d(n0, n1, "UdpInErrors")
h = rd("host.log")
lanes = re.findall(r"lane (\d): packets (\d+), IQ words \d+, wire ([\d.]+) GB.*?seq gaps (\d+), uhd ovf (\d+).*?host_drop (\d+).*?restarts (\d+).*?dead (\d+)", h)
host = sum(int(x[1]) for x in lanes)
print(f"== packet flow of {T} (counter differences over the whole step)")
print(f"  frames into the NIC (InPackets)              {nic_in:14,d}")
print(f"  dropped by the NIC (InDroppedDma)            {nic_drop:14,d}")
print(f"  dropped in the kernel backlog (softnet)      {soft:14,d}   (time_squeeze, not a drop: {squeeze:,d})")
print(f"  UDP datagrams delivered to sockets           {udp_in:14,d}")
print(f"  UDP dropped, socket buffer full (Rcvbuf)     {udp_buf:14,d}   (all UDP errors {udp_err:,d})")
print(f"  packets the host received (SUMMARY)          {host:14,d}")
print(f"  other frames, not data (NIC frames - host data packets - drops; inferred: the FPGA's flow-control acks + control replies) {nic_in - host - nic_drop - soft - udp_buf:,d}")
for l, p, gb, gap, ovf, hd, rs, dead in lanes:
    print(f"  lane {l}: {int(p):,d} packets = {gb} GB, sequence gaps {gap}, UHD overflows {ovf}, host ring drops {hd}, "
          f"restarts {rs}, deaths {dead}")
lost = nic_drop + soft + udp_buf + sum(int(x[5]) for x in lanes)
print(f"  PACKETS LOST (NIC + softnet + socket + host ring drops) = {lost:,d}"
      + ("" if not host else f" = {100.0 * lost / (host + lost):.4f} % of the data packets"))
print(f"  sequence gaps = {sum(int(x[3]) for x in lanes):,d} gap EVENTS seen by the host (each event = one or more of the lost packets above, or a loss inside the X310 / UHD)")
