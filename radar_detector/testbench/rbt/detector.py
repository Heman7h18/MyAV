"""Per-channel pulse detector, written as the FPGA would compute it: integers only, shifts instead of divides,
one sample per step. This is the bit-true golden model for a future v6_pulse_det_ch.v (Phase B); the same code with
the same parameters is what the radar detector module would run in C++ on the v6.1 IQ stream (Phase A).

Per sample n of one channel (I, Q = int16):
  1. P[n]   = I^2 + Q^2                                      (31-bit unsigned; 2 DSP48)
  2. S[n]   = P[n] + ... + P[n-L+1]                          (L = 1, 2, 4, 8: a short shift register + adder)
  3. floor  Nf[n] = Nf[n-1] + ((P[n] << F) - Nf[n-1]) >>> K   (Nf = N * 2^F, F fractional bits so small steps are
            not truncated to 0; updated ONLY while idle, no candidate open, and S <= T_hi: a pulse never raises it)
  4. thresholds, with the multiplier a in eighths (a8 = 8 a, e.g. 6.0 -> 48): compared as
            S * 2^F * 8  >  a8 * L * Nf        (no division anywhere; a8 * L is a small constant -> shift-adds)
  5. state machine
       IDLE    : S > T_hi starts a candidate (remember its first sample as TOA); C consecutive samples above T_hi
                 -> ACTIVE; one sample below -> candidate dropped (a noise spike), floor keeps learning
       ACTIVE  : peak = max(S); S > T_lo -> last_hit = n, hang = H; else hang = hang - 1;
                 hang == 0 -> report PDW {toa, end = last_hit, pw = end - toa + 1, peak} -> IDLE
                 n - toa >= max_pw -> report it flagged 'timeout' -> IDLE (the floor may have moved: re-learn)
       pulses shorter than min_pw are dropped.
  6. warm-up: the first `warmup` samples only train the floor (det off), with a FAST shift (K_warm = 5, tau 32
     samples) for the first warmup/2 samples so the floor settles from its first-sample start, then K.
"""
from dataclasses import dataclass, field

import numpy as np


@dataclass
class DetParams:
    L: int = 1             # moving-sum length (samples)
    K: int = 10            # floor IIR shift: time constant 2^K samples
    F: int = 10            # fractional bits of the floor
    a_hi8: int = 48        # T_hi multiplier x 8   (48 = 6.0 x the mean of S)
    a_lo8: int = 24        # T_lo multiplier x 8   (24 = 3.0)
    C: int = 3             # confirm samples
    H: int = 80            # hangover samples (80 x 25 ns = 2 us)
    min_pw: int = 2        # samples
    max_pw: int = 40000    # samples (1 ms at 40 MS/s)
    warmup: int = 2048     # samples
    name: str = ''


@dataclass
class Pdw:
    ch: int
    toa: int               # channel sample index of the first sample above T_hi
    end: int               # last sample above T_lo
    peak: int              # max S inside the pulse
    floor: float           # N at the start (power units of P)
    timeout: bool = False

    @property
    def pw(self):
        return self.end - self.toa + 1


def detect(I, Q, ch, p: DetParams, trace=False):
    """I, Q: integer arrays (one channel). Returns (pdws, tr) with tr = dict of per-sample arrays when trace."""
    I = np.asarray(I, np.int64)
    Q = np.asarray(Q, np.int64)
    P = (I * I + Q * Q).tolist()
    L, K, F = p.L, p.K, p.F
    thi = p.a_hi8 * L
    tlo = p.a_lo8 * L
    one = 1 << F
    nf = (P[0] if P else 0) << F
    hist = [0] * L
    s = 0
    hi_ptr = 0
    state = 0               # 0 idle, 1 active
    cand = 0
    cand_toa = cand_pk = 0
    toa = last = peak = hang = 0
    floor_at = 0.0
    out = []
    if trace:
        tS, tN, tG = np.zeros(len(P)), np.zeros(len(P)), np.zeros(len(P), np.int8)
    for n, pw_ in enumerate(P):
        s += pw_ - hist[hi_ptr]
        hist[hi_ptr] = pw_
        hi_ptr = hi_ptr + 1 if hi_ptr + 1 < L else 0
        s8f = (s << F) << 3            # S * 2^F * 8
        above_hi = s8f > thi * nf
        if n < p.warmup:
            nf += ((pw_ << F) - nf) >> (5 if n < p.warmup // 2 else K)
            if trace:
                tS[n], tN[n] = s, nf / one
            continue
        if state == 0:
            if above_hi:
                if cand == 0:
                    cand_toa, cand_pk = n, s
                elif s > cand_pk:
                    cand_pk = s
                cand += 1
                if cand >= p.C:
                    state, toa, last, peak, hang, cand = 1, cand_toa, n, cand_pk, p.H, 0
                    floor_at = nf / one
            else:
                cand = 0
                nf += ((pw_ << F) - nf) >> K
        else:
            if s > peak:
                peak = s
            if s8f > tlo * nf:
                last, hang = n, p.H
            else:
                hang -= 1
            if hang <= 0 or n - toa >= p.max_pw:
                timeout = hang > 0
                if last - toa + 1 >= p.min_pw:
                    out.append(Pdw(ch, toa, last, peak, floor_at, timeout))
                state = 0
        if trace:
            tS[n], tN[n], tG[n] = s, nf / one, state
    if trace:
        return out, dict(S=tS, N=tN, gate=tG)
    return out, None


def detect_all(Y, p: DetParams, channels=range(4)):
    """Y: (frames x 4) complex int16 channel samples. Returns a flat list of PDWs, sorted by TOA."""
    pd = []
    for k in channels:
        o, _ = detect(Y[:, k].real.astype(np.int64), Y[:, k].imag.astype(np.int64), k, p)
        pd += o
    pd.sort(key=lambda d: (d.toa, d.ch))
    return pd


def ca_cfar_1d(P, n_ref=32, n_guard=8, alpha=None, pfa=1e-6):
    """Float reference (radarbench-style cell averaging): noise = mean of n_ref/2 cells each side, skipping n_guard
    each side of the cell under test; a = M (pfa^(-1/M) - 1), M = n_ref. Returns (hit, noise)."""
    P = np.asarray(P, float)
    if alpha is None:
        alpha = n_ref * (pfa ** (-1.0 / n_ref) - 1.0)
    h = n_ref // 2
    k = np.zeros(2 * (h + n_guard) + 1)
    k[:h] = 1
    k[-h:] = 1
    noise = np.convolve(P, k / n_ref, mode='same')
    return P > alpha * noise, noise
