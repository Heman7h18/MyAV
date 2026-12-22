#!/usr/bin/env python3
"""Golden fixtures for the C++ parity tests, written by the PYTHON reference.

    ~/micromamba/envs/gr38/bin/python tools/make_fixtures.py

Reference = ../../rx_level_monitor.py (class RffeAGC and the "RFFE connected" input-power step in
App.on_frame) + ../../agc.py (constants, prx_estimate, split_gain). Nothing is changed there.

tests/fixtures/agc_cases.csv, one row per AGC call:
  kind      lookup | update
  freq_hz, dbfs, g_applied, setting_applied   (inputs; dbfs etc. empty on lookup)
  action, g, lna_word, dca_db, dca_word, setting, extra, p_dbm, adc_dbm, limit   (expected outputs)

Two kinds of cases:
  chain   - whole sequences through an ideal RFFE + 2945 (dBFS made from a true input power and the
            gains the AGC itself sent, ADC clipped at 0 dBFS), like the loop on the hardware
  random  - single calls with random dBFS / applied gains, to hit every branch (keep, RFFE only,
            extra 2945 gain, less 2945 gain, 2945 limits, noise-floor cap)
"""
import csv
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))       # folder with rx_level_monitor.py
sys.path.insert(0, ROOT)
import agc as A                                                    # noqa: E402
import rx_level_monitor as M                                       # noqa: E402  (imports PyQt5, no window)

OUT = os.path.join(HERE, "..", "tests", "fixtures", "agc_cases.csv")
GMIN, GMAX = 0.0, 99.0                                             # 2945 gain range (UHD)
comp = M.load_comp(os.path.join(ROOT, "gain_compensation.csv"))   # MHz -> dB
rows = []


def row(kind, mhz, dbfs, g_app, set_app, cmd, p, action, limit):
    rows.append(dict(kind=kind, freq_hz=f"{mhz * 1e6:.6f}",
                     dbfs="" if dbfs is None else repr(dbfs),
                     g_applied="" if g_app is None else repr(g_app),
                     setting_applied="" if set_app is None else repr(set_app),
                     action=action, g=repr(cmd["g"]), lna_word=cmd["lna_word"], dca_db=repr(cmd["dca"]),
                     dca_word=cmd["dca_word"], setting=repr(cmd["u"] + comp[mhz]), extra=repr(cmd["u"]),
                     p_dbm=repr(p), adc_dbm=repr(cmd["adc"]), limit=int(limit)))


def action_of(text):
    if text.startswith("lookup"):
        return "lookup"
    if text.startswith("keep"):
        return "keep"
    if text.startswith("LNAs all on"):
        return "extra_usrp"
    if text.startswith("DCA full"):
        return "less_usrp"
    return "rffe_only"


def call_update(agc, mhz, dbfs, g_now, setting_now):
    """Exactly the RFFE-connected branch of App.on_frame."""
    c = comp[mhz]
    real = setting_now - c
    dbm = dbfs + M.FS_DBM
    p_in = dbm + A.IL - g_now - real
    cmd = agc.update(mhz, p_in, real, GMIN - c, GMAX - c)
    return cmd, p_in


def lookup(agc, mhz, d_km):
    c = comp[mhz]
    cmd = agc.lookup(mhz, d_km, GMIN - c, GMAX - c)
    return cmd, A.prx_estimate(mhz / 1e3, d_km)


# ---- chain sequences (ideal hardware loop) ----
for mhz in (446.0, 131.55, 2441.5, 5795.0, 1842.5):
    agc = M.RffeAGC()
    cmd, p_est = lookup(agc, mhz, 0.1)
    row("lookup", mhz, None, None, None, cmd, p_est, "lookup", "limit" in cmd["action"])
    g_now, set_now = cmd["g"], cmd["u"] + comp[mhz]
    for p_true in (-90, -90, -90, -60, -60, -19, -19, -19, -19, -100, -100, -130, -140, -140, -45.3, -45.3):
        dbfs = min(p_true - A.IL + g_now + (set_now - comp[mhz]) - M.FS_DBM, 0.0)   # ADC clips at 0 dBFS
        cmd, p = call_update(agc, mhz, dbfs, g_now, set_now)
        row("update", mhz, dbfs, g_now, set_now, cmd, p, action_of(cmd["action"]), "limit" in cmd["action"])
        g_now, set_now = cmd["g"], cmd["u"] + comp[mhz]

# ---- random single calls ----
rnd = random.Random(20261215)
freqs = sorted(comp)
for _ in range(400):
    mhz = rnd.choice(freqs)
    agc = M.RffeAGC()
    g_app = rnd.randrange(-63, 177) / 2.0                          # -31.5 .. 88 in 0.5 dB
    set_app = rnd.randrange(0, 199) / 2.0                          # 0 .. 99 in 0.5 dB
    dbfs = round(rnd.uniform(-140.0, 0.0), 3)
    if rnd.random() < 0.15:                                         # force "keep" cases
        dbfs = round(A.TARGET - M.FS_DBM + rnd.uniform(-0.99, 0.99), 3)
    agc.state[mhz] = g_app                                         # this G was in use during the capture
    cmd, p = call_update(agc, mhz, dbfs, g_app, set_app)
    row("update", mhz, dbfs, g_app, set_app, cmd, p, action_of(cmd["action"]), "limit" in cmd["action"])

# ---- 2945 gain limit cases (very strong input with everything already at minimum) ----
for mhz, dbfs, g_app, set_app in ((131.55, -0.5, -31.5, 0.0), (446.0, 0.0, -31.5, 2.0), (5795.0, -1.0, -31.5, 0.0),
                                  (446.0, -3.0, -20.0, 10.0)):
    agc = M.RffeAGC()
    agc.state[mhz] = g_app
    cmd, p = call_update(agc, mhz, dbfs, g_app, set_app)
    row("update", mhz, dbfs, g_app, set_app, cmd, p, action_of(cmd["action"]), "limit" in cmd["action"])

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
counts = {}
for r in rows:
    counts[r["action"]] = counts.get(r["action"], 0) + 1
print(f"wrote {len(rows)} cases to {os.path.relpath(OUT)}: {counts}, "
      f"limit {sum(r['limit'] for r in rows)}")
