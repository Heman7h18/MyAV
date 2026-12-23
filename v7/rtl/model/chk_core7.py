"""v7 (2026-12-23): the v6 block 3 checker with the output scale X / 16 (HEAD_ROOM 4); --fft4 is not used (xfft IP: checked by
"scale" against the exact transform). v6 text below ("4*out", "X/4" read 16 there).
v6 block 3 -- stimulus + checker for tb_v6_core.v (whole core: PFB -> circ_buffer -> FFT -> exp_shifter ->
downselect -> count_cycle). M = 4 (v6) or 16 (the unmodified v5 core, the quality control).

  stim  --kind s2|weak|tone --m M --n N --out F     stimulus, one '{I[15:0],Q[15:0]}' hex word per line
  check --m M --taps T --stim S --out O [--fft4]    stage checks + quality; prints RESULT lines

Checks (each prints PASS/FAIL lines that the gate parses):
  fft    (v6 only, --fft4) every FFT output word == fft4 bit-exact model of the circ_buffer frame it came from
  shift  every exp_shifter output == exact model of exp_shifter at avg_len 0: shift = BLK_EXP - 2 applied to
         pcorr = {16 x sign, x, 16 x x[0]} (left shifts fill with bit 0 and WRAP, right shifts truncate),
         tuser = {tlast, tuser[22:0]}
  out    core output == exp_shifter output record for record (downselect mask FFFF), tlast every 352 records
  scale  INDEPENDENT of the exp_shifter transcription: every exp_shifter output word vs the exact full-precision
         transform X of its circ_buffer frame: |4*out - X| <= 2^(BLK_EXP+2)+8 (re and im), or a WRAP where |X/4| does not
         fit 16 bits; WRAP must occur only there (= C19 / the e = 3 corner), everything else ERR
  model  final output x 4 vs the direct-form 2x-oversampled channelizer model built from the same integer taps
         (fixed convention of v6/sim/s2_pfb4/chk_s2.py: frame f <-> input index f*M/2-1, gain 2^-24 e^-j2pik/M);
         reports per-channel SNR, output error in LSB (rms per component), output level; for --kind tone the power of
         every channel in dBc, next to the model's dBc
A line "R" in the files (soft reset) splits the run into segments; the stage checks run per segment (a frame cut by the
reset is dropped) and the model check is skipped (history across a reset is not defined until block 6).
"""
import argparse
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
HR = 4                                     # exp_shifter HEAD_ROOM of v7_chan_top: output = X / 16 (v6, v5: 2)
LS = float(1 << HR)                        # weight of one output LSB in X


def s16(v):
    v = np.asarray(v, dtype=np.int64) & 0xFFFF
    return np.where(v >= 0x8000, v - 0x10000, v)


def i16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


# ---------------------------------------------------------------- stimulus
def cmd_stim(a):
    rng = np.random.default_rng(a.seed)
    n = np.arange(a.n)
    if a.kind == 's2':
        x = rng.normal(0, 1500, a.n) + 1j * rng.normal(0, 1500, a.n)
        for f, amp in ((0.0123, 2000), (0.2711, 2000), (-0.2289, 1500)):
            x += amp * np.exp(2j * np.pi * f * n)
    elif a.kind == 'weak':          # low level: noise sigma 6 LSB (about -75 dBFS) + one tone of 60 LSB
        x = rng.normal(0, 6, a.n) + 1j * rng.normal(0, 6, a.n) + 60 * np.exp(2j * np.pi * 0.2711 * n)
    elif a.kind == 'loud':          # near full scale: a 0.97 FS tone at the centre of ch k0 + noise (large BLK_EXP)
        k0 = 1 if a.m == 4 else 5
        x = 31800 * np.exp(2j * np.pi * k0 / a.m * n) + rng.normal(0, 300, a.n) + 1j * rng.normal(0, 300, a.n)
    elif a.kind == 'fstone':        # the same 0.97 FS tone WITHOUT noise: a steady tone (arm gain 1.0002) must not wrap
        k0 = 1 if a.m == 4 else 5
        x = 31800 * np.exp(2j * np.pi * k0 / a.m * n)
    else:                           # tone: amplitude --amp, --off channels above the centre of ch k0 (1 at M=4, 5 at M=16)
        k0 = 1 if a.m == 4 else 5
        x = a.amp * np.exp(2j * np.pi * (k0 + a.off) / a.m * n)
    i = np.clip(np.round(x.real), -32768, 32767).astype(np.int64) & 0xFFFF
    q = np.clip(np.round(x.imag), -32768, 32767).astype(np.int64) & 0xFFFF
    with open(a.out, 'w') as fh:
        fh.writelines('%08x\n' % ((ii << 16) | qq) for ii, qq in zip(i, q))
    print('wrote %d samples (%s, M=%d) to %s' % (a.n, a.kind, a.m, a.out))
    return 0


