#!/usr/bin/env python3
"""Offline test of df_gate D2 (priority + AUTO, HemP 2026-12-11). Starts its own df_gate (offscreen, ports 158xx) with a fake DF
scheduler (accepts approved requests, counts open connections) and a fake core (status lines with df_active), sends module
requests with DF/python/tools/df_send_request.py and checks the gate's states through its control port. Nothing live is touched.
    python3 DF/df_gate/tests/test_d2_priority.py [path/to/df_gate]"""
import json, os, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); DF = os.path.dirname(os.path.dirname(HERE))
GATE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "build_pc", "df_gate")
LISTEN, CTL, SCHED, CORE = 15811, 15812, 15801, 15310
fails = []; procs = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)), flush=True)
    if not cond: fails.append(name)

class FakeSched(threading.Thread):                  # the DF scheduler side: every approved request opens one connection
    def __init__(s):
        super().__init__(daemon=True); s.conns = []; s.srv = socket.create_server(("127.0.0.1", SCHED)); s.srv.settimeout(0.2)
    def run(s):
        while True:
            try: c, _ = s.srv.accept(); c.setblocking(False); s.conns.append(c)
            except socket.timeout: pass
            for c in list(s.conns):
                try:
                    d = c.recv(65536)
                    if d == b"": s.conns.remove(c); c.close()
                except BlockingIOError: pass
                except OSError: s.conns.remove(c)
    def open(s): return len(s.conns)

class FakeCore(threading.Thread):                   # status lines with df_active (+ df_cf while active, as the core), 5 per s
    def __init__(s):
        super().__init__(daemon=True); s.active = False; s.cf = 0; s.srv = socket.create_server(("127.0.0.1", CORE)); s.c = None
    def run(s):
        s.c, _ = s.srv.accept()
        while True:
            st = {"type": "status", "df_active": s.active}
            if s.active and s.cf: st["df_cf"] = s.cf
            try: s.c.sendall((json.dumps(st) + "\n").encode())
            except OSError: return
            time.sleep(0.2)

def ctl(cmd):
    with socket.create_connection(("127.0.0.1", CTL)) as c:
        c.sendall((cmd + "\n").encode()); b = b""
        while not b.endswith(b"\n"): b += c.recv(65536)
    return json.loads(b)
