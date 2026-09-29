#!/usr/bin/env python3
"""Stimulus + schedule for tb_chan_multi (four v4.5 channelizers, 2026-09-29). Local only.

usage: gen_chan_multi.py <scenario> <out_dir>      scenario = same | diff
Complex int16 {I[31:16], Q[15:0]} per sample; one PFB frame = 8 input samples. Channel k is centred
at k/16 cycles/sample (k < 8) or (k-16)/16 (k >= 8); a tone at offset o (fraction of the 12.5 kHz
spacing) appears inside its channel at o/2 cycles/record (checked on the 2026-09-28 lockstep run:
+0.2 -> +0.1027). Noise sigma 200 LSB per component (as tb_v4_core). Timeline (frames):
0-400 noise only (detector warm-up is 256 frames), tones between 400 and 1000, then >= 600 frames
of noise so every hang/decay has expired before the final silence window 1600-1900.

same : ONE multi-tone stimulus into all four instances, identical back-pressure (BP 3, random, the
       same pattern) -> all four must be bit-identical to each other; instance 0 also lockstep-
       checked against a GATING=0 reference. Tones: 7 simultaneous/overlapping, 3 amplitudes,
       adjacent channels 5+6, DC channel 0, negative-frequency side, one at -0.3 offset, one weak
       tone (~5 dB over noise) that must never be detected.
diff : four DIFFERENT inputs (independent noise, disjoint tone sets), different back-pressure:
       inst0 = A (BP 0), inst1 = B with a channel hop 3 -> 12 like a walkie being re-tuned (BP 1),
       inst2 = noise only = an antenna with no RF, must send NOTHING all run (BP 4),
       inst3 = A again, BP 0 like inst0 -> must be bit-identical to inst0 while 1 and 2 run
       different signals next to it (crosstalk proof).
"""
import json, os, sys
import numpy as np

scen, out = sys.argv[1], sys.argv[2]
NFR = 1900; N = 8 * NFR; SIGMA = 200.0

def make(seed, tones):
    rng = np.random.default_rng(seed); n = np.arange(N)
    x = rng.normal(0, SIGMA, N) + 1j * rng.normal(0, SIGMA, N)
    for ch, a, f0, f1, off in tones:
        f = ((ch if ch < 8 else ch - 16) + off) / 16.0
        s, e = 8 * f0, 8 * f1
        x[s:e] += a * np.exp(1j * (2 * np.pi * f * n[s:e] + rng.uniform(0, 2 * np.pi)))
    pk = max(np.abs(x.real).max(), np.abs(x.imag).max()); assert pk < 32767, pk
    i = np.round(x.real).astype(np.int64) & 0xFFFF; q = np.round(x.imag).astype(np.int64) & 0xFFFF
    return ["%04x%04x" % (a, b) for a, b in zip(i, q)], float(pk)

MT = [  # (channel, amplitude, first frame, end frame, offset)
    (2, 2500, 400, 1000, 0.2), (5, 1500, 450, 950, 0.2), (6, 1500, 500, 900, 0.2),
    (9, 2000, 550, 1000, -0.3), (13, 800, 400, 1000, 0.2), (0, 2000, 600, 800, 0.2),
    (11, 100, 400, 1000, 0.2)]                       # ch11: weak (~5 dB over noise), never detected; no strong neighbour
A = [(1, 2500, 400, 1000, 0.2), (7, 1500, 500, 900, 0.2)]
B = [(3, 2000, 420, 700, 0.2), (12, 2000, 700, 1000, 0.2), (10, 2500, 450, 1000, -0.3), (6, 100, 400, 1000, 0.2)]   # ch6 weak
WEAK = 100
if scen == "same":
    tone_sets = [MT] * 4; seeds = [101] * 4; bp = [3, 3, 3, 3]; ident = [[0, 1], [0, 2], [0, 3]]
elif scen == "diff":
    tone_sets = [A, B, [], A]; seeds = [201, 202, 203, 201]; bp = [0, 1, 4, 0]; ident = [[0, 3]]
else:
    sys.exit("scenario must be same or diff")
os.makedirs(out, exist_ok=True)
cache, pks = {}, []
for k in range(4):
    key = (seeds[k], tuple(tone_sets[k]))
    if key not in cache: cache[key] = make(seeds[k], tone_sets[k])
    lines, pk = cache[key]; pks.append(pk)
    open(os.path.join(out, f"stim{k}.hex"), "w").write("\n".join(lines) + "\n")
inst = []
for k in range(4):
    ts = tone_sets[k]
    inst.append(dict(
        tones=ts,
        must=[[c, f0 + 60, f1] for c, a, f0, f1, o in ts if a > WEAK],
        never=[[c, 0, NFR] for c, a, f0, f1, o in ts if a <= WEAK],
        silence=[[0, 380], [1600, NFR]] + ([[0, NFR]] if not ts else []),
        spectral=[[c, a, f0 + 60, f1 - 10, o / 2.0] for c, a, f0, f1, o in ts if a > WEAK]))
json.dump(dict(scenario=scen, NFR=NFR, N=N, bp=bp, identical=ident, lockstep=0, inst=inst, peak=pks),
          open(os.path.join(out, "sched.json"), "w"), indent=1)
print(f"{scen}: {N} samples x 4 instances, BP {bp}, identical pairs {ident}, input peaks {[round(p) for p in pks]} -> {out}")
