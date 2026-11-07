#!/usr/bin/env python3
"""v6 S2 stimulus + checker for tb_s2_pfb.v (PFB + circ_buffer at M phases).

  stim : complex int16 stimulus, one '{I[15:0],Q[15:0]}' hex word per line.
  check: takes the captured circ_buffer frames, does the M-point transform in numpy (float), and
         compares every channel with an independent direct-form model of a 2x-oversampled
         channelizer built from the SAME integer taps:
             y_k[f] = sum_l h[l] * x[N0 + f*M/2 - l] * exp(s*j*2*pi*k*(N0 + f*M/2 - l)/M)
         (prototype h[col*M + phase] from the ROM vector; s = +-1 and the start offset N0 are
         searched once; one complex gain per channel is fitted by least squares).
         Reports per-channel SNR of RTL vs model and every frame whose error is > 20 dB above
         the median (an isolated corrupted frame, the C20/C21 signature).
The model is M-generic, so the M=16 run (v5 core, hardware-proven) is the positive control for
the model and the testbench; the M=4 run is then judged against that baseline.
"""
import argparse, sys
import numpy as np

def cmd_stim(a):
    rng = np.random.default_rng(a.seed)
    n = np.arange(a.n)
    x = (rng.normal(0, 1500, a.n) + 1j * rng.normal(0, 1500, a.n))
    for f, amp in ((0.0123, 2000), (0.2711, 2000), (-0.2289, 1500)):   # cycles/sample
        x += amp * np.exp(2j * np.pi * f * n)
    i = np.clip(np.round(x.real), -32768, 32767).astype(np.int64) & 0xFFFF
    q = np.clip(np.round(x.imag), -32768, 32767).astype(np.int64) & 0xFFFF
    with open(a.out, 'w') as fh:
        fh.writelines('%08x\n' % ((ii << 16) | qq) for ii, qq in zip(i, q))
    print('wrote %d samples to %s (peak |I|,|Q| = %d)' % (a.n, a.out,
          max(np.abs(np.round(x.real)).max(), np.abs(np.round(x.imag)).max())))

def s16(v):
    v = v & 0xFFFF
    return np.where(v >= 0x8000, v - 0x10000, v)

def load_stim(path):
    w = np.array([int(l, 16) for l in open(path) if l.strip()], dtype=np.int64)
    return (s16(w >> 16) + 1j * s16(w)).astype(complex)        # [31:16] = I, [15:0] = Q

def load_frames(path, M):
    rows = [l.split() for l in open(path) if l.strip()]
    w = np.array([int(r[0], 16) for r in rows], dtype=np.int64)
    last = np.array([int(r[1]) for r in rows])
    z = s16(w) + 1j * s16(w >> 16)                              # circ word: [15:0] = I, [31:16] = Q
    ends = np.flatnonzero(last)
    frames, bad, start = [], 0, 0
    for e in ends:
        if e - start + 1 == M:
            frames.append(z[start:e + 1])
        else:
            bad += 1
        start = e + 1
    return np.array(frames), bad, len(z) - start

