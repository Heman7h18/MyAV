#!/usr/bin/env python3
"""Stimulus for tb_det_unit (v4.4). FFT-output records: BFP mantissa + per-frame BLK_EXP,
plus a per-record threshold column. 30 frames per tick. Scenarios: H, L, Q."""
import sys, numpy as np
scen, out = sys.argv[1], sys.argv[2]
FPT = 30
T = {"H": 2200, "L": 3000, "Q": 1500}[scen]
NF = FPT * T
rng = np.random.default_rng({"H": 7, "L": 11, "Q": 13}[scen])
sig = 100.0 if scen == "H" else 2.0
npow = 2 * sig**2
amp = lambda db: np.sqrt(npow * 10**(db / 10))
f = np.arange(NF); tk = f // FPT
X = rng.normal(0, sig, (NF, 16)) + 1j * rng.normal(0, sig, (NF, 16))
thr = np.full(NF, 2033)                                     # 9.0 dB
def tone(ch, db, on, rot): X[:, ch] += on * amp(db) * np.exp(2j * np.pi * rot * f)
LEAK = {1: -30.92, 2: -31.26, 3: -31.96, 4: -33.09, 5: -34.79, 6: -37.31, 7: -41.32, 8: -48.82}
def leak_all(ch, db, on, rot):      # measured leakage profile (HANDOFF 2026-09-07)
    for c in range(16):
        d = min((c - ch) % 16, (ch - c) % 16)
        if d: X[:, c] += on * amp(db) * 10**(LEAK[d] / 20) * np.exp(2j * np.pi * (rot + 0.07 * d) * f)
if scen == "H":
    X[:, 0] += amp(10)                                      # DC spur
    on7 = np.ones(NF); tone(7, 30, on7, 0.013)              # carrier from reset (now absorbed)
    X[:, 9] += 0.1 * on7 * amp(30) * np.exp(-2j * np.pi * 0.013 * f)
    on4 = ((tk >= 200) & (tk < 600)).astype(float); tone(4, 50, on4, 0.031)
    for nb in (3, 5): X[:, nb] += on4 * amp(50) * 10**(-31 / 20) * np.exp(2j * np.pi * 0.2 * f)
    X[:, 12] += on4 * 0.1 * amp(50) * np.exp(-2j * np.pi * 0.031 * f)
    dmr = (((tk - 1000) % 50) < 25) & (tk >= 1000) & (tk < 1800)
    tone(9, 25, dmr.astype(float), 0.047)
    tone(2, 25, ((tk >= 1000) & (tk < 1800)).astype(float), 0.021)
    tone(11, 5, ((tk >= 1000) & (tk < 1800)).astype(float), 0.061)
else:
    burst = ((((tk - 200) % 50) < 25) & (tk >= 200) & (tk < 1400)).astype(float)
    tone(6, 96, burst, 0.037)                                # BLK_EXP ~3 during bursts
    if scen == "L":
        leak_all(6, 96, burst, 0.037)
        X[:, 10] += burst * 0.1 * amp(96) * np.exp(-2j * np.pi * 0.037 * f)   # image
        thr[(tk >= 1500) & (tk < 1800)] = 0                   # clamped to 6 dB in RTL
        thr[(tk >= 1800) & (tk < 2100)] = 0xFFFF              # 24.08 dB
        tone(13, 20, ((tk >= 1800) & (tk < 2400)).astype(float), 0.053)
pk = np.max(np.maximum(np.abs(X.real), np.abs(X.imag)), axis=1)
e = np.clip(np.ceil(np.log2(np.maximum(pk, 1) / 32767.0)), 0, 7).astype(int)
m = X / (2.0 ** e)[:, None]
I = np.clip(np.round(m.real), -32768, 32767).astype(np.int64) & 0xFFFF
Q = np.clip(np.round(m.imag), -32768, 32767).astype(np.int64) & 0xFFFF
with open(out, "w") as fo:
    for fi in range(NF):
        for c in range(16):
            fo.write(f"{I[fi, c]:04x}{Q[fi, c]:04x} {e[fi]:x} {c:x} {thr[fi]:04x}\n")
idle = np.median(np.abs(m.real[:, 1]) + 0)
print(f"{scen}: frames {NF}, records {NF*16}, BLK_EXP used {sorted(set(e.tolist()))}, "
      f"median |idle ch1 mantissa| at e=0 frames {np.median(np.abs(m.real[e == 0, 1])):.1f} LSB")
