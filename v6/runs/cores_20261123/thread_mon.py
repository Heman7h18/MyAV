#!/usr/bin/env python3
# ~100 ms monitor for the multi-core test (rev 3). Per sample:
#   "<t> th dt:<s> tid:cpu:on_ms:wait_ms:nonvol:vol ..."  every thread of the host: CPU it last ran on, ms on a CPU,
#       ms waiting for a CPU (run queue), nonvoluntary and voluntary context switches, all over the last dt seconds
#       (absolute, not normalised; /proc/<tid>/schedstat + status). Voluntary switches show hand-offs between threads
#       (e.g. UHD's "zero_copy_recv" -> host rx thread) that cost wake-up time without showing up as CPU time.
#   "<t> cpu c:busy%:irq+softirq% ..."  every CPU >= 5 % busy.
#   "<t> names tid:comm ..."  at the start and whenever the thread set changes.
# t = end of the interval. Ends by itself when the host exits; flushes on SIGTERM. No root.
# usage: thread_mon.py <host pid> <out>
import os, signal, sys, time
pid, out = int(sys.argv[1]), sys.argv[2]
signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
def threads():
    r = {}
    for t in os.listdir(f"/proc/{pid}/task"):
        try:
            s = open(f"/proc/{pid}/task/{t}/stat").read(); f = s[s.rfind(")") + 2:].split()
            run, wait, _ = map(int, open(f"/proc/{pid}/task/{t}/schedstat").read().split())
            st = {l.split(":")[0]: l.split()[1] for l in open(f"/proc/{pid}/task/{t}/status") if "ctxt_switches" in l}
            r[int(t)] = (run, int(f[36]), wait, int(st.get("nonvoluntary_ctxt_switches", 0)), int(st.get("voluntary_ctxt_switches", 0)))
        except (OSError, ValueError): pass
    return r
def names(ts):
    r = []
    for t in sorted(ts):
        try: r.append(f"{t}:{open(f'/proc/{pid}/task/{t}/comm').read().strip().replace(' ', '_')}")
        except OSError: pass
    return " ".join(r)
def cpus():
    r = {}
    for l in open("/proc/stat"):
        if l.startswith("cpu") and l[3].isdigit():
            c = l.split(); v = list(map(int, c[1:9])); r[int(c[0][3:])] = (sum(v), sum(v) - v[3] - v[4], v[5] + v[6])
    return r
pt, pc, t0 = threads(), cpus(), time.time()
with open(out, "w", buffering=1 << 16) as f:
    f.write(f"{t0:.3f} names {names(pt)}\n")
    while os.path.exists(f"/proc/{pid}"):
        time.sleep(0.1)
        try: nt = threads()
        except OSError: break
        nc, t = cpus(), time.time(); dt = t - t0
        if set(nt) != set(pt): f.write(f"{t:.3f} names {names(nt)}\n")
        th = " ".join(f"{k}:{v[1]}:{(v[0] - pt[k][0]) / 1e6:.1f}:{(v[2] - pt[k][2]) / 1e6:.1f}:{v[3] - pt[k][3]}:{v[4] - pt[k][4]}"
                      for k, v in sorted(nt.items()) if k in pt)
        cl = []
        for k, v in nc.items():
            tot = v[0] - pc[k][0]
            if tot <= 0: continue
            b, s = 100.0 * (v[1] - pc[k][1]) / tot, 100.0 * (v[2] - pc[k][2]) / tot
            if b >= 5: cl.append(f"{k}:{b:.0f}:{s:.0f}")
        f.write(f"{t:.3f} th dt:{dt:.4f} {th}\n{t:.3f} cpu {' '.join(cl)}\n")
        pt, pc, t0 = nt, nc, t