def load_stim(path, ns):
    w = np.array([int(l, 16) for l in open(path) if l.strip()][:ns], dtype=np.int64)
    return (s16(w >> 16) + 1j * s16(w)).astype(complex)


def segments(path):
    segs = [[]]
    for l in open(path):
        p = l.split()
        if not p:
            continue
        if p == ['R']:
            segs.append([])
        else:
            segs[-1].append(p)
    return segs


# ---------------------------------------------------------------- exp_shifter model (avg_len = 0)
def exp_shift(x, s):
    p = ((x & 0xFFFF) << 16) | (0xFFFF if x & 1 else 0)          # bits [31:0] = {x, 16 x x[0]}
    if x & 0x8000:
        p |= 0xFFFF << 32                                         # bits [47:32] = sign
    s = max(-7, min(7, s))                                        # the case default clamps to +-7
    return (p >> (16 - s)) & 0xFFFF                               # bits [31-s : 16-s]


def model_shift(fft_rows):
    out = []
    for w, u, t in fft_rows:
        w, u, t = int(w, 16), int(u, 16), int(t)
        re, im = w & 0xFFFF, (w >> 16) & 0xFFFF                   # raw FFT word: [15:0] re, [31:16] im
        e = (u >> 8) & 31
        tuser = (t << 23) | (e << 16) | (u & 0xF)                 # {tlast, tuser[22:0]} with bin at [10:0]
        out.append(((exp_shift(re, e - HR) << 16) | exp_shift(im, e - HR), tuser, t))
    return out


def report(name, ok, text):
    print('%s %s %s' % ('PASS' if ok else 'FAIL', name, text))
    return ok


def frames_of(circ, M):
    """circ rows -> list of complete frames [(re, im) x M]; a frame cut by a reset (wrong length) is returned as None"""
    frames, cur = [], []
    for w, t, p in circ:
        v = int(w, 16)
        cur.append((i16(v), i16(v >> 16)))                        # circ word: [15:0] re, [31:16] im
        if int(t):
            frames.append(cur if len(cur) == M else None); cur = []
    return frames


def exact_X(fr, M):
    z = np.array([complex(r, i) for r, i in fr])
    X = np.fft.ifft(z) * M
    return [(int(round(c.real)), int(round(c.imag))) for c in X]


