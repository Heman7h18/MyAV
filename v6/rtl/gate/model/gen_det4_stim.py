"""v6 block 4 -- stimulus for tb_det4 (the detector at M = 4): fft4-output records (BFP mantissa + per-frame BLK_EXP
0..3) plus a per-record threshold column, FPT frames per tick. The M = 4 version of the v5 unit test
(optimization_scripts/v4_gating/gen_det_stim.py, scenarios H / L / Q), plus P4 (each channel alone in turn) and I4
(the mirror pairs: ch0 and ch2 are their own mirrors, ch3's image lands in ch1).
At M = 4 the mirror (image) channel of ch1 is ch3; ch0 and ch2 are their own mirrors.
Usage: gen_det4_stim.py <H4|L4|Q4|P4|I4> <out> [FPT]"""
import sys

import numpy as np

scen, out = sys.argv[1], sys.argv[2]
FPT = int(sys.argv[3]) if len(sys.argv) > 3 else 120
T = {"H4": 2200, "L4": 2800, "Q4": 1500, "P4": 2400, "I4": 1800}[scen]
NF = FPT * T
rng = np.random.default_rng({"H4": 7, "L4": 11, "Q4": 13, "P4": 17, "I4": 19}[scen])
sig = 100.0 if scen in ("H4", "P4", "I4") else 2.0
npow = 2 * sig ** 2
amp = lambda db: np.sqrt(npow * 10 ** (db / 10))
f = np.arange(NF)
tk = f // FPT
X = rng.normal(0, sig, (NF, 4)) + 1j * rng.normal(0, sig, (NF, 4))
thr = np.full(NF, 2033)                                     # 9.0 dB


def tone(ch, db, on, rot):
    X[:, ch] += on * amp(db) * np.exp(2j * np.pi * rot * f)


def win(a, b):
    return ((tk >= a) & (tk < b)).astype(float)


if scen == "H4":
    X[:, 0] += amp(10)                                      # DC spur, from reset
    tone(2, 30, np.ones(NF), 0.013)                         # carrier present from reset (absorbed BY DESIGN)
    on1 = win(200, 600)
    tone(1, 50, on1, 0.031)                                 # strong tone in ch1
    for nb in (0, 2):                                       # leakage into the neighbours, -31 dBc
        X[:, nb] += on1 * amp(50) * 10 ** (-31 / 20) * np.exp(2j * np.pi * 0.2 * f)
    X[:, 3] += on1 * 0.1 * amp(50) * np.exp(-2j * np.pi * 0.031 * f)          # image of ch1, -20 dB
    dmr = ((((tk - 1000) % 50) < 25) & (tk >= 1000) & (tk < 1800)).astype(float)
    tone(3, 25, dmr, 0.047)                                 # DMR-like 25/25 bursts in ch3
    tone(1, 5, win(1000, 1800), 0.061)                      # weak (+5 dB, below the 9 dB threshold)
elif scen == "I4":
    tone(0, 50, win(200, 600), 0.011)                       # strong ch0 ...
    tone(2, 35, win(200, 600), 0.023)                       # ... and ch2 15 dB below it: its own mirror, must open
    on3 = win(1000, 1400)
    tone(3, 50, on3, 0.029)                                 # strong ch3 ...
    X[:, 1] += on3 * 0.1 * amp(50) * np.exp(-2j * np.pi * 0.029 * f)          # ... its image in ch1, -20 dB: never on
elif scen == "P4":
    for k in range(4):                                      # each channel alone, +30 dB, 200 ticks, 550 apart (hang 286)
        tone(k, 30, win(200 + 550 * k, 400 + 550 * k), 0.017 + 0.01 * k)
else:
    burst = ((((tk - 200) % 50) < 25) & (tk >= 200) & (tk < 1400)).astype(float)
    tone(1, 90, burst, 0.037)                               # BLK_EXP 2 during bursts
    if scen == "L4":
        for nb, dbc in ((0, -31.0), (2, -31.3), (3, -35.0)):
            X[:, nb] += burst * amp(90) * 10 ** (dbc / 20) * np.exp(2j * np.pi * (0.037 + 0.07 * nb) * f)
        X[:, 3] += burst * 0.1 * amp(90) * np.exp(-2j * np.pi * 0.037 * f)   # image
        thr[(tk >= 1500) & (tk < 1800)] = 0                 # clamped to 6 dB in RTL
        thr[(tk >= 1800) & (tk < 2100)] = 0xFFFF            # 24.08 dB
        tone(2, 20, win(1800, 2400), 0.053)
pk = np.max(np.maximum(np.abs(X.real), np.abs(X.imag)), axis=1)
e = np.clip(np.ceil(np.log2(np.maximum(pk, 1) / 32767.0)), 0, 3).astype(int)
m = X / (2.0 ** e)[:, None]
I = np.clip(np.round(m.real), -32768, 32767).astype(np.int64) & 0xFFFF
Q = np.clip(np.round(m.imag), -32768, 32767).astype(np.int64) & 0xFFFF
with open(out, "w") as fo:
    for fi in range(NF):
        for c in range(4):
            fo.write(f"{I[fi, c]:04x}{Q[fi, c]:04x} {e[fi]:x} {c:x} {thr[fi]:04x}\n")
print(f"{scen}: frames {NF}, records {NF * 4}, FPT {FPT}, BLK_EXP used {sorted(set(e.tolist()))}")
