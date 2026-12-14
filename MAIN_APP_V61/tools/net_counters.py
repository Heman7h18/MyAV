#!/usr/bin/env python3
"""Packet-loss recorder (2026-12-03): once per second, every counter that tells WHERE a lost packet went, as one CSV row.
Read-only (ethtool -S, /proc, /sys). Run beside rx_channelize_v6; classify a host sequence gap afterwards by which column moved:
  <nic>_rx_errors / <nic>_crc       frames damaged on the wire (cable / SFP)
  <nic>_dma_drop                    frames the NIC could not hand to the PC (InDroppedDma)
  softnet_drop                      kernel backlog drops
  udp_rcvbuf_err / udp_in_err       datagrams dropped at a full socket
  nothing moved but host gaps rose  lost before the PC (USRP side / switchless link) or a sequence restart
    tools/net_counters.py [--nics enp101s0,enp180s0] [--out run_logs/net_counters.csv] [--secs 0]
"""
import argparse
import re
import subprocess
import sys
import time

ap = argparse.ArgumentParser()
ap.add_argument("--nics", default="enp101s0,enp180s0")
ap.add_argument("--out", default="run_logs/net_counters.csv")
ap.add_argument("--secs", type=float, default=0, help="0 = until Ctrl-C")
a = ap.parse_args()
nics = [n for n in a.nics.split(",") if n]


def ethtool(n):
    out = subprocess.run(["ethtool", "-S", n], capture_output=True, text=True).stdout
    d = dict((k.strip(), int(v)) for k, v in re.findall(r"^\s*([^:]+):\s*(\d+)\s*$", out, re.M))
    sysfs = lambda f: int(open("/sys/class/net/%s/statistics/%s" % (n, f)).read())
    return {"rx_packets": sysfs("rx_packets"), "rx_bytes": sysfs("rx_bytes"), "rx_errors": sysfs("rx_errors"),
            "crc": sysfs("rx_crc_errors"), "dma_drop": d.get("InDroppedDma", 0), "rx_dropped": sysfs("rx_dropped")}


def udp():
    l = [x.split() for x in open("/proc/net/snmp") if x.startswith("Udp:")]
    d = dict(zip(l[0][1:], map(int, l[1][1:])))
    return {"udp_in": d["InDatagrams"], "udp_rcvbuf_err": d["RcvbufErrors"], "udp_in_err": d["InErrors"]}


def softnet():
    return {"softnet_drop": sum(int(x.split()[1], 16) for x in open("/proc/net/softnet_stat"))}


def row():
    r = {"epoch": "%.3f" % time.time()}
    for n in nics:
        for k, v in ethtool(n).items():
            r["%s_%s" % (n, k)] = v
    r.update(udp())
    r.update(softnet())
    return r


first = row()
cols = list(first)
with open(a.out, "w") as f:
    f.write(",".join(cols) + "\n")
    f.write(",".join(str(first[c]) for c in cols) + "\n")
    f.flush()
    t0 = time.time()
    loss = [c for c in cols if c.endswith(("rx_errors", "crc", "dma_drop", "rx_dropped", "rcvbuf_err", "udp_in_err", "softnet_drop"))]
    try:
        while not a.secs or time.time() - t0 < a.secs:
            time.sleep(1.0)
            r = row()
            f.write(",".join(str(r[c]) for c in cols) + "\n")
            f.flush()
            moved = ["%s +%d" % (c, int(r[c]) - int(first[c])) for c in loss if int(r[c]) != int(first[c])]
            sys.stdout.write("\r%s  loss counters since start: %s" % (time.strftime("%H:%M:%S"), ", ".join(moved) or "none moved") + " " * 10)
            sys.stdout.flush()
    except KeyboardInterrupt:
        pass
print("\nwritten", a.out)
