#!/usr/bin/env python3
# Non-root helper for the NIC queue steering of run_cores.sh (STEER=1). Root actions (ethtool -N, rps_cpus) stay in
# the runner, behind sudo the user authorised in the terminal.
#   ports <pid> <min_rb> <n>   print the local UDP ports of the host's DATA sockets = its sockets connected to the
#                              X310 (192.168.40.2:49153) whose kernel receive buffer (ss skmem rb) >= min_rb; exactly n
#                              of them or exit 2. (UHD: data sockets get recv_buff_size, x2 by the kernel; control /
#                              async sockets get ~25 MB, x2 = ~50 MB: eth_manager.cpp:306-308, 339-340.)
#   predict <port>...         RSS queue each port's flow will land on: Toeplitz hash (key + indirection table from
#                              `ethtool -x enp101s0`) over src IP 192.168.40.2, dst IP 192.168.40.1, src port 49153,
#                              dst port = the host's local port (standard IPv4 4-tuple order). An ASSUMPTION (the driver
#                              does not report the hashed fields): `verify` checks it on the real counters.
#   verify <eth_a> <eth_b> <softnet_a> <softnet_b> <q1> <q2>
#                              from two ethtool -S / softnet snapshots taken with traffic flowing: queues q1 and q2 must
#                              each carry >= 20 % of the frames and all other queues together <= 2 %; prints the CPUs
#                              that did the protocol work (softnet "processed" column) and their time_squeeze. Exit 2
#                              on failure.
import re, subprocess, sys
def ports(pid, min_rb, n):
    out = subprocess.run(["ss", "-uamnp"], capture_output=True, text=True).stdout.splitlines()
    found = []
    for i, l in enumerate(out):
        if f"pid={pid}," not in l or "192.168.40.2:49153" not in l: continue
        f = l.split(); local = f[3] if len(f) > 3 else ""
        sk = l if "skmem" in l else (out[i + 1] if i + 1 < len(out) else "")
        m = re.search(r"rb(\d+)", sk)
        if m and int(m.group(1)) >= min_rb: found.append((int(local.rsplit(":", 1)[1]), int(m.group(1))))
    if len(found) != n:
        sys.exit(print(f"steer: {len(found)} data sockets (rb >= {min_rb}) of pid {pid}, expected {n}: {found}") or 2)
    print(" ".join(str(p) for p, _ in sorted(found)))
def toeplitz(key, data):
    k = int.from_bytes(key, "big"); kb = len(key) * 8; h = 0
    for i, byte in enumerate(data):
        for b in range(8):
            if byte & (0x80 >> b): h ^= (k >> (kb - 32 - (i * 8 + b))) & 0xFFFFFFFF
    return h
def rss():
    o = subprocess.run(["ethtool", "-x", "enp101s0"], capture_output=True, text=True).stdout
    key = bytes(int(x, 16) for x in re.search(r"RSS hash key:\s*\n\s*([0-9a-f:]+)", o).group(1).split(":"))
    tbl = [int(x) for l in o.splitlines() if re.match(r"\s*\d+:\s", l) for x in l.split(":", 1)[1].split()]
    return key, tbl
def predict(ports):
    key, tbl = rss(); out = []
    for p in ports:
        data = bytes([192, 168, 40, 2, 192, 168, 40, 1]) + (49153).to_bytes(2, "big") + int(p).to_bytes(2, "big")
        out.append(tbl[toeplitz(key, data) % len(tbl)])
    print(" ".join(map(str, out)))
def eth(f): return {k: int(v) for k, v in re.findall(r"^\s*(\S.*?):\s+(\d+)\s*$", open(f).read(), re.M)}
def sn(f): return [[int(x, 16) for x in l.split()] for l in open(f) if l.strip()]
def verify(ea, eb, sa, sb, q1, q2):
    a, b = eth(ea), eth(eb)
    d = {q: b.get(f"Queue[{q}] InPackets", 0) - a.get(f"Queue[{q}] InPackets", 0) for q in range(8)}
    tot = sum(d.values()) or 1
    print("  steer check, frames per queue since the rules: " + " ".join(f"q{q}:{100.0 * v / tot:.1f}%" for q, v in d.items() if v)
          + f" (total {tot:,d})")
    s0, s1 = sn(sa), sn(sb)
    proc = {c: (y[0] - x[0], y[2] - x[2]) for c, (x, y) in enumerate(zip(s0, s1))}
    ptot = sum(v[0] for v in proc.values()) or 1
    print("  protocol work (softnet processed) per CPU: " + " ".join(f"CPU{c}:{100.0 * p / ptot:.0f}%(squeeze {s})"
                                                                     for c, (p, s) in proc.items() if p > 0.02 * ptot))
    ok = tot > 10000 and d[q1] >= 0.2 * tot and d[q2] >= 0.2 * tot and tot - d[q1] - d[q2] <= 0.02 * tot
    if not ok: sys.exit(print(f"steer: traffic NOT on queues {q1} and {q2} as steered") or 2)
    print(f"  steer check PASS: queues {q1} and {q2} carry {100.0 * (d[q1] + d[q2]) / tot:.1f} % of the frames")
c = sys.argv[1]
if c == "ports": ports(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))
elif c == "predict": predict(sys.argv[2:])
elif c == "verify": verify(*sys.argv[2:6], int(sys.argv[6]), int(sys.argv[7]))
else: sys.exit("usage: steer.py ports <pid> <min_rb> <n> | verify <eth_a> <eth_b> <softnet_a> <softnet_b> <q1> <q2>")
