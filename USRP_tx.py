#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: Not titled yet
# Author: avgarde
# GNU Radio version: 3.10.1.1

from packaging.version import Version as StrictVersion

if __name__ == '__main__':
    import ctypes
    import sys
    if sys.platform.startswith('linux'):
        try:
            x11 = ctypes.cdll.LoadLibrary('libX11.so')
            x11.XInitThreads()
        except:
            print("Warning: failed to XInitThreads()")

from PyQt5 import Qt
from gnuradio import qtgui
from gnuradio.filter import firdes
import sip
from gnuradio import filter
from gnuradio import gr
from gnuradio.fft import window
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation
from gnuradio import uhd
import time
from gnuradio.filter import pfb
from gnuradio.qtgui import Range, RangeWidget
from PyQt5 import QtCore



from gnuradio import qtgui

class USRP_tx(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "Not titled yet", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("Not titled yet")
        qtgui.util.check_set_qss()
        try:
            self.setWindowIcon(Qt.QIcon.fromTheme('gnuradio-grc'))
        except:
            pass
        self.top_scroll_layout = Qt.QVBoxLayout()
        self.setLayout(self.top_scroll_layout)
        self.top_scroll = Qt.QScrollArea()
        self.top_scroll.setFrameStyle(Qt.QFrame.NoFrame)
        self.top_scroll_layout.addWidget(self.top_scroll)
        self.top_scroll.setWidgetResizable(True)
        self.top_widget = Qt.QWidget()
        self.top_scroll.setWidget(self.top_widget)
        self.top_layout = Qt.QVBoxLayout(self.top_widget)
        self.top_grid_layout = Qt.QGridLayout()
        self.top_layout.addLayout(self.top_grid_layout)

        self.settings = Qt.QSettings("GNU Radio", "USRP_tx")

        try:
            if StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
                self.restoreGeometry(self.settings.value("geometry").toByteArray())
            else:
                self.restoreGeometry(self.settings.value("geometry"))
        except:
            pass

        ##################################################
        # Variables
        ##################################################
        self.samp_rate = samp_rate = 200e3
        self.nchans = nchans = 16
        self.lpf = lpf = filter.file_taps_loader('/home/avgarde/LPF_12.5e3_shan', False).get_taps()
        self.freq_shift = freq_shift = 200e3
        self.BB = BB = 5e3

        ##################################################
        # Blocks
        ##################################################
        self.uhd_usrp_source_0 = uhd.usrp_source(
            ",".join(("addr=192.168.10.2", '')),
            uhd.stream_args(
                cpu_format="fc32",
                args='',
                channels=[0],
            ),
        )
        self.uhd_usrp_source_0.set_samp_rate(samp_rate)
        self.uhd_usrp_source_0.set_time_unknown_pps(uhd.time_spec(0))

        self.uhd_usrp_source_0.set_center_freq(446.00e6, 0)
        self.uhd_usrp_source_0.set_antenna("RX2", 0)
        self.uhd_usrp_source_0.set_gain(30, 0)
        self.qtgui_freq_sink_x_raw_rx = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            samp_rate, #bw
            "Raw RX Spectrum", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_raw_rx.set_update_time(0.10)
        self.qtgui_freq_sink_x_raw_rx.set_y_axis(-140, 10)
        self.qtgui_freq_sink_x_raw_rx.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_raw_rx.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_raw_rx.enable_autoscale(True)
        self.qtgui_freq_sink_x_raw_rx.enable_grid(False)
        self.qtgui_freq_sink_x_raw_rx.set_fft_average(1.0)
        self.qtgui_freq_sink_x_raw_rx.enable_axis_labels(True)
        self.qtgui_freq_sink_x_raw_rx.enable_control_panel(False)
        self.qtgui_freq_sink_x_raw_rx.set_fft_window_normalized(False)



        labels = ['', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_raw_rx.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_raw_rx.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_raw_rx.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_raw_rx.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_raw_rx.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_raw_rx_win = sip.wrapinstance(self.qtgui_freq_sink_x_raw_rx.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_freq_sink_x_raw_rx_win)
        self.qtgui_freq_sink_x_ch_out_1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            200e3, #bw
            "Channelizer Outputs (8-15)", #name
            8,
            None # parent
        )
        self.qtgui_freq_sink_x_ch_out_1.set_update_time(0.10)
        self.qtgui_freq_sink_x_ch_out_1.set_y_axis(-140, 10)
        self.qtgui_freq_sink_x_ch_out_1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_ch_out_1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_ch_out_1.enable_autoscale(True)
        self.qtgui_freq_sink_x_ch_out_1.enable_grid(False)
        self.qtgui_freq_sink_x_ch_out_1.set_fft_average(1.0)
        self.qtgui_freq_sink_x_ch_out_1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_ch_out_1.enable_control_panel(False)
        self.qtgui_freq_sink_x_ch_out_1.set_fft_window_normalized(False)



        labels = ['Ch 8', 'Ch 9', 'Ch 10', 'Ch 11', 'Ch 12',
            'Ch 13', 'Ch 14', 'Ch 15', 'Ch 16', 'Ch 17']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(8):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_ch_out_1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_ch_out_1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_ch_out_1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_ch_out_1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_ch_out_1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_ch_out_1_win = sip.wrapinstance(self.qtgui_freq_sink_x_ch_out_1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_ch_out_1_win, 3, 1, 1, 1)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_ch_out_0 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            200e3, #bw
            "Channelizer Outputs (0-7)", #name
            8,
            None # parent
        )
        self.qtgui_freq_sink_x_ch_out_0.set_update_time(0.10)
        self.qtgui_freq_sink_x_ch_out_0.set_y_axis(-140, 10)
        self.qtgui_freq_sink_x_ch_out_0.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_ch_out_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_ch_out_0.enable_autoscale(True)
        self.qtgui_freq_sink_x_ch_out_0.enable_grid(False)
        self.qtgui_freq_sink_x_ch_out_0.set_fft_average(1.0)
        self.qtgui_freq_sink_x_ch_out_0.enable_axis_labels(True)
        self.qtgui_freq_sink_x_ch_out_0.enable_control_panel(False)
        self.qtgui_freq_sink_x_ch_out_0.set_fft_window_normalized(False)



        labels = ['Ch 0', 'Ch 1', 'Ch 2', 'Ch 3', 'Ch 4',
            'Ch 5', 'Ch 6', 'Ch 7', 'Ch 8', 'Ch 9']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(8):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_ch_out_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_ch_out_0.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_ch_out_0.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_ch_out_0.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_ch_out_0.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_ch_out_0_win = sip.wrapinstance(self.qtgui_freq_sink_x_ch_out_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_ch_out_0_win, 3, 0, 1, 1)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.pfb_channelizer_0 = pfb.channelizer_ccf(
            nchans,
            lpf,
            16/5,
            100)
        self.pfb_channelizer_0.set_channel_map([])
        self.pfb_channelizer_0.declare_sample_delay(0)
        self._freq_shift_range = Range(0, 3.2e6, 200e3, 200e3, 200)
        self._freq_shift_win = RangeWidget(self._freq_shift_range, self.set_freq_shift, "'freq_shift'", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_layout.addWidget(self._freq_shift_win)
        self._BB_range = Range(-100e3, 100e3, 1, 5e3, 200)
        self._BB_win = RangeWidget(self._BB_range, self.set_BB, "'BB'", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_layout.addWidget(self._BB_win)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.pfb_channelizer_0, 6), (self.qtgui_freq_sink_x_ch_out_0, 6))
        self.connect((self.pfb_channelizer_0, 3), (self.qtgui_freq_sink_x_ch_out_0, 3))
        self.connect((self.pfb_channelizer_0, 2), (self.qtgui_freq_sink_x_ch_out_0, 2))
        self.connect((self.pfb_channelizer_0, 1), (self.qtgui_freq_sink_x_ch_out_0, 1))
        self.connect((self.pfb_channelizer_0, 4), (self.qtgui_freq_sink_x_ch_out_0, 4))
        self.connect((self.pfb_channelizer_0, 5), (self.qtgui_freq_sink_x_ch_out_0, 5))
        self.connect((self.pfb_channelizer_0, 0), (self.qtgui_freq_sink_x_ch_out_0, 0))
        self.connect((self.pfb_channelizer_0, 7), (self.qtgui_freq_sink_x_ch_out_0, 7))
        self.connect((self.pfb_channelizer_0, 13), (self.qtgui_freq_sink_x_ch_out_1, 5))
        self.connect((self.pfb_channelizer_0, 12), (self.qtgui_freq_sink_x_ch_out_1, 4))
        self.connect((self.pfb_channelizer_0, 15), (self.qtgui_freq_sink_x_ch_out_1, 7))
        self.connect((self.pfb_channelizer_0, 10), (self.qtgui_freq_sink_x_ch_out_1, 2))
        self.connect((self.pfb_channelizer_0, 14), (self.qtgui_freq_sink_x_ch_out_1, 6))
        self.connect((self.pfb_channelizer_0, 11), (self.qtgui_freq_sink_x_ch_out_1, 3))
        self.connect((self.pfb_channelizer_0, 8), (self.qtgui_freq_sink_x_ch_out_1, 0))
        self.connect((self.pfb_channelizer_0, 9), (self.qtgui_freq_sink_x_ch_out_1, 1))
        self.connect((self.uhd_usrp_source_0, 0), (self.pfb_channelizer_0, 0))
        self.connect((self.uhd_usrp_source_0, 0), (self.qtgui_freq_sink_x_raw_rx, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "USRP_tx")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_samp_rate(self):
        return self.samp_rate

    def set_samp_rate(self, samp_rate):
        self.samp_rate = samp_rate
        self.qtgui_freq_sink_x_raw_rx.set_frequency_range(0, self.samp_rate)
        self.uhd_usrp_source_0.set_samp_rate(self.samp_rate)

    def get_nchans(self):
        return self.nchans

    def set_nchans(self, nchans):
        self.nchans = nchans

    def get_lpf(self):
        return self.lpf

    def set_lpf(self, lpf):
        self.lpf = lpf
        self.pfb_channelizer_0.set_taps(self.lpf)

    def get_freq_shift(self):
        return self.freq_shift

    def set_freq_shift(self, freq_shift):
        self.freq_shift = freq_shift

    def get_BB(self):
        return self.BB

    def set_BB(self, BB):
        self.BB = BB




def main(top_block_cls=USRP_tx, options=None):

    if StrictVersion("4.5.0") <= StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
        style = gr.prefs().get_string('qtgui', 'style', 'raster')
        Qt.QApplication.setGraphicsSystem(style)
    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls()

    tb.start()

    tb.show()

    def sig_handler(sig=None, frame=None):
        tb.stop()
        tb.wait()

        Qt.QApplication.quit()

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)

    timer = Qt.QTimer()
    timer.start(500)
    timer.timeout.connect(lambda: None)

    qapp.exec_()

if __name__ == '__main__':
    main()
