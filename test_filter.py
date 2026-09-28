import os
import numpy as np
from gnuradio.filter import firdes
from gnuradio.fft import window

fs = 16e6
cutoff = 495e3
transition = 10e3

taps = list(firdes.low_pass(1.0, fs, cutoff, transition, window.WIN_BLACKMAN_hARRIS))
# Pad to multiple of 16
remainder = len(taps) % 16
if remainder != 0:
    taps = taps + [0.0] * (16 - remainder)
taps = np.array(taps)

print("Number of taps after padding:", len(taps))
print("Is multiple of 16:", len(taps) % 16 == 0)

# Compute frequency response at specific frequencies
freqs = np.array([0, 100e3, 400e3, 490e3, 500e3, 1e6, 2e6, 4e6, 8e6])
for f in freqs:
    n = np.arange(len(taps))
    h = np.sum(taps * np.exp(-1j * 2 * np.pi * f * n / fs))
    mag_db = 20 * np.log10(np.abs(h))
    print(f"Frequency: {f/1e3:8.1f} kHz | Magnitude: {np.abs(h):8.4f} | {mag_db:6.1f} dB")




