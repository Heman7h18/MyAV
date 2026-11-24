#!/usr/bin/env python3
# Pin the threads of a running rx_channelize_v6 (no root: own process). Per lane three hot threads, each on its own
# physical core (CPU n and n+16 are one core on this Xeon 4216; NIC queue IRQs are on CPUs 1-8):
#   UHD receive thread "zero_copy_recv" (UHD eth_manager.cpp:350-353, one per streamer, created in get_rx_stream in
#   --lanes order), host rx thread, host work thread (created rx, work per lane in --lanes order, then meta, then ctl:
#   rx_channelize_v6.cpp:684-700). Everything else of the process (main = watchdog / restarts, meta, ctl, ZMQ and other
#   UHD threads) goes to the "rest" CPUs. NEVER put zero_copy_recv on the rx thread's core (offline: 365k -> 78k pkt/s).
# Identification: zero_copy_recv by name; host threads = threads named like the process, created after the last
# zero_copy_recv (tid order), exactly 2 x lanes + 2 of them, and the rx / work roles are checked from the kernel wait
# channel over ~1 s (/proc/.../wchan; /proc/.../syscall needs ptrace rights): a work thread sleeps in nanosleep whenever
# its ring is empty (rx_channelize_v6.cpp:186), the rx thread never calls nanosleep (it waits in UHD's futex). Works
# with traffic flowing too (the first rule, voluntary switches, failed when a lane had channels open at gain 0).
# Before pinning it also checks the machine: every hot CPU's hyperthread sibling is CPU + 16, no enp101s0 interrupt and
# no RPS mask touches a hot CPU or its sibling (RPS fff = CPUs 0-11 would put softirq on 9-11: use 1ff first).
# Refuses (exit 2, nothing pinned) if anything does not match. --show: prints the map only (no machine check; the role
# check is retried 3 times because a channel open at gain 0 makes the rx thread busy), labelled "not pinned".
# usage: pin_threads.py <pid> <lanes, e.g. 1 or 2> [--show]
import os, sys, time
LAYOUT = {1: dict(uz=[10], rx=[11], wk=[12], rest=[9, 25]),           # CPU 9 carries the NIC's link IRQ 103: not hot
          2: dict(uz=[10, 13], rx=[11, 14], wk=[12, 15], rest=[9, 25])}
pid, nl = int(sys.argv[1]), int(sys.argv[2]); show = "--show" in sys.argv
def comm(t):
    try: return open(f"/proc/{pid}/task/{t}/comm").read().strip()
    except OSError: return None
def vol(t):
    try: return int(next(l.split()[1] for l in open(f"/proc/{pid}/task/{t}/status") if l.startswith("voluntary_ctxt")))
    except (OSError, StopIteration): return None
tids = sorted(int(t) for t in os.listdir(f"/proc/{pid}/task"))
main_comm = comm(pid)
uz = [t for t in tids if comm(t) == "zero_copy_recv"]
if len(uz) != nl: sys.exit(print(f"pin_threads: {len(uz)} zero_copy_recv threads, expected {nl}: {[(t, comm(t)) for t in tids]}") or 2)
host = [t for t in tids if t > max(uz) and comm(t) == main_comm]
if len(host) != 2 * nl + 2: sys.exit(print(f"pin_threads: {len(host)} host threads after the last zero_copy_recv, expected {2 * nl + 2}: {[(t, comm(t)) for t in tids]}") or 2)
rx, wk = host[0:2 * nl:2], host[1:2 * nl:2]
def wchan(t):
    try: return open(f"/proc/{pid}/task/{t}/wchan").read().strip()
    except OSError: return ""
v0 = {t: vol(t) for t in rx + wk}; seen = {t: {} for t in rx + wk}
for _ in range(400):                                   # ~1 s
    for t in seen:
        w = wchan(t); seen[t][w] = seen[t].get(w, 0) + 1
    time.sleep(0.0025)
sw = {t: (vol(t) or 0) - (v0[t] or 0) for t in v0}
ns = lambda t: sum(n for w, n in seen[t].items() if "nanosleep" in w)
bad = [k for k in range(nl) if ns(rx[k]) > 0 or ns(wk[k]) == 0]
if bad: sys.exit(print(f"pin_threads: roles not confirmed (work thread must be seen in nanosleep, the rx thread never): "
                       f"wait channels { {t: seen[t] for t in seen} } rx {rx} work {wk}") or 2)
L = LAYOUT[nl]; plan = {}
if not show:                                           # the machine must match the layout's assumptions
    hot = L["uz"] + L["rx"] + L["wk"]; both = set(hot) | {c + 16 for c in hot}
    for c in hot:
        sib = open(f"/sys/devices/system/cpu/cpu{c}/topology/thread_siblings_list").read().strip()
        if sib != f"{c},{c + 16}": sys.exit(print(f"pin_threads: CPU {c} siblings '{sib}', layout assumes {c},{c + 16}") or 2)
    for l in open("/proc/interrupts"):
        if "enp101s0" in l:
            irq = l.split(":")[0].strip(); eff = open(f"/proc/irq/{irq}/effective_affinity_list").read().strip()
            cs = {int(x) for part in eff.split(",") for x in (range(int(part.split("-")[0]), int(part.split("-")[-1]) + 1))}
            if cs & both: sys.exit(print(f"pin_threads: enp101s0 IRQ {irq} on CPU {eff} = a hot CPU or its sibling") or 2)
    import glob
    for q in glob.glob("/sys/class/net/enp101s0/queues/rx-*/rps_cpus"):
        m = int(open(q).read().strip().replace(",", ""), 16)
        if any((m >> c) & 1 for c in both): sys.exit(print(f"pin_threads: {q} = {m:x} includes a hot CPU or its sibling (sudo bash tune_cores.sh rps 1ff)") or 2)
for k in range(nl): plan[uz[k]] = ("uhd_recv", k, L["uz"][k]); plan[rx[k]] = ("rx", k, L["rx"][k]); plan[wk[k]] = ("work", k, L["wk"][k])
rest = set(L["rest"])
for t in tids:
    if t not in plan: plan[t] = (comm(t), -1, None)
for t in tids:
    role, k, c = plan[t]
    cpus = {c} if c is not None else rest
    if not show:
        try: os.sched_setaffinity(t, cpus)
        except OSError as e: sys.exit(print(f"pin_threads: tid {t}: {e}") or 2)
    sv = f" ({sw[t]} switches/s, nanosleep seen {ns(t)}x)" if t in sw else ""
    print(f"  tid {t:7d} {role:16s} lane-index {k:2d} -> CPU {sorted(os.sched_getaffinity(t))}{' (not pinned; planned ' + str(sorted(cpus)) + ')' if show else ''}{sv}")
print("pin_threads: " + ("shown only" if show else "pinned") + f" ({nl} lane(s)); siblings of the hot CPUs ({', '.join(str(c + 16) for c in L['uz'] + L['rx'] + L['wk'])}) must stay free")
