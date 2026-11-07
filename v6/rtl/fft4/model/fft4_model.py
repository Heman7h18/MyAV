"""v6 block 1 -- fft4 bit-exact reference model, stimulus generator and checker.

Spec (same text as src/fft4.v):
  inverse 4-point DFT, no 1/N:  X[k] = sum_n x[n] * j^(n*k)
  BLK_EXP = smallest e in 0..3 such that every re/im of X0..X3 / 2^e, convergent rounding
            (round half to even), fits signed 16; output = those rounded values.
  word = {im[15:0], re[15:0]}; tuser = {3'b0, BLK_EXP[4:0], 4'b0, bin[3:0]}; tlast on bin 3.

Commands (run with any python3 that has numpy, e.g. ~/miniforge3/envs/sdr_env/bin/python -I):
  selftest                         model checks itself (numpy, rounding ties, the overflow corner)
  stim  --out F --frames N --seed S    write N frames (4 words each) as 8-digit hex lines
  check --stim F --out F [--frames N]  compare a tb_fft4 capture with the model, word by word
"""
import argparse
import random
import sys

import numpy as np


def s16(w):
    w &= 0xFFFF
    return w - 0x10000 if w & 0x8000 else w


def conv_round(v, e):
    """v / 2^e, round half to even, exact integer arithmetic (floor division = arithmetic shift)."""
    if e == 0:
        return v
    q, r = v >> e, v & ((1 << e) - 1)
    half = 1 << (e - 1)
    if r > half or (r == half and (q & 1)):
        q += 1
    return q


def dft4_inverse(x):
    """x = list of 4 complex ints (re, im) -> X = list of 4 (re, im), full precision."""
    (x0r, x0i), (x1r, x1i), (x2r, x2i), (x3r, x3i) = x
    ar, ai, br, bi = x0r + x2r, x0i + x2i, x1r + x3r, x1i + x3i
    cr, ci, dr, di = x0r - x2r, x0i - x2i, x1r - x3r, x1i - x3i
    return [(ar + br, ai + bi), (cr - di, ci + dr), (ar - br, ai - bi), (cr + di, ci - dr)]


def bfp(X):
    for e in range(4):
        out = [(conv_round(r, e), conv_round(i, e)) for (r, i) in X]
        if all(-32768 <= c <= 32767 for p in out for c in p):
            return e, out
    raise AssertionError('e = 3 must always fit')


def frame_words(x):
    """4 input complex ints -> 4 expected (word, tuser, tlast)."""
    e, out = bfp(dft4_inverse(x))
    return [(((i & 0xFFFF) << 16) | (r & 0xFFFF), (e << 8) | k, int(k == 3))
            for k, (r, i) in enumerate(out)]


# ------------------------------------------------------------------ stimulus
CORNER = [
    # X1r = 32767 + 32768 + 32768 + 32767 = 131070 -> /4 = 32767.5 -> 32768 -> e = 3
    [(32767, 0), (0, -32768), (-32768, 0), (0, 32767)],
    # all -32768: X0 = -131072 -> e = 2 gives exactly -32768 (fits)
    [(-32768, -32768)] * 4,
    # all +32767: X0 = 131068 -> /4 = 32767 exactly -> e = 2
    [(32767, 32767)] * 4,
    # X3r corner: Cr + Di = (x0r - x2r) + (x1i - x3i)
    [(32767, 0), (0, 32767), (-32768, 0), (0, -32768)],
    # impulse at n = 0, full scale -> all bins = x0, e = 0
    [(32767, -32768), (0, 0), (0, 0), (0, 0)],
    # zeros
    [(0, 0)] * 4,
]


def gen_frames(n, seed):
    rng = random.Random(seed)
    frames = [list(f) for f in CORNER]
    while len(frames) < n:
        kind = rng.randrange(6)
        if kind == 0:      # full-scale uniform
            f = [(rng.randint(-32768, 32767), rng.randint(-32768, 32767)) for _ in range(4)]
        elif kind == 1:    # random amplitude 2^a, hits e = 0..3
            a = rng.randint(0, 15)
            f = [(rng.randint(-(1 << a), (1 << a) - 1), rng.randint(-(1 << a), (1 << a) - 1)) for _ in range(4)]
        elif kind == 2:    # one tone at bin k (x[n] = A * j^(-nk) -> X[k] = 4A)
            k, a = rng.randrange(4), rng.randint(1, 32767)
            ph = [(a, 0), (0, -a), (-a, 0), (0, a)]           # A * (-j)^m for m = 0..3
            f = [ph[(n * k) % 4] for n in range(4)]
        elif kind == 3:    # near the e boundaries: values around 2^13..2^15
            a = rng.choice([8191, 8192, 16383, 16384, 32767])
            f = [(rng.choice([-a, a, -a - 1, a - 1]), rng.choice([-a, a, 0])) for _ in range(4)]
        elif kind == 4:    # rounding ties: multiples of 2^(e-1) near full scale
            m = rng.choice([1, 2, 4])
            f = [(rng.randint(-16384, 16383) * 2 + rng.choice([0, m]),
                  rng.randint(-16384, 16383) * 2 + rng.choice([0, m])) for _ in range(4)]
            f = [(max(-32768, min(32767, r)), max(-32768, min(32767, i))) for (r, i) in f]
        else:              # extremes only
            f = [(rng.choice([-32768, 32767]), rng.choice([-32768, 32767])) for _ in range(4)]
        frames.append(f)
    return frames[:n]


