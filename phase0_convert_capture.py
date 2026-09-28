#!/usr/bin/env python3
"""
Convert a UHD sc16 capture into the format the channelizer testbench reads,
and verify it landed where you intended before spending simulation time.

The testbench stimulus format was reverse-engineered from the known-good
reference file sig_tones_2048.bin and is:

    BIG-endian 32-bit words, one per sample
        bits [31:16] = I, signed int16
        bits [15:0]  = Q, signed int16
    peak amplitude scaled to +/-16384 (2^14) -- half of int16 full scale,
    i.e. 6 dB of headroom left for the PFB's internal fixed-point growth.

UHD writes the opposite byte order (little-endian interleaved int16), so the
conversion is, at heart, a byte swap plus a rescale.

Usage:
    ./phase0_convert_capture.py cap_equal.sc16 -o sig_real_16ch.bin

Then point the testbench's stimulus path at the output file.
"""

import argparse
import os
import sys

import numpy as np

M_CHAN = 16
TARGET_PEAK = 16384  # 2^14, matches sig_tones_2048.bin


def load_capture(path, fmt):
    """Load a capture as float I/Q arrays.

    sc16 : raw interleaved signed int16, little-endian (what
           phase0_txrx_capture.py and `uhd_rx_samples_to_file --type short`
           produce). Counts are already in int16 units.
    fc32 : raw interleaved float32 (what a GNU Radio File Sink set to
           'complex' produces). Nominally +/-1.0 full scale, so it is scaled
           up to int16 units here to keep the rest of the pipeline identical.
    """
    if fmt == "sc16":
        raw = np.fromfile(path, dtype="<i2")
        if raw.size % 2:
            raw = raw[:-1]
        iq = raw.reshape(-1, 2)
        return iq[:, 0].astype(np.float64), iq[:, 1].astype(np.float64)

    if fmt == "fc32":
        raw = np.fromfile(path, dtype="<f4")
        if raw.size % 2:
            raw = raw[:-1]
        iq = raw.reshape(-1, 2).astype(np.float64) * 32768.0
        return iq[:, 0], iq[:, 1]

    sys.exit("unknown --format %r" % fmt)


def spectral_report(x, samp_rate, offset_frac, floor_db=-60.0):
    """FFT the capture, find the significant tones, and say which
    channel of a 16-channel split each one falls into."""
    n = min(1 << 16, 1 << int(np.floor(np.log2(x.size))))
    if n < 1024:
        print("  (too few samples for a spectral report)")
        return []
    w = np.hanning(n)
    X = np.fft.fftshift(np.abs(np.fft.fft(x[:n] * w)))
    X = X / max(X.max(), 1e-30)
    f = np.fft.fftshift(np.fft.fftfreq(n, d=1.0 / samp_rate))
    db = 20.0 * np.log10(X + 1e-30)

    spacing = samp_rate / float(M_CHAN)

    # local maxima above the floor
    peaks = []
    for i in range(2, n - 2):
        if db[i] < floor_db:
            continue
        if db[i] >= db[i - 1] and db[i] >= db[i + 1] and db[i] > db[i - 2] and db[i] > db[i + 2]:
            peaks.append(i)
    # keep the strongest few, and merge ones sitting in the same bin cluster
    peaks.sort(key=lambda i: -db[i])
    kept = []
    for i in peaks:
        if all(abs(f[i] - f[j]) > spacing * 0.05 for j in kept):
            kept.append(i)
        if len(kept) >= 12:
            break
    kept.sort(key=lambda i: f[i])

    print("  %-10s %-16s %-8s %-10s %s"
          % ("level dB", "freq (kHz)", "channel", "offset", "in-channel pos"))
    print("  " + "-" * 66)
    found = []
    for i in kept:
        freq = f[i]
        # nearest channel: channel centres are at k*spacing, k = -8..7
        kk = int(np.round(freq / spacing))
        ch = kk % M_CHAN
        resid = freq - kk * spacing
        print("  %-10.1f %+16.4f %-8d %+10.4f %+.3f x spacing"
              % (db[i], freq / 1e3, ch, resid / 1e3, resid / spacing))
        found.append((ch, freq, db[i], resid / spacing))
    print()
    return found