def req(src, cf):
    p = subprocess.Popen([sys.executable, os.path.join(DF, "python", "tools", "df_send_request.py"), "--cf", str(cf), "--src", src,
                          "--port", str(LISTEN)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p); time.sleep(0.6); return p
def rows(): return {r["id"]: r for r in ctl("list")["requests"]}
def state(i): return rows()[i]["state"]

sched, core = FakeSched(), FakeCore(); sched.start(); core.start()
tmp = tempfile.mkdtemp(); pf = os.path.join(tmp, "df_priority.conf")
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
gate = subprocess.Popen([GATE, "--listen", str(LISTEN), "--control", str(CTL), "--df", f"127.0.0.1:{SCHED}", "--core", f"127.0.0.1:{CORE}",
                         "--allow", "2,4,6,7", "--prio-file", pf], env=env, stdout=open(os.path.join(tmp, "gate.log"), "w"), stderr=subprocess.STDOUT)
try:
    time.sleep(1.5)
    l = ctl("list")
    check("default mode AUTO, priority drone > radar > IMSI > terrestrial", l["mode"] == "auto" and l["priority"] == ["DRONE", "RADAR", "IMSI", "terrestrial"], l)
    check("priority file written with the defaults", "order = drone,radar,imsi,terrestrial" in open(pf).read() and "mode = auto" in open(pf).read())
    req("terrestrial", 446.1e6); time.sleep(0.5)
    check("AUTO: terrestrial approved at once (nothing running)", state(1) == "DF RUNNING" and sched.open() == 1, rows())
    core.active = True; core.cf = 446.1e6; time.sleep(0.6)
    req("DRONE", 5.8e9); time.sleep(0.6)
    r = rows()
    check("AUTO: drone pre-empts terrestrial", r[2]["state"] == "DF RUNNING" and r[1]["state"] == "WAITING" and r[1]["preempted"] == 1, r)
    check("one DF connection at a time after the pre-emption", sched.open() == 1, sched.open())
    core.cf = 5.8e9; time.sleep(0.6)               # HW 2026-12-11: DF stays active straight into the drone's DF (no idle edge)
    check("DF active across the hand-over: drone still running", state(2) == "DF RUNNING", rows())
    req("RADAR", 9.4e9); time.sleep(0.5)
    check("AUTO: radar (lower than drone) waits", state(3) == "WAITING" and state(2) == "DF RUNNING", rows())
    req("DRONE", 5.8005e9); time.sleep(0.4)
    r = rows(); check("a repeat (same source, CF within 1 MHz) counts on the running row", len(r) == 3 and r[2]["requests"] == 2, r)
    core.active = False; time.sleep(0.8)
    r = rows()
    check("drone DF done -> DONE (its own CF was seen); radar (2) before terrestrial (4) starts",
          r[2]["state"] == "DONE" and r[3]["state"] == "DF RUNNING" and r[1]["state"] == "WAITING", r)
    core.active = True; core.cf = 9.4e9; time.sleep(0.6)
    a = ctl("approve 1"); time.sleep(0.6); r = rows()
    check("user Approve of terrestrial wins: it runs, pinned; radar back to WAITING and held",
          r[1]["state"] == "DF RUNNING" and r[1]["pinned"] and r[3]["state"] == "WAITING" and r[3]["held"], r)
    req("DRONE", 2.437e9); time.sleep(0.6); r = rows()
    check("a pinned request is never pre-empted by AUTO (drone waits)", r[1]["state"] == "DF RUNNING" and r[4]["state"] == "WAITING", r)
    ctl("unpin 1"); time.sleep(0.6); r = rows()
    check("unpin -> AUTO pre-empts with the higher-priority drone", r[4]["state"] == "DF RUNNING" and r[1]["state"] == "WAITING", r)
    p = ctl("prio terrestrial,drone,radar,imsi"); time.sleep(0.6); r = rows()
    check("priority changed live: terrestrial now first pre-empts the drone", p["ok"] and r[1]["state"] == "DF RUNNING" and r[4]["state"] == "WAITING", (p, r))
    check("priority saved to the file", "order = terrestrial,drone,radar,imsi" in open(pf).read())
    check("bad priority list refused", not ctl("prio drone,nonsense")["ok"])
    ctl("hold 4"); ctl("mode manual"); time.sleep(0.3)
    check("mode manual saved", "mode = manual" in open(pf).read() and ctl("list")["mode"] == "manual")
    t = ctl("tomon"); time.sleep(0.5); r = rows()
    check("Back to MON: running ended, mode MANUAL, nothing restarts", t["ok"] and r[1]["state"] == "ENDED" and sched.open() == 0
          and all(x["state"] != "DF RUNNING" for x in r.values()), r)
    req("RADAR", 3.1e9); time.sleep(0.6)
    check("MANUAL: a new request only waits", rows()[5]["state"] == "WAITING" and sched.open() == 0, rows())
    ctl("mode auto"); time.sleep(0.6); r = rows()
    check("back to AUTO: the best UNHELD waiting request starts (new radar 5; radar 3 + drone 4 stay held)",
          r[5]["state"] == "DF RUNNING" and r[3]["state"] == "WAITING" and r[3]["held"] and r[4]["state"] == "WAITING" and r[4]["held"], r)
    ctl("release 4"); time.sleep(0.6); r = rows()
    check("release the drone -> with terrestrial,drone,radar it pre-empts radar 5", r[4]["state"] == "DF RUNNING" and r[5]["state"] == "WAITING"
          and r[5]["preempted"] == 1, r)
    procs[-2].terminate() if len(procs) > 1 else None
finally:
    for p in procs: p.terminate()
    gate.terminate(); gate.wait(5)
log = open(os.path.join(tmp, "gate.log")).read()
check("every AUTO decision logged with its reason", log.count("AUTO: request") >= 5 and "pre-empts running" in log, log[-800:])
print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}  (gate log: {tmp}/gate.log)")
sys.exit(1 if fails else 0)