def write_stim(path, frames):
    with open(path, 'w') as fh:
        for f in frames:
            for (r, i) in f:
                fh.write('%08x\n' % (((i & 0xFFFF) << 16) | (r & 0xFFFF)))


def read_stim(path):
    words = [int(l, 16) for l in open(path) if l.strip()]
    if len(words) % 4:
        raise SystemExit('stim length %d not a multiple of 4' % len(words))
    return [[(s16(w), s16(w >> 16)) for w in words[k:k + 4]] for k in range(0, len(words), 4)]


# ------------------------------------------------------------------ commands
def selftest():
    bad = 0
    # numpy: inverse DFT without 1/N = N * ifft
    rng = np.random.default_rng(1)
    for _ in range(20000):
        x = rng.integers(-32768, 32768, size=(4, 2))
        X = dft4_inverse([tuple(map(int, p)) for p in x])
        ref = 4 * np.fft.ifft(x[:, 0] + 1j * x[:, 1])
        if any(abs(complex(r, i) - ref[k]) > 1e-6 for k, (r, i) in enumerate(X)):
            bad += 1
    print('numpy agreement (20000 random frames): %s' % ('OK' if bad == 0 else 'FAIL %d' % bad))
    ties = [(5, 1, 2), (7, 1, 4), (-5, 1, -2), (-7, 1, -4), (6, 2, 2), (10, 2, 2), (14, 2, 4),
            (-6, 2, -2), (-10, 2, -2), (12, 3, 2), (20, 3, 2), (28, 3, 4), (3, 1, 2), (1, 1, 0)]
    tb = [(v, e, w, conv_round(v, e)) for (v, e, w) in ties if conv_round(v, e) != w]
    print('rounding ties: %s' % ('OK' if not tb else 'FAIL %s' % tb))
    exps = [bfp(dft4_inverse(f))[0] for f in CORNER]
    want = [3, 2, 2, 3, 0, 0]
    print('corner exponents %s (want %s): %s' % (exps, want, 'OK' if exps == want else 'FAIL'))
    cnt = [0] * 4
    for f in gen_frames(20000, 7):
        cnt[bfp(dft4_inverse(f))[0]] += 1
    print('BLK_EXP histogram of a 20000-frame stimulus: %s' % cnt)
    ok = bad == 0 and not tb and exps == want and min(cnt) > 0
    print('SELFTEST %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


def check(stim, out, frames_expected):
    """Segments: output starts at frame 0; a line "RESET f" (mid-run reset, input resumed at frame f)
    starts a new segment at frame f. Every segment before the last may end anywhere (the reset cut it);
    the last must run to the final frame."""
    frames = read_stim(stim)
    exp = [w for f in frames for w in frame_words(f)]
    nfr = len(frames) if frames_expected is None else frames_expected
    segs = [[0, []]]
    for ln in open(out):
        p = ln.split()
        if len(p) == 2 and p[0] == 'RESET':
            segs.append([int(p[1]), []])
        elif len(p) == 3:
            segs[-1][1].append((int(p[0], 16), int(p[1], 16), int(p[2])))
    errs, nbad, ncmp = [], 0, 0
    for si, (f0, got) in enumerate(segs):
        last = si == len(segs) - 1
        n_want = 4 * (nfr - f0)
        if (last and len(got) != n_want) or (not last and len(got) > n_want):
            errs.append('segment %d (from frame %d): got %d words, expected %s%d'
                        % (si, f0, len(got), '' if last else 'at most ', n_want))
        for j, g in enumerate(got[:n_want]):
            k = 4 * f0 + j
            ncmp += 1
            if g != exp[k]:
                nbad += 1
                if nbad <= 8:
                    e = exp[k]
                    errs.append('word %d (frame %d bin %d): got %08x/%04x/%d expected %08x/%04x/%d  input %s'
                                % (k, k // 4, k % 4, g[0], g[1], g[2], e[0], e[1], e[2], frames[k // 4]))
    hist = [0] * 4
    for k in range(0, 4 * nfr, 4):
        hist[(exp[k][1] >> 8) & 31] += 1
    print('compared %d words in %d segment(s), %d differ; BLK_EXP histogram (expected) e0..e3 = %s'
          % (ncmp, len(segs), nbad, hist))
    for e in errs:
        print('  ' + e)
    ok = not errs
    print('RESULT %s' % ('PASS' if ok else 'FAIL'))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    sp.add_parser('selftest')
    a = sp.add_parser('stim')
    a.add_argument('--out', required=True)
    a.add_argument('--frames', type=int, default=20000)
    a.add_argument('--seed', type=int, default=1)
    c = sp.add_parser('check')
    c.add_argument('--stim', required=True)
    c.add_argument('--out', required=True)
    c.add_argument('--frames', type=int, default=None)
    args = ap.parse_args()
    if args.cmd == 'selftest':
        return selftest()
    if args.cmd == 'stim':
        write_stim(args.out, gen_frames(args.frames, args.seed))
        print('wrote %d frames to %s' % (args.frames, args.out))
        return 0
    return check(args.stim, args.out, args.frames)


if __name__ == '__main__':
    sys.exit(main())
