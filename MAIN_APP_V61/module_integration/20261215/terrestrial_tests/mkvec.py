#!/usr/bin/env python3
# real DMR channel IQ (25 kS/s, 10 Sep walkie) -> 200 kS/s band view, carrier at OFFSET Hz from the band centre, + flat noise over 200 kHz
import sys, numpy as np
from scipy.signal import resample_poly
src, out, off = sys.argv[1], sys.argv[2], float(sys.argv[3]); snr_db = float(sys.argv[4]) if len(sys.argv) > 4 else 30.0
x = np.fromfile(src, dtype=np.complex64).astype(np.complex128)
y = resample_poly(x, 8, 1)                                  # 25 k -> 200 k
n = np.arange(len(y)); y *= np.exp(2j * np.pi * off * n / 200e3)
p = np.mean(np.abs(y) ** 2); rng = np.random.default_rng(1)
y += np.sqrt(p / 10 ** (snr_db / 10) / 2) * (rng.standard_normal(len(y)) + 1j * rng.standard_normal(len(y)))
y = y / np.max(np.abs(y)) * 0.5
y.astype(np.complex64).tofile(out)
