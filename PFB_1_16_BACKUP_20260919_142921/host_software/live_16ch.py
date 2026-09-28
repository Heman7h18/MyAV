#!/usr/bin/env python3
"""
Live 16-channel display for the FPGA 1:16 PFB channelizer.

    rx_channelize (owns the USRP)  --ZMQ-->  this  -->  16 x QT Frequency Sink

Why a ZMQ bridge instead of a plain UHD source:
  * UHD 3.15's Python API has no `rfnoc`, and gr-ettus is not installed, so
    GNU Radio cannot build an RFNoC graph or address pfbchannelizer_0.
  * `UHD: USRP Source` is multi_usrp, which (a) throws on this image because
    the DDC/DUC counts don't match its fixed template, and (b) could not route
    through the channelizer even if it loaded.
  * The channelizer also needs fft_size / pkt_size / taps / channel-mask
    written over the control plane before it passes a single sample, and that
    must happen in the SAME process that streams (one exclusive device claim).
  So the C++ program owns the device; GNU Radio is the display.

Channel k centre = LO + k*125 kHz for k<8, LO + (k-16)*125 kHz for k>=8
(channels 8..15 carry the negative half of the band).
"""
import signal
import sys

try:                       # PyQt5 >= 5.11 ships sip inside the package;
    from PyQt5 import sip  # there is no top-level `sip` in this env.
except ImportError:        # older layouts keep it top-level
    import sip
from PyQt5 import Qt
from gnuradio import blocks, gr, qtgui, zeromq
from gnuradio.filter import firdes

M = 16
CH_RATE = 250e3          # 2 * fs / M  with fs = 2 MS/s
LO_HZ = 445.498575e6     # ACTUAL LO reported by the radio, not the request
FFT = 1024
ENDPOINT = "tcp://127.0.0.1:5555"


class Live16(gr.top_block, Qt.QWidget):
    def __init__(self, endpoint=ENDPOINT, lo=LO_HZ):
        gr.top_block.__init__(self, "16-Channel PFB Channelizer -- live")
        Qt.QWidget.__init__(self)
        self.setWindowTitle("1:16 PFB Channelizer  |  live from USRP FPGA")

        outer = Qt.QVBoxLayout(self)
        hdr = Qt.QLabel(
            "Radio_1 -> DDC_0 (decim 100) -> pfbchannelizer_0 -> host      "
            "LO %.6f MHz   spacing 125 kHz   per-channel %.0f kS/s"
            % (lo / 1e6, CH_RATE / 1e3))
        hdr.setStyleSheet("font-weight:bold; padding:4px;")
        outer.addWidget(hdr)
        grid = Qt.QGridLayout()
        outer.addLayout(grid)

        self.src = zeromq.sub_source(gr.sizeof_gr_complex, 1, endpoint, 100, False, -1)
        self.deint = blocks.deinterleave(gr.sizeof_gr_complex, 1)

        self.sinks = []
        for k in range(M):
            centre = lo + (k if k < 8 else k - M) * 125e3
            s = qtgui.freq_sink_c(FFT, firdes.WIN_BLACKMAN_hARRIS,
                                  centre, CH_RATE, "ch %d" % k, 1)
            s.set_update_time(0.10)
            s.set_y_axis(-140, 0)
            s.enable_grid(True)
            s.enable_autoscale(False)
            s.set_line_label(0, "ch %d  %.4f MHz" % (k, centre / 1e6))
            self.sinks.append(s)
            w = sip.wrapinstance(s.pyqwidget(), Qt.QWidget)
            grid.addWidget(w, k // 4, k % 4)
            self.connect((self.deint, k), (s, 0))

        self.connect(self.src, self.deint)


def main():
    ep = sys.argv[1] if len(sys.argv) > 1 else ENDPOINT
    lo = float(sys.argv[2]) if len(sys.argv) > 2 else LO_HZ
    qapp = Qt.QApplication(sys.argv)
    tb = Live16(ep, lo)
    tb.start()
    tb.show()

    def quit_(*_):
        tb.stop(); tb.wait(); qapp.quit()
    signal.signal(signal.SIGINT, quit_)
    signal.signal(signal.SIGTERM, quit_)
    timer = Qt.QTimer(); timer.start(200); timer.timeout.connect(lambda: None)
    qapp.exec_()


if __name__ == "__main__":
    main()
