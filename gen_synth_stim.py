#!/usr/bin/env python3
"""Generate a clean, properly-levelled synthetic stimulus for the channelizer.

WHY: every over-the-air capture so far sits at 3-12% of ADC full scale, so an
isolation measurement made with one is bounded by the capture's own noise floor,
not by the filter. Feeding the block from the host removes the ADC entirely.

FORMAT (identical to phase0_convert_capture.py, so the same tooling reads it):
    big-endian int16 pairs -- I_hi I_lo Q_hi Q_lo
    i.e. tdata[31:16] = I, tdata[15:0] = Q

The tone is placed at an exactly integer number of cycles over the record, so
there is NO truncation leakage to confuse the rejection measurement:
    f = 656.25 kHz, fs = 2 MHz, N = 262144  ->  cycles = 86016.0 exactly
"""
import argparse, numpy as np

M, FS = 16, 2e6
SPACING = FS/M                      # 125 kHz

p = argparse.ArgumentParser()
p.add_argument("--out", default="/home/avgarde/MyAV/sig_synth_ch5.bin")
p.add_argument("--n", type=int, default=262144)
p.add_argument("--chan", type=int, default=5)
p.add_argument("--offset", type=float, default=0.25, help="x channel spacing")
p.add_argument("--amp", type=float, default=16384.0, help="peak, int16 units (16384 = 50%% FS)")
cfg = p.parse_args()

f = cfg.chan*SPACING + cfg.offset*SPACING
cycles = f*cfg.n/FS
n = np.arange(cfg.n)
x = cfg.amp*np.exp(2j*np.pi*f*n/FS)

I = np.clip(np.round(x.real), -32768, 32767).astype(np.int64)
Q = np.clip(np.round(x.imag), -32768, 32767).astype(np.int64)
packed = np.empty((cfg.n, 2), dtype=">i2")
packed[:,0] = I; packed[:,1] = Q
packed.tofile(cfg.out)

print("wrote %s" % cfg.out)
print("  samples        : %d  (%d bytes)" % (cfg.n, cfg.n*4))
print("  tone abs freq  : %+.4f kHz  = ch%d + %.4f x spacing" % (f/1e3, cfg.chan, cfg.offset))
print("  cycles in rec  : %.6f  %s" % (cycles, "EXACTLY INTEGER -> no leakage"
                                       if abs(cycles-round(cycles))<1e-9 else "*** non-integer, will leak ***"))
print("  peak amplitude : %.0f  (%.1f%% of int16 full scale)" % (cfg.amp, 100.0*cfg.amp/32768.0))
print("  expected: ch%d strong; every other channel shows the filter's rejection" % cfg.chan)
