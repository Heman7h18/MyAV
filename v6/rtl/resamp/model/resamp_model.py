"""v6 block 5 -- bit-exact model of v6_resampler (DESIGN.md section 1) + the reference tap designer (section 2).

  resample(x, H, step)     -> (outputs, number of saturated outputs); x = list of (I, Q) ints after a clear
  design_taps(r)           -> H, a (P+1) x T list of ints, signed 25 bit, unit 2^-22
  step_of(r)               -> 32-bit step = round(2^32 (1/r - 1))
The integer table H is the golden reference: the C++ host port (block 11) must reproduce it exactly (Python round()
is round-half-even; the rounding residue goes to the first largest tap; I0 = 30-term series).
"""
import math

P, T = 256, 32                # phases, taps per phase
FB = 22                       # tap fraction bits: signed 25 bit, unit 2^-22 (range -4 .. +4 - 2^-22)
ONE = 1 << FB                 # 1.0
TMAX = (1 << 24) - 1


def step_of(r):
    assert 0.5 < r <= 1.0, 'r must be in (1/2, 1] (the RTL step register is 32 bit; 2026-11-26: below 2/3 for the TwinRX)'
    s = min(int(round((1.0 / r - 1.0) * 2 ** 32)), 2 ** 32 - 1)   # r just above 1/2 rounds to 2^32: the register's top (= host)
    return s


def _kaiser(t, half, beta):
    a = t / half
    if abs(a) > 1:
        return 0.0
    i0 = lambda v: sum(((v / 2) ** k / math.factorial(k)) ** 2 for k in range(30))
    return i0(beta * math.sqrt(1 - a * a)) / i0(beta)


def identity_taps():
    """r = 1: y[m] = x[m - 16] -- the same 16-sample delay as the filters (DESIGN.md 2)."""
    H = [[0] * T for _ in range(P + 1)]
    for p in range(P + 1):
        H[p][16] = ONE
    return H


def design_taps(r, beta=8.6, fc=None):
    if r >= 1.0:
        return identity_taps()
    fc = 0.485 * r if fc is None else fc            # 3 % below r/2 (DESIGN.md 2: best worst-row stopband at r = 2/3)
    H = []
    for p in range(P + 1):
        g = []
        for j in range(T):
            t = j + p / P - T / 2
            s = 2 * fc if t == 0 else math.sin(2 * math.pi * fc * t) / (math.pi * t)
            g.append(s * _kaiser(t, T / 2, beta))
        sc = ONE / sum(g)
        row = [int(round(v * sc)) for v in g]
        row[max(range(T), key=lambda j: abs(row[j]))] += ONE - sum(row)
        assert sum(row) == ONE and all(-TMAX - 1 <= v <= TMAX for v in row)
        H.append(row)
    return H


def sat16(v):
    return (min(32767, max(-32768, v)), v > 32767 or v < -32768)


def resample(x, H, step):
    """Outputs computed while input lasts (output m needs input sample k_m)."""
    out, nsat = [], 0
    acc, k = 0, 0
    sh = FB + 16
    while k < len(x):
        p, w = acc >> 24, (acc >> 8) & 0xFFFF
        res, anys = [], False
        for c in (0, 1):
            A = sum(H[p][j] * x[k - j][c] for j in range(T) if k - j >= 0)
            B = sum(H[p + 1][j] * x[k - j][c] for j in range(T) if k - j >= 0)
            v = (A * (1 << 16) + (B - A) * w + (1 << (sh - 1))) >> sh
            v, s = sat16(v)
            anys |= s
            res.append(v)
        nsat += anys                                  # outputs with a saturated I or Q (the RTL's sat_cnt)
        out.append(tuple(res))
        acc += step
        k += 1 + (acc >> 32)
        acc &= 0xFFFFFFFF
    return out, nsat
