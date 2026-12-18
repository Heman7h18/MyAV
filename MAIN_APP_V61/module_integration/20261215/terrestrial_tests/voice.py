#!/usr/bin/env python3
# seconds of decoded voice in a float32 8 kHz... output: count 20 ms blocks with rms above a floor (the decoder's audio tap rate below)
import sys, numpy as np
a = np.fromfile(sys.argv[1], dtype=np.float32); fs = float(sys.argv[2]) if len(sys.argv) > 2 else 48000.0
blk = int(fs * 0.02); k = len(a) // blk
if k == 0: print("0.0 s voice (0 samples)"); sys.exit()
r = np.sqrt(np.mean(a[:k * blk].reshape(k, blk) ** 2, axis=1))
print("%.1f s voice of %.1f s audio" % (np.sum(r > 1e-3) * 0.02, len(a) / fs))
