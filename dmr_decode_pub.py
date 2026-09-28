#!/usr/bin/env python3
"""
STEP 1a -- DECODER process.  Radio-paced, never blocks on the sound card.

  ZMQ :5555 (16ch fc32 from rx_channelize)
    -> deinterleave(16), pick one channel        25 kHz
    -> rational_resampler 48/25                  48 kHz   (DSD requires 48 kHz)
    -> low pass 6.25 kHz  (one 12.5 kHz DMR ch)
    -> simple squelch
    -> quadrature demod  gain = fs/(2*pi*dev) = 48000/(2*pi*1944) = 3.93
    -> DSD  (DMR/MOTOTRBO, C4FM, mbelib AMBE+2)   8 kHz PCM
    -> rational_resampler 6/1                    48 kHz
    -> volume
    -> ZMQ PUB :5556                             48 kHz float, shallow HWM

WHY THE AUDIO SINK IS NOT IN THIS PROCESS
  Measured on this machine, against PulseAudio's own sink monitor:
      audio.sink(48000,'',False)  -> RMS 0.00000   SILENT (drops everything)
      audio.sink(48000,'',True)   -> RMS 0.33004   audible
  So the sink MUST block.  But a blocking sink paces the entire flowgraph from
  the sound-card clock, which drifts against the USRP clock; ZMQ then drops
  messages and every drop is a HOLE that breaks DSD's symbol sync.
  Putting the sink in a separate process breaks that coupling: ZMQ PUB drops
  instead of backpressuring, so this process always runs at radio rate.

There is no GUI here -- the Qt sinks segfaulted in libQt5Widgets.so.5.12.9
(confirmed 5x in journalctl -k) and that killed the process outright.
"""
import argparse, signal, sys, time

from gnuradio import analog, blocks, filter, gr
from gnuradio.filter import firdes
from gnuradio.fft import window
from gnuradio import zeromq
import dsd

M, CH_RATE, AUDIO_RATE = 16, 25000, 48000


class Decoder(gr.top_block):
    def __init__(self, ch, gain, squelch, volume, ep_in, ep_out):
        gr.top_block.__init__(self, "dmr decoder -> zmq audio")
        src = zeromq.sub_source(gr.sizeof_gr_complex, 1, ep_in, 100, False, -1, '')
        deint = blocks.deinterleave(gr.sizeof_gr_complex * 1, 1)
        self.connect(src, deint)

        # deinterleave requires EVERY output connected, and blocks.selector only
        # consumes from its selected input (can stall the graph) -- so null the rest
        self.nulls = []
        for k in range(M):
            if k != ch:
                n = blocks.null_sink(gr.sizeof_gr_complex * 1)
                self.nulls.append(n)
                self.connect((deint, k), n)

        rs_iq = filter.rational_resampler_ccf(interpolation=48, decimation=25,
                                              taps=[], fractional_bw=0.4)
        lpf = filter.fir_filter_ccf(1, firdes.low_pass(
            1.0, AUDIO_RATE, 6250, 2000, window.WIN_HAMMING, 6.76))
        sq = analog.simple_squelch_cc(squelch, 0.05)
        qd = analog.quadrature_demod_cf(gain)
        self.dsdb = dsd.dsd_block_ff(dsd.dsd_FRAME_DMR_MOTOTRBO,
                                     dsd.dsd_MOD_C4FM, 3, True, 2)
        rs_au = filter.rational_resampler_fff(interpolation=6, decimation=1,
                                              taps=[], fractional_bw=0.4)
        vol = blocks.multiply_const_ff(volume)
        # shallow HWM: drop stale audio rather than accumulate latency
        pub = zeromq.pub_sink(gr.sizeof_float, 1, ep_out, 100, False, 16, '')

        self.connect((deint, ch), rs_iq, lpf, sq, qd, self.dsdb, rs_au, vol, pub)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ch', type=int, default=4, help='channelizer channel 0-15')
    ap.add_argument('--gain', type=float, default=3.93)
    ap.add_argument('--squelch', type=float, default=-100.0)
    ap.add_argument('--volume', type=float, default=8.0)
    ap.add_argument('--zmq-in', default='tcp://127.0.0.1:5555')
    ap.add_argument('--zmq-out', default='tcp://127.0.0.1:5556')
    a = ap.parse_args()

    lo = 446105006.0
    centre = lo + (a.ch if a.ch < 8 else a.ch - M) * 12500.0
    print(f"DECODER  ch {a.ch} = {centre/1e6:.6f} MHz")
    print(f"  gain {a.gain}  squelch {a.squelch} dB  volume {a.volume}")
    print(f"  audio -> {a.zmq_out}   (run dmr_player.py to hear it)")
    print("  'VOICE' lines below mean speech is decoding\n")

    tb = Decoder(a.ch, a.gain, a.squelch, a.volume, a.zmq_in, a.zmq_out)
    tb.start()

    def stop(*_):
        print("\nstopping decoder"); tb.stop(); tb.wait(); sys.exit(0)
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    while True:
        time.sleep(1)


if __name__ == '__main__':
    main()
