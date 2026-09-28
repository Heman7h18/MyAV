#!/usr/bin/env python3
"""
ANALOG FM voice through the FPGA channelizer -- no DSD, no vocoder, no sync.

Switch the walkie to ANALOG FM (PMR446 analog channels) and run this.

  ZMQ :5555 -> deinterleave(16) -> pick channel      25 kHz
    -> resample 48/25                                48 kHz
    -> LPF 5 kHz  (analog PMR446: 12.5 kHz ch, +-2.5 kHz deviation)
    -> optional squelch
    -> quadrature demod   gain = fs/(2*pi*dev) = 48000/(2*pi*2500) = 3.06
    -> FM de-emphasis
    -> audio LPF 3.4 kHz (speech)
    -> volume -> audio sink   (ok_to_block=True is FINE here)

WHY ok_to_block=True IS SAFE FOR ANALOG, UNLIKE DMR:
  Measured on this machine, audio.sink(...,False) delivers RMS 0.00000 -- it
  drops everything -- so the sink MUST block.  A blocking sink paces the graph
  off the sound-card clock, and for DMR that caused ZMQ drops -> holes ->
  DSD lost symbol sync.  Analog FM has NO symbol timing and NO frame sync, so
  an occasional dropped sample is an inaudible click.  One process is enough.
"""
import argparse, signal, sys, time
from gnuradio import analog, blocks, filter, gr
from gnuradio.filter import firdes
from gnuradio.fft import window
from gnuradio import zeromq
from gnuradio import audio

M, CH_RATE, AUD = 16, 25000, 48000


class FmListen(gr.top_block):
    def __init__(self, ch, gain, squelch, volume, tau, ep, dev):
        gr.top_block.__init__(self, "analog FM via FPGA channelizer")
        src = zeromq.sub_source(gr.sizeof_gr_complex, 1, ep, 100, False, -1, '')
        deint = blocks.deinterleave(gr.sizeof_gr_complex * 1, 1)
        self.connect(src, deint)
        self.nulls = []
        for k in range(M):
            if k != ch:
                n = blocks.null_sink(gr.sizeof_gr_complex * 1)
                self.nulls.append(n); self.connect((deint, k), n)

        rs = filter.rational_resampler_ccf(interpolation=48, decimation=25,
                                           taps=[], fractional_bw=0.4)
        chan_lpf = filter.fir_filter_ccf(1, firdes.low_pass(
            1.0, AUD, 5000, 1500, window.WIN_HAMMING, 6.76))
        sq = analog.simple_squelch_cc(squelch, 0.05)
        qd = analog.quadrature_demod_cf(gain)
        deemph = analog.fm_deemph(AUD, tau)
        aud_lpf = filter.fir_filter_fff(1, firdes.low_pass(
            1.0, AUD, 3400, 800, window.WIN_HAMMING, 6.76))
        vol = blocks.multiply_const_ff(volume)
        snk = (blocks.null_sink(gr.sizeof_float) if dev == 'none'
               else audio.sink(AUD, '' if dev == 'default' else dev, True))

        self.connect((deint, ch), rs, chan_lpf, sq, qd, deemph, aud_lpf, vol, snk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ch', type=int, default=0, help='channelizer channel 0-15')
    ap.add_argument('--gain', type=float, default=3.06, help='quad demod gain (NBFM 2.5 kHz dev)')
    ap.add_argument('--squelch', type=float, default=-100.0)
    ap.add_argument('--volume', type=float, default=4.0)
    ap.add_argument('--tau', type=float, default=300e-6, help='de-emphasis time constant')
    ap.add_argument('--device', default='default')
    ap.add_argument('--zmq', default='tcp://127.0.0.1:5555')
    a = ap.parse_args()
    lo = 446105006.0
    centre = lo + (a.ch if a.ch < 8 else a.ch - M) * 12500.0
    print(f"ANALOG FM  ch {a.ch} = {centre/1e6:.6f} MHz")
    print(f"  demod gain {a.gain}  squelch {a.squelch} dB  volume {a.volume}  tau {a.tau*1e6:.0f}us")
    print("  >>> SET THE WALKIE TO ANALOG FM MODE, then key and talk <<<")
    print("  Ctrl+C to stop\n")
    tb = FmListen(a.ch, a.gain, a.squelch, a.volume, a.tau, a.zmq, a.device)
    tb.start()

    def stop(*_):
        tb.stop(); tb.wait(); sys.exit(0)
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    while True:
        time.sleep(1)


if __name__ == '__main__':
    main()
