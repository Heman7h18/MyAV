#!/usr/bin/env python3
"""Checker for tb_chan_multi (four v4.5 channelizers side by side, 2026-09-29). Local only.
usage: chk_chan_multi.py <run_dir> <sched.json>
Pass criteria (written before the first run):
 - run finished (no timeout / deadlock); every instance consumed every input sample
 - LOCKSTEP: instance 0's downselect records == the GATING=0 reference fed the same accepted samples
   on the same cycles, record for record; lock_miss 0
 - every "identical" pair (same stimulus, same back-pressure): downselect records bit-identical AND
   output words bit-identical except the 4-bit instance id in header word W0 [23:20]
 - per instance: clean 0..15 round robin; downselect almost_full never; gate never refused a record;
   output FIFO never overflowed, peak <= 510; gate flags OR-accumulated over the run = 00;
   core constants 16,512,39
 - per instance packets: W0 = A5 / ant = INST_ID / mode 0 / ver 1 / mask != 0, seq +1 from 0,
   length 3 + F*k with 1 <= F <= min(22, 349/k), <= 352 words, every payload word bit-exact vs the
   record that instance's gate saw at (W1 + j/k, channel); no trailing fragment
 - detector timeline per instance: every strong tone streamed for >= half of its window; weak tone
   never; pure silence (0 packets) in the silence windows (whole run for a no-RF instance); outside
   its own tones (+500-frame release allowance) no channel streamed at all (no crosstalk, no leakage)
 - spectral, from each instance's own downselect records: every strong tone's channel peaks at the
   designed in-channel frequency (+/- 1.5 FFT bins) and is >= 20 dB (>= 10 dB for amplitude < 1500)
   above the strongest channel of that instance that carries no tone in that window."""
