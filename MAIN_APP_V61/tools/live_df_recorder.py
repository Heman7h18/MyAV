#!/usr/bin/env python3
"""Live MON + DF recorder (2026-12-22, read-only). Polls the core's status feed (:5310, 'status' JSON lines) and df_gate's request list
(control :5812, 'list'), writes one timestamped JSON line per sample to OUT/samples.jsonl, and prints a one-line live view.
  python3 tools/live_df_recorder.py OUT_DIR        (Ctrl-C to stop; copy run_logs/ afterwards for the logs)"""
import json, os, socket, sys, time

out = sys.argv[1] if len(sys.argv) > 1 else "run_logs/live_df_%s" % time.strftime("%Y%m%d_%H%M%S")
os.makedirs(out, exist_ok=True)
f = open(os.path.join(out, "samples.jsonl"), "a", buffering=1)


def feed_conn():
    s = socket.create_connection(("127.0.0.1", 5310), timeout=3)
    return s, s.makefile()


def gate_list():
    try:
        s = socket.create_connection(("127.0.0.1", 5812), timeout=2)
        s.sendall(b"list\n")
        line = s.makefile().readline()
        s.close()
        return json.loads(line) if line else None
    except (OSError, ValueError):
        return None


feed = None
last_gate = 0.0
gate = None
seen = {}                                   # request id -> last state, to print changes
print("recording to", out, flush=True)
while True:
    try:
        if feed is None:
            feed = feed_conn()
        line = feed[1].readline()
        if not line:
            raise OSError("feed closed")
        o = json.loads(line)
    except (OSError, ValueError):
        feed = None
        time.sleep(1)
        continue
    if o.get("type") != "status":
        continue
    now = time.time()
    if now - last_gate >= 1.0:
        gate, last_gate = gate_list(), now
    rec = {"t": round(now, 3), "hms": time.strftime("%H:%M:%S"), "core": o, "gate": gate}
    f.write(json.dumps(rec) + "\n")
    reqs = (gate or {}).get("requests") or []
    for r in reqs:
        k = r.get("id")
        if seen.get(k) != r.get("state"):
            seen[k] = r.get("state")
            print("%s  REQUEST #%s %-6s %-10s %s MHz  %s" % (rec["hms"], k, r.get("from"), r.get("state"), r.get("cf_mhz", r.get("cf")),
                                                         r.get("why", "")), flush=True)
    mc = o.get("module_cycles")
    df = o.get("df") if isinstance(o.get("df"), (str, dict)) else o.get("mode")
    sys.stdout.write("\r%s  drone laps %s  gate %s  core mode %s      " % (rec["hms"], mc, (gate or {}).get("mode", "-"),
                                                                       json.dumps(df)[:60] if df is not None else "-"))
    sys.stdout.flush()