def cmd_check(a):
    M, O = a.m, a.out
    allok = True
    C, Fs, S, Ou = segments(O + '.circ'), segments(O + '.fft'), segments(O + '.shf'), segments(O)
    if not (len(C) == len(Fs) == len(S) == len(Ou)):
        return report('segments', False, 'different number of reset segments per stage file') and 1
    nseg = len(C)
    n_fft = n_fbad = n_shf = n_sbad = n_out = n_obad = 0
    sc_ok = sc_wrap = sc_err = sc_wrap_unexp = 0
    hist = np.zeros(8, int)
    order_ok_all, tl_ok = True, True
    for si in range(nseg):
        last = si == nseg - 1
        frames = frames_of(C[si], M)
        fft, shf, out = Fs[si], S[si], Ou[si]
        # ---- fft4 in place (v6)
        if a.fft4:
            exp = []
            for fr in frames:
                exp.extend(F4.frame_words(fr) if fr is not None else [(None, None, None)] * M)
            n = min(len(exp), len(fft)) if not last else len(fft)
            if last and len(fft) != len(exp):
                n_fbad += 1
            for i in range(min(n, len(exp))):
                if (int(fft[i][0], 16), int(fft[i][1], 16), int(fft[i][2])) != exp[i]:
                    n_fbad += 1
            n_fft += len(fft)
        # ---- exp_shifter (transcribed model)
        ms = model_shift(fft)
        n = min(len(ms), len(shf))
        n_sbad += sum(1 for i in range(n) if (int(shf[i][0], 16), int(shf[i][1], 16), int(shf[i][2])) != ms[i])
        if last and len(shf) != len(ms):
            n_sbad += 1
        n_shf += len(shf)
        for _, u, _ in fft:
            hist[min(7, (int(u, 16) >> 8) & 31)] += 1
        # ---- independent scale check: exp_shifter output vs the exact transform of its circ frame
        for j, fr in enumerate(frames):
            if fr is None or M * j + M > len(shf):
                continue
            X = exact_X(fr, M)
            for k in range(M):
                w, u = int(shf[M * j + k][0], 16), int(shf[M * j + k][1], 16)
                e = (u >> 16) & 31
                outv = (i16(w >> 16), i16(w))                        # shf word: [31:16] re, [15:0] im
                tol = 2 ** (e + 2) + 2 * LS
                fits = all(-32768 <= np.floor(x / LS) <= 32767 for x in X[k])
                good = all(abs(LS * o - x) <= tol for o, x in zip(outv, X[k]))
                if good:
                    sc_ok += 1
                elif not fits:
                    sc_wrap += 1
                else:
                    sc_err += 1
            # (a wrap where X/4 fits would be an ERR above; a WRAP is only counted where X/4 does not fit)
        # ---- downselect + count_cycle
        n = min(len(out), len(shf))
        n_obad += sum(1 for i in range(n) if out[i][0] != shf[i][0] or int(out[i][1], 16) != int(shf[i][1], 16))
        if last and len(out) != len(shf):
            n_obad += 1
        n_out += len(out)
        chs = [int(r[1], 16) & 0xF for r in out]
        order_ok_all &= all(c == i % M for i, c in enumerate(chs))
        # packets: whole frames, at most 352 records (count_cycle; see v6_chan_top header for its rhythm defect)
        start = 0
        for i, r in enumerate(out):
            if int(r[2]):
                ln = i - start + 1
                tl_ok &= (ln % M == 0 and ln <= 352)
                start = i + 1
    # no check may pass on missing / empty data: every stage and every segment must carry words
    short = [k for k, segs in (('circ', C), ('fft', Fs), ('shift', S), ('out', Ou)) if sum(len(x) for x in segs) < a.minw
             or any(len(x) < 64 for x in segs)]
    allok &= report('data', not short, 'every stage file holds >= %d words and every segment >= 64%s' %
                    (a.minw, '' if not short else ' -- TOO FEW in: %s' % ', '.join(short)))
    if a.fft4:
        allok &= report('fft', n_fbad == 0, '%d FFT words vs fft4 model of the circ frames: %d differ (%d segment(s))' % (n_fft, n_fbad, nseg))
    allok &= report('shift', n_sbad == 0, '%d exp_shifter words vs transcribed model: %d differ; BLK_EXP histogram 0..7 = %s' % (n_shf, n_sbad, list(hist)))
    allok &= report('scale', sc_err == 0, 'exp_shifter output vs the exact transform of its circ_buffer frame / 16 (sees nothing before circ_buffer): %d OK, %d WRAP (only where |X/16| > 16 bit), %d ERR' % (sc_ok, sc_wrap, sc_err))
    allok &= report('out', n_obad == 0 and order_ok_all and tl_ok,
                    '%d output records == exp_shifter records: %d differ; channel order 0..%d from the first record of every segment: %s; every packet whole frames <= 352: %s' %
                    (n_out, n_obad, M - 1, 'yes' if order_ok_all else 'NO', 'yes' if tl_ok else 'NO'))
    if nseg > 1:
        print('RESULT M=%d SEGMENTS=%d STAGES=%s' % (M, nseg, 'PASS' if allok else 'FAIL'))
        return 0
    out = Ou[0]

    # ---- quality against the direct-form model
    vec = np.load(a.taps)
    h = np.array([vec[c * 16 + p] for c in range(32) for p in range(M)], dtype=float)
    x = load_stim(a.stim, a.ns)
    w = np.array([int(r[0], 16) for r in out], dtype=np.int64)
    ch = np.array([int(r[1], 16) & 0xF for r in out])
    z = s16(w >> 16) + 1j * s16(w)                                # output word: [31:16] re, [15:0] im
    Fr = len(z) // M
    chk = ch[:Fr * M].reshape(Fr, M)
    order_ok = bool(np.all(chk == np.arange(M)))
    Z = z[:Fr * M].reshape(Fr, M) * LS                           # undo the fixed scale (shift = BLK_EXP - 2)
    PAD = 8 * M
    xp = np.concatenate((np.zeros(PAD, complex), x))
    nn = np.arange(len(xp)) - PAD
    conv = [np.convolve(xp * np.exp(-2j * np.pi * k * nn / M), h) for k in range(M)]
    nm = (len(conv[0]) - PAD - 1) // (M // 2)
    mi = PAD - 1 + np.arange(nm) * (M // 2)
    Y = np.stack([conv[k][mi] * 2.0 ** -24 * np.exp(-2j * np.pi * k / M) for k in range(M)], axis=1)
    W = 64
    good = np.arange(W, min(Fr - 2, nm))
    err = Z[good] - Y[good]
    sig = np.sum(np.abs(Y[good]) ** 2, axis=0)
    ner = np.sum(np.abs(err) ** 2, axis=0)
    snr = 10 * np.log10(sig / np.maximum(ner, 1e-30))
    tot = 10 * np.log10(np.sum(sig) / max(np.sum(ner), 1e-30))
    lvl = 10 * np.log10(np.mean(np.abs(z[:Fr * M].reshape(Fr, M)[good]) ** 2, axis=0) + 1e-30)
    fe = np.sum(np.abs(err) ** 2, axis=1) / np.maximum(np.sum(np.abs(Y[good]) ** 2, axis=1), 1e-30)
    worst = 10 * np.log10(np.max(fe) + 1e-30)
    nbadf = int(np.sum(fe > 1e-4))                                # frames whose error is above -40 dB
    print('MODEL M=%d frames %d (checked %d..%d) channel order 0..%d in every frame: %s' %
          (M, Fr, good[0], good[-1], M - 1, 'yes' if order_ok else 'NO'))
    print('MODEL total SNR %.1f dB, worst single frame error %.1f dB' % (tot, worst))
    elsb = np.sqrt(ner / (LS * LS * 2 * len(good)))                 # output units (Z = 4 z), per component
    for k in range(M):
        print('MODEL ch%-2d SNR %6.1f dB   error %.2f LSB rms   output level %6.1f dB (re of 16-bit words)' % (k, snr[k], elsb[k], lvl[k]))
    print('ERRLSB max %.2f' % np.max(elsb))
    print('BADFRAMES %d of %d frames with error above -40 dB' % (nbadf, len(good)))
    if a.kind == 'tone':
        p = np.mean(np.abs(Z[good]) ** 2, axis=0)
        pm = np.mean(np.abs(Y[good]) ** 2, axis=0)
        kt = int(np.argmax(pm))
        with np.errstate(divide='ignore'):
            dbc = 10 * np.log10(p / p[kt])
            dbm = 10 * np.log10(pm / pm[kt])
        lsb = 10 * np.log10(LS * LS / p[kt])                          # one output LSB^2, relative to the tone channel
        bad_ch = []
        for i in range(M):
            if dbm[i] > lsb + 20:                                  # model power well above the output LSB: must agree
                if abs(dbc[i] - dbm[i]) > 0.5:
                    bad_ch.append(i)
            elif dbc[i] > lsb + 10:                                # model below the LSB: RTL must not show leakage
                bad_ch.append(i)
        print('TONE strongest ch%d; per channel RTL dBc / model dBc: %s; one output LSB = %.1f dBc; %s' %
              (kt, ' '.join('ch%d %.1f/%.1f' % (i, dbc[i], dbm[i]) for i in range(M) if i != kt), lsb,
               'AGREE' if not bad_ch else 'DISAGREE ch %s' % bad_ch))
    print('RESULT M=%d SNR_TOTAL=%.1f WORST_FRAME=%.1f ORDER=%s STAGES=%s' %
          (M, tot, worst, 'ok' if order_ok else 'BAD', 'PASS' if allok else 'FAIL'))
    return 0


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('stim')
    p.add_argument('--kind', choices=('s2', 'weak', 'tone', 'loud', 'fstone'), required=True)
    p.add_argument('--off', type=float, default=0.25)
    p.add_argument('--amp', type=float, default=16384)
    p.add_argument('--m', type=int, default=4)
    p.add_argument('--n', type=int, default=8000)
    p.add_argument('--seed', type=int, default=4)
    p.add_argument('--out', required=True)
    p = sp.add_parser('check')
    p.add_argument('--m', type=int, required=True)
    p.add_argument('--taps', required=True)
    p.add_argument('--stim', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--ns', type=int, default=8000)
    p.add_argument('--kind', choices=('s2', 'weak', 'tone', 'loud', 'fstone'), default='s2')
    p.add_argument('--fft4', action='store_true')
    p.add_argument('--minw', type=int, default=4000, help='minimum words per stage file')
    a = ap.parse_args()
    return cmd_stim(a) if a.cmd == 'stim' else cmd_check(a)


if __name__ == '__main__':
    sys.exit(main())
