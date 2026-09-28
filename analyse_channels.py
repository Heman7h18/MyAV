#!/usr/bin/env python3
"""De-interleave chan_results.bin into 16 per-channel streams, then measure
and plot each channel's baseband spectrum.

WHY THIS EXISTS
---------------
m_axis_tdata is a time-multiplexed round-robin stream: one sample per channel
per 16-beat frame. There is no per-channel waveform to look at in the
simulator. To see a channel as a signal you must gather its every-16th sample
across many frames, which is what this script does.

RATES (derived, not assumed)
----------------------------
  input sample rate            fs      = 2 MS/s   (capture rate)
  channels                     M       = 16
  channel spacing              fs/M    = 125 kHz
  output records per input smp         = 2        (M/2 oversampling)
  per-channel output rate      2*fs/M  = 250 kS/s
  => each channel is 2x oversampled for its 125 kHz width, so its spectrum
     spans +/-125 kHz and the channel's own passband is the middle +/-62.5 kHz.

  A tone placed at +0.25 x spacing = +31.25 kHz from a channel centre must
  therefore appear at +31.25 kHz in that channel's baseband stream, i.e. at
  +0.125 x the per-channel sample rate. That is the falsifiable prediction
  this script checks.

Usage:
  python3 analyse_channels.py [-f chan_results.bin] [--nfft 16384] [--png out.png]
"""
import argparse
import os
import sys

import numpy as np

M = 16
FS_IN = 2e6                     # capture sample rate
SPACING = FS_IN / M             # 125 kHz
FS_CH = 2.0 * FS_IN / M         # 250 kS/s per channel
'''TONE_CH = (3, 6, 10, 13)
TONE_OFFSET = 0.25 * SPACING    # +31.25 kHz, by design'''


def load(path):
    raw = open(path, "rb").read()
    n = len(raw) // 8
    w = np.frombuffer(raw[:n * 8], dtype=">u8")
    tdata = w & np.uint64(0xFFFFFFFF)
    tuser = ((w >> np.uint64(32)) & np.uint64(0xFFFFFF)).astype(np.int64)
    ch = (tuser & 0x7FF).astype(int)
    exp = ((tuser >> 16) & 0x1F).astype(int)
    i_raw = np.ascontiguousarray((tdata >> np.uint64(16)) & np.uint64(0xFFFF)).astype("<u2")
    q_raw = np.ascontiguousarray(tdata & np.uint64(0xFFFF)).astype("<u2")
    I = np.frombuffer(i_raw.tobytes(), dtype="<i2").astype(np.float64)
    Q = np.frombuffer(q_raw.tobytes(), dtype="<i2").astype(np.float64)
    return ch, exp, I + 1j * Q


