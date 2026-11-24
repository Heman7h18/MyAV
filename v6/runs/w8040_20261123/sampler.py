#!/usr/bin/env python3
# 10 ms wall-clock sampler for the w8040 run: the host's own UDP sockets (rx_queue bytes, drops), softnet
# dropped/squeezed summed over CPUs, and every 100 ms the NIC's drop/error counters. usage: sampler.py <host pid> <out>
import os, re, sys, time, subprocess
pid, out = int(sys.argv[1]), sys.argv[2]
def inodes():
    s = set()
    for fd in os.listdir(f"/proc/{pid}/fd"):
        try:
            m = re.match(r"socket:\[(\d+)\]", os.readlink(f"/proc/{pid}/fd/{fd}"))
            if m: s.add(m.group(1))
        except OSError: pass
    return s
ino, n = set(), 0
with open(out, "w", buffering=1 << 16) as f:
    while os.path.exists(f"/proc/{pid}"):
        t = time.time()
        if n % 100 == 0:
            try: ino = inodes()
            except OSError: break
        socks = []
        for l in open("/proc/net/udp").readlines()[1:]:
            c = l.split()
            if c[9] in ino:   # local port : rx_queue bytes : drops
                socks.append(f"{int(c[1].split(':')[1], 16)}:{int(c[4].split(':')[1], 16)}:{c[12]}")
        dr = sq = 0
        for l in open("/proc/net/softnet_stat"):
            c = l.split(); dr += int(c[1], 16); sq += int(c[2], 16)
        f.write(f"{t:.3f} sn {dr} {sq} u {' '.join(socks)}\n")
        if n % 10 == 0:
            e = subprocess.run(["ethtool", "-S", "enp101s0"], capture_output=True, text=True).stdout
            k = [l.strip().replace(" ", "") for l in e.splitlines() if re.search("drop|err|miss|fifo|over", l, re.I) and not l.strip().endswith(": 0")]
            f.write(f"{t:.3f} eth {' '.join(k)}\n")
        n += 1
        time.sleep(max(0.0, 0.01 - (time.time() - t)))
