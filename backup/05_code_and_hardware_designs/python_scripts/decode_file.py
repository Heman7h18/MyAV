#!/usr/bin/env python3
"""
Decode a CAPTURED channel offline through the real DSD -- no radio needed.

Reads capture_chN.c8 (complex float32 @ 25 kS/s, one channelizer channel) and
runs the exact production chain, optionally with a DC BLOCKER on the FM
discriminator.

WHY THE DC BLOCKER:  measured on capture_ch0.c8, the four 4FSK levels sit at
  -1400, -200, +1133, +2333 Hz  vs the DMR ideal -1944, -648, +648, +1944
i.e. a CONSTANT +467 Hz offset -- 36% of the 1296 Hz level spacing.  DSD's
documentation requires ~zero DC offset on its input; a bias that large lets a
sync pattern match occasionally but never hold, so dmr_voice.c:262 discards
every first frame and processMbeFrame is never reached -> silence.

Fixing it on the IQ is WRONG (measured: frequency shift -> 5 humps, DC notch ->
8 humps; the notch's group delay corrupts the phase).  It must be removed from
the real-valued discriminator, after the demodulator.
"""
import argparse, os, sys
from gnuradio import analog, blocks, filter, gr
from gnuradio.filter import firdes
from gnuradio.fft import window
import dsd

AUDIO_RATE, CH_RATE = 48000, 25000


class FileDecode(gr.top_block):
    def __init__(self, infile, outfile, gain, dcblock, dc_d, repeat):
        gr.top_block.__init__(self, "offline decode")
        src = blocks.file_source(gr.sizeof_gr_complex, infile, repeat)
        rs = filter.rational_resampler_ccf(interpolation=48, decimation=25,
                                           taps=[], fractional_bw=0.4)
        lpf = filter.fir_filter_ccf(1, firdes.low_pass(
            1.0, AUDIO_RATE, 6250, 2000, window.WIN_HAMMING, 6.76))
        qd = analog.quadrature_demod_cf(gain)
        self.dsdb = dsd.dsd_block_ff(dsd.dsd_FRAME_DMR_MOTOTRBO,
                                     dsd.dsd_MOD_C4FM, 3, True, 2)
        snk = blocks.file_sink(gr.sizeof_float, outfile, False)
        snk.set_unbuffered(False)
        if dcblock:
            dcb = filter.dc_blocker_ff(dc_d, True)
            self.connect(src, rs, lpf, qd, dcb, self.dsdb, snk)
        else:
            self.connect(src, rs, lpf, qd, self.dsdb, snk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--infile', default='capture_ch0.c8')
    ap.add_argument('--out', default='/tmp/dec_audio.f32')
    ap.add_argument('--gain', type=float, default=3.93)
    ap.add_argument('--dcblock', action='store_true')
    ap.add_argument('--dc-d', type=int, default=256)
    ap.add_argument('--repeat', action='store_true')
    a = ap.parse_args()
    if os.path.exists(a.out):
        os.remove(a.out)
    tb = FileDecode(a.infile, a.out, a.gain, a.dcblock, a.dc_d, a.repeat)
    tb.run()
    n = os.path.getsize(a.out)//4 if os.path.exists(a.out) else 0
    print(f"[decode_file] wrote {n} samples to {a.out}")


if __name__ == '__main__':
    main()
