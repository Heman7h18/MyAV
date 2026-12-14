#!/usr/bin/env python3
"""Module tap (2026-12-03): what a downstream module really receives from the core's lane buffers. Connects as one more
module (MODH, its own credits, so it never takes IQ away from the real modules) to every lane buffer and, per entry, logs
the CF, the sample count, the mean power (dBFS) and the strongest line's offset from the CF, to a CSV and a live line per lane.
    tools/module_tap.py [--lanes 0,1,2,3] [--out run_logs/module_tap.csv]
Ports: lane 0 5301, lane 1 5302, lane 2 5304, lane 3 5303 (docs/NAMING.md).
"""
import argparse
import socket
import struct
import sys
import threading
import time

import numpy as np

PORT = {0: 5301, 1: 5302, 2: 5304, 3: 5303}
ap = argparse.ArgumentParser()
ap.add_argument("--lanes", default="0,1,2,3")
ap.add_argument("--out", default="run_logs/module_tap.csv")
a = ap.parse_args()
lock = threading.Lock()
out = open(a.out, "w")
out.write("epoch,lane,cf_hz,n,rate_sps,dbfs,peak_offset_hz,peak_dbfs\n")
stats = {}


def recv(s, k):
    b = bytearray()
    while len(b) < k:
        c = s.recv(min(k - len(b), 1 << 22))
        if not c:
            raise EOFError
        b += c
    return bytes(b)


def tap(lane):
    st = stats[lane] = {"entries": 0, "samples": 0, "last": "", "rate": 0.0, "state": "connecting"}
    while True:
        try:
            s = socket.create_connection(("127.0.0.1", PORT[lane]), timeout=60)
            s.sendall(b"MODH" + b"module_tap".ljust(28, b"\0"))
            magic, ver, lane_id, rate = struct.unpack("<4sIId", recv(s, 20))
            st["rate"] = rate
            st["state"] = "connected (StreamHello lane %d, %.0f S/s, protocol %d)" % (lane_id, rate, ver)
            s.sendall(b"R" * 20)
            while True:
                if recv(s, 4) != b"MONB":
                    raise EOFError
                cf, n = struct.unpack("<dI", recv(s, 12))
                iq = np.frombuffer(recv(s, n * 8), dtype=np.complex64)
                s.sendall(b"R")
                p = float(np.mean(np.abs(iq) ** 2)) if n else 0.0
                db = 10 * np.log10(max(p, 1e-15))
                m = min(n, 65536)
                off, pk = float("nan"), float("nan")
                if m >= 256:
                    x = iq[:m] * np.hanning(m)
                    sp = np.abs(np.fft.fftshift(np.fft.fft(x))) ** 2
                    k = int(np.argmax(sp))
                    off = (k - m / 2) * rate / m
                    pk = 10 * np.log10(max(sp[k] / (np.sum(np.hanning(m)) ** 2), 1e-15))
                with lock:
                    out.write("%.3f,%d,%.0f,%d,%.0f,%.1f,%.0f,%.1f\n" % (time.time(), lane, cf, n, rate, db, off, pk))
                    out.flush()
                    st["entries"] += 1
                    st["samples"] += n
                    st["last"] = "%.4f MHz n=%d %.1f dBFS line %+.1f kHz" % (cf / 1e6, n, db, off / 1e3)
        except (OSError, EOFError) as e:
            st["state"] = "not connected (%s), retrying" % type(e).__name__
            time.sleep(2)


lanes = [int(x) for x in a.lanes.split(",")]
for l in lanes:
    threading.Thread(target=tap, args=(l,), daemon=True).start()
try:
    while True:
        time.sleep(1)
        with lock:
            lines = ["lane %d: %s | entries %d, samples %d | last: %s" % (l, stats[l]["state"], stats[l]["entries"], stats[l]["samples"], stats[l]["last"])
                     for l in lanes if l in stats]
        sys.stdout.write("\x1b[2J\x1b[H" + time.strftime("%H:%M:%S") + "  module tap (what the modules receive)\n" + "\n".join(lines) + "\n")
        sys.stdout.flush()
except KeyboardInterrupt:
    print("\nwritten", a.out)
