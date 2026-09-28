#!/usr/bin/env python3
"""Stimulus for tb_v4_core (full-core v4.4 integration sim). Local only.

Complex int16 input {I[31:16], Q[15:0]} to chan_top_2x_gated. One frame = 8 input samples
(M/2 hop of the 2x-oversampled 1:16 PFB), so frame f starts at sample 8*f.
Channel k is centred at +k/16 cycles/sample (k < 8) and (k-16)/16 (k >= 8); every tone sits
at +0.2 channel off centre. Writes the hex file and a JSON schedule the checker reads.
"""
import json, sys
import numpy as np

out_hex = sys.argv[1] if len(sys.argv) > 1 else "v4_core_stim.hex"
out_js  = sys.argv[2] if len(sys.argv) > 2 else "v4_core_sched.json"
NFR = 3500
N = 8 * NFR
SIGMA = 200.0                         # noise, LSB per component
rng = np.random.default_rng(20260925)
n = np.arange(N)
x = rng.normal(0, SIGMA, N) + 1j * rng.normal(0, SIGMA, N)

BURST = [1, 2, 4, 5, 6, 7, 9, 11, 12, 13, 14, 15]
tones = [  # (channel, amplitude, first frame, end frame)
    (3, 3000, 600, 900),              # strong, ends after soft reset 1
    (10, 3000, 750, 1050),            # strong, straddles soft reset 1
    (12, 100, 600, 1100),             # weak (~5 dB over noise): must never be detected
] + [(k, 1500, 1500, 1800) for k in BURST] + [
    (6, 3000, 2450, 2750),            # after soft reset 2 + 256-frame warm-up: detect, release
]
for k, a, f0, f1 in tones:
    f = ((k if k < 8 else k - 16) + 0.2) / 16.0
    ph = rng.uniform(0, 2 * np.pi)
    s, e = 8 * f0, 8 * f1
    x[s:e] += a * np.exp(1j * (2 * np.pi * f * n[s:e] + ph))

pk = max(np.abs(x.real).max(), np.abs(x.imag).max())
assert pk < 32767, pk
i = np.round(x.real).astype(np.int64) & 0xFFFF
q = np.round(x.imag).astype(np.int64) & 0xFFFF
with open(out_hex, "w") as fh:
    for a, b in zip(i, q):
        fh.write("%04x%04x\n" % (a, b))

sched = {
    "NFR": NFR, "N": N, "tones": tones, "burst": BURST,
    # resets, as input sample indices (tb parameters) and frames
    "RST1": 8 * 800, "HRST": 8 * 1700, "RST2": 8 * 2100,
    # fcap = 1 while the gated DUT's input index is in this range (sample indices)
    "FCAP1": [8 * 1650, 8 * 1800],
    # checks, in absolute frames
    "must": [[3, 660, 800]] + [[k, 1560, 1650] for k in BURST] + [[6, 2510, 2750]],
    "never": [[12, 0, 1500]],
    "silence": [[850, 1500], [1750, 2450], [3300, 3500]],
    "any_ok": [[1500, 1700]],         # burst: leakage channels may also open
}
json.dump(sched, open(out_js, "w"), indent=1)
print(f"wrote {N} samples ({NFR} frames), peak {pk:.0f} LSB -> {out_hex}, {out_js}")
