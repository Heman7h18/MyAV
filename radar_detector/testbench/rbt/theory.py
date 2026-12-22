"""Detection math for the passive pulse detector, closed form. Every function here is checked against a Monte Carlo
run in run_bench.py (experiment E1 / E2), so a wrong formula shows up as a FAIL line, not as a nice-looking plot.

Notation (plain text, same as the report):
  P[n]   = I[n]^2 + Q[n]^2                    power of one complex sample
  N      = E{P} on noise                       the noise floor (mean noise power)
  S_L[n] = P[n] + P[n-1] + ... + P[n-L+1]      moving sum of L powers (L = 1: no smoothing)
  T      = a * L * N                           threshold; a = multiplier relative to the mean of S_L

Noise: I, Q independent Gaussian, variance s^2 each -> P is exponential with mean N = 2 s^2:
  pdf(P) = (1/N) exp(-P/N),  Pr{P > a N} = exp(-a)                      (L = 1)
  S_L of L INDEPENDENT powers is Gamma(L, N):  Pr{S_L > a L N} = Q(L, a L) (regularised upper incomplete gamma)
Signal (constant-amplitude pulse, Swerling 0) with per-sample SNR r = A^2 / N:
  2 S_L / N is noncentral chi-square, 2L degrees of freedom, noncentrality 2 L r
  Pd = Pr{chi2'(2L, 2Lr) > 2 a L}      (L = 1: Marcum Q1(sqrt(2r), sqrt(2a)))
"""
import math

import numpy as np
from scipy import special, stats


def pfa_single(a):
    """Pr{P > a N} for one noise sample (exponential): exp(-a)."""
    return math.exp(-a)


def alpha_for_pfa(pfa, L=1):
    """Threshold multiplier a (relative to the mean of S_L) giving false-alarm probability pfa per test."""
    if L == 1:
        return -math.log(pfa)
    return special.gammainccinv(L, pfa) / L


def pfa_smoothed(a, L):
    """Pr{S_L > a L N} for L independent noise powers."""
    return float(special.gammaincc(L, a * L))


def pd(snr_lin, a, L=1):
    """Detection probability per test, constant-amplitude signal of per-sample SNR snr_lin (linear)."""
    return float(stats.ncx2.sf(2 * a * L, 2 * L, 2 * L * snr_lin))


def snr_for_pd(pd_want, a, L=1):
    """Per-sample SNR (linear) that gives pd_want at multiplier a."""
    lo, hi = 1e-3, 1e4
    for _ in range(100):
        mid = math.sqrt(lo * hi)
        if pd(mid, a, L) < pd_want:
            lo = mid
        else:
            hi = mid
    return hi


def pfa_confirm(p, C):
    """C consecutive samples all above threshold, IF the samples were independent: p^C (optimistic bound)."""
    return p ** C


def ca_cfar_alpha(pfa, M):
    """Cell-averaging CFAR with M reference cells (exponential noise): a = M (pfa^(-1/M) - 1) -> -ln(pfa) as M -> inf."""
    return M * (pfa ** (-1.0 / M) - 1.0)


def iir_m_eff(K):
    """Equivalent number of averaged samples of the IIR floor N[n] = N[n-1] + (P - N[n-1]) / 2^K.
    Variance of the estimate = lam / (2 - lam) * N^2 with lam = 2^-K; an M-sample mean has N^2 / M -> M = (2 - lam) / lam."""
    lam = 2.0 ** -K
    return (2.0 - lam) / lam


def iir_tau_samples(K):
    """Time constant (samples) of the IIR floor: about 2^K."""
    return 2.0 ** K


def gated_floor_bias(a):
    """Updating N only on samples with P <= a N measures E{P | P <= a N} = N (1 - (1 + a) e^-a) / (1 - e^-a), not N."""
    e = math.exp(-a)
    return (1 - (1 + a) * e) / (1 - e)


def hangover_close_prob(p_lo, H):
    """After a pulse ends, the gate closes only after H CONSECUTIVE samples below T_lo. On pure noise a sample is above
    T_lo with probability p_lo, so the chance of H in a row below it is (1 - p_lo)^H (independent samples)."""
    return (1.0 - p_lo) ** H


def mean_samples_to_close(p_lo, H):
    """Expected number of samples until the first run of H consecutive 'below T_lo' samples (independent noise):
    E = (1 - q^H) / (p q^H) with q = 1 - p_lo, p = p_lo  (classic run-length result)."""
    q = 1.0 - p_lo
    if p_lo <= 0:
        return float(H)
    return (1.0 - q ** H) / (p_lo * q ** H)


def false_pdw_rate(p_hi, C, fs):
    """False pulse reports per second from noise at sample rate fs, C-sample confirm, independent samples."""
    return fs * p_hi ** C


def db(x):
    return 10.0 * math.log10(x)


def table_alpha(pfas=(1e-2, 1e-3, 1e-4, 1e-6, 1e-8), fs=40e6):
    rows = []
    for p in pfas:
        a = alpha_for_pfa(p)
        rows.append(dict(pfa=p, alpha=a, alpha_db=db(a), false_per_s=p * fs))
    return rows


def empirical_tail(x, thr):
    x = np.asarray(x)
    return float(np.count_nonzero(x > thr)) / x.size