def main():
    p = argparse.ArgumentParser(
        description="Convert a UHD sc16 capture to channelizer testbench format",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("infile", help="input capture (raw interleaved int16, little-endian)")
    p.add_argument("-o", "--out", default=None,
                   help="output stimulus file (default: <infile stem>_tb.bin)")
    p.add_argument("--format", choices=("sc16", "fc32"), default="sc16",
                   help="input format: sc16 = interleaved int16 (the .py "
                        "capture script, uhd_rx_samples_to_file --type short); "
                        "fc32 = interleaved float32 (GRC File Sink 'complex')")
    p.add_argument("--samp-rate", type=float, default=2e6,
                   help="sample rate the capture was taken at, Hz")
    p.add_argument("--offset-frac", type=float, default=0.25,
                   help="tone offset used at capture time, for the report")
    p.add_argument("--expect-channels", type=int, nargs="*", default=[3, 6, 10, 13],
                   help="channels tones were meant to land in")
    p.add_argument("--peak", type=int, default=TARGET_PEAK,
                   help="rescale so the peak magnitude equals this")
    p.add_argument("--no-rescale", action="store_true",
                   help="keep original amplitudes (do not rescale to --peak)")
    p.add_argument("--nsamps", type=int, default=0,
                   help="truncate to this many samples (0 = keep all)")
    cfg = p.parse_args()

    if not os.path.exists(cfg.infile):
        sys.exit("no such file: %s" % cfg.infile)

    out = cfg.out or (os.path.splitext(cfg.infile)[0] + "_tb.bin")
    if os.path.exists(out):
        sys.exit("refusing to overwrite existing file: %s" % out)

    I, Q = load_capture(cfg.infile, cfg.format)
    if cfg.nsamps and cfg.nsamps < I.size:
        I, Q = I[:cfg.nsamps], Q[:cfg.nsamps]
    x = I + 1j * Q

    print("=" * 72)
    print("input: %s" % cfg.infile)
    print("=" * 72)
    print("  samples      : %d  (%.4f s at %.3f MS/s)"
          % (x.size, x.size / cfg.samp_rate, cfg.samp_rate / 1e6))
    print("  peak |IQ|    : %.0f  (%.1f%% of int16 full scale)"
          % (np.abs(x).max(), 100.0 * np.abs(x).max() / 32768.0))
    print("  rms  |IQ|    : %.1f" % np.sqrt((np.abs(x) ** 2).mean()))
    print("  I mean       : %+.1f   Q mean: %+.1f  (large values => DC offset)"
          % (I.mean(), Q.mean()))
    clipped = int(np.sum((np.abs(I) >= 32767) | (np.abs(Q) >= 32767)))
    print("  clipped      : %d samples" % clipped)
    if clipped:
        print("  *** input clipped -- recapture at lower gain; do not trust "
              "results from clipped data ***")
    print()

    print("spectral content, mapped onto a %d-channel split "
          "(spacing %.3f kHz):" % (M_CHAN, cfg.samp_rate / M_CHAN / 1e3))
    found = spectral_report(x, cfg.samp_rate, cfg.offset_frac)

    if cfg.expect_channels:
        got = sorted({ch for (ch, _f, _d, _r) in found})
        want = sorted(set(cfg.expect_channels))
        print("  expected channels: %s" % want)
        print("  channels with content: %s" % got)
        missing = [k for k in want if k not in got]
        extra = [k for k in got if k not in want]
        if missing:
            print("  *** MISSING from %s -- tone absent, too weak, or "
                  "mis-tuned ***" % missing)
        if extra:
            print("  note: unexpected content in %s (ambient traffic, LO "
                  "leakage at ch0, or an image)" % extra)
        if not missing and not extra:
            print("  all expected tones present, nothing unexpected. Good.")
        print()

    # ---------------- rescale and write ----------------
    if cfg.no_rescale:
        Is, Qs = I, Q
        print("writing without rescaling")
    else:
        peak = max(np.abs(x).max(), 1e-9)
        g = cfg.peak / peak
        Is, Qs = I * g, Q * g
        print("rescaling by %.5f so peak = %d (matches sig_tones_2048.bin "
              "headroom)" % (g, cfg.peak))

    Ii = np.clip(np.round(Is), -32768, 32767).astype(np.int64)
    Qi = np.clip(np.round(Qs), -32768, 32767).astype(np.int64)

    # BIG-endian int16 pairs: bytes come out I_hi, I_lo, Q_hi, Q_lo, which is
    # exactly a big-endian 32-bit word with I in [31:16] and Q in [15:0].
    packed = np.empty((Ii.size, 2), dtype=">i2")
    packed[:, 0] = Ii
    packed[:, 1] = Qi
    packed.tofile(out)

    print("wrote %s: %d bytes (%d samples)"
          % (out, os.path.getsize(out), os.path.getsize(out) // 4))
    print()

    # ---------------- verify the round trip ----------------
    print("verification -- reading the file back the way the testbench does:")
    w = np.fromfile(out, dtype=">u4")
    Iv = (w >> 16).astype(np.int32)
    Iv = np.where(Iv >= 32768, Iv - 65536, Iv)
    Qv = (w & 0xFFFF).astype(np.int32)
    Qv = np.where(Qv >= 32768, Qv - 65536, Qv)
    ok = np.array_equal(Iv, Ii.astype(np.int32)) and np.array_equal(Qv, Qi.astype(np.int32))
    print("  big-endian decode matches what was written : %s" % ("YES" if ok else "NO"))
    print("  first 6 samples (I, Q): %s"
          % list(zip(Iv[:6].tolist(), Qv[:6].tolist())))
    print("  peak |IQ| in output: %.0f" % np.abs(Iv + 1j * Qv).max())
    if not ok:
        sys.exit("*** round-trip check FAILED -- do not use this file ***")

    # sanity: the same little-endian misread that bit parse_chan_results.py
    wle = np.fromfile(out, dtype="<u4")
    Il = (wle >> 16).astype(np.int32)
    Il = np.where(Il >= 32768, Il - 65536, Il)
    print("  (for contrast, a little-endian misread gives peak %.0f -- "
          "nonsense, as expected)" % np.abs(Il).max())
    print()
    print("Next: point the testbench stimulus path at %s, set FFT_SIZE = 16, "
          "leave the channel mask as-is (bits 0-15 are already set), run "
          "xsim, then compare chan_results.bin against the Python model."
          % os.path.abspath(out))


if __name__ == "__main__":
    main()
