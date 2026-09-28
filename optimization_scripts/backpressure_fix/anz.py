#!/usr/bin/env python3
"""Clean validator for a chan_results capture.

Reports, for a given capture:
  - out/in record ratio   (must be ~2.0 for the M/2 2x-oversampled core;
                            a collapse to ~1.0 means output frames were dropped)
  - BFP exponents present
  - round-robin integrity  (does the tuser channel index cycle 0..15 cleanly)
  - per-channel peak frequency, in kHz and in units of channel spacing
  - tone-mapping check against the Phase-0 golden predictions

Usage:  anz.py <capture.bin> [in_samples]
Record: 64-bit BE {7'd0, tlast, tuser[23:0], tdata[31:0]},
        tuser[3:0]=channel, tuser[20:16]=BFP exp, tdata[31:16]=I, [15:0]=Q.
"""
import sys
import numpy as np

M = 16
FS_IN = 2e6
SPACING = FS_IN / M          # 125 kHz
FS_CH = 2.0 * FS_IN / M      # 250 kHz per channel

# Phase-0 golden: (channel, predicted in-channel offset kHz) for the strong tones
GOLD = {5: +31.2500, 10: +31.2500, 12: +31.2500, 3: -41.5039, 2: +41.2598}

cap = sys.argv[1] if len(sys.argv) > 1 else "/home/avgarde/MyAV/chan_results_ch6.bin"
in_samples = int(sys.argv[2]) if len(sys.argv) > 2 else 262144

raw = open(cap, "rb").read()
n = len(raw) // 8
w = np.frombuffer(raw[:n * 8], dtype=">u8")
tuser = ((w >> np.uint64(32)) & np.uint64(0xFFFFFF)).astype(np.int64)
tlast = ((w >> np.uint64(56)) & np.uint64(0x1)).astype(int)
ch = (tuser & 0xF).astype(int)
exp = ((tuser >> 16) & 0x1F).astype(int)
tdata = (w & np.uint64(0xFFFFFFFF))
i_raw = np.ascontiguousarray((tdata >> np.uint64(16)) & np.uint64(0xFFFF)).astype("<u2")
q_raw = np.ascontiguousarray(tdata & np.uint64(0xFFFF)).astype("<u2")
I = np.frombuffer(i_raw.tobytes(), dtype="<i2").astype(np.float64)
Q = np.frombuffer(q_raw.tobytes(), dtype="<i2").astype(np.float64)
x = I + 1j * Q

print("=" * 72)
print("CAPTURE:", cap)
print("=" * 72)
print("  records out          : %d" % n)
print("  input samples         : %d" % in_samples)
print("  out/in ratio          : %.4f   (expect ~2.0; ~1.0 => frames dropped)"
      % (n / in_samples))
print("  BFP exponents present : %s" % sorted(set(exp.tolist())))
print("  records / 16          : %.4f   (integer => whole 16-ch frames)" % (n / 16))

# round-robin integrity: does channel index advance 0,1,2,...,15,0,... ?
head = ch[:64]
expect = np.arange(64) % 16
rr_ok = np.array_equal(head, expect)
print("  round-robin 0..15     : %s   first16=%s"
      % ("CLEAN" if rr_ok else "BROKEN", ch[:16].tolist()))
# global check: every record's channel == index%16 (after any lead-in)
# find the offset that best aligns
best_off, best_hits = 0, -1
for off in range(16):
    hits = int((ch[off:off + 16 * 1000] ==
                (np.arange(len(ch[off:off + 16 * 1000])) % 16)).sum())
    if hits > best_hits:
        best_hits, best_off = hits, off
print("  best RR alignment off : %d (%d/%d match)"
      % (best_off, best_hits, min(16000, len(ch) - best_off)))

# de-interleave by tuser channel index, skip settling
SKIP = 64
st = []
for k in range(M):
    idx = np.nonzero(ch == k)[0]
    st.append(x[idx][SKIP:])
L = min(len(v) for v in st)
st = np.array([v[:L] for v in st])
print("  samples/channel       : %d" % L)

nfft = 1 << int(np.floor(np.log2(L)))
nfft = min(nfft, 16384)
win = np.hanning(nfft)
freqs = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0 / FS_CH))
binhz = FS_CH / nfft
print("  per-channel FFT len   : %d  (bin = %.2f Hz)" % (nfft, binhz))
print()
print("  ch  peakfreq(kHz)  x_spacing   peak_dB   2nd_dB   RMS")
print("  " + "-" * 62)
spec = np.zeros((M, nfft))
rms = np.zeros(M)
for k in range(M):
    seg = st[k][:nfft]
    rms[k] = np.sqrt((np.abs(st[k]) ** 2).mean())
    spec[k] = np.fft.fftshift(np.abs(np.fft.fft(seg * win)) / win.sum())
ref = spec.max()
peak = {}
for k in range(M):
    j = int(np.argmax(spec[k]))
    f = freqs[j]
    peak[k] = f
    order = np.argsort(spec[k])[::-1]
    pdb = 20 * np.log10(spec[k][order[0]] / ref + 1e-30)
    # 2nd peak at least 3 bins away
    sdb = -99
    for jj in order[1:]:
        if abs(jj - order[0]) > 3:
            sdb = 20 * np.log10(spec[k][jj] / ref + 1e-30)
            break
    print("  %2d  %+11.4f    %+6.3f   %7.2f  %7.2f  %8.1f"
          % (k, f / 1e3, f / SPACING, pdb, sdb, rms[k]))

print()
print("  TONE-MAPPING CHECK vs Phase-0 golden (bin tol = 2 bins = %.1f Hz):"
      % (2 * binhz))
allok = True
for k, off in GOLD.items():
    err = peak[k] / 1e3 - off
    good = abs(err * 1e3) < 2 * binhz
    allok = allok and good
    print("    ch%-2d  measured %+9.4f  predicted %+9.4f  err %+7.1f Hz  %s"
          % (k, peak[k] / 1e3, off, err * 1e3, "OK" if good else "OFF"))
print()
print("  VERDICT: %s" % ("all golden tones land on prediction -> mapping PROVEN"
                          if allok else "MISMATCH -- investigate"))
