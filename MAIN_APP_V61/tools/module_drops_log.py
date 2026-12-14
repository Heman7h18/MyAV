#!/usr/bin/env python3
"""module_drops_log.py -- read-only watcher of the per-module sent / drops counters the MON dashboard shows.
Listens as one more client on the core's feed (127.0.0.1:5310); sends nothing.  Logs every 10 s to
run_logs/module_drops_<stamp>.csv (time, lane, module, sent, drops, new_drops) and prints a line whenever drops grow.
  python3 tools/module_drops_log.py --until 18:00 [--quiet]        stop with Ctrl+C / kill -INT
"""
import argparse, datetime, json, os, signal, socket, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
stop = [False]
signal.signal(signal.SIGINT, lambda *a: stop.__setitem__(0, True))
signal.signal(signal.SIGTERM, lambda *a: stop.__setitem__(0, True))
ap = argparse.ArgumentParser()
ap.add_argument("--port", type=int, default=5310)
ap.add_argument("--until", default="")
ap.add_argument("--every", type=float, default=10.0)
ap.add_argument("--quiet", action="store_true")
a = ap.parse_args()
end = None
if a.until:
    t = datetime.datetime.strptime(a.until, "%H:%M").time(); d = datetime.datetime.combine(datetime.date.today(), t)
    end = d if d > datetime.datetime.now() else d + datetime.timedelta(days=1)
path = os.path.join(ROOT, "run_logs", "module_drops_%s.csv" % time.strftime("%Y%m%d_%H%M%S"))
f = open(path, "w"); f.write("time,lane,module,sent,drops,new_drops\n"); f.flush()
latest = {}; prev = {}; nxt = 0.0; s = None; buf = b""
if not a.quiet: print("logging to", path)
while not stop[0] and not (end and datetime.datetime.now() >= end):
    if s is None:
        try: s = socket.create_connection(("127.0.0.1", a.port), timeout=3); s.settimeout(1.0); buf = b""
        except OSError: time.sleep(2); continue
    try:
        d = s.recv(65536)
        if not d: raise OSError("closed")
        buf += d
    except socket.timeout: pass
    except OSError: s = None; continue
    while b"\n" in buf:
        ln, buf = buf.split(b"\n", 1)
        try: j = json.loads(ln)
        except ValueError: continue
        if j.get("type") == "modules":
            for c in j.get("clients", []): latest[(j.get("lane"), c.get("name"))] = (c.get("sent", 0), c.get("drops", 0))
    if time.time() >= nxt:
        nxt = time.time() + a.every; ts = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        for (lane, name), (sent, drops) in sorted(latest.items(), key=lambda x: (str(x[0][0]), str(x[0][1]))):
            p = prev.get((lane, name)); new = max(0, drops - p[1]) if p and drops >= p[1] else 0
            if p and drops < p[1]: new = 0                       # module reconnected: counters restart
            f.write("%s,%s,%s,%d,%d,%d\n" % (ts, lane, name, sent, drops, new)); f.flush()
            if new and not a.quiet: print("%s lane %s %s: drops +%d (total %d, sent %d)" % (ts[11:], lane, name, new, drops, sent), flush=True)
            prev[(lane, name)] = (sent, drops)
print("stopped; log:", path)
