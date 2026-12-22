#!/usr/bin/env python3
"""Offline test of df_gate (D2 2026-12-11, DF plan 2026-12-21). Starts its own df_gate (offscreen, ports 158xx) with a fake DF scheduler
(accepts released requests, remembers their CF, can refuse one by closing it) and a fake core (status lines with df_active / df_cf and
module_cycles = drone cycles), sends module requests with DF/python/tools/df_send_request.py and checks the gate's states through its
control port. Nothing live is touched.
    python3 DF/df_gate/tests/test_d2_priority.py [path/to/df_gate]
Covers: the allow list and groups (drone / other), automatic mode (check after every 5 drone cycles, batch of up to 3 bands, drone first,
no pre-emption, run end -> DONE and the count restarts), STOP, a refused request (FAILED), a DF that never starts (back to WAITING),
a module that leaves before its request was sent, manual mode (Approve, pinned), custom priority (group, bands, deselect while running),
the order and the looks (saved, sent to a fake DF scheduler status port, sent again when it shows other values, the run's bands taken in
that order), and the defaults of a fresh priority file."""
import json, os, socket, struct, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); DF = os.path.dirname(os.path.dirname(HERE))
GATE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "build", "df_gate")
LISTEN, CTL, SCHED, CORE, STATUS = 15811, 15812, 15801, 15310, 15804
fails = []; procs = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)), flush=True)
    if not cond: fails.append(name)

class FakeSched(threading.Thread):                  # the DF scheduler side: every released request opens one connection
    def __init__(s, port=SCHED):
        super().__init__(daemon=True); s.conns = {}; s.lock = threading.Lock()
        s.srv = socket.create_server(("127.0.0.1", port)); s.srv.settimeout(0.1)
    def run(s):
        while True:
            try: c, _ = s.srv.accept(); c.setblocking(False); s.conns[c] = b""
            except socket.timeout: pass
            with s.lock:
                for c in list(s.conns):
                    try:
                        d = c.recv(65536)
                        if d == b"": del s.conns[c]; c.close()
                        else: s.conns[c] += d
                    except BlockingIOError: pass
                    except OSError: s.conns.pop(c, None)
    def open(s): return len(s.conns)
    def cfs(s):                                     # MHz of the requests received on the open connections
        with s.lock:
            return sorted(round(struct.unpack_from("<d", b, 32)[0] / 1e6, 3) for b in s.conns.values() if len(b) >= 41)
    def refuse(s, mhz):                             # as the real scheduler does with a refused request: close that connection
        with s.lock:
            for c, b in list(s.conns.items()):
                if len(b) >= 41 and abs(struct.unpack_from("<d", b, 32)[0] / 1e6 - mhz) < 0.01: c.close(); del s.conns[c]

class FakeCore(threading.Thread):                   # status lines with df_active (+ df_cf while active) and module_cycles, 5 per s
    def __init__(s):
        super().__init__(daemon=True); s.active = False; s.cf = 0; s.cycles = 0
        s.srv = socket.create_server(("127.0.0.1", CORE)); s.c = None
    def run(s):
        s.c, _ = s.srv.accept()
        while True:
            st = {"type": "status", "df_active": s.active, "module_cycles": [s.cycles, 0, 0, 0]}
            if s.active and s.cf: st["df_cf"] = s.cf
            try: s.c.sendall((json.dumps(st) + "\n").encode())
            except OSError: return
            time.sleep(0.2)

class FakeStatus(threading.Thread):                 # the DF scheduler's status port: records the gate's settings lines, answers status
    def __init__(s):
        super().__init__(daemon=True); s.lines = []; s.c = None
        s.srv = socket.create_server(("127.0.0.1", STATUS))
    def run(s):
        s.c, _ = s.srv.accept()
        for line in s.c.makefile():
            s.lines.append(line.strip())
    def status(s, drone, other, order):             # what a scheduler shows it uses
        s.c.sendall((json.dumps({"type": "df_status", "weights": {"drone": drone, "other": other}, "order": order}) + "\n").encode())
    def send(s, obj): s.c.sendall((json.dumps(obj) + "\n").encode())

