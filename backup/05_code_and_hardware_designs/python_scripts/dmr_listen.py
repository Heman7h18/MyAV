#!/usr/bin/env python3
"""
HEADLESS live DMR voice decoder -- no Qt, no GUI, just audio.

Run in sdr_env (GNU Radio 3.10 + real gr-dsd).  rx_channelize must already be
publishing in rfnoc3.

WHY HEADLESS: the GRC flowgraph segfaults inside libQt5Widgets.so.5.12.9
(confirmed 5 times in `journalctl -k`), which killed the process before any
audio reached the sound card.  The DSP chain itself was always fine -- DSD was
printing "VOICE" bursts at 54-92% input level.  Removing the GUI removes the
crash and most of the CPU load.

CHAIN (rates matter -- the FPGA bank is M/2 oversampled, 25 kHz per channel):
  ZMQ 16ch interleaved fc32
    -> deinterleave(16), pick one channel      25 kHz
    -> rational_resampler 48/25                48 kHz   <- DSD requires 48 kHz
    -> low pass 6.25 kHz (one 12.5 kHz DMR channel)
    -> simple squelch
    -> quadrature demod (gain = fs/(2*pi*dev) = 48000/(2*pi*1944) = 3.93)
    -> DSD (DMR/MOTOTRBO, C4FM, mbelib AMBE+2)  8 kHz PCM
    -> rational_resampler 6/1                  48 kHz
    -> volume -> audio sink (ok_to_block=False)

The other 15 deinterleave outputs go to null sinks: `deinterleave` requires
every output connected, and using blocks.selector risks stalling the graph
because it only consumes from the selected input.
"""
import argparse
import signal
import sys
import time

from gnuradio import analog, audio, blocks, filter, gr
from gnuradio.filter import firdes
from gnuradio.fft import window
from gnuradio import zeromq
import dsd

M = 16
CH_RATE = 25000       # 2*fs/M with fs = 200 kS/s
AUDIO_RATE = 48000    # DSD input rate -- fixed by DSD


class DmrListen(gr.top_block):
    def __init__(self, ch, gain, squelch, volume, endpoint):
        gr.top_block.__init__(self, "DMR listen (headless)")

        src = zeromq.sub_source(gr.sizeof_gr_complex, 1, endpoint, 100, False, -1, '')
        deint = blocks.deinterleave(gr.sizeof_gr_complex * 1, 1)
        self.connect(src, deint)

        # every deinterleave output must be consumed
        self.nulls = []
        for k in range(M):
            if k != ch:
                n = blocks.null_sink(gr.sizeof_gr_complex * 1)
                self.nulls.append(n)
                self.connect((deint, k), n)

        rs_iq = filter.rational_resampler_ccf(
            interpolation=48, decimation=25, taps=[], fractional_bw=0.4)
        lpf = filter.fir_filter_ccf(
            1, firdes.low_pass(1.0, AUDIO_RATE, 6250, 2000, window.WIN_HAMMING, 6.76))
        sq = analog.simple_squelch_cc(squelch, 0.05)
        qd = analog.quadrature_demod_cf(gain)
        self.dsd = dsd.dsd_block_ff(dsd.dsd_FRAME_DMR_MOTOTRBO,
                                    dsd.dsd_MOD_C4FM, 3, True, 2)
        rs_au = filter.rational_resampler_fff(
            interpolation=6, decimation=1, taps=[], fractional_bw=0.4)
        vol = blocks.multiply_const_ff(volume)
        snk = audio.sink(AUDIO_RATE, '', False)   # False: never pace the graph
                                                  # from the sound-card clock

        self.connect((deint, ch), rs_iq, lpf, sq, qd, self.dsd, rs_au, vol, snk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ch', type=int, default=4, help='channelizer channel 0-15')
    ap.add_argument('--gain', type=float, default=3.93, help='quad demod gain')
    ap.add_argument('--squelch', type=float, default=-100.0, help='squelch dB')
    ap.add_argument('--volume', type=float, default=3.0)
    ap.add_argument('--zmq', default='tcp://127.0.0.1:5555')
    a = ap.parse_args()

    lo = 446105006.0
    centre = lo + (a.ch if a.ch < 8 else a.ch - M) * 12500.0
    print(f"listening: channelizer ch {a.ch}  ({centre/1e6:.6f} MHz)")
    print(f"  demod gain {a.gain}   squelch {a.squelch} dB   volume {a.volume}")
    print(f"  DSD: DMR/MOTOTRBO, C4FM, verbosity 2  -- 'VOICE' lines mean speech")
    print("  Ctrl+C to stop\n")

    tb = DmrListen(a.ch, a.gain, a.squelch, a.volume, a.zmq)
    tb.start()

    def stop(*_):
        print("\nstopping...")
        tb.stop(); tb.wait(); sys.exit(0)
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    while True:
        time.sleep(1)


if __name__ == '__main__':
    main()
