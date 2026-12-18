#!/usr/bin/env python3
"""Records the core's dashboard feed (127.0.0.1:5310, JSON lines) with the receive time; look spectra dropped (size). Read-only."""
import json, socket, sys, time
out = open(sys.argv[1], "a")
while True:
    try:
        s = socket.create_connection(("127.0.0.1", 5310), timeout=30)
        f = s.makefile("rb")
        for line in f:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            o.pop("spec", None)
            o["_rx"] = round(time.time(), 3)
            out.write(json.dumps(o, separators=(",", ":")) + "\n")
            out.flush()
    except OSError:
        time.sleep(2)