def ctl(cmd, port=CTL):
    with socket.create_connection(("127.0.0.1", port)) as c:
        c.sendall((cmd + "\n").encode()); b = b""
        while not b.endswith(b"\n"): b += c.recv(65536)
    return json.loads(b)
def req(src, cf, port=LISTEN):
    p = subprocess.Popen([sys.executable, os.path.join(DF, "python", "tools", "df_send_request.py"), "--cf", str(cf), "--src", src,
                          "--port", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p); time.sleep(0.5); return p
def rows(port=CTL): return {r["id"]: r for r in ctl("list", port)["requests"]}
def state(i): return rows()[i]["state"]
def cycles_to(n):                                   # the drone module finishes cycles (the core's count goes up)
    while core.cycles < n: core.cycles += 1; time.sleep(0.25)
    time.sleep(0.5)
def run_ends():                                     # the DF scheduler gives the radio back (no source left)
    core.active = False; time.sleep(0.8)

sched, core, stat = FakeSched(), FakeCore(), FakeStatus(); sched.start(); core.start(); stat.start()
tmp = tempfile.mkdtemp(); pf = os.path.join(tmp, "df_priority.conf")
open(pf, "w").write("mode = auto\norder = drone,gnss,imsi\ncycles = 5\nno_cycle_s = 0\nstart_timeout_s = 5\nbatch = 3\n")
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
gate = subprocess.Popen([GATE, "--listen", str(LISTEN), "--control", str(CTL), "--df", f"127.0.0.1:{SCHED}", "--core", f"127.0.0.1:{CORE}",
                         "--df-status", f"127.0.0.1:{STATUS}", "--prio-file", pf], env=env, stdout=open(os.path.join(tmp, "gate.log"), "w"),
                        stderr=subprocess.STDOUT)
try:
    time.sleep(1.5)
    l = ctl("list")
    check("file read: AUTOMATIC, drone > gnss > IMSI, every 5 drone cycles, default priority, allow 1,4,7 (the default)",
          l["mode"] == "auto" and l["priority"] == ["DRONE", "gnss", "IMSI"] and l["cycles"]["every"] == 5
          and l["priority_mode"] == "default" and sorted(l["allow"]) == [1, 4, 7], l)
    check("the core's drone cycle count is read", l["core"] and l["cycles"]["count"] == 0 and l["cycles"]["since"] == 0, l["cycles"])
    check("order + looks sent to the DF scheduler's status port when it connects (weights 5 2, order 4,1,7)",
          stat.lines[:2] == ["weights 5 2", "order 4,1,7"] and l["looks"] == {"drone": 5, "other": 2} and l["order"] == [4, 1, 7], (stat.lines, l))
    stat.status(5, 2, [4, 1, 7]); time.sleep(0.3)
    check("its status shows them: in sync", ctl("list")["sched"] == {"addr": f"127.0.0.1:{STATUS}", "connected": True, "in_sync": True},
          ctl("list")["sched"])

    # ---- groups / allow list
    req("terrestrial", 446.1e6); req("RADAR", 9.4e9)
    r = rows()
    check("terrestrial (2) and radar (6) are REFUSED", r[1]["state"] == "REFUSED" and r[2]["state"] == "REFUSED", r)
    req("gnss", 1575.42e6); req("DRONE", 2437e6); req("IMSI", 1842.6e6); req("DRONE", 5785e6)
    r = rows()
    check("drone -> group drone; GNSS, IMSI -> group other", (r[3]["group"], r[4]["group"], r[5]["group"], r[6]["group"]) ==
          ("other", "drone", "other", "drone"), r)
    check("AUTOMATIC: requests WAIT for the check (no DF before 5 drone cycles)",
          all(r[i]["state"] == "WAITING" for i in (3, 4, 5, 6)) and sched.open() == 0, r)

    # ---- automatic switch every 5 drone cycles
    cycles_to(4)
    check("4 drone cycles: still nothing released", sched.open() == 0 and all(state(i) == "WAITING" for i in (3, 4, 5, 6)), rows())
    cycles_to(5)
    r = rows()
    check("5th drone cycle: ONE run of 3 bands - both drones first, then GNSS (priority); IMSI waits",
          r[4]["state"] == "DF RUNNING" and r[6]["state"] == "DF RUNNING" and r[3]["state"] == "DF RUNNING" and r[5]["state"] == "WAITING"
          and r[4]["run"] == r[6]["run"] == r[3]["run"] == 1 and sched.cfs() == [1575.42, 2437.0, 5785.0], (r, sched.cfs()))
    core.active = True; core.cf = 2437e6; time.sleep(0.6)
    req("IMSI", 2115e6)
    r = rows()
    check("a new request during the run only WAITS (no pre-emption, the run is not restarted)",
          r[7]["state"] == "WAITING" and sched.open() == 3 and ctl("list")["run"]["started"], (r, sched.open()))
    req("DRONE", 2437.4e6)
    check("a repeat (same source, CF within 1 MHz) counts on the running row", rows()[4]["requests"] == 2 and len(rows()) == 7, rows())
    cycles_to(5)
    run_ends()
    r = rows()
    check("the DF scheduler gives the radio back: the run's rows are DONE, connections closed, back to MON",
          all(r[i]["state"] == "DONE" for i in (3, 4, 6)) and sched.open() == 0 and not ctl("list")["run"]["on"], (r, sched.open()))
    check("the count restarted at the run's end: IMSI requests still wait", ctl("list")["cycles"]["since"] == 0
          and r[5]["state"] == "WAITING" and r[7]["state"] == "WAITING", ctl("list")["cycles"])
    cycles_to(9)
    check("4 cycles after the run: nothing released", sched.open() == 0, sched.cfs())
    cycles_to(10)
    r = rows()
    check("5 cycles after the run: the waiting IMSI bands go (one run of 2)", r[5]["state"] == "DF RUNNING" and r[7]["state"] == "DF RUNNING"
          and sched.cfs() == [1842.6, 2115.0], (r, sched.cfs()))
    s = ctl("stop"); time.sleep(0.5); r = rows()
    check("STOP: the whole run STOPPED, connections closed, mode stays AUTOMATIC",
          s["ok"] and r[5]["state"] == "STOPPED" and r[7]["state"] == "STOPPED" and sched.open() == 0 and ctl("list")["mode"] == "auto", (s, r))

    # ---- safety: refused request, DF that never starts, module gone before sending
    req("DRONE", 915e6)                             # #8
    cycles_to(15)
    check("next check: the drone band runs", state(8) == "DF RUNNING" and sched.cfs() == [915.0], (rows(), sched.cfs()))
    sched.refuse(915.0); time.sleep(0.6); r = rows()
    check("the DF scheduler closes the connection (refused): FAILED at once, the run is over (no stuck DF RUNNING)",
          r[8]["state"] == "FAILED" and "closed the connection" in r[8]["why"] and not ctl("list")["run"]["on"], r[8])
    req("gnss", 1227.6e6)                           # #9
    cycles_to(20)
    check("next check: GNSS released", state(9) == "DF RUNNING", rows())
    time.sleep(5.5); r = rows()                     # the core never goes into DF (e.g. no AoA connected)
    check("DF did not start within start_timeout_s: back to WAITING (try 1 of 3), connection closed, run over",
          r[9]["state"] == "WAITING" and "did not start" in r[9]["why"] and sched.open() == 0 and not ctl("list")["run"]["on"], r[9])

    # ---- manual mode
    ctl("mode manual"); time.sleep(0.3)
    cycles_to(25)
    check("MANUAL: a check point releases nothing", state(9) == "WAITING" and sched.open() == 0, rows())
    a = ctl("approve 9"); time.sleep(0.5); r = rows()
    check("MANUAL: Approve releases it at once, pinned", a["ok"] and r[9]["state"] == "DF RUNNING" and r[9]["pinned"], (a, r[9]))
    core.active = True; core.cf = 1227.6e6; time.sleep(0.6); run_ends()
    check("MANUAL: DF done -> DONE", state(9) == "DONE", rows()[9])
    check("mode manual saved", "mode = manual" in open(pf).read())

    # ---- custom priority
    ctl("mode auto"); ctl("priority custom"); c = ctl("custom group other"); time.sleep(0.3)
    req("DRONE", 5800e6); req("IMSI", 1850e6); req("gnss", 1176.45e6)    # #10 drone, #11 IMSI, #12 GNSS
    cycles_to(30)
    r = rows()
    check("CUSTOM group other: only GNSS / IMSI bands go, the drone band waits (not selected)",
          r[10]["state"] == "WAITING" and not r[10]["selected"] and r[11]["state"] == "DF RUNNING" and r[12]["state"] == "DF RUNNING", (c, r))
    core.active = True; core.cf = 1850e6; time.sleep(0.6)
    b = ctl("custom bands 1850"); time.sleep(0.5); r = rows()
    check("custom bands 1850 MHz while running: the deselected GNSS band goes back to WAITING, IMSI 1850 keeps running",
          b["ok"] and r[12]["state"] == "WAITING" and r[11]["state"] == "DF RUNNING" and sched.cfs() == [1850.0], (b, r, sched.cfs()))
    check("custom saved to the file", "priority = custom" in open(pf).read() and "custom_group = other" in open(pf).read()
          and "custom_bands = 1850.000000" in open(pf).read(), open(pf).read())
    check("bad band list refused", not ctl("custom bands nonsense")["ok"])
    run_ends()
    ctl("priority default"); ctl("custom bands all"); time.sleep(0.3)
    cycles_to(35)
    r = rows()
    check("back to DEFAULT: the drone band and the GNSS band go together", r[10]["state"] == "DF RUNNING" and r[12]["state"] == "DF RUNNING", r)
    t = ctl("tomon"); time.sleep(0.5); r = rows()
    check("Back to MON: the run ENDED, mode MANUAL", t["ok"] and r[10]["state"] == "ENDED" and r[12]["state"] == "ENDED"
          and sched.open() == 0 and ctl("list")["mode"] == "manual", r)

    # ---- order and looks (the DF console's Up / Down and looks boxes send these)
    n0 = len(stat.lines)
    lk = ctl("looks 3 1"); time.sleep(0.4); l = ctl("list")
    check("looks 3 1: accepted, shown, sent to the DF scheduler", lk["ok"] and l["looks"] == {"drone": 3, "other": 1}
          and stat.lines[n0:n0 + 2] == ["weights 3 1", "order 4,1,7"] and not l["sched"]["in_sync"], (lk, l["looks"], stat.lines[n0:]))
    check("bad looks refused (0, 101, one number)", not any(ctl(c)["ok"] for c in ("looks 0 2", "looks 5 101", "looks 5")))
    o = ctl("prio imsi,gnss,drone"); time.sleep(0.4)
    check("prio imsi,gnss,drone: accepted and sent (order 7,1,4)", o["ok"] and stat.lines[-1] == "order 7,1,4", stat.lines[n0:])
    f = open(pf).read()
    check("order and looks saved to the priority file", "order = imsi,gnss,drone" in f and "looks_drone = 3" in f and "looks_other = 1" in f, f)
    stat.status(3, 1, [7, 1, 4]); time.sleep(0.3)
    check("the scheduler shows them: in sync", ctl("list")["sched"]["in_sync"], ctl("list")["sched"])
    n1 = len(stat.lines)
    t0 = time.time()                                    # a restarted scheduler shows its config file values, a line a second
    while time.time() - t0 < 5 and len(stat.lines) < n1 + 2:
        stat.status(5, 2, []); time.sleep(0.5)
    check("a scheduler showing other values (restarted) gets them again (within 3 s of the last send)",
          stat.lines[n1:n1 + 2] == ["weights 3 1", "order 7,1,4"] and time.time() - t0 < 4, (stat.lines[n1:], time.time() - t0))
    stat.send({"type": "df_ack", "ok": False, "cmd": "order 7,1,4", "error": "test refusal"}); time.sleep(0.3)
    check("a refusal from the scheduler is logged", "DF scheduler refused 'order 7,1,4': test refusal" in open(os.path.join(tmp, "gate.log")).read())
    req("DRONE", 2450e6); req("gnss", 1227.6e6); req("IMSI", 1860e6)
    ctl("mode auto"); cycles_to(core.cycles + 5)
    glog = open(os.path.join(tmp, "gate.log")).read()
    import re
    m = re.findall(r"AUTO: check \(after 5 drone cycles\): DF run with 3 request\(s\): (.*) \[run", glog)
    check("the run's bands go in the new order: IMSI, gnss, DRONE", bool(m) and re.findall(r"(DRONE|gnss|IMSI) [\d.]+ MHz", m[-1]) ==
          ["IMSI", "gnss", "DRONE"], m[-1:] or glog[-800:])
finally:
    for p in procs: p.terminate()
    gate.terminate(); gate.wait(5)
log = open(os.path.join(tmp, "gate.log")).read()
check("the gate exits cleanly on SIGTERM with module and scheduler connections open (exit code 0)", gate.returncode == 0
      and "corrupted" not in log, (gate.returncode, log[-300:]))
check("every automatic decision logged with its reason", log.count("AUTO: check (after 5 drone cycles)") >= 3 and "DF run 1 over" in log, log[-1500:])

# ---- a fresh priority file: the defaults; a module that leaves before its request was sent
procs.clear()
hang = socket.socket(); hang.bind(("127.0.0.1", 15821)); hang.listen(0)       # never accepted: backlog 0 holds ONE connection,
fill = [socket.create_connection(("127.0.0.1", 15821), timeout=2)]               # so the gate's connect after it hangs (SYN retries)
pf2 = os.path.join(tmp, "fresh.conf")
gate2 = subprocess.Popen([GATE, "--listen", "15831", "--control", "15832", "--df", "127.0.0.1:15821", "--core", "127.0.0.1:15833",
                          "--df-status", "off", "--prio-file", pf2], env=env, stdout=open(os.path.join(tmp, "gate2.log"), "w"), stderr=subprocess.STDOUT)
try:
    time.sleep(1.5)
    l = ctl("list", 15832); f = open(pf2).read()
    check("fresh file: AUTOMATIC, drone > gnss > IMSI, 5 cycles, 60 s fallback, batch 3, default priority, written to the file",
          l["mode"] == "auto" and l["priority"] == ["DRONE", "gnss", "IMSI"] and l["cycles"]["every"] == 5 and l["cycles"]["no_cycle_s"] == 60
          and "order = drone,gnss,imsi" in f and "cycles = 5" in f and "batch = 3" in f, (l, f))
    check("fresh file: looks drone 5, other 2; --df-status off: not connected", l["looks"] == {"drone": 5, "other": 2}
          and "looks_drone = 5" in f and "looks_other = 2" in f and l["sched"] == {"addr": "off", "connected": False, "in_sync": False}, (l, f))
    check("no core: the drone cycle count is unknown (only the 60 s fallback applies)", l["cycles"]["count"] is None and not l["core"], l)
    m = req("DRONE", 2437e6, 15831)
    ctl("cycles 0", 15832); time.sleep(0.6)
    r = rows(15832)
    check("cycles 0 = check at once: released, connecting (the scheduler does not answer)", r[1]["state"] == "CONNECTING", r)
    m.terminate(); m.wait(); time.sleep(0.6); r = rows(15832)
    check("the module leaves before its request was sent: MODULE GONE, never sent, run over",
          r[1]["state"] == "MODULE GONE" and not ctl("list", 15832)["run"]["on"], r)
finally:
    gate2.terminate(); gate2.wait(5)
    check("the second gate exits cleanly too", gate2.returncode == 0, gate2.returncode)
    for s in fill: s.close()
    hang.close()
print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}  (gate logs: {tmp})")
sys.exit(1 if fails else 0)
