#!/usr/bin/env python3
"""live_multi.py -- live view of SEVERAL 1:16 channelizer instances at once.

Pairs with rx_channelize_multi, which publishes instance k on tcp://127.0.0.1:(5555+k)
as interleaved fc32: 16 channels round-robin, whole frames only.

Run in the sdr_env conda env (GNU Radio 3.10).  rx_channelize_multi runs in
rfnoc3 (UHD 3.15) -- the two UHD versions must never share a process, which is
exactly why the link between them is ZMQ.

  python3 live_multi.py --n 2 --fs 200e3 --lo 446.105006e6
"""
import argparse, sys, signal
from gnuradio import gr, blocks, zeromq, qtgui
from PyQt5 import Qt
import sip

M = 16

class MultiChanView(gr.top_block, Qt.QWidget):
    def __init__(self, n_inst=2, fs=200e3, lo=446.105006e6, base=5555, show=8):
        gr.top_block.__init__(self, "1:16 Channelizer -- multi-instance")
        Qt.QWidget.__init__(self)
        self.setWindowTitle("1:16 Channelizer -- %d instances" % n_inst)
        self.top_layout = Qt.QVBoxLayout(self)
        ch_rate = 2.0 * fs / M          # per-channel rate (M/2 oversampled)
        spacing = fs / M

        for k in range(n_inst):
            ep = "tcp://127.0.0.1:%d" % (base + k)
            src = zeromq.sub_source(gr.sizeof_gr_complex, 1, ep, 100, False, (-1), '')
            dei = blocks.deinterleave(gr.sizeof_gr_complex, 1)
            self.connect(src, dei)

            row = Qt.QHBoxLayout()
            row.addWidget(Qt.QLabel("inst %d (%s)" % (k, ep)))
            self.top_layout.addLayout(row)
            grid = Qt.QGridLayout()
            self.top_layout.addLayout(grid)

            for c in range(M):
                if c < show:
                    # channel centre: k<M/2 -> +k*spacing ; k>=M/2 -> -(M-k)*spacing
                    fc = lo + (c * spacing if c < M // 2 else -(M - c) * spacing)
                    snk = qtgui.freq_sink_c(1024, 0, fc, ch_rate,
                                            "i%d ch%d  %.4f MHz" % (k, c, fc / 1e6), 1, None)
                    snk.set_update_time(0.10)
                    snk.enable_autoscale(True)
                    self.connect((dei, c), snk)
                    w = sip.wrapinstance(snk.qwidget(), Qt.QWidget)
                    grid.addWidget(w, c // 4, c % 4)
                else:
                    self.connect((dei, c), blocks.null_sink(gr.sizeof_gr_complex))

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=2, help="number of instances")
    p.add_argument("--fs", type=float, default=200e3, help="channelizer input rate")
    p.add_argument("--lo", type=float, default=446.105006e6, help="ACHIEVED LO (C13: 1244 Hz low)")
    p.add_argument("--base", type=int, default=5555)
    p.add_argument("--show", type=int, default=8, help="channels to plot per instance")
    a = p.parse_args()

    qapp = Qt.QApplication(sys.argv)
    tb = MultiChanView(a.n, a.fs, a.lo, a.base, a.show)
    tb.start()
    tb.show()
    signal.signal(signal.SIGINT, lambda *_: (tb.stop(), tb.wait(), qapp.quit()))
    qapp.exec_()
    tb.stop(); tb.wait()

if __name__ == "__main__":
    main()
