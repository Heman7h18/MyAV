#!/usr/bin/env python3
"""MINIMAL, hand-checkable version: pull ONE channel out and find its tone.

No cleverness, no hidden steps. Every line is explained. Run it, change the
channel number, and see for yourself that the answer tracks reality.

    python3 demo_one_channel.py 3      # a tone channel
    python3 demo_one_channel.py 8      # an "empty" channel
"""
import sys
import numpy as np

CH = int(sys.argv[1]) if len(sys.argv) > 1 else 3
FILE = sys.argv[2] if len(sys.argv) > 2 else "chan_results_3ms_snapshot.bin"

# ---------------------------------------------------------------- STEP 1
# Read the file as 64-bit BIG-endian words. One word = one output record.
# The testbench wrote store_vec = {7'd0, tlast, tuser[23:0], tdata[31:0]}
w = np.fromfile(FILE, dtype=">u8")
print("STEP 1  read %d records" % len(w))

# ---------------------------------------------------------------- STEP 2
# Split each 64-bit word into its fields, exactly as the RTL packed them.
tdata = w & np.uint64(0xFFFFFFFF)                       # bits [31:0]
tuser = (w >> np.uint64(32)) & np.uint64(0xFFFFFF)      # bits [55:32]
chan = (tuser & np.uint64(0x7FF)).astype(int)           # tuser[10:0]
print("STEP 2  first 16 channel indices: %s" % chan[:16].tolist())

# ---------------------------------------------------------------- STEP 3
# tdata holds I in the top 16 bits and Q in the bottom 16, both signed.
i_u = ((tdata >> np.uint64(16)) & np.uint64(0xFFFF)).astype(np.int64)
q_u = (tdata & np.uint64(0xFFFF)).astype(np.int64)
I = np.where(i_u >= 32768, i_u - 65536, i_u)            # two's complement
Q = np.where(q_u >= 32768, q_u - 65536, q_u)
print("STEP 3  record 0: I=%d Q=%d   record 3: I=%d Q=%d"
      % (I[0], Q[0], I[3], Q[3]))

# ---------------------------------------------------------------- STEP 4
# THE DE-INTERLEAVE. Keep only the records whose channel index == CH.
# Because the stream is a strict 0..15 round robin, this is every 16th record.
keep = np.nonzero(chan == CH)[0]
x = I[keep] + 1j * Q[keep]
print("STEP 4  channel %d has %d samples" % (CH, len(x)))
print("        their record indices start: %s  (spacing %d)"
      % (keep[:5].tolist(), keep[1] - keep[0]))

# ---------------------------------------------------------------- STEP 5
# Drop the settling transient, take a power-of-two block for the FFT.
x = x[64:]
N = 16384
x = x[:N]
print("STEP 5  using %d samples after discarding 64 settling frames" % N)

# ---------------------------------------------------------------- STEP 6
# The sample rate of THIS stream. Derived, not assumed:
#   input rate 2 MS/s, 2 output records per input sample (M/2 oversampling),
#   shared round-robin between 16 channels
#   ->  2 * 2e6 / 16 = 250 kS/s
FS_CH = 2 * 2e6 / 16
print("STEP 6  per-channel sample rate = 2*2MS/s/16 = %.0f kS/s" % (FS_CH / 1e3))

# ---------------------------------------------------------------- STEP 7
# FFT it. Hanning window to stop the block edges smearing the peak.
X = np.fft.fftshift(np.abs(np.fft.fft(x * np.hanning(N))))
f = np.fft.fftshift(np.fft.fftfreq(N, d=1.0 / FS_CH))
print("STEP 7  FFT bin width = %.0f Hz / %.4f kHz" % (FS_CH / N, FS_CH / N / 1e3))

# ---------------------------------------------------------------- STEP 8
# Where is the peak?
j = int(np.argmax(X))
print()
print("RESULT  channel %d peak is at %+.4f kHz" % (CH, f[j] / 1e3))
print("        expected for a tone channel: +31.2500 kHz")
print("        (= +0.25 x the 125 kHz channel spacing, as transmitted)")
print()
print("        top 5 peaks, for context:")
for k in np.argsort(-X)[:40]:
    if all(abs(f[k] - f[m]) > 2000 for m in [j] if m != k) or k == j:
        pass
seen = []
for k in np.argsort(-X):
    if all(abs(f[k] - s) > 5000 for s in seen):
        seen.append(f[k])
        print("          %+10.4f kHz   %7.2f dB"
              % (f[k] / 1e3, 20 * np.log10(X[k] / X[j])))
    if len(seen) == 5:
        break
