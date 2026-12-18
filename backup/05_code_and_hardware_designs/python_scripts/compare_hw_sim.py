#!/usr/bin/env python3
"""Compare hardware channelizer output against the Phase 0 simulation.

SIM  file: 8-byte BIG-endian records {7'd0, tlast, tuser[23:0], tdata[31:0]}
HW   file: 4-byte BIG-endian records = tdata[31:0] only
           (m_axis_tuser is unconnected at noc_block_channelizer.v:342, so the
            hardware carries no channel index and no BFP exponent)

Rates are a property of the sample SEQUENCE, not wall-clock time. The stimulus
was captured at 2 MS/s, so the per-channel output rate is still 2*2e6/16 =
250 kS/s even though the host fed the block at its own pace.
"""
import sys, numpy as np

M       = 16
FS_IN   = 2e6
SPACING = FS_IN / M          # 125 kHz
FS_CH   = 2.0 * FS_IN / M    # 250 kS/s

sim_path = sys.argv[1] if len(sys.argv) > 1 else "/home/avgarde/MyAV/chan_results_ch6.bin"
hw_path  = sys.argv[2] if len(sys.argv) > 2 else "/home/avgarde/MyAV/chan_hw_ch6_short.bin"

# ---------------------------------------------------------------- load
w = np.fromfile(sim_path, dtype=">u8")
sim_tdata = (w & np.uint64(0xFFFFFFFF)).astype(np.uint32)
sim_tuser = ((w >> np.uint64(32)) & np.uint64(0xFFFFFF)).astype(np.uint32)
sim_chan  = (sim_tuser & 0x7FF).astype(int)
sim_exp   = ((sim_tuser >> 16) & 0x1F).astype(int)

hw_tdata = np.fromfile(hw_path, dtype=">u4")

print("="*74)
print("HARDWARE vs SIMULATION")
print("="*74)
print("  sim : %-52s %8d records" % (sim_path.split('/')[-1], len(sim_tdata)))
print("  hw  : %-52s %8d records" % (hw_path.split('/')[-1],  len(hw_tdata)))
print("  sim channel indices, first 16 : %s" % sim_chan[:16].tolist())
print("  sim BFP exponents present     : %s" % sorted(set(sim_exp.tolist())))
print()

# ------------------------------------------------- 1. bit-exact substring search
print("-"*74)
print("1. BIT-EXACT SEARCH  (is the hardware stream a substring of the sim?)")
print("-"*74)
NEEDLE = 64
found_at = None
if len(hw_tdata) > 4000:
    start = 2000
    needle = hw_tdata[start:start+NEEDLE].tobytes()
    hay    = sim_tdata.tobytes()
    idx = hay.find(needle)
    if idx >= 0 and idx % 4 == 0:
        found_at = idx // 4
        print("  needle = hw[%d:%d] (%d records)" % (start, start+NEEDLE, NEEDLE))
        print("  FOUND in sim at record %d  -> offset = sim %d corresponds to hw %d"
              % (found_at, found_at, start))
        d = found_at - start
        n = min(len(hw_tdata), len(sim_tdata) - d) if d >= 0 else min(len(hw_tdata) + d, len(sim_tdata))
        if d >= 0:
            a, b = hw_tdata[:n], sim_tdata[d:d+n]
        else:
            a, b = hw_tdata[-d:-d+n], sim_tdata[:n]
        eq = int((a == b).sum())
        print("  overlap compared : %d records" % n)
        print("  identical        : %d  (%.4f%%)" % (eq, 100.0*eq/max(n,1)))
        print("  VERDICT: %s" % ("BIT-EXACT over the whole overlap"
                                 if eq == n else "matches at the anchor but diverges"))
        if eq != n:
            bad = np.nonzero(a != b)[0]
            print("  first divergence at overlap index %d (hw record %d)"
                  % (bad[0], bad[0] + (0 if d>=0 else -d)))
    else:
        print("  needle = hw[%d:%d] NOT found in the sim stream." % (start, start+NEEDLE))
        print("  => not bit-identical. Falling back to spectral comparison.")
