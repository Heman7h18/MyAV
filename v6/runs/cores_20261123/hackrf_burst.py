#!/usr/bin/python3
# HackRF One stimulus for the v6 load tests: band-limited complex NOISE (flat, --bw wide, centred at --freq), keyed
# --on / --off seconds with 2 ms raised-cosine edges, so the v6 detector sees channel power far above its floor in every
# channel the noise covers, and (keyed faster than the detector's 350 ms hang) keeps those channels open. Amp OFF unless
# asked, low VGA by default (cabled through a splitter). System python (GR 3.10 + gr-soapy), no conda. Ctrl-C / TERM stops.
# usage: hackrf_burst.py --freq 461.106e6 --bw 18e6 --on 0.25 --off 0.25 [--vga 0] [--level 0.3] [--secs 0]
import argparse, signal, sys, time
import numpy as np
from gnuradio import gr, blocks, soapy
ap = argparse.ArgumentParser()
ap.add_argument("--freq", type=float, required=True, help="centre of the noise band (Hz) = HackRF LO")
ap.add_argument("--bw", type=float, default=18e6, help="noise bandwidth (Hz), <= 0.9 x rate")
ap.add_argument("--rate", type=float, default=20e6, help="HackRF sample rate (2e6..20e6)")
ap.add_argument("--on", type=float, default=0.25); ap.add_argument("--off", type=float, default=0.25)
ap.add_argument("--vga", type=float, default=0.0, help="TX VGA 0..47 dB")
ap.add_argument("--amp", type=int, default=0, choices=[0, 1])
ap.add_argument("--level", type=float, default=0.3, help="digital rms level 0..0.5")
ap.add_argument("--secs", type=float, default=0, help="0 = until Ctrl-C / TERM")
ap.add_argument("--hop", default="", help="comma list of offsets from --freq (Hz): the HackRF retunes to each in turn (2026-11-25:"
                " one 18 MHz noise hopped over a lane's 4 channel positions keeps every channel open, dwell x positions < 350 ms hang)")
ap.add_argument("--dwell", type=float, default=0.06, help="seconds per hop position")
o = ap.parse_args()
hops = [float(v) for v in o.hop.split(",") if v.strip()] if o.hop else []
if hops and not 0.005 <= o.dwell <= 5: sys.exit("bad arguments: dwell 0.005..5 s")
if not (2e6 <= o.rate <= 20e6 and 0 < o.bw <= 0.9 * o.rate and 0 <= o.vga <= 47 and 0 < o.level <= 0.5 and o.on > 0 and o.off >= 0):
    sys.exit("bad arguments: rate 2e6..20e6, bw <= 0.9 rate, vga 0..47, level 0..0.5, on > 0, off >= 0")
fs = o.rate; n_on = int(round(o.on * fs)); n = n_on + int(round(o.off * fs))
rng = np.random.default_rng(1)
x = (rng.standard_normal(n_on) + 1j * rng.standard_normal(n_on)).astype(np.complex64)
X = np.fft.fft(x); f = np.fft.fftfreq(n_on, 1 / fs); X[np.abs(f) > o.bw / 2] = 0; x = np.fft.ifft(X)
x = x / np.sqrt(np.mean(np.abs(x) ** 2)) * o.level
r = int(0.002 * fs); w = 0.5 - 0.5 * np.cos(np.pi * np.arange(r) / r)
if o.off > 0: x[:r] *= w; x[-r:] *= w[::-1]
buf = np.zeros(n, np.complex64); buf[:n_on] = np.clip(x.real, -1, 1) + 1j * np.clip(x.imag, -1, 1)
tb = gr.top_block("hackrf_burst")
src = blocks.vector_source_c(buf, True)
snk = soapy.sink("driver=hackrf", "fc32", 1, "", "", [""], [""])
snk.set_sample_rate(0, fs); snk.set_bandwidth(0, min(28e6, max(1.75e6, o.bw)))
snk.set_frequency(0, o.freq); snk.set_gain(0, "AMP", 14.0 * o.amp); snk.set_gain(0, "VGA", o.vga)
tb.connect(src, snk)
if hops: print(f"HackRF hop: {len(hops)} positions {', '.join(f'{(o.freq + h)/1e6:.3f}' for h in hops)} MHz, {o.dwell*1e3:g} ms each "
              f"(a position revisited every {len(hops) * o.dwell * 1e3:g} ms)", flush=True)
print(f"HackRF TX: noise {o.bw/1e6:g} MHz wide at {o.freq/1e6:.6f} MHz, {o.on:g} s on / {o.off:g} s off, VGA {o.vga:g} dB, "
      f"amp {'ON' if o.amp else 'off'}, level {o.level:g}, {'until stopped' if o.secs == 0 else f'{o.secs:g} s'}", flush=True)
stop = {"now": False}
signal.signal(signal.SIGINT, lambda *_: stop.update(now=True)); signal.signal(signal.SIGTERM, lambda *_: stop.update(now=True))
tb.start(); t0 = time.time()
nh, worst = 0, 0.0
while not stop["now"] and (o.secs == 0 or time.time() - t0 < o.secs):
    if not hops: time.sleep(0.2); continue
    ts = time.time(); snk.set_frequency(0, o.freq + hops[nh % len(hops)]); worst = max(worst, time.time() - ts); nh += 1
    time.sleep(max(0.0, o.dwell - (time.time() - ts)))
if hops: print(f"HackRF hop: {nh} retunes, slowest retune call {worst*1e3:.1f} ms", flush=True)
tb.stop(); tb.wait(); print(f"HackRF TX stopped after {time.time() - t0:.1f} s", flush=True)
