#!/usr/bin/env python3
"""Automatic DF trigger: a monitoring detection of a Wi-Fi band sends a DF request (MAIN_APP 2026-11-26).

User: "in monitoring we get the Wi-Fi bands; with that only, send the DF request, then switch to DF and continue the DF
flow as we planned". The flow:

    core monitoring (lane 0) --look ACTIVE on a Wi-Fi band--> this trigger --module request (CF)--> DF scheduler (in the core)
      -> monitoring pauses, all 4 lanes on that CF (one shared LO) -> AoA bridge -> AZ/EL -> monitoring resumes

It is a client like a module, the core is not changed: it reads the core's feed (127.0.0.1:5310, the dashboard's JSON
lines) and sends module requests to the DF scheduler (127.0.0.1:5801).

    python3 tools/df_auto_trigger.py                      # run until Ctrl-C
    python3 tools/df_auto_trigger.py --once               # stop after the first DF request has run
    python3 tools/df_auto_trigger.py --dry-run            # only print what it would request

Rules (all options below):
  * only looks on --lane (0 = the drone lane) whose band name matches --bands (Wi-Fi 5 GHz by default) and that are ACTIVE
  * only CFs the AoA array covers: --min-hz .. --max-hz (3-6 GHz), and not 5.00-5.14 GHz (LO fallback band)
  * --hits ACTIVE looks of the same band within --window s before a request
  * at most one request per CF every --cooldown s, and at least --gap s between any two requests, so monitoring keeps
    the radio most of the time (DF pauses ALL monitoring while it runs)
  * never while DF already has the radio (the core's status line: df_active)
Every decision is printed; every AZ/EL that comes back is printed. Without a phase calibration the bridge gives no
angles (require_calibration = 1) or UNCALIBRATED ones (the flow-test config).
"""
import argparse
import json
import math
import os
import re
import select
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import df_packets as dp  # noqa: E402


def addr(s):
    h, p = s.rsplit(":", 1)
    return h, int(p)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--feed", default="127.0.0.1:5310", help="the core's feed (dashboard JSON lines)")
    ap.add_argument("--df", default="127.0.0.1:5801", help="the DF scheduler's module port")
    ap.add_argument("--lane", type=int, default=0, help="FPGA lane 0..3 whose detections trigger DF (lane 0 = drone / Wi-Fi; was --channel 1)")
    ap.add_argument("--bands", default=r"Wi-?Fi ?5", help="regular expression on the band name (default: the Wi-Fi 5 GHz bands)")
    ap.add_argument("--min-hz", type=float, default=3e9, help="lowest CF to request (AoA array: 3-6 GHz)")
    ap.add_argument("--max-hz", type=float, default=6e9, help="highest CF to request")
    ap.add_argument("--hits", type=int, default=1, help="ACTIVE looks of a band within --window before a request")
    ap.add_argument("--window", type=float, default=30.0, help="seconds for --hits")
    ap.add_argument("--cooldown", type=float, default=20.0, help="seconds before the same CF is requested again")
    ap.add_argument("--gap", type=float, default=10.0, help="seconds between any two requests (monitoring keeps the radio)")
    ap.add_argument("--src", default="DRONE", help="source name/number in the request (lane 0 = the drone lane)")
    ap.add_argument("--once", action="store_true", help="stop after the first request has run")
    ap.add_argument("--dry-run", action="store_true", help="print the requests, do not send them")
    a = ap.parse_args(argv)
    src = int(a.src) if a.src.isdigit() else [n.lower() for n in dp.SRC_NAMES].index(a.src.lower())
    band_re = re.compile(a.bands, re.I)

    def say(msg):
        print("%s %s" % (time.strftime("%H:%M:%S"), msg), flush=True)

    feed = socket.create_connection(addr(a.feed), timeout=5)
    feed.setblocking(False)
    dfs = None
    if not a.dry_run:
        dfs = socket.create_connection(addr(a.df), timeout=5)
        dfs.setblocking(False)
    say("trigger up: lane %d looks matching /%s/ ACTIVE -> DF request (%.1f-%.1f GHz, hits %d in %.0f s, cooldown %.0f s, gap %.0f s)%s"
        % (a.lane, a.bands, a.min_hz / 1e9, a.max_hz / 1e9, a.hits, a.window, a.cooldown, a.gap,
           " DRY RUN" if a.dry_run else ""))
    fbuf = b""
    framer = dp.Framer()
    hits = {}                  # cf -> [times of ACTIVE looks]
    last_req_cf = {}           # cf -> time of the last request
    last_req = -1e9
    df_active = False
    sent = 0
    ran = False                # --once: the request has been seen running (df_active) and has ended
    skipped_note = set()
    while True:
        rd = [feed] + ([dfs] if dfs else [])
        r, _, _ = select.select(rd, [], [], 0.5)
        if feed in r:
            chunk = feed.recv(1 << 20)
            if not chunk:
                say("the core's feed closed - stopping")
                return 1
            fbuf += chunk
        if dfs and dfs in r:
            chunk = dfs.recv(1 << 16)
            if not chunk:
                say("the DF port closed - stopping")
                return 1
            framer.push(chunk)
            for p in framer:
                if isinstance(p.body, dp.P4):
                    m = p.body
                    say("   AoA answer %.3f MHz S%d: AZ %s EL %s" % (m.cf_hz / 1e6, m.source_no,
                                                                  "null" if math.isnan(m.az_deg) else "%.1f" % m.az_deg,
                                                                  "null" if math.isnan(m.el_deg) else "%.1f" % m.el_deg))
        while b"\n" in fbuf:
            line, fbuf = fbuf.split(b"\n", 1)
            try:
                o = json.loads(line)
            except ValueError:
                continue
            now = time.time()
            if o.get("type") == "status":
                was = df_active
                df_active = bool(o.get("df_active"))
                if was != df_active:
                    say("DF has the radio (monitoring paused, all 4 lanes on %.3f MHz)" % (o.get("df_cf", 0) / 1e6)
                        if df_active else "DF done: monitoring resumed")
                    if not df_active and a.once and sent:
                        ran = True
                continue
            if o.get("type") != "look" or o.get("lane") != a.lane or not o.get("active"):
                continue
            band, cf = str(o.get("band", "")), float(o.get("cf") or 0)
            if not band_re.search(band):
                continue
            if not (a.min_hz <= cf <= a.max_hz) or 5.00e9 <= cf <= 5.14e9:
                if band not in skipped_note:
                    skipped_note.add(band)
                    say("ACTIVE %s %.3f MHz: not requested (outside %.1f-%.1f GHz / LO fallback band)" % (band, cf / 1e6,
                                                                                                         a.min_hz / 1e9, a.max_hz / 1e9))
                continue
            h = [t for t in hits.get(cf, []) if now - t <= a.window] + [now]
            hits[cf] = h
            if len(h) < a.hits:
                continue
            if df_active:
                continue
            if now - last_req_cf.get(cf, -1e9) < a.cooldown or now - last_req < a.gap:
                continue
            if a.once and sent:
                continue
            say("ACTIVE %s %.3f MHz (peak %s dBFS, floor %s) -> DF request" % (band, cf / 1e6, o.get("peak"), o.get("floor")))
            if dfs:
                dp.send_packet(dfs, dp.ModuleRequest(float(int(round(cf))), src, dp.NULL))
            last_req_cf[cf] = last_req = now
            hits[cf] = []
            sent += 1
        if a.once and (ran or (a.dry_run and sent)):
            say("--once: done")
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("stopped")
