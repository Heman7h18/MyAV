#!/usr/bin/env python3
"""B210 test transmitter for the v6 channelizer (2026-11-18).

System GNU Radio 3.10 + system UHD 4.11 (NO conda):  /usr/bin/python3 v6/tools/b210_tx.py
Cabled: B210 TX/RX (chain A) -> 1:2 power divider -> X310 SBX A RX2 / SBX B RX2. Never radiate.

Modes:
  noise  (default) band-limited Gaussian noise, --bw wide (6 MHz), centred on --freq (1 GHz)
  tone   one CW tone at --freq + --tone-offset
  --comb o1,o2,...  one tone (tone mode) or one --bw noise block (noise mode) at EACH offset from --freq (2026-11-21:
         fill every X310 channel at once, e.g. blocks on the ch3/ch0 and ch1/ch2 boundaries)
The B210 LO is placed --lo-offset (10 MHz) away and the FPGA DUC shifts the signal back, so the B210's own LO leakage
lands 15 MHz from --freq, outside the 6 MHz band.

Level: B210 output is roughly -30 dBm at --gain 50, -40 dBm at 40 (1 GHz, uncalibrated, ~+10 dBm at 89.8). The divider
takes ~3.5 dB more. Keep the X310 SBX input well under -15 dBm: --gain is refused above 70.
"""
import argparse, math, signal, sys, time
from gnuradio import gr, blocks, analog, filter, uhd
from gnuradio.filter import firdes


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--freq", type=float, default=1e9, help="centre frequency, Hz (default 1e9)")
    p.add_argument("--bw", type=float, default=6e6, help="noise bandwidth, Hz (default 6e6)")
    p.add_argument("--rate", type=float, default=8e6, help="B210 sample rate, S/s (default 8e6)")
    p.add_argument("--otw", choices=("sc8", "sc16"), default="sc8",
                   help="USB sample format (default sc8: 8e6 x 2 B = 16 MB/s, safe on USB 2)")
    p.add_argument("--gain", type=float, default=40.0, help="B210 TX gain dB, 0..70 (default 40)")
    p.add_argument("--mode", choices=("noise", "tone"), default="noise")
    p.add_argument("--tone-offset", type=float, default=1e6, help="tone mode: Hz from --freq (default 1e6)")
    p.add_argument("--lo-offset", type=float, default=15e6, help="B210 LO offset from --freq, Hz (default 15e6: LO leakage outside a 24 MS/s X310 band)")
    p.add_argument("--burst", type=float, default=0.0,
                   help="on/off keying period in s (0 = always on): on half, off half; the v6 detector closes a steady signal after ~2 s")
    p.add_argument("--ramp", type=float, default=0.02, help="burst on/off ramp in s (default 0.02; linear, no key clicks)")
    p.add_argument("--comb", default="", help="comma list of offsets in Hz from --freq: a tone / noise block at each (replaces --tone-offset)")
    p.add_argument("--args", default="type=b200", help="UHD device args (default type=b200)")
    a = p.parse_args()
    if not 0 <= a.gain <= 70:
        sys.exit("refused: --gain %.1f outside 0..70 (protects the X310 input)" % a.gain)
    if a.mode == "noise" and not 0 < a.bw < 0.9 * a.rate:
        sys.exit("refused: --bw must be > 0 and < 0.9 x --rate")
    offs = [float(x) for x in a.comb.split(",")] if a.comb else []
    if offs and max(abs(o) for o in offs) + (a.bw / 2 if a.mode == "noise" else 0) > 0.45 * a.rate:
        sys.exit("refused: every --comb offset (+ bw/2 in noise mode) must lie within +-0.45 x --rate")
    interp = int(56e6 // a.rate) // 2 * 2      # largest EVEN interpolation (DUC halfband on: no images at +-rate)
    if interp == 0 and a.rate <= 56e6:
        interp = 1                            # 28..56 MS/s: master clock = rate, no DUC interpolation (no images), no DUC shift
    mcr = interp * a.rate                     # 8 MS/s -> 48 MHz master clock
    if interp == 1:
        if a.lo_offset != 0:
            sys.exit("refused: above 28 MS/s --lo-offset must be 0 (no DUC shift): the B210 LO then leaks at --freq")
    elif interp < 2 or abs(a.lo_offset) + a.rate / 2 > 0.4 * mcr:
        sys.exit("refused: need an even interpolation <= 56 MHz / rate and |--lo-offset| + rate/2 <= 0.4 x master clock")

    tb = gr.top_block("b210_tx")
    sink = uhd.usrp_sink(a.args + ",master_clock_rate=%g" % mcr, uhd.stream_args(cpu_format="fc32", otw_format=a.otw, channels=[0]), "")
    sink.set_samp_rate(a.rate)
    res = sink.set_center_freq(uhd.tune_request(a.freq, a.lo_offset), 0)
    sink.set_gain(a.gain, 0)
    sink.set_antenna("TX/RX", 0)

    if offs:
        add = blocks.add_cc()
        amp = min(0.5, 0.9 / len(offs))       # tones: peak of the sum <= 0.9
        for i, o in enumerate(offs):
            if a.mode == "noise":
                taps = firdes.low_pass(1.0, a.rate, a.bw / 2 * 0.97, a.bw * 0.03)
                tb.connect(analog.noise_source_c(analog.GR_GAUSSIAN, 0.15, i + 1), filter.fft_filter_ccf(1, taps),
                           blocks.rotator_cc(2 * math.pi * o / a.rate), (add, i))
            else:
                tb.connect(analog.sig_source_c(a.rate, analog.GR_COS_WAVE, o, amp, 0), (add, i))
        last = add
        what = "comb of %d %s at %s MHz" % (len(offs), "noise blocks %.3f MHz wide" % (a.bw / 1e6) if a.mode == "noise"
                                             else "tones", ", ".join("%+.3f" % (o / 1e6) for o in offs))
    elif a.mode == "noise":
        src = analog.noise_source_c(analog.GR_GAUSSIAN, 0.15, 0)
        taps = firdes.low_pass(1.0, a.rate, a.bw / 2 * 0.97, a.bw * 0.03)
        lpf = filter.fft_filter_ccf(1, taps)
        tb.connect(src, lpf)
        last = lpf
        what = "noise %.3f MHz wide (%d taps)" % (a.bw / 1e6, len(taps))
    else:
        src = analog.sig_source_c(a.rate, analog.GR_COS_WAVE, a.tone_offset, 0.5, 0)
        last = src
        what = "CW tone at %+.3f MHz" % (a.tone_offset / 1e6)

    if a.burst > 0:
        key = analog.sig_source_f(a.rate, analog.GR_SQR_WAVE, 1.0 / a.burst, 1.0, 0)   # 1 for half the period, else 0
        L = max(1, int(a.ramp * a.rate))           # moving average: square -> trapezoid with --ramp linear edges
        ramp = blocks.moving_average_ff(L, 1.0 / L, 4000)
        mul = blocks.multiply_cc()
        tb.connect(key, ramp, blocks.float_to_complex(), (mul, 1))
        tb.connect(last, (mul, 0))
        last = mul
        what += ", keyed %.2f s on / %.2f s off, %.0f ms ramps" % (a.burst / 2, a.burst / 2, 1e3 * a.ramp)
    tb.connect(last, sink)

    print("B210 TX: %s centred %.6f MHz, rate %.3f MS/s (%s over USB, master clock %.0f MHz), gain %.1f dB (actual %.1f), antenna TX/RX"
          % (what, a.freq / 1e6, sink.get_samp_rate() / 1e6, a.otw, mcr / 1e6, a.gain, sink.get_gain(0)))
    print("  tune: LO %.6f MHz (actual %.6f), DSP %+.6f MHz -> centre %.6f MHz"
          % (res.target_rf_freq / 1e6, res.actual_rf_freq / 1e6, res.actual_dsp_freq / 1e6,
             (res.actual_rf_freq + res.actual_dsp_freq) / 1e6))   # TX: UHD reports the DUC shift with the sign inverted
    print("  Ctrl-C stops. 'U' on the console = B210 underflow (a gap in the signal).", flush=True)

    stop = []
    signal.signal(signal.SIGINT, lambda *_: stop.append(1))
    signal.signal(signal.SIGTERM, lambda *_: stop.append(1))
    tb.start()
    t0 = time.time()
    while not stop:
        time.sleep(0.2)
    tb.stop(); tb.wait()
    print("B210 TX stopped after %.0f s" % (time.time() - t0))


if __name__ == "__main__":
    main()