else:
    print("  hardware capture too short for a meaningful search")
print()

# ------------------------------------------------- 2. hardware channel structure
print("-"*74)
print("2. HARDWARE PER-CHANNEL SPECTRA  (de-interleaved by position)")
print("-"*74)

def deint(x, phase):
    n = (len(x) - phase) // M
    return x[phase:phase+n*M].reshape(n, M).T          # (16, n)

def iq(u):
    I = ((u >> np.uint32(16)) & np.uint32(0xFFFF)).astype(np.int32)
    Q = (u & np.uint32(0xFFFF)).astype(np.int32)
    I = np.where(I >= 32768, I - 65536, I)
    Q = np.where(Q >= 32768, Q - 65536, Q)
    return I.astype(np.float64) + 1j*Q.astype(np.float64)

# choose the rotation so that de-interleaving is aligned; try all 16 and pick
# the one whose per-channel RMS spread is largest (a real channelisation shows
# strong contrast between active and empty channels)
best = None
for ph in range(M):
    st = deint(hw_tdata, ph)
    if st.shape[1] < 256: continue
    r = np.array([np.sqrt((np.abs(iq(st[k]))**2).mean()) for k in range(M)])
    spread = r.max() / max(r.min(), 1e-9)
    if best is None or spread > best[0]:
        best = (spread, ph, st, r)
spread, phase, st, rms = best
print("  best de-interleave phase : %d   (RMS max/min contrast %.1fx)" % (phase, spread))
L = st.shape[1]
SKIP = min(64, L//4)
nfft = 1 << int(np.floor(np.log2(L - SKIP)))
nfft = min(nfft, 4096)
print("  samples per channel      : %d  (using %d for the FFT, skipping %d)" % (L, nfft, SKIP))
print("  per-channel rate         : %.1f kS/s   bin = %.2f Hz" % (FS_CH/1e3, FS_CH/nfft))
print()

win = np.hanning(nfft); wg = win.sum()
freqs = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0/FS_CH))
spec = np.zeros((M, nfft)); pk = np.zeros(M); pkf = np.zeros(M)
for k in range(M):
    x = iq(st[k])[SKIP:SKIP+nfft]
    if len(x) < nfft: x = np.pad(x, (0, nfft-len(x)))
    S = np.fft.fftshift(np.abs(np.fft.fft(x*win))/wg)
    spec[k] = S
    j = int(np.argmax(S)); pk[k] = S[j]; pkf[k] = freqs[j]
ref = pk.max(); rms_ref = rms.max()
active = [k for k in range(M) if 20*np.log10(max(rms[k],1e-9)/rms_ref) > -6.0]

print("  %-4s %-12s %-9s %-15s %-9s %s" % ("ch","RMS","dB rel","peak kHz","peak dB","x spacing"))
print("  " + "-"*70)
for k in range(M):
    print("  %-4d %-12.1f %-9.2f %+15.4f %-9.2f %+9.4f %s"
          % (k, rms[k], 20*np.log10(max(rms[k],1e-9)/rms_ref), pkf[k]/1e3,
             20*np.log10(max(pk[k],1e-12)/ref), pkf[k]/SPACING,
             "<-- ACTIVE" if k in active else ""))
print()
print("  active channels (within 6 dB of the strongest): %s" % active)
print()
print("-"*74)
print("3. CLAIM CHECK -- tone at +0.25 x spacing = +31.2500 kHz?")
print("-"*74)
binw = FS_CH/nfft
for k in active:
    err = pkf[k] - 0.25*SPACING
    print("    ch%-3d measured %+10.4f kHz   error %+8.4f kHz (%.2f bins)  %s"
          % (k, pkf[k]/1e3, err/1e3, err/binw, "OK" if abs(err) < 2*binw else "OFF"))