def deinterleave(ch, x, skip_frames):
    """Return a (16, L) array: row k is channel k's own sample stream."""
    # The stream is a strict 0..15 round robin (validated separately), so the
    # frame index of record r is r//16 and its channel is r%16. Rather than
    # trust that, gather by the actual tuser channel index.
    out = []
    for k in range(M):
        idx = np.nonzero(ch == k)[0]
        out.append(x[idx][skip_frames:])
    L = min(len(v) for v in out)
    return np.array([v[:L] for v in out])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("-f", "--file", default="/home/avgarde/MyAV/chan_results_2.bin")
    p.add_argument("--nfft", type=int, default=16384,
                   help="FFT length per channel (power of 2)")
    p.add_argument("--skip-frames", type=int, default=64,
                   help="frames to discard for PFB/FFT settling")
    p.add_argument("--png", default="/home/avgarde/MyAV/channel_spectra_2.png")
    cfg = p.parse_args()

    if not os.path.exists(cfg.file):
        sys.exit("no such file: %s" % cfg.file)

    ch, exp, x = load(cfg.file)
    n = len(ch)
    print("=" * 78)
    print("DE-INTERLEAVE  %s" % cfg.file)
    print("=" * 78)
    print("  records                 : %d" % n)
    print("  frames (records/16)     : %d" % (n // M))
    print("  BFP exponents present   : %s" % sorted(set(exp.tolist())))
    odd = int((exp != 0).sum())
    """if odd:
      "  print("  NOTE: %d records (%.4f%%) have a non-zero BFP exponent."
       "       % (odd, 100.0 * odd / n))
       " print("        They are NOT rescaled here -- the exponent convention is")
      "  print("        unverified against the golden model. Their energy share is")
       " print("        negligible, so the spectra below are unaffected.")
     """

    st = deinterleave(ch, x, cfg.skip_frames)
    L = st.shape[1]
    print("  samples per channel     : %d  (after discarding %d settling frames)"
          % (L, cfg.skip_frames))

    nfft = min(cfg.nfft, 1 << int(np.floor(np.log2(L))))
    print("  FFT length per channel  : %d" % nfft)
    print()
    print("  per-channel sample rate : %.1f kS/s   (= 2*fs/M, M/2 oversampled)"
          % (FS_CH / 1e3))
    print("  channel spacing         : %.1f kHz" % (SPACING / 1e3))
    print("  predicted tone offset   : %+.2f kHz  (= +0.25 x spacing)"
          % (TONE_OFFSET / 1e3))
    print()

    # ---------------- per-channel measurement ----------------
    win = np.hanning(nfft)
    wgain = win.sum()
    freqs = np.fft.fftshift(np.fft.fftfreq(nfft, d=1.0 / FS_CH))
    spec = np.zeros((M, nfft))
    rms = np.zeros(M)
    for k in range(M):
        seg = st[k][:nfft]
        rms[k] = np.sqrt((np.abs(st[k]) ** 2).mean())
        spec[k] = np.fft.fftshift(np.abs(np.fft.fft(seg * win)) / wgain)

    ref = spec.max()
    rms_ref = rms.max()

    active_channels = [k for k in range(M) if 20 * np.log10(rms[k] / rms_ref) > -5.0]

    print("=" * 78)
    print("PER-CHANNEL RESULTS")
    print("=" * 78)
    print("  %-4s %-11s %-9s %-14s %-11s %-9s %s"
          % ("ch", "RMS", "dB rel", "peak freq kHz", "peak dB", "offset", ""))
    print("  " + "-" * 76)
    results = []
    for k in range(M):
        j = int(np.argmax(spec[k]))
        f_pk = freqs[j]
        pk_db = 20 * np.log10(spec[k][j] / ref)
        results.append((k, rms[k], f_pk, pk_db))
       # tag = "<-- ACTIVE" if k in active_channels else ""
	tag = "<-- ACTIVE" if k in active_channels else ""

        print("  %-4d %-11.2f %-9.2f %+14.4f %-11.2f %-9s %s"
              % (k, rms[k], 20 * np.log10(rms[k] / rms_ref), f_pk / 1e3, pk_db,
                 "%+.4f" % (f_pk / SPACING), tag))

    print()
    print("=" * 78)
    print("CLAIM CHECK -- do the tones sit at the designed in-channel offset?")
    print("=" * 78)
    print("  predicted: %+.4f kHz  (%+.3f x spacing) in EVERY tone channel"
          % (TONE_OFFSET / 1e3, 0.25))
    print()
    ok = True
    for k in TONE_CH:
        f_pk = results[k][2]
        err = f_pk - TONE_OFFSET
        good = abs(err) < FS_CH / nfft * 2      # within 2 FFT bins
        ok = ok and good
        print("    ch%-3d measured %+10.4f kHz   error %+8.4f kHz (%.2f bins)   %s"
              % (k, f_pk / 1e3, err / 1e3, err / (FS_CH / nfft),
                 "OK" if good else "OFF"))
    print()
    print("  VERDICT: %s" % ("all four tones at the designed offset -- "
                             "frequency mapping PROVEN" if ok else "MISMATCH"))

    print()
    print("=" * 78)
    print("TONE-CHANNEL FLATNESS")
    print("=" * 78)
    #tdb = {k: 20 * np.log10(rms[k] / rms_ref) for k in TONE_CH}
    tdb = {k: 20 * np.log10(rms[k] / rms_ref) for k in active_channels}

    for k, d in tdb.items():
        print("    ch%-3d %+7.2f dB" % (k, d))
    print("  spread: %.2f dB" % (max(tdb.values()) - min(tdb.values())))

    # ---------------- plot ----------------
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("\n(matplotlib unavailable -- numbers above are the result)")
        return

    fig, axes = plt.subplots(4, 4, figsize=(17, 11), sharex=True, sharey=True)
    for k in range(M):
        ax = axes[k // 4][k % 4]
        db = 20 * np.log10(spec[k] / ref + 1e-30)
        #tone = k in TONE_CH
        tone = k in active_channels

        ax.plot(freqs / 1e3, db, lw=0.6,
                color="#1f77b4" if tone else "#999999")
       # ax.axvline(TONE_OFFSET / 1e3, color="#d62728", ls="--", lw=0.8)
       if tone:
        ax.axvline(results[k][2] / 1e3, color="#d62728", ls="--", lw=0.8)

        ax.axvspan(-SPACING / 2e3, SPACING / 2e3, color="#2ca02c", alpha=0.07)
       # ax.set_title("ch %d%s   %.1f dB" % (k, "  (TONE)" if tone else "",
       ax.set_title("ch %d%s   %.1f dB" % (k, "  (ACTIVE)" if tone else "",

                                            20 * np.log10(rms[k] / rms_ref)),
                     fontsize=10, fontweight="bold" if tone else "normal")
        ax.set_ylim(-90, 5)
        ax.grid(alpha=0.25, lw=0.4)
    for ax in axes[3]:
        ax.set_xlabel("baseband frequency (kHz)")
    for row in axes:
        row[0].set_ylabel("dB rel. strongest")
    fig.suptitle("1:16 PFB channelizer -- per-channel baseband spectra\n"
                 "%d samples/channel at %.0f kS/s   |   red dashed = designed "
                 "tone offset %+.2f kHz   |   green band = 125 kHz channel width"
                 % (nfft, FS_CH / 1e3, TONE_OFFSET / 1e3), fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(cfg.png, dpi=110)
    print("\nwrote %s" % cfg.png)
    

if __name__ == "__main__":
    main()
