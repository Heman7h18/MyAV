"""1:4 channelizer of the v6 FPGA lane, as a direct-form model built from the SAME integer taps the RTL uses.

Taps: v6/sim/s2_pfb4/gen/taps_m4.npy (generator of v6/rtl/pfb/src/v6_tap_rom_m4.v; theseus Channelizer(M=4, gen_2X=True,
taps_per_phase=32, qvec_coef=(25,24)), K=22.086093). Prototype h[col*4 + phase] = vec[col*16 + phase], 128 taps.
Model convention (the one the RTL was checked against in v6/sim/s2_pfb4/chk_s2.py and v6/rtl/core/model/chk_core.py):
    y_k[f] = 2^-24 exp(-j 2 pi k / M) sum_l h[l] x[f M/2 - 1 - l] exp(-j 2 pi k (f M/2 - 1 - l) / M)
i.e. channel k = band-pass at +k fs/M, then decimate by M/2 = 2 (2x oversampled output).
With fs = 80 MS/s (lane BW 80 MHz): channel spacing fs/M = 20 MHz, output rate fs/2 = 40 MS/s per channel (25 ns),
centres ch0 = 0, ch1 = +20 MHz, ch2 = +-40 MHz (the band edge, half of it at each end), ch3 = -20 MHz.
Prototype measured: flat (-0.01 dB) to +-8 MHz, -6.0 dB at +-10 MHz (the crossover with the neighbour), -62 dB at
+-12 MHz, group delay 64 input samples (800 ns at 80 MS/s).
Gain: normalised so a tone at a channel centre comes out with amplitude 1 (the RTL has its own fixed scale; the
detector works on ratios to its own noise floor, so only the int16 quantisation level matters, set by out_scale).
"""
import os

import numpy as np
from scipy import signal

M = 4
HERE = os.path.dirname(os.path.abspath(__file__))
TAPS = os.path.normpath(os.path.join(HERE, '..', '..', '..', 'v6', 'sim', 's2_pfb4', 'gen', 'taps_m4.npy'))
GROUP_DELAY = 64          # input samples (prototype peak at l = 64, symmetric about it)


def prototype():
    vec = np.load(TAPS)
    return np.array([vec[c * 16 + p] for c in range(32) for p in range(M)], dtype=float)


def centres(fs):
    """Channel centre frequencies, wrapped to [-fs/2, fs/2): ch2 is reported at -fs/2 (it is the band edge)."""
    c = np.arange(M) * fs / M
    return np.where(c >= fs / 2, c - fs, c)


def channelize(x, fs=80e6, out_scale=None):
    """x: complex lane samples (full scale 1.0). Returns (Y, t) with Y[f, k] the 4 channels at fs/2 and t[f] the input
    time (s) each output frame represents (input index 2f - 1 minus the 64-sample group delay).
    out_scale: None = float output; a number = round to int16 after multiplying (1.0 -> out_scale), like the FPGA."""
    h = prototype()
    g = 1.0 / h.sum()
    n = np.arange(len(x))
    nf = (len(x) + 1) // 2
    Y = np.empty((nf, M), complex)
    for k in range(M):
        xm = x * np.exp(-2j * np.pi * k * n / M)
        c = signal.oaconvolve(xm, h)[:len(x)]
        idx = 2 * np.arange(nf) - 1
        v = np.where(idx >= 0, c[np.clip(idx, 0, None)], 0)
        Y[:, k] = v * g * np.exp(-2j * np.pi * k / M)
    t = (2 * np.arange(nf) - 1 - GROUP_DELAY) / fs
    if out_scale is not None:
        Yi = np.round(Y * out_scale)
        Yi = np.clip(Yi.real, -32768, 32767) + 1j * np.clip(Yi.imag, -32768, 32767)
        return Yi, t
    return Y, t


def response(fs=80e6, nfft=16384):
    """Magnitude response (dB) of every channel vs input frequency: list of (freqs, [4 x dB])."""
    h = prototype()
    H = np.fft.fftshift(np.fft.fft(h / h.sum(), nfft))
    f = np.fft.fftshift(np.fft.fftfreq(nfft)) * fs
    out = []
    for k in range(M):
        fk = f - k * fs / M
        fk = (fk + fs / 2) % fs - fs / 2                      # channel k sees the prototype shifted to k fs/M
        Hk = np.interp(fk, f, np.abs(H))
        out.append(20 * np.log10(np.maximum(Hk, 1e-12)))
    return f, np.array(out)
