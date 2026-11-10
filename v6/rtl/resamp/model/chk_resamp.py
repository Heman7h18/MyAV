"""v6 block 5 -- stimulus / taps / checks for tb_resamp.
  stim  --kind mix|tones|fs|stop|odd|small|big --r R --n N --out F   complex int16 stimulus (hex I[31:16] Q[15:0])
  taps  --r R --out F [--scale S] [--kind design|tie|rnd]  257 x 32 taps (hex, 25-bit two's complement); prints the
        step and the expected tap checksum (tw_sum after loading this file)
  check --stim F --taps F --step S --outa A --outb B [--clrat K] [--hot] [--twrun] [--expect-sat]
        PASS/FAIL lines: bitexact (lane A and B vs the model), lanes identical, saturation count vs model
        --hot: each log holds "R n" (n = old-stream samples of that lane): old part must be a PREFIX of the model on
        x[:n] (queued outputs are dropped by the clear), the new part == the model on x[n:]
  quality --stim F --out A --r R --kind tones|stop          SNR / alias on the RTL output (tones kind: SNR per tone)
"""
import argparse
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import resamp_model as M  # noqa: E402

TONES = (0.05, 0.2, 0.375)          # tone frequencies as fractions of fout (passband)
STOPS = (0.44, 0.47, 0.50)          # stopband tones as fractions of fin (r = 0.70 case)


def s16(v):
    v &= 0xFFFF
    return v - 65536 if v & 0x8000 else v


def wr_stim(path, x):
    with open(path, 'w') as f:
        for i, q in x:
            f.write('%04x%04x\n' % (i & 0xFFFF, q & 0xFFFF))


def rd_stim(path):
    out = []
    for ln in open(path):
        v = int(ln, 16)
        out.append((s16(v >> 16), s16(v)))
    return out


def rd_taps(path):
    v = [int(ln, 16) for ln in open(path)]
    v = [t - (1 << 25) if t & (1 << 24) else t for t in v]
    return [v[r * 32:(r + 1) * 32] for r in range(257)]


def rd_out(path, splits=None):
    segs, cur = [], []
    for ln in open(path):
        ln = ln.strip()
        if ln.startswith('R'):
            segs.append(cur)
            cur = []
            if splits is not None and len(ln) > 1:
                splits.append(int(ln.split()[1]))
        elif ln:
            v = int(ln, 16)
            cur.append((s16(v >> 16), s16(v)))
    segs.append(cur)
    return segs


def tone_set(n, r, freqs, amp, rng, noise=0.0):
    k = np.arange(n)
    x = np.zeros(n, complex)
    for f in freqs:
        x += amp * np.exp(2j * np.pi * (f * k + rng.random()))
    x += noise * (rng.normal(size=n) + 1j * rng.normal(size=n))
    return [(int(np.clip(round(v.real), -32768, 32767)), int(np.clip(round(v.imag), -32768, 32767))) for v in x]