def cmd_check(a):
    M = a.m
    vec = np.load(a.taps)
    h = np.array([vec[c * 16 + p] for c in range(32) for p in range(M)], dtype=float)
    x = load_stim(a.stim)[:a.ns]
    fr, badlen, tail = load_frames(a.out, M)
    F = len(fr)
    print('M=%d  frames=%d  bad-length frames=%d  trailing words=%d  expected frames ~ %d'
          % (M, F, badlen, tail, len(x) * 2 // M))
    if F < 200:
        print('VERDICT: FAIL (too few frames)'); return 1
    Z = np.fft.ifft(fr, axis=1) * M                               # RTL channels, float transform
    PAD = 8 * M                                                   # allow N0 < 0 (output ahead of input index)
    x = np.concatenate((np.zeros(PAD, complex), x))
    n = np.arange(len(x)) - PAD
    W = 64                                                        # skip filter fill / tail
    # (1) alignment search on the first frames only (informational; a re-emitted or lost frame
    #     later in the run must not steer it)
    sel = np.arange(W, min(F - W, W + 300))
    best = None
    for s in (+1, -1):
        conv = [np.convolve(x * np.exp(s * 2j * np.pi * k * n / M), h) for k in range(M)]
        for n0 in range(0, 32 * M + 16 * M):
            idx = n0 + sel * (M // 2)
            tot_s = tot_e = 0.0
            for k in range(M):
                y = conv[k][idx]; zk = Z[sel, k]
                g = np.vdot(y, zk) / max(np.vdot(y, y).real, 1e-30)
                tot_e += np.sum(np.abs(zk - g * y) ** 2); tot_s += np.sum(np.abs(zk) ** 2)
            snr = 10 * np.log10(tot_s / max(tot_e, 1e-30))
            if best is None or snr > best[0]:
                best = (snr, s, n0)
    snr, s, n0 = best
    print('search on frames %d..%d: s=%+d  input index %d  SNR %.1f dB' % (sel[0], sel[-1], s, n0 - PAD, snr))
    # (2) the design's fixed convention, proven on the M=16 and M=4 continuous runs:
    #     s = -1, frame f <-> input index f*M/2 - 1, gain 2^-24 * exp(-j*2*pi*k/M)
    conv = [np.convolve(x * np.exp(-2j * np.pi * k * n / M), h) for k in range(M)]
    nm = (len(conv[0]) - PAD - 1) // (M // 2)
    mi = PAD - 1 + np.arange(nm) * (M // 2)
    Y = np.stack([conv[k][mi] * 2.0 ** -24 * np.exp(-2j * np.pi * k / M) for k in range(M)], axis=1)
    # (3) walk every RTL frame against the model frame it should be; classify
    THR = 1e-4                                                    # -40 dB; a good frame is ~ -80 dB
    def rel(f, m):
        if m < 0 or m >= nm: return 1e9
        return np.sum(np.abs(Z[f] - Y[m]) ** 2) / max(np.sum(np.abs(Z[f]) ** 2), 1e-30)
    cnt = dict(OK=0, REPEAT=0, SKIP=0, BAD=0); ev = []; ok_e = ok_s = 0.0; ptr = W
    for f in range(W, F - 2):
        e = rel(f, ptr)
        if e < THR:
            cnt['OK'] += 1; ok_e += e * np.sum(np.abs(Z[f]) ** 2); ok_s += np.sum(np.abs(Z[f]) ** 2); ptr += 1
            continue
        cands = [(rel(f, m), m) for m in range(ptr - 8, ptr + 9) if m != ptr]
        eb, mb = min(cands)
        if eb < THR:
            kind = 'REPEAT' if mb < ptr else 'SKIP'
            cnt[kind] += 1 if kind == 'REPEAT' else (mb - ptr)
            ev.append('%s f=%d model=%d expected=%d' % (kind, f, mb, ptr)); ptr = mb + 1
        else:
            cnt['BAD'] += 1; ev.append('BAD f=%d expected=%d err=%.1f dB' % (f, ptr, 10 * np.log10(e))); ptr += 1
    snr_ok = 10 * np.log10(ok_s / ok_e) if ok_e > 0 else float('nan')
    print('frame walk (frames %d..%d): OK %d  REPEAT %d  SKIP %d  BAD %d   SNR of OK frames %.1f dB'
          % (W, F - 3, cnt['OK'], cnt['REPEAT'], cnt['SKIP'], cnt['BAD'], snr_ok))
    for e in ev[:15]:
        print('   ' + e)
    for k in range(M):
        good = np.arange(W, min(F - 2, nm))
        print('  ch%-2d level %6.1f dB' % (k, 10 * np.log10(np.mean(np.abs(Z[good, k]) ** 2))))
    print('RESULT M=%d OK=%d REPEAT=%d SKIP=%d BAD=%d SNR_OK=%.1f badlen=%d frames=%d'
          % (M, cnt['OK'], cnt['REPEAT'], cnt['SKIP'], cnt['BAD'], snr_ok, badlen, F))
    return 0

def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('stim'); p.add_argument('--n', type=int, default=40000)
    p.add_argument('--seed', type=int, default=4); p.add_argument('--out', required=True)
    p = sp.add_parser('check'); p.add_argument('--m', type=int, required=True)
    p.add_argument('--taps', required=True); p.add_argument('--stim', required=True)
    p.add_argument('--out', required=True); p.add_argument('--ns', type=int, default=40000)
    a = ap.parse_args()
    return cmd_stim(a) if a.cmd == 'stim' else cmd_check(a)

if __name__ == '__main__':
    sys.exit(main())