import json, os, sys
import numpy as np
d = sys.argv[1]; S = json.load(open(sys.argv[2]))
FMAX = {k: 349 // k for k in range(1, 17)}
res = []
def chk(name, ok, det=""): res.append((name, bool(ok), det))

def load_ds(fn):
    recs = []
    for l in open(os.path.join(d, fn)):
        a, c, _ = l.split(); recs.append((int(a, 16), int(c)))
    return recs
def load_out(fn):
    return [tuple(int(t, 16) if i == 0 else int(t) for i, t in enumerate(l.split())) for l in open(os.path.join(d, fn))]

ev = [l.split() for l in open(os.path.join(d, "ev.txt"))]
done = next((e for e in ev if e and e[0] == "S"), None)
chk("testbench finished (no timeout / deadlock)", done is not None and not any(e[0] == "T" for e in ev),
    " ".join(" ".join(e) for e in ev if e[0] == "T"))
SS = dict(kv.split("=") for kv in done[1:]) if done else {}
I = {int(e[1]): dict(kv.split("=") for kv in e[2:]) for e in ev if e and e[0] == "I"}
ds = {k: load_ds(f"ds{k}.txt") for k in range(4)}
outs = {k: load_out(f"out{k}.txt") for k in range(4)}
ref = load_ds("ref0_ds.txt")

# ---- lockstep (instance 0)
n = min(len(ds[0]), len(ref)); bad = [i for i in range(n) if ds[0][i] != ref[i]]
chk("LOCKSTEP inst 0: downselect records == GATING=0 reference, record for record, equal length, lock_miss 0",
    not bad and n > 0 and len(ds[0]) == len(ref) and SS.get("lock_miss") == "0",
    f"compared {n}, mismatched {len(bad)} (first frames {sorted({i // 16 for i in bad})[:6]}), lengths {len(ds[0])}/{len(ref)}, lock_miss {SS.get('lock_miss')}")
chk("reference core: almost_full never, flags 00, no overflow", SS.get("ref_af") == "0" and SS.get("ref_flags") == "00" and SS.get("ref_ovf") == "0",
    f"af {SS.get('ref_af')} flags {SS.get('ref_flags')} ovf {SS.get('ref_ovf')}")

# ---- identical pairs
for a, b in S["identical"]:
    dsd = ds[a] == ds[b]
    oa, ob = outs[a], outs[b]
    def strip(o):  # clear W0[23:20] (instance id) in every header word
        r, pos = [], 0
        for w, l in o:
            r.append(((w & ~0x00F00000) if pos == 0 else w, l)); pos = 0 if l else pos + 1
        return r
    same_out = strip(oa) == strip(ob) and len(oa) > 0
    chk(f"inst {a} == inst {b}: downselect records bit-identical and packets identical except the instance id",
        dsd and same_out, f"ds {len(ds[a])}/{len(ds[b])} {'same' if dsd else 'DIFFER'}, out words {len(oa)}/{len(ob)} {'same' if same_out else 'DIFFER'}")

# ---- per instance
for k in range(4):
    sk = S["inst"][k]; ik = I.get(k, {}); recs = ds[k]
    chk(f"inst {k}: consumed every input sample", ik.get("idx") == str(S["N"]), f"idx {ik.get('idx')} of {S['N']}")
    first = next((i for i, (_, c) in enumerate(recs) if c == 0), len(recs))
    rr = sum(1 for i in range(first, len(recs)) if recs[i][1] != (i - first) % 16)
    chk(f"inst {k}: clean 0..15 round robin, {len(recs)} records", rr == 0 and first == 0 and len(recs) > 0, f"errors {rr}, first ch0 at {first}")
    chk(f"inst {k}: almost_full never, gate never refused, FIFO no overflow (peak <= 510), flags 00, consts 16,512,39",
        ik.get("af") == "0" and ik.get("ds_refused") == "0" and ik.get("ovf") == "0" and int(ik.get("fifo_peak", 999)) <= 510
        and ik.get("flags") == "00" and ik.get("consts") == "16,512,39",
        " ".join(f"{x}={ik.get(x)}" for x in ("bp", "af", "ds_refused", "ovf", "fifo_peak", "gbuf_peak", "flags", "hold_cyc", "out_words")))
    # record index by (frame, ch)
    idx = {}
    for i, (a, c) in enumerate(recs[first:]): idx[(i // 16, c)] = a
    pkts, cur = [], []
    for w, l in outs[k]:
        cur.append(w)
        if l: pkts.append(cur); cur = []
    bad_hdr = bad_len = bad_word = over = 0; seq = 0; opened = {}; notes = []
    for p in pkts:
        if len(p) < 4: bad_len += 1; continue
        w0, w1, w2 = p[:3]
        mark, ant, mode, ver, m = w0 >> 24, (w0 >> 20) & 15, (w0 >> 18) & 3, (w0 >> 16) & 3, w0 & 0xFFFF
        if (mark, ant, mode, ver) != (0xA5, k, 0, 1) or m == 0 or (w2 & 0xFF) or ((w2 >> 8) & 0x0B) or (w2 >> 24) != seq:
            bad_hdr += 1; notes.append(f"{w0:08x} {w2:08x}")
        seq = (seq + 1) & 255
        chs = [c for c in range(16) if m >> c & 1]; kk = len(chs); L = len(p) - 3
        if len(p) > 352: over += 1
        if L % kk or not (1 <= L // kk <= min(22, FMAX[kk])): bad_len += 1
        for j, w in enumerate(p[3:]):
            if idx.get((w1 + j // kk, chs[j % kk])) != w: bad_word += 1
        for f in range(L // kk): opened[w1 + f] = opened.get(w1 + f, 0) | m
    chk(f"inst {k}: packets well-formed (A5, ant {k}, seq +1, lengths, <= 352), no trailing fragment",
        bad_hdr == 0 and bad_len == 0 and over == 0 and not cur, f"{len(pkts)} packets, bad hdr {bad_hdr} {notes[:2]}, bad len {bad_len}, over {over}, fragment {len(cur)}")
    chk(f"inst {k}: every payload word bit-exact vs its own downselect record", bad_word == 0 and (pkts or not sk["must"]),
        f"words {sum(len(p) - 3 for p in pkts)}, bad {bad_word}")
    fw = lambda ch: [f for f, m in opened.items() if m >> ch & 1]
    for ch, f0, f1 in sk["must"]:
        hit = [f for f in fw(ch) if f0 <= f < f1]
        chk(f"inst {k}: ch{ch} streamed during frames {f0}-{f1}", len(hit) >= (f1 - f0) // 2, f"{len(hit)} of {f1 - f0}")
    for ch, f0, f1 in sk["never"]:
        hit = [f for f in fw(ch) if f0 <= f < f1]
        chk(f"inst {k}: weak ch{ch} never streamed", not hit, f"{len(hit)} frames")
    for f0, f1 in sk["silence"]:
        hit = [f for f in opened if f0 <= f < f1]
        chk(f"inst {k}: PURE SILENCE frames {f0}-{f1}: 0 packets", not hit, f"{len(hit)} frames")
    allowed = {}
    for ch, a, f0, f1, o in sk["tones"]:
        if a > 100:
            for f in range(f0, f1 + 500): allowed.setdefault(f, set()).add(ch)
    stray = sorted((f, c) for f, m in opened.items() for c in range(16) if m >> c & 1 and c not in allowed.get(f, ()))
    chk(f"inst {k}: only its own tone channels ever streamed (no leakage, no crosstalk)", not stray,
        f"{len(stray)} stray (frame, ch), first {stray[:4]}")
    # spectral
    if sk["spectral"]:
        X = np.zeros((len(recs[first:]) // 16, 16), complex)
        for i, (a, c) in enumerate(recs[first:first + 16 * X.shape[0]]):
            re, im = (a >> 16) & 0xFFFF, a & 0xFFFF
            X[i // 16, c] = complex(re - ((re >> 15) << 16), im - ((im >> 15) << 16))
        tones = sk["tones"]
        for ch, a, f0, f1, fexp in sk["spectral"]:
            x = X[f0:f1, ch]; nn = len(x)
            F = np.fft.fft(x * np.hanning(nn)); pk = np.fft.fftfreq(nn)[np.argmax(abs(F))]
            pw = lambda c: 10 * np.log10(np.mean(abs(X[f0:f1, c]) ** 2) + 1e-9)
            busy = {c2 for c2, a2, g0, g1, o2 in tones if a2 > 100 and g0 < f1 and g1 > f0}
            others = [c for c in range(16) if c not in busy]
            margin = pw(ch) - max(pw(c) for c in others)
            need = 20.0 if a >= 1500 else 10.0
            chk(f"inst {k}: tone ch{ch} (amp {a}) peaks at {fexp:+.3f} cyc/rec, >= {need:.0f} dB over the strongest idle channel",
                abs(pk - fexp) <= 1.5 / nn and margin >= need, f"peak {pk:+.4f} (bin {1 / nn:.4f}), margin {margin:.1f} dB over ch{max(others, key=pw)}")

print(f"== {d}  scenario {S['scenario']}  bp {S['bp']}")
for nm, ok, det in res: print(f"  {'PASS' if ok else 'FAIL'}  {nm}  {det}")
v = all(ok for _, ok, _ in res)
print(f"  VERDICT: {'PASS' if v else 'FAIL'}  ({sum(ok for _, ok, _ in res)}/{len(res)} checks)")
sys.exit(0 if v else 1)