def cmd_stim(a):
    rng = np.random.default_rng(a.seed)
    if a.kind == 'mix':        # noise + 5 tones spread over the input band (stresses every tap and phase)
        x = tone_set(a.n, a.r, (0.03, -0.17, 0.29, -0.41, 0.47), 3000, rng, noise=1500)
    elif a.kind == 'tones':    # one tone per segment of n/3 samples, at TONES * fout, --amp LSB (default 16384 = 50 % FS)
        x = []
        for f in TONES:
            x += tone_set(a.n // 3, a.r, (f * a.r,), a.amp, rng)
    elif a.kind == 'stop':     # stopband tones, one per segment, 12000 LSB
        x = []
        for f in STOPS:
            x += tone_set(a.n // 3, a.r, (f,), 12000, rng)
    elif a.kind == 'odd':      # random odd values: with 0.5 taps every output is a rounding tie
        v = rng.integers(-16000, 16000, size=(a.n, 2)) * 2 + 1
        x = [(int(i), int(q)) for i, q in v]
    elif a.kind == 'small':    # +-300 random: large random taps keep the sums big (2^36 units) without saturating
        v = rng.integers(-300, 301, size=(a.n, 2))
        x = [(int(i), int(q)) for i, q in v]
    elif a.kind == 'big':      # full-range random: with full-range taps the sums reach the top bits (and saturate)
        v = rng.integers(-32768, 32768, size=(a.n, 2))
        x = [(int(i), int(q)) for i, q in v]
    elif a.kind == 'ext':      # constant -32768 (first half) / +32767 (second half): with the 'ext' taps every sum
        x = [(-32768, -32768) if kk < a.n // 2 else (32767, 32767) for kk in range(a.n)]   # sits at its width limit
    elif a.kind == 'fs':       # full-scale square-ish waveform: overshooting taps must saturate, never wrap
        k = np.arange(a.n)
        x = [(32767 if (kk // 9) % 2 else -32768, -32768 if (kk // 13) % 2 else 32767) for kk in k]
    else:
        raise SystemExit('kind?')
    wr_stim(a.out, x)
    print('stim %s n %d' % (a.kind, len(x)))


def cmd_taps(a):
    if a.kind == 'tie':        # every row: 0.5 at tap 16 -> y = x / 2, a tie for every odd x
        H = [[(1 << 21) if j == 16 else 0 for j in range(32)] for _ in range(257)]
    elif a.kind == 'ext':      # extremes: even rows all -2^24, odd rows all 2^24 - 1 -> |A|, |B| = 2^44, |B - A| ~ 2^45
        H = [[-(1 << 24) if r % 2 == 0 else (1 << 24) - 1 for _ in range(32)] for r in range(257)]
    elif a.kind == 'rnd':      # random full-range taps: no symmetry, every tap position and the top sum bits exercised
        rng = np.random.default_rng(a.seed)
        H = [[int(v) for v in rng.integers(-(1 << 24), 1 << 24, size=32)] for _ in range(257)]
    else:
        H = M.design_taps(a.r)
    if a.scale != 1.0:         # overshooting taps (saturation test): every tap x scale, still in 25 bits
        H = [[max(-(1 << 24), min((1 << 24) - 1, int(round(t * a.scale)))) for t in row] for row in H]
    tsum = 0
    with open(a.out, 'w') as f:
        for r, row in enumerate(H):
            for j, t in enumerate(row):
                f.write('%07x\n' % (t & 0x1FFFFFF))
                tsum = ((((tsum << 1) | (tsum >> 31)) & 0xFFFFFFFF) + (((r * 32 + j) << 18) ^ (t & 0xFFFFFFFF))) & 0xFFFFFFFF
    print('step %d twsum %d' % ((M.step_of(a.r) if a.r < 1 else 0), tsum))


def cmd_check(a):
    x, H = rd_stim(a.stim), rd_taps(a.taps)
    ok = True

    def rep(name, cond, text):
        nonlocal ok
        ok &= bool(cond)
        print('%s %s %s' % ('PASS' if cond else 'FAIL', name, text))

    if a.twlog:                # writes streamed across the first sample: lane L got the first twcnt_L of them
        W = [tuple(int(v) for v in ln.split()[1:]) for ln in open(a.twlog) if ln.startswith('W')]
        def applied(n):
            G = [row[:] for row in H]
            for ad, d in W[:n]:
                G[ad // 32][ad % 32] = d - (1 << 25) if d & (1 << 24) else d
            return G
        HA, HB = applied(a.twcnt_a), applied(a.twcnt_b)
        eA, _ = M.resample(x, HA, a.step)
        eB, _ = M.resample(x, HB, a.step)
        A, B = rd_out(a.outa), rd_out(a.outb)
        rep('twb_A', A == [eA] and 0 < a.twcnt_a < len(W), 'lane A accepted %d of %d streamed writes; output %s the model with exactly those' % (a.twcnt_a, len(W), '==' if A == [eA] else '!='))
        rep('twb_B', B == [eB] and 0 < a.twcnt_b < len(W), 'lane B accepted %d of %d; output %s the model' % (a.twcnt_b, len(W), '==' if B == [eB] else '!='))
        print('RESULT', 'PASS' if ok else 'FAIL')
        sys.exit(0 if ok else 1)

    if a.hot:
        spa, spb = [], []
        A, B = rd_out(a.outa, spa), rd_out(a.outb, spb)
        ok_l = True
        for name, got, sp in (('A', A, spa), ('B', B, spb)):
            if len(sp) != 1 or len(got) != 2:
                rep('hot_%s' % name, False, 'markers %s' % sp)
                ok_l = False
                continue
            n = sp[0]
            old, _ = M.resample(x[:n], H, a.step)
            new, _ = M.resample(x[n:], H, a.step)
            pre = got[0] == old[:len(got[0])]
            rep('hot_%s' % name, pre and got[1] == new and len(new) > 500,
                'clear after %d samples: %d old-stream words delivered = a prefix of the model (%d dropped from the queue), '
                'new stream %d words %s the model on x[%d:]' % (n, len(got[0]), len(old) - len(got[0]), len(got[1]),
                                                                '==' if got[1] == new else '!=', n))
        print('RESULT', 'PASS' if ok and ok_l else 'FAIL')
        sys.exit(0 if ok and ok_l else 1)
    if a.clrat >= 0:
        e1, s1 = M.resample(x[:a.clrat], H, a.step)
        e2, s2 = M.resample(x[a.clrat:], H, a.step)
        exp, nsat = [e1, e2], s2                      # sat_cnt counts since the last clear
    else:
        e, nsat = M.resample(x, H, a.step)
        exp = [e]
    A, B = rd_out(a.outa), rd_out(a.outb)
    nexp = sum(len(s) for s in exp)
    rep('nonempty', nexp >= 1000, 'model outputs %d' % nexp)
    if True:
        for name, got in (('A', A), ('B', B)):
            d = None
            if got != exp:
                for si, (g, ee) in enumerate(zip(got, exp)):
                    j = next((i for i in range(min(len(g), len(ee))) if g[i] != ee[i]), None)
                    if j is not None or len(g) != len(ee):
                        d = 'segment %d output %s (got %s, model %s; lengths %d / %d)' % (
                            si, j, g[j] if j is not None else '-', ee[j] if j is not None else '-', len(g), len(ee))
                        break
                d = d or 'segment count %d vs %d' % (len(got), len(exp))
            rep('bitexact_' + name, got == exp, ('%d outputs == model' % nexp) if got == exp else d)
        rep('lanes_identical', A == B, '')
    rep('sat_expectation', (nsat > 0) == a.expect_sat, 'model saturated outputs %d (expected %s)' % (nsat, 'some' if a.expect_sat else 'none'))
    print('MODEL satcnt %d' % min(nsat, 65535))   # what sat_cnt must read (it stops at 65535)
    print('MODEL satraw %d' % nsat)
    print('RESULT', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


def cmd_quality(a):
    x = rd_stim(a.stim)
    y = rd_out(a.out)[0]
    s = M.step_of(a.r) if a.r < 1 else 0
    n = len(x)
    seg = n // 3
    res = []
    yy = np.array([i + 1j * q for i, q in y])
    tm = np.arange(len(y)) * (1 + s / 2 ** 32)          # output time in input samples
    for idx in range(3):
        lo, hi = idx * seg + 64, (idx + 1) * seg - 64      # inputs of this segment, away from its edges
        sel = (tm >= lo + 32) & (tm < hi)
        ys, ts = yy[sel], tm[sel] - 16                      # delay D = 16
        xin = np.array([i + 1j * q for i, q in x[idx * seg:(idx + 1) * seg]])
        if a.kind == 'tones':
            f = TONES[idx] * a.r
            # ideal: the input tone itself (fit amplitude / phase from the input segment), evaluated at ts
            kk = np.arange(idx * seg, (idx + 1) * seg)
            c = np.vdot(np.exp(2j * np.pi * f * kk), xin) / len(kk)
            ideal = c * np.exp(2j * np.pi * f * ts)
            g = np.vdot(ideal, ys) / np.vdot(ideal, ideal)
            err = ys - g * ideal
            snr = 10 * np.log10(np.mean(np.abs(g * ideal) ** 2) / np.mean(np.abs(err) ** 2))
            res.append(('tone %.3f fout' % TONES[idx], snr, 20 * np.log10(abs(g)), np.sqrt(np.mean(np.abs(err) ** 2) / 2)))
        else:
            pw = np.mean(np.abs(ys) ** 2)
            p = 10 * np.log10(pw / 12000 ** 2) if pw > 0 else -200.0      # all-zero output (e.g. a tone at fin/2)
            res.append(('stop %.2f fin' % STOPS[idx], p, 0, 0))
    # metric (DESIGN.md 2): the error after fitting ONE complex gain per tone (the filter's own passband gain and
    # phase); the gain itself is gated separately (ripple), the delay by the bit-exact checks
    for name, v, gdb, lsb in res:
        print('QUALITY r %.4f %s %s %.1f dB%s' % (a.r, name, 'SNR' if a.kind == 'tones' else 'out', v,
                                                 (' gain %+.4f dB err %.3f LSB' % (gdb, lsb)) if a.kind == 'tones' else ''))


def cmd_floor(a):
    """error floor of an IDEAL floating-point implementation of the same taps (no tap / output rounding unless asked),
    for a 50 % FS tone at f fout: splits the RTL's error into filter design, input quantisation, output rounding"""
    r, f, amp, n = a.r, a.f * a.r, 16384, 6000
    rng = np.random.default_rng(3)
    ph = rng.random()
    k = np.arange(n)
    xc = amp * np.exp(2j * np.pi * (f * k + ph))
    xq = np.round(xc.real) + 1j * np.round(xc.imag)
    H = np.array(M.design_taps(r), float) / M.ONE
    s = M.step_of(r)

    def run(x, rnd):
        out, acc, kk = [], 0, 0
        while kk < len(x):
            p, w = acc >> 24, ((acc >> 8) & 0xFFFF) / 65536.0
            win = np.array([x[kk - j] if kk - j >= 0 else 0 for j in range(32)])
            A, B = H[p] @ win, H[p + 1] @ win
            y = A + (B - A) * w
            out.append(np.round(y.real) + 1j * np.round(y.imag) if rnd else y)
            acc += s
            kk += 1 + (acc >> 32)
            acc &= 0xFFFFFFFF
        return np.array(out)

    def err(y):
        t = np.arange(len(y)) * (1 + s / 2 ** 32) - 16
        sel = slice(100, len(y) - 50)
        ideal = amp * np.exp(2j * np.pi * (f * t + ph))
        g = np.vdot(ideal[sel], y[sel]) / np.vdot(ideal[sel], ideal[sel])
        return np.sqrt(np.mean(np.abs(y[sel] - g * ideal[sel]) ** 2) / 2)
    print('FLOOR r %.4f tone %.3f fout: float filter, exact input %.3f LSB | + input quantisation %.3f | + output rounding %.3f LSB rms per component'
          % (r, a.f, err(run(xc, False)), err(run(xq, False)), err(run(xq, True))))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('stim'); p.add_argument('--kind', default='mix'); p.add_argument('--r', type=float, default=0.7)
    p.add_argument('--n', type=int, default=20000); p.add_argument('--out'); p.add_argument('--seed', type=int, default=5)
    p.add_argument('--amp', type=float, default=16384)
    p = sp.add_parser('taps'); p.add_argument('--r', type=float, default=0.7); p.add_argument('--out'); p.add_argument('--scale', type=float, default=1.0)
    p.add_argument('--kind', default='design'); p.add_argument('--seed', type=int, default=3)
    p = sp.add_parser('check'); p.add_argument('--stim'); p.add_argument('--taps'); p.add_argument('--step', type=int)
    p.add_argument('--outa'); p.add_argument('--outb'); p.add_argument('--clrat', type=int, default=-1)
    p.add_argument('--twrun', action='store_true'); p.add_argument('--expect-sat', action='store_true')
    p.add_argument('--hot', action='store_true'); p.add_argument('--twlog', default='')
    p.add_argument('--twcnt-a', type=int, default=0); p.add_argument('--twcnt-b', type=int, default=0)
    p = sp.add_parser('quality'); p.add_argument('--stim'); p.add_argument('--out'); p.add_argument('--r', type=float)
    p.add_argument('--kind', default='tones')
    p = sp.add_parser('floor'); p.add_argument('--r', type=float); p.add_argument('--f', type=float, default=0.375)
    a = ap.parse_args()
    {'stim': cmd_stim, 'taps': cmd_taps, 'check': cmd_check, 'quality': cmd_quality, 'floor': cmd_floor}[a.cmd](a)


if __name__ == '__main__':
    main()
