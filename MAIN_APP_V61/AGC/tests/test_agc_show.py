#!/usr/bin/env python3
"""AGC SHOW mode offline (2026-12-22, HemP: "just show what the AGC is ready to send, from the IQ it is already given").
The real core with its test radio (RFFE control + levels that follow the gains, lane 1 TETRA only) started with --agc-show and the
real agc_service, private ports:
  S1  status: AGC connected, show_only, decisions coming; applied stays 0
  S2  look lines carry the AGC's decision (3 packets byte-exact, P from the IQ) marked show_only
  S3  the looks keep running at the PLAN gain (the decision is not applied) and the RFFE words are never written (rffe_set false)
  S4  core log: "[SHOW: calculated only, not applied]"; no "[RFFE not set]"
  S5  control AGC ON = apply: the looks then run at the decision's gain (2nd cuts behaviour); AGC SHOW = back to the plan gain
    python3 AGC/tests/test_agc_show.py"""
import json, os, socket, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(os.path.join(HERE, "..", ".."))
CORE = os.environ.get("AGC_SHOW_CORE") or os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
AGC = os.path.join(APP, "AGC", "build", "agc_service")
tmp = tempfile.mkdtemp(prefix="agc_show_")
fails, procs = [], []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)[:1200]), flush=True)
    if not cond: fails.append(name)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def text(p): return open(p, errors="replace").read() if os.path.exists(p) else ""


def wait(cond, timeout, step=0.1):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v: return v
        time.sleep(step)
    return cond()


class Feed(threading.Thread):
    def __init__(s, port):
        super().__init__(daemon=True); s.looks, s.status, s.plan = [], None, {}
        s.sock = socket.create_connection(("127.0.0.1", port), timeout=5); s.start()

    def run(s):
        f = s.sock.makefile()
        for line in f:
            try: o = json.loads(line)
            except ValueError: continue
            t = o.get("type")
            if t == "look" and o.get("lane") == 1: s.looks.append(o)
            elif t == "status": s.status = o
            elif t == "plan": s.plan[o["lane"]] = o

    def send(s, line): s.sock.sendall((line + "\n").encode())


agc_port, feed_port, base = free_port(), free_port(), free_port()
core_log, agc_log = os.path.join(tmp, "core.log"), os.path.join(tmp, "agc.log")
core = subprocess.Popen([CORE, "--test-agc-level", "-60,30", "--only", "1=TETRA", "--disable", "0", "--disable", "2", "--disable", "3",
                         "--agc-port", str(agc_port), "--agc-show", "--module-port", str(base), "--feed-port", str(feed_port),
                         "--results", tmp], stdout=open(core_log, "w"), stderr=subprocess.STDOUT)
procs.append(core)
try:
    if not wait(lambda: f"AGC port 127.0.0.1:{agc_port} open" in text(core_log), 30): sys.exit("core did not start:\n" + text(core_log)[-3000:])
    feed = Feed(feed_port)
    procs.append(subprocess.Popen([AGC, "--core", f"127.0.0.1:{agc_port}"], stdout=open(agc_log, "w"), stderr=subprocess.STDOUT))
    shown = lambda: [l for l in feed.looks if l.get("agc") and l["agc"].get("show_only") is True and l["agc"].get("action") != "lookup"]
    wait(lambda: len(shown()) >= 5, 30)
    st = (feed.status or {}).get("agc") or {}
    check("S1 status: AGC connected, show_only, decisions; nothing applied", st.get("connected") is True and st.get("show_only") is True
          and st.get("decisions", 0) > 0 and st.get("applied") == 0, st)
    sh = shown()
    a = sh[-1]["agc"] if sh else {}
    check("S2 look lines carry the AGC's decision from the IQ: 3 packets (6 bytes each), P measured, marked show_only",
          len(sh) >= 5 and len(a.get("pkt", [])) == 3 and all(len(p.split()) == 6 for p in a.get("pkt", []))
          and isinstance(a.get("p_dbm"), (int, float)) and a.get("show_only") is True, sh[-1:] if sh else feed.looks[-2:])
    plan_g = {b["cf"]: b["gain"] for b in feed.plan.get(1, {}).get("bands", [])}
    gains = {(l["cf"], l["gain"]) for l in sh}
    check("S3 the looks run at the PLAN gain (decision not applied), RFFE words never written",
          len(sh) >= 5 and all(abs(g - plan_g.get(cf, -999)) < 0.01 for cf, g in gains) and not any(l["agc"].get("rffe_set") for l in sh)
          and any(abs(l["agc"]["gain"] - l["gain"]) > 0.5 for l in sh), (gains, plan_g, [(l["gain"], l["agc"]["gain"]) for l in sh[-3:]]))
    lg = text(core_log)
    check("S4 core log: decisions logged as calculated only; no RFFE write", "[SHOW: calculated only, not applied]" in lg
          and "[RFFE not set]" not in lg and "AGC SHOW mode" in lg, [l for l in lg.splitlines() if "[agc]" in l][-6:])
    n0 = len(feed.looks)
    feed.send("AGC ON")
    applied = lambda: [l for l in feed.looks[n0:] if l.get("agc") and l["agc"].get("show_only") is False and abs(l["gain"] - l["agc"]["gain"]) < 0.01]
    ok_on = wait(lambda: len(applied()) >= 3, 30)
    n1 = len(feed.looks)
    feed.send("AGC SHOW")
    back = lambda: [l for l in feed.looks[n1:] if l.get("agc") and l["agc"].get("show_only") is True and abs(l["gain"] - plan_g.get(l["cf"], -999)) < 0.01]
    ok_show = wait(lambda: len(back()) >= 3, 30)
    check("S5 AGC ON applies the decision (look gain = decision gain); AGC SHOW goes back to the plan gain",
          bool(ok_on) and bool(ok_show), ([(l["gain"], (l.get("agc") or {}).get("gain"), (l.get("agc") or {}).get("show_only")) for l in feed.looks[n0:][-6:]]))
finally:
    for p in procs[::-1]:
        p.terminate()
        try: p.wait(10)
        except subprocess.TimeoutExpired: p.kill()
print(f"\n{'FAILED: ' + ', '.join(fails) if fails else 'all checks passed'}   (logs: {tmp})")
sys.exit(1 if fails else 0)
