#!/usr/bin/env python3
"""
STEP 1b -- PLAYER process.  Sound-card-paced.  Deliberately trivial.

  ZMQ SUB :5556 (48 kHz float)  ->  audio.sink(48000, dev, ok_to_block=True)

ok_to_block MUST be True.  Measured against PulseAudio's sink monitor on this
machine: False -> RMS 0.00000 (silent), True -> RMS 0.33004 (audible).
Because this is a separate process, its blocking cannot backpressure the
decoder or the radio -- ZMQ PUB simply drops if this process falls behind.
"""
import argparse, signal, sys, time
from gnuradio import audio, blocks, gr
from gnuradio import zeromq

AUDIO_RATE = 48000


class Player(gr.top_block):
    def __init__(self, ep, dev, gain):
        gr.top_block.__init__(self, "dmr player")
        src = zeromq.sub_source(gr.sizeof_float, 1, ep, 100, False, 16, '')
        vol = blocks.multiply_const_ff(gain)
        snk = audio.sink(AUDIO_RATE, dev, True)   # True is mandatory -- see above
        self.connect(src, vol, snk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--zmq', default='tcp://127.0.0.1:5556')
    ap.add_argument('--device', default='', help="'' = ALSA default, or 'pulse'")
    ap.add_argument('--gain', type=float, default=1.0)
    a = ap.parse_args()
    print(f"PLAYER  {a.zmq} -> audio device '{a.device or 'default'}'  gain {a.gain}")
    print("  Ctrl+C to stop\n")
    tb = Player(a.zmq, a.device, a.gain)
    tb.start()

    def stop(*_):
        tb.stop(); tb.wait(); sys.exit(0)
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    while True:
        time.sleep(1)


if __name__ == '__main__':
    main()
