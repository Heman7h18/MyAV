#!/usr/bin/env python3
"""Act as a downstream module: send one module request, print every P4 that comes back.

    python3 df_send_request.py --cf 2.437e9 --src DRONE [--velocity M_S] [--host 127.0.0.1 --port 5801]

--velocity is the target velocity in m/s; leave it out when the module does not know it (sent as null).
"""
import argparse
import math
import os
import socket
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import df_packets as dp  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cf", type=float, required=True, help="centre frequency, Hz")
ap.add_argument("--velocity", type=float, default=dp.NULL,
                help="target velocity, m/s (default: null = unknown)")
ap.add_argument("--src", default="DRONE", help="module name or number: " + ", ".join(dp.SRC_NAMES))
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, default=5801)
a = ap.parse_args()
if math.isinf(a.velocity):
    ap.error("--velocity must be a number")
src = int(a.src) if a.src.isdigit() else [n.lower() for n in dp.SRC_NAMES].index(a.src.lower())

with socket.create_connection((a.host, a.port)) as s:
    dp.send_packet(s, dp.ModuleRequest(a.cf, src, a.velocity))
    vel = "null" if math.isnan(a.velocity) else f"{a.velocity:g} m/s"
    print(f"sent module request: CF {a.cf / 1e6:.6f} MHz, src {dp.src_name(src)}, velocity {vel}; waiting for P4 (Ctrl-C to stop)")
    while (p := dp.recv_packet(s)) is not None:
        b = p.body
        fmt = lambda v: "null" if math.isnan(v) else f"{v:.2f}"
        vfmt = lambda v: "null" if math.isnan(v) else f"{v:.2f} m/s"
        print(f"P4 req_id={p.hdr.req_id} S{b.source_no}: AZ {fmt(b.az_deg)} deg, EL {fmt(b.el_deg)} deg, "
              f"velocity {vfmt(b.velocity)}")
    print("scheduler closed the connection")
