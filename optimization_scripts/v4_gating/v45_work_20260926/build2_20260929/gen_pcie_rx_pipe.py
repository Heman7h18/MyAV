#!/usr/bin/env python3
"""Stimulus + phase table for tb_pcie_rx_pipe (exception E5, 2026-09-29). Local only.

usage: gen_pcie_rx_pipe.py <out_dir> <seed>
Writes words.hex (one line per input word: 17 hex digits = {tlast, data[63:0]}),
cfg.hex (8 x 32-bit fields per phase) and stim.json (the same packets, for the checker's model).

Packets follow CVITA framing as cvita_chunker reads it: header word bits [47:32] = length in
BYTES L, the packet has exactly ceil(L/8) words, tlast on the last one. Every packet fits its
phase's frame size (frame_size >= 2: with frame_size 1 the stock chunker pads from whatever is on
its input bus, which is timing-dependent -- not a valid configuration, so not tested).
Phase 6 contains one deliberately oversized packet: the chunker must enter ST_ERROR and discard
the rest of that phase in both DUTs; the clear at the start of phase 7 must recover it.
"""
import json, os, sys
import numpy as np

out, seed = sys.argv[1], int(sys.argv[2])
rng = np.random.default_rng(seed)
# pin / pa / pb: probability x256 that the source offers a word / sink A / sink B is ready in a
# cycle (256 = always). pa = 999 -> bursty sink (128 cycles ready, 64 not).
PH = [
    dict(fs=16,  swap=0, en=1, pin=128, pa=128, pb=77,  npk=300, maxw=16),   # moderate, random
    dict(fs=16,  swap=4, en=1, pin=256, pa=256, pb=256, npk=300, maxw=16),   # full rate, no back-pressure
    dict(fs=256, swap=2, en=1, pin=230, pa=26,  pb=51,  npk=40,  maxw=256),  # heavy back-pressure, long frames
    dict(fs=2,   swap=1, en=1, pin=180, pa=154, pb=102, npk=400, maxw=1),    # 1-word packets, 1 pad each
    dict(fs=64,  swap=7, en=0, pin=128, pa=128, pb=128, npk=60,  maxw=64),   # stream disabled: all dropped
    dict(fs=64,  swap=0, en=1, pin=200, pa=999, pb=100, npk=100, maxw=64),   # bursty sink on A
    dict(fs=8,   swap=3, en=1, pin=150, pa=100, pb=200, npk=200, maxw=8, err_at=120),  # error mid-phase
    dict(fs=32,  swap=5, en=1, pin=240, pa=40,  pb=250, npk=150, maxw=32),   # recovery after clear
]
words, pk_all = [], []
for p, c in enumerate(PH):
    start = len(words); pks = []
    for k in range(c["npk"]):
        if c.get("err_at") == k:
            L = 8 * (c["fs"] + 1)                       # axi_len = fs + 1 > fs -> ST_ERROR
            nw = 3
        else:
            nw = int(rng.integers(1, c["maxw"] + 1))
            L = int(rng.integers(8 * (nw - 1) + 1, 8 * nw + 1))   # ceil(L/8) == nw
        hdr = (int(rng.integers(0, 1 << 16)) << 48) | (L << 32) | (p << 24) | (k & 0xFFFFFF)
        pw = [hdr] + [int(rng.integers(0, 1 << 63)) * 2 + int(rng.integers(0, 2)) for _ in range(nw - 1)]
        for i, w in enumerate(pw):
            words.append((1 if i == nw - 1 else 0, w))
        pks.append(dict(L=L, words=[f"{w:016x}" for w in pw]))
    c["start"], c["end"] = start, len(words)
    pk_all.append(pks)
assert len(words) < 65536, len(words)
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "words.hex"), "w") as f:
    for t, w in words:
        f.write(f"{t:01x}{w:016x}\n")
with open(os.path.join(out, "cfg.hex"), "w") as f:
    for c in PH:
        for v in (c["fs"], c["swap"], c["en"], c["pin"], c["pa"], c["pb"], c["start"], c["end"]):
            f.write(f"{v:08x}\n")
json.dump(dict(seed=seed, phases=PH, packets=pk_all), open(os.path.join(out, "stim.json"), "w"))
print(f"seed {seed}: {len(words)} input words, {sum(c['npk'] for c in PH)} packets, {len(PH)} phases -> {out}")
