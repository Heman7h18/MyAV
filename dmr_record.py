#!/usr/bin/env python3
"""
DIAGNOSTIC: record DSD's decoded audio to a FILE instead of the sound card.

Purpose: take the speakers, ALSA, and PulseAudio completely out of the loop so
we can answer one question with evidence -- does DSD actually emit PCM samples?

Everything upstream is already proven: the FPGA channelizes, ZMQ delivers with
recv-q 0 and no drops, and DSD reports "+DMR ... VOICE" sync.  What is NOT
proven is that the AMBE vocoder produces audio samples.

Writes:
  dsd_audio_8k.f32   DSD output, float32, 8 kHz   (the decoded speech)
  disc_48k.f32       FM discriminator, float32, 48 kHz  (what DSD is fed)

Both are raw float32. Sample count = filesize / 4.
"""
import argparse, signal, sys, time, os

from gnuradio import analog, blocks, filter, gr
from gnuradio.filter import firdes
from gnuradio.fft import window
from gnuradio import zeromq
import dsd

M, CH_RATE, AUDIO_RATE = 16, 25000, 48000


class Rec(gr.top_block):
    def __init__(self, ch, gain, squelch, endpoint):
        gr.top_block.__init__(self, "dmr record")
        src = zeromq.sub_source(gr.sizeof_gr_complex, 1, endpoint, 100, False, -1, '')
        deint = blocks.deinterleave(gr.sizeof_gr_complex * 1, 1)
        self.connect(src, deint)
        self.nulls = []
        for k in range(M):
            if k != ch:
                n = blocks.null_sink(gr.sizeof_gr_complex * 1)
                self.nulls.append(n); self.connect((deint, k), n)

        rs = filter.rational_resampler_ccf(interpolation=48, decimation=25,
                                           taps=[], fractional_bw=0.4)
        lpf = filter.fir_filter_ccf(1, firdes.low_pass(
            1.0, AUDIO_RATE, 6250, 2000, window.WIN_HAMMING, 6.76))
        sq = analog.simple_squelch_cc(squelch, 0.05)
        qd = analog.quadrature_demod_cf(gain)
        self.dsdb = dsd.dsd_block_ff(dsd.dsd_FRAME_DMR_MOTOTRBO,
                                     dsd.dsd_MOD_C4FM, 3, True, 2)

        self.f_disc = blocks.file_sink(gr.sizeof_float, 'disc_48k.f32', False)
        self.f_disc.set_unbuffered(False)
        self.f_aud = blocks.file_sink(gr.sizeof_float, 'dsd_audio_8k.f32', False)
        self.f_aud.set_unbuffered(False)

        self.connect((deint, ch), rs, lpf, sq, qd)
        self.connect(qd, self.dsdb)
        self.connect(qd, self.f_disc)
        self.connect(self.dsdb, self.f_aud)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ch', type=int, default=4)
    ap.add_argument('--gain', type=float, default=3.93)
    ap.add_argument('--squelch', type=float, default=-100.0)
    ap.add_argument('--secs', type=float, default=25.0)
    ap.add_argument('--zmq', default='tcp://127.0.0.1:5555')
    a = ap.parse_args()

    for f in ('disc_48k.f32', 'dsd_audio_8k.f32'):
        if os.path.exists(f):
            os.remove(f)

    print(f"RECORDING {a.secs:.0f} s from channelizer ch {a.ch}")
    print("  >>> KEY THE WALKIE AND TALK CONTINUOUSLY NOW <<<\n")
    tb = Rec(a.ch, a.gain, a.squelch, a.zmq)
    tb.start()
    t0 = time.time()
    while time.time() - t0 < a.secs:
        time.sleep(2.0)
        d = os.path.getsize('disc_48k.f32') // 4 if os.path.exists('disc_48k.f32') else 0
        v = os.path.getsize('dsd_audio_8k.f32') // 4 if os.path.exists('dsd_audio_8k.f32') else 0
        print(f"  t={time.time()-t0:5.1f}s  discriminator {d:9d} samples   "
              f"DSD audio {v:8d} samples")
    tb.stop(); tb.wait()
    d = os.path.getsize('disc_48k.f32') // 4
    v = os.path.getsize('dsd_audio_8k.f32') // 4
    print(f"\ndone.  discriminator {d} samples ({d/48000:.1f} s)")
    print(f"       DSD audio     {v} samples ({v/8000:.1f} s)")
    print("  DSD audio 0 samples  -> the vocoder produced NOTHING (decode fault)")
    print("  DSD audio > 0        -> decode works, the fault is the audio output")


if __name__ == '__main__':
    main()
