#!/usr/bin/env python3
"""Connect to a DF port, print every packet and optionally save the raw stream.

    python3 df_listen.py --port 5802 --save run1.dfpk     # as the AoA: record the real P2s
    python3 df_listen.py --port 5803                      # as the UI: print every P4

On the AoA port it only listens: it never sends P3 or P4, so it never makes up a result.
(The scheduler logs "no P3 from AoA" and ends the cycle - expected without the real AoA.)
Read a saved file back with build/df_decode FILE.
"""
import argparse
import math
import os
import socket
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import df_packets as dp  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, required=True)
ap.add_argument("--save", help="append every packet's raw bytes to this file")
a = ap.parse_args()
out = open(a.save, "ab") if a.save else None
fmt = lambda v: "null" if math.isnan(v) else f"{v:.2f}"
vfmt = lambda v: "null" if math.isnan(v) else f"{v:.2f} m/s"

with socket.create_connection((a.host, a.port)) as s:
    print(f"connected to {a.host}:{a.port}")
    while (p := dp.recv_packet(s)) is not None:
        if out:
            out.write(dp.encode(p.body, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns))
            out.flush()
        b, h = p.body, p.hdr
        name = dp.TYPE_NAMES[h.type]
        line = f"{name} req_id={h.req_id} seq={h.seq} t={h.time_ns / 1e9:.6f}s"
        if isinstance(b, (dp.P2, dp.P4)) and b.n_samples:
            pw = 10 * np.log10(np.mean(np.abs(b.iq) ** 2, axis=1) + 1e-30)
            line += f" {b.n_ant}x{b.n_samples} @ {b.samp_rate_hz / 1e6:.3f} MS/s, dBFS " + \
                " ".join(f"{v:.1f}" for v in pw)
        if isinstance(b, dp.P2):
            line += f", cycle {b.cycle}, velocity {vfmt(b.velocity)}"
        if isinstance(b, dp.CycleStart):
            line += f", cycle {b.cycle_no}: " + ", ".join(f"{f / 1e6:.6f} MHz" for f in b.cf_hz)
        if isinstance(b, dp.P4):
            line += f", S{b.source_no} AZ {fmt(b.az_deg)} EL {fmt(b.el_deg)}, velocity {vfmt(b.velocity)}"
        print(line, flush=True)
print("connection closed")
