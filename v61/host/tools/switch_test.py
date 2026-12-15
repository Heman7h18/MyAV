#!/usr/bin/env python3
"""switch_test.py (2026-12-15): times MON (bypass) <-> DF (channelizer) on a running rx_channelize_v6 --mainapp (v6.1).
Sends "mode df <LO> <BW>" / "mode mon" on the control REP (5590), reads the S lines (5591) and checks each lane's live path:
MON = the --mon-raw-lanes lanes raw, DF = every lane chan. Prints every reply and the round-trip time. Nothing else is sent.
  switch_test.py [--cycles 5] [--lo 446.106e6] [--bw 20e6] [--raw 0,1,2,3] [--ctl tcp://127.0.0.1:5590] [--meta tcp://127.0.0.1:5591]"""
import argparse, re, threading, time
import zmq

ap = argparse.ArgumentParser()
ap.add_argument("--cycles", type=int, default=5)
ap.add_argument("--lo", type=float, default=446.106e6)
ap.add_argument("--bw", type=float, default=20e6)
ap.add_argument("--raw", default="0,1,2,3")
ap.add_argument("--ctl", default="tcp://127.0.0.1:5590")
ap.add_argument("--meta", default="tcp://127.0.0.1:5591")
a = ap.parse_args()
raw_lanes = {int(x) for x in a.raw.split(",") if x != ""}
ctx = zmq.Context.instance()
S = {}
def meta():
    s = ctx.socket(zmq.SUB); s.connect(a.meta); s.setsockopt_string(zmq.SUBSCRIBE, "")
    while True:
        ln = s.recv_string()
        m = re.match(r"S (\d) ", ln)
        if m: S[int(m.group(1))] = (time.time(), dict(re.findall(r"(\w+)=(\S+)", ln)))
threading.Thread(target=meta, daemon=True).start()

def cmd(text, tmo=15000):
    r = ctx.socket(zmq.REQ); r.setsockopt(zmq.RCVTIMEO, tmo); r.setsockopt(zmq.LINGER, 0); r.connect(a.ctl)
    t0 = time.time(); r.send_string(text)
    try: rep = r.recv_string()
    except zmq.Again: rep = "TIMEOUT"
    r.close(); return rep, (time.time() - t0) * 1e3

def paths(after, want):
    """wait for an S line of every lane newer than 'after'; return (ok, text)"""
    t_end = time.time() + 4
    while time.time() < t_end:
        if len(S) == 4 and all(S[l][0] > after for l in S): break
        time.sleep(0.05)
    txt, ok = [], True
    for l in sorted(S):
        p = S[l][1].get("path", "?"); w = "raw" if (want == "mon" and l in raw_lanes) else "chan"
        ok &= p == w; txt.append("%d:%s%s" % (l, p, "" if p == w else "(want %s)" % w))
    return ok, " ".join(txt)

time.sleep(2.5)
ok0, t0 = paths(0, "mon"); print("start   paths %s %s" % (t0, "PASS" if ok0 else "FAIL"), flush=True)
res = []
for c in range(1, a.cycles + 1):
    rep, ms = cmd("mode df %.0f %.0f" % (a.lo, a.bw)); t = time.time()
    okd, pd = paths(t, "df")
    print("cycle %d MON->DF %6.0f ms  %s | paths %s %s" % (c, ms, rep, pd, "PASS" if okd and rep.startswith("OK") else "FAIL"), flush=True)
    time.sleep(1.0)
    rep2, ms2 = cmd("mode mon"); t = time.time()
    okm, pm = paths(t, "mon")
    print("cycle %d DF->MON %6.0f ms  %s | paths %s %s" % (c, ms2, rep2, pm, "PASS" if okm and rep2.startswith("OK") else "FAIL"), flush=True)
    res.append((ms, ms2, okd and okm and rep.startswith("OK") and rep2.startswith("OK")))
    time.sleep(1.0)
if res:
    d = sorted(r[0] for r in res); m = sorted(r[1] for r in res)
    print("SUMMARY %d cycles: MON->DF median %.0f ms (max %.0f), DF->MON median %.0f ms (max %.0f), %d/%d cycles PASS"
          % (len(res), d[len(d) // 2], d[-1], m[len(m) // 2], m[-1], sum(r[2] for r in res), len(res)), flush=True)
