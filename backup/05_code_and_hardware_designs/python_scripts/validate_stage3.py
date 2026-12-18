#!/usr/bin/env python3
"""Rigorous Stage 3 validation.

Three independent things, in order:
  1. What tones are actually IN the stimulus, and where should each land?
  2. What did the SIMULATION produce per channel? (sim has real tuser channel
     indices, so its de-interleave is unambiguous.)
  3. What did the HARDWARE produce per channel? The hardware has no tuser, so
     its de-interleave phase is unknown -- we pick the phase that best matches
     the simulation's per-channel peak pattern. Using the sim as the phase
     reference is legitimate: the phase is a labelling, not a measurement.

PREDICTION (from the rate arithmetic, not fitted):
  a tone at absolute baseband frequency f lands in channel k = round(f/spacing)
  and appears in that channel's stream at ((f - k*spacing + 125) mod 250) - 125 kHz
"""
import sys, numpy as np

M, FS_IN = 16, 2e6
SPACING  = FS_IN / M            # 125 kHz
FS_CH    = 2.0 * FS_IN / M      # 250 kS/s

stim_path = sys.argv[1] if len(sys.argv) > 1 else "/home/avgarde/MyAV/sig_ch6_tb.bin"
sim_path  = sys.argv[2] if len(sys.argv) > 2 else "/home/avgarde/MyAV/chan_results_ch6.bin"
hw_path   = sys.argv[3] if len(sys.argv) > 3 else "/home/avgarde/MyAV/chan_hw_ch6_short.bin"

def iq32(u):
    I = ((u >> np.uint32(16)) & np.uint32(0xFFFF)).astype(np.int32)
    Q = (u & np.uint32(0xFFFF)).astype(np.int32)
    I = np.where(I >= 32768, I - 65536, I)
    Q = np.where(Q >= 32768, Q - 65536, Q)
    return I.astype(np.float64) + 1j*Q.astype(np.float64)

def peaks(x, fs, nfft, nmax=8, min_sep_hz=8000, floor_db=-30.0):
    nfft = min(nfft, 1 << int(np.floor(np.log2(len(x)))))
    x = x[:nfft]
    S = np.fft.fftshift(np.abs(np.fft.fft(x*np.hanning(nfft))))
    f = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0/fs))
    ref = S.max()
    out = []
    for j in np.argsort(-S):
        if 20*np.log10(max(S[j],1e-12)/ref) < floor_db: break
        if all(abs(f[j]-g) > min_sep_hz for g,_ in out):
            out.append((f[j], 20*np.log10(max(S[j],1e-12)/ref)))
        if len(out) >= nmax: break
    return out, nfft, fs/nfft

print("="*78)
print("STAGE 3 VALIDATION -- input, simulation, hardware")
print("="*78)

# ---------------------------------------------------------------- 1. INPUT
print()
print("1. WHAT IS ACTUALLY IN THE STIMULUS")
print("-"*78)
stim = np.fromfile(stim_path, dtype=">u4")
xin  = iq32(stim)
pk, nfft_in, binw_in = peaks(xin, FS_IN, 65536, nmax=8, min_sep_hz=20000)
print("  %s : %d samples, FFT %d, bin %.2f Hz" % (stim_path.split('/')[-1], len(xin), nfft_in, binw_in))
print()
print("  %-14s %-9s   %-8s %-14s %s" % ("abs freq kHz","dB","-> chan","in-chan kHz","x spacing"))
print("  " + "-"*68)
pred = {}
for f, d in pk:
    k = int(round(f/SPACING)) % M
    off = ((f - round(f/SPACING)*SPACING + SPACING/2) % SPACING) - SPACING/2
    # in-channel position on a 250 kHz-wide stream
    offw = ((f - round(f/SPACING)*SPACING + FS_CH/2) % FS_CH) - FS_CH/2
    print("  %+14.4f %-9.2f   ch%-6d %+14.4f %+9.4f" % (f/1e3, d, k, offw/1e3, offw/SPACING))
    pred.setdefault(k, []).append((f, offw, d))

# ---------------------------------------------------------------- 2. SIM
print()
print("2. SIMULATION, de-interleaved by its REAL tuser channel index")
print("-"*78)
w = np.fromfile(sim_path, dtype=">u8")
s_td = (w & np.uint64(0xFFFFFFFF)).astype(np.uint32)
s_ch = ((w >> np.uint64(32)) & np.uint64(0x7FF)).astype(int)
sim_pk = {}
for k in range(M):
    x = iq32(s_td[s_ch == k])
    if len(x) < 512: continue
    p,_,bw = peaks(x[64:], FS_CH, 4096, nmax=1, min_sep_hz=5000, floor_db=-60)
    sim_pk[k] = p[0] if p else (float('nan'), float('nan'))
print("  records %d, channels present %s" % (len(s_td), sorted(set(s_ch.tolist()))))

# ---------------------------------------------------------------- 3. HW
print()
print("3. HARDWARE -- choose the de-interleave phase that matches the sim")
print("-"*78)
hw = np.fromfile(hw_path, dtype=">u4")
def deint(x, ph):
    n = (len(x)-ph)//M
    return x[ph:ph+n*M].reshape(n, M).T

scores = []
for ph in range(M):
    st = deint(hw, ph)
    if st.shape[1] < 512: continue
    err = 0.0; got = {}
    for k in range(M):
        x = iq32(st[k])
        p,_,bw = peaks(x[64:], FS_CH, 2048, nmax=1, min_sep_hz=5000, floor_db=-60)
        got[k] = p[0] if p else (float('nan'), float('nan'))
        if k in sim_pk and np.isfinite(sim_pk[k][0]) and np.isfinite(got[k][0]):
            err += abs(got[k][0] - sim_pk[k][0])
    scores.append((err/M, ph, got))
scores.sort()
mean_err, phase, hw_pk = scores[0]
print("  phase scores (mean |hw peak - sim peak| in Hz, lower is better):")
for e, ph, _ in scores[:5]:
    print("      phase %-3d  %12.1f Hz %s" % (ph, e, "<-- BEST" if ph == phase else ""))
print()
print("  chosen phase : %d" % phase)
print()
print("  %-4s %-16s %-16s %-13s %s" % ("ch","sim peak kHz","hw peak kHz","delta Hz","match"))
print("  " + "-"*70)
agree = 0; total = 0
for k in range(M):
    sf = sim_pk.get(k,(float('nan'),))[0]; hf = hw_pk.get(k,(float('nan'),))[0]
    if np.isfinite(sf) and np.isfinite(hf):
        d = hf - sf; total += 1
        ok = abs(d) < 2*(FS_CH/2048)
        agree += int(ok)
        print("  %-4d %+16.4f %+16.4f %+13.1f %s" % (k, sf/1e3, hf/1e3, d, "OK" if ok else "DIFFER"))
    else:
        print("  %-4d %16s %16s %13s" % (k, "n/a", "n/a", ""))
print()
print("  per-channel peak agreement : %d / %d channels" % (agree, total))
print()
print("4. VERDICT")
print("-"*78)
print("  Hardware and simulation agree on the peak position in %d of %d channels." % (agree, total))
print("  Bin width at the hardware FFT length is %.2f Hz." % (FS_CH/2048))
