"""v6.1 -- bit-exact model of the gate's / raw packer's dBFS code (v6/rtl/v61/DESIGN.md section 3).

code(S, F): S = sum of I^2 + Q^2 over the whole frames (raw: samples) of one channel, F = number of them.
  L(x) = 256 e + T[m]  (e = leading-one position of x, m = the 8 bits below it, T[m] = round(256 log2(1 + m / 256)))
  z = 7680 - (L(S) - L(F)); c = (24660 z + 2^19) >> 20 (arithmetic); clamp 0..254; S = 0 or F = 0 -> 254.
  0.5 dB units of -dBFS, 0 dBFS = mean I^2 + Q^2 = 2^30 (32768^2). Float reference: code_float().
"""
import math

T = [round(256 * math.log2(1 + m / 256)) for m in range(256)]
K = 24660                                   # round(20 log10(2) x 2^12) = round(6.0206 x 4096)


def lg(x):
    e = x.bit_length() - 1 if x else 0
    m = ((x << (39 - e)) & ((1 << 40) - 1)) >> 31 & 0xFF
    return 256 * e + T[m]


def code(s, f):
    if s == 0 or f == 0:
        return 254
    c = (K * (7680 - (lg(s) - lg(f))) + (1 << 19)) >> 20
    return 0 if c < 0 else 254 if c > 254 else c


def code_float(s, f):
    if s == 0 or f == 0:
        return 254
    c = round(-2 * 10 * math.log10(s / f / 2 ** 30))
    return 0 if c < 0 else 254 if c > 254 else c


def iq_pow(w):
    i, q = (w >> 16) & 0xFFFF, w & 0xFFFF
    i -= (i & 0x8000) << 1
    q -= (q & 0x8000) << 1
    return i * i + q * q


if __name__ == '__main__':                   # self-check: worst difference to float over a sweep
    import random
    random.seed(1)
    worst = 0
    for _ in range(200000):
        f = random.randint(1, 347)
        s = random.randint(0, f * 2 ** 31) if random.random() < 0.5 else int(f * 2 ** random.uniform(-30, 31))
        worst = max(worst, abs(code(s, f) - code_float(s, f)))
    for f in (1, 2, 86, 115, 173, 347):
        for s in (1, f, f << 30, f << 31, (f << 31) - 1):
            worst = max(worst, abs(code(s, f) - code_float(s, f)))
    print('dbfs_model self-check: worst |code - float code| = %d (must be <= 1)' % worst)
    print('full-scale tone 2^30 per sample:', code(2 ** 30 * 100, 100), ' -60 dBFS:', code(round(2 ** 30 * 1e-6) * 10, 10))
