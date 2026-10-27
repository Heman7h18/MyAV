#!/usr/bin/python3
"""hackrf_tx.py -- HackRF One test transmitter for the v5 channelizer (system GNU Radio 3.10 + gr-soapy).

Sends narrowband FM (band-limited noise, voice-like) keyed ON/OFF at --freq, so the v5 activity detector opens
and closes and the A-B lag scan has a modulated signal (a steady carrier is absorbed by the detector in 1-2 s).
The HackRF is tuned --offset below --freq and the signal is shifted up digitally, so the HackRF's own LO
leakage stays out of the test channel. Low power by default (amp off, VGA 10 dB).

Run WITHOUT any conda env (system python3 has GNU Radio 3.10.12 + SoapyHackRF):
    /usr/bin/python3 v5/tools/hackrf_tx.py                      # 446.10625 MHz, 3 s on / 2 s off, until Ctrl-C
    /usr/bin/python3 v5/tools/hackrf_tx.py --freq 446.11875e6 --vga 20 --secs 600
    /usr/bin/python3 v5/tools/hackrf_tx.py --offset 0 --dev 0 --off 0 --on 0.5 --vga 0   # pure CW AT --freq (the HackRF
                                                                                         # LO itself), until Ctrl-C
"""
import argparse, signal, sys, time
import numpy as np
from gnuradio import gr, blocks, soapy

ap = argparse.ArgumentParser()
ap.add_argument("--freq", type=float, default=446.10625e6, help="RF frequency of the signal (Hz)")
ap.add_argument("--offset", type=float, default=200e3, help="HackRF tuned this far BELOW --freq (Hz)")
ap.add_argument("--rate", type=float, default=2e6, help="HackRF sample rate (S/s, >= 2e6)")
ap.add_argument("--dev", type=float, default=2.5e3, help="FM peak deviation (Hz)")
ap.add_argument("--audio-bw", type=float, default=3e3, help="modulating noise bandwidth (Hz)")
ap.add_argument("--on", type=float, default=3.0, help="seconds ON per period")
ap.add_argument("--off", type=float, default=2.0, help="seconds OFF per period (0 = continuous)")
ap.add_argument("--vga", type=float, default=10.0, help="HackRF TX VGA gain 0..47 dB")
ap.add_argument("--amp", type=int, default=0, choices=[0, 1], help="HackRF TX amplifier (+14 dB) 0/1")
ap.add_argument("--level", type=float, default=0.5, help="digital amplitude 0..1")
ap.add_argument("--secs", type=float, default=0, help="stop after this many seconds (0 = until Ctrl-C)")
ap.add_argument("--seed", type=int, default=1)
o = ap.parse_args()
if not (0 <= o.vga <= 47 and 0 < o.level <= 1 and o.rate >= 2e6 and o.on > 0 and o.off >= 0):
    sys.exit("bad arguments: vga 0..47, level 0..1, rate >= 2e6, on > 0, off >= 0")

# one period of baseband: FM by low-passed noise at +offset, gated ON for o.on s with 10 ms raised-cosine edges
fs = o.rate; n_on = int(round(o.on * fs)); n = n_on + int(round(o.off * fs))
rng = np.random.default_rng(o.seed)
x = rng.standard_normal(n_on)
X = np.fft.rfft(x); X[int(o.audio_bw * n_on / fs):] = 0; m = np.fft.irfft(X, n_on)
m = np.clip(m / (3.0 * m.std()), -1.0, 1.0)                       # peak deviation = o.dev
ph = 2 * np.pi * np.cumsum(o.offset + o.dev * m) / fs
env = np.ones(n_on)
if o.off > 0:                                                      # keyed: 10 ms edges; continuous (--off 0): none, a clean carrier
    r = int(0.01 * fs); w = 0.5 - 0.5 * np.cos(np.pi * np.arange(r) / r); env[:r] = w; env[-r:] = w[::-1]
buf = np.zeros(n, np.complex64); buf[:n_on] = (o.level * env * np.exp(1j * ph)).astype(np.complex64)

tb = gr.top_block("hackrf_tx")
src = blocks.vector_source_c(buf, True)
snk = soapy.sink("driver=hackrf", "fc32", 1, "", "", [""], [""])
snk.set_sample_rate(0, fs)
snk.set_bandwidth(0, 1.75e6)
snk.set_frequency(0, o.freq - o.offset)
snk.set_gain(0, "AMP", 14.0 * o.amp)
snk.set_gain(0, "VGA", o.vga)
tb.connect(src, snk)

print(f"HackRF TX: signal at {o.freq/1e6:.6f} MHz (tuned {(o.freq-o.offset)/1e6:.6f} MHz + {o.offset/1e3:.0f} kHz digital), "
      f"FM +/-{o.dev/1e3:.1f} kHz, {o.on:g} s on / {o.off:g} s off, VGA {o.vga:g} dB, amp {'ON' if o.amp else 'off'}, "
      f"rate {fs/1e6:g} MS/s, {'until Ctrl-C' if o.secs == 0 else f'{o.secs:g} s'}", flush=True)
stop = {"now": False}
signal.signal(signal.SIGINT, lambda *_: stop.update(now=True)); signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
tb.start(); t0 = time.time()
while not stop["now"] and (o.secs == 0 or time.time() - t0 < o.secs):
    time.sleep(0.2)
tb.stop(); tb.wait()
print(f"HackRF TX stopped after {time.time() - t0:.1f} s", flush=True)
