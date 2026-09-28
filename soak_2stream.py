#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: PFB Soak Monitor -- 2 streams, dedicated DDCs
# Author: HemP
# Description: 24-48 h soak monitor for two simultaneous channelizer streams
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
from PyQt5.QtCore import QObject, pyqtSlot
from gnuradio import qtgui
from gnuradio.filter import firdes
import sip
from gnuradio import blocks
from gnuradio import gr
from gnuradio.fft import window
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation
from gnuradio import zeromq



from gnuradio import qtgui

class soak_2stream(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "PFB Soak Monitor -- 2 streams, dedicated DDCs", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("PFB Soak Monitor -- 2 streams, dedicated DDCs")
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

        self.settings = Qt.QSettings("GNU Radio", "soak_2stream")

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
        self.sel_b = sel_b = 0
        self.sel_a = sel_a = 0
        self.lo = lo = 446105006
        self.ch_rate = ch_rate = 25000
        self.avg_len = avg_len = 2500

        ##################################################
        # Blocks
        ##################################################
        # Create the options list
        self._sel_b_options = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
        # Create the labels list
        self._sel_b_labels = map(str, self._sel_b_options)
        # Create the combo box
        self._sel_b_tool_bar = Qt.QToolBar(self)
        self._sel_b_tool_bar.addWidget(Qt.QLabel("inst1  channel" + ": "))
        self._sel_b_combo_box = Qt.QComboBox()
        self._sel_b_tool_bar.addWidget(self._sel_b_combo_box)
        for _label in self._sel_b_labels: self._sel_b_combo_box.addItem(_label)
        self._sel_b_callback = lambda i: Qt.QMetaObject.invokeMethod(self._sel_b_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._sel_b_options.index(i)))
        self._sel_b_callback(self.sel_b)
        self._sel_b_combo_box.currentIndexChanged.connect(
            lambda i: self.set_sel_b(self._sel_b_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._sel_b_tool_bar, 0, 1, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._sel_a_options = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
        # Create the labels list
        self._sel_a_labels = map(str, self._sel_a_options)
        # Create the combo box
        self._sel_a_tool_bar = Qt.QToolBar(self)
        self._sel_a_tool_bar.addWidget(Qt.QLabel("inst0  channel" + ": "))
        self._sel_a_combo_box = Qt.QComboBox()
        self._sel_a_tool_bar.addWidget(self._sel_a_combo_box)
        for _label in self._sel_a_labels: self._sel_a_combo_box.addItem(_label)
        self._sel_a_callback = lambda i: Qt.QMetaObject.invokeMethod(self._sel_a_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._sel_a_options.index(i)))
        self._sel_a_callback(self.sel_a)
        self._sel_a_combo_box.currentIndexChanged.connect(
            lambda i: self.set_sel_a(self._sel_a_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._sel_a_tool_bar, 0, 0, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.zmq_b = zeromq.sub_source(gr.sizeof_gr_complex, 1, 'tcp://127.0.0.1:5556', 100, False, -1, '')
        self.zmq_a = zeromq.sub_source(gr.sizeof_gr_complex, 1, 'tcp://127.0.0.1:5555', 100, False, -1, '')
        self.sel_blk_b = blocks.selector(gr.sizeof_gr_complex*1,sel_b,0)
        self.sel_blk_b.set_enabled(True)
        self.sel_blk_a = blocks.selector(gr.sizeof_gr_complex*1,sel_a,0)
        self.sel_blk_a.set_enabled(True)
        self.mavg_b = blocks.moving_average_ff(avg_len, 1.0/avg_len, 4000, 1)
        self.mavg_a = blocks.moving_average_ff(avg_len, 1.0/avg_len, 4000, 1)
        self.mag_b = blocks.complex_to_mag_squared(1)
        self.mag_a = blocks.complex_to_mag_squared(1)
        self.level = qtgui.time_sink_f(
            2048, #size
            10, #samp_rate
            "channel power over time -- 48 h soak", #name
            2, #number of inputs
            None # parent
        )
        self.level.set_update_time(0.50)
        self.level.set_y_axis(-120, 10)

        self.level.set_y_label('channel power (dB)', "")

        self.level.enable_tags(False)
        self.level.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.level.enable_autoscale(False)
        self.level.enable_grid(True)
        self.level.enable_axis_labels(True)
        self.level.enable_control_panel(False)
        self.level.enable_stem_plot(False)


        labels = ['inst0 (ant0)', 'inst1 (ant2)', '', '', '',
            '', '', '', '', '']
        widths = [2, 2, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'cyan',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(2):
            if len(labels[i]) == 0:
                self.level.set_line_label(i, "Data {0}".format(i))
            else:
                self.level.set_line_label(i, labels[i])
            self.level.set_line_width(i, widths[i])
            self.level.set_line_color(i, colors[i])
            self.level.set_line_style(i, styles[i])
            self.level.set_line_marker(i, markers[i])
            self.level.set_line_alpha(i, alphas[i])

        self._level_win = sip.wrapinstance(self.level.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._level_win, 2, 0, 1, 2)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.fft_b = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            lo, #fc
            ch_rate, #bw
            "inst1  spectrum", #name
            1,
            None # parent
        )
        self.fft_b.set_update_time(0.25)
        self.fft_b.set_y_axis(-140, 10)
        self.fft_b.set_y_label('Relative Gain', 'dB')
        self.fft_b.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.fft_b.enable_autoscale(True)
        self.fft_b.enable_grid(True)
        self.fft_b.set_fft_average(0.2)
        self.fft_b.enable_axis_labels(True)
        self.fft_b.enable_control_panel(False)
        self.fft_b.set_fft_window_normalized(False)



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
                self.fft_b.set_line_label(i, "Data {0}".format(i))
            else:
                self.fft_b.set_line_label(i, labels[i])
            self.fft_b.set_line_width(i, widths[i])
            self.fft_b.set_line_color(i, colors[i])
            self.fft_b.set_line_alpha(i, alphas[i])

        self._fft_b_win = sip.wrapinstance(self.fft_b.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._fft_b_win, 1, 1, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.fft_a = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            lo, #fc
            ch_rate, #bw
            "inst0  spectrum", #name
            1,
            None # parent
        )
        self.fft_a.set_update_time(0.25)
        self.fft_a.set_y_axis(-140, 10)
        self.fft_a.set_y_label('Relative Gain', 'dB')
        self.fft_a.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.fft_a.enable_autoscale(True)
        self.fft_a.enable_grid(True)
        self.fft_a.set_fft_average(0.2)
        self.fft_a.enable_axis_labels(True)
        self.fft_a.enable_control_panel(False)
        self.fft_a.set_fft_window_normalized(False)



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
                self.fft_a.set_line_label(i, "Data {0}".format(i))
            else:
                self.fft_a.set_line_label(i, labels[i])
            self.fft_a.set_line_width(i, widths[i])
            self.fft_a.set_line_color(i, colors[i])
            self.fft_a.set_line_alpha(i, alphas[i])

        self._fft_a_win = sip.wrapinstance(self.fft_a.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._fft_a_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.deint_b = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.deint_a = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.dec_b = blocks.keep_one_in_n(gr.sizeof_float*1, avg_len)
        self.dec_a = blocks.keep_one_in_n(gr.sizeof_float*1, avg_len)
        self.db_b = blocks.nlog10_ff(10, 1, 0)
        self.db_a = blocks.nlog10_ff(10, 1, 0)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.db_a, 0), (self.level, 0))
        self.connect((self.db_b, 0), (self.level, 1))
        self.connect((self.dec_a, 0), (self.db_a, 0))
        self.connect((self.dec_b, 0), (self.db_b, 0))
        self.connect((self.deint_a, 14), (self.sel_blk_a, 14))
        self.connect((self.deint_a, 3), (self.sel_blk_a, 3))
        self.connect((self.deint_a, 11), (self.sel_blk_a, 11))
        self.connect((self.deint_a, 4), (self.sel_blk_a, 4))
        self.connect((self.deint_a, 1), (self.sel_blk_a, 1))
        self.connect((self.deint_a, 5), (self.sel_blk_a, 5))
        self.connect((self.deint_a, 0), (self.sel_blk_a, 0))
        self.connect((self.deint_a, 13), (self.sel_blk_a, 13))
        self.connect((self.deint_a, 7), (self.sel_blk_a, 7))
        self.connect((self.deint_a, 10), (self.sel_blk_a, 10))
        self.connect((self.deint_a, 2), (self.sel_blk_a, 2))
        self.connect((self.deint_a, 8), (self.sel_blk_a, 8))
        self.connect((self.deint_a, 6), (self.sel_blk_a, 6))
        self.connect((self.deint_a, 15), (self.sel_blk_a, 15))
        self.connect((self.deint_a, 12), (self.sel_blk_a, 12))
        self.connect((self.deint_a, 9), (self.sel_blk_a, 9))
        self.connect((self.deint_b, 7), (self.sel_blk_b, 7))
        self.connect((self.deint_b, 15), (self.sel_blk_b, 15))
        self.connect((self.deint_b, 2), (self.sel_blk_b, 2))
        self.connect((self.deint_b, 0), (self.sel_blk_b, 0))
        self.connect((self.deint_b, 14), (self.sel_blk_b, 14))
        self.connect((self.deint_b, 12), (self.sel_blk_b, 12))
        self.connect((self.deint_b, 6), (self.sel_blk_b, 6))
        self.connect((self.deint_b, 8), (self.sel_blk_b, 8))
        self.connect((self.deint_b, 9), (self.sel_blk_b, 9))
        self.connect((self.deint_b, 3), (self.sel_blk_b, 3))
        self.connect((self.deint_b, 11), (self.sel_blk_b, 11))
        self.connect((self.deint_b, 10), (self.sel_blk_b, 10))
        self.connect((self.deint_b, 5), (self.sel_blk_b, 5))
        self.connect((self.deint_b, 13), (self.sel_blk_b, 13))
        self.connect((self.deint_b, 1), (self.sel_blk_b, 1))
        self.connect((self.deint_b, 4), (self.sel_blk_b, 4))
        self.connect((self.mag_a, 0), (self.mavg_a, 0))
        self.connect((self.mag_b, 0), (self.mavg_b, 0))
        self.connect((self.mavg_a, 0), (self.dec_a, 0))
        self.connect((self.mavg_b, 0), (self.dec_b, 0))
        self.connect((self.sel_blk_a, 0), (self.fft_a, 0))
        self.connect((self.sel_blk_a, 0), (self.mag_a, 0))
        self.connect((self.sel_blk_b, 0), (self.fft_b, 0))
        self.connect((self.sel_blk_b, 0), (self.mag_b, 0))
        self.connect((self.zmq_a, 0), (self.deint_a, 0))
        self.connect((self.zmq_b, 0), (self.deint_b, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "soak_2stream")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_sel_b(self):
        return self.sel_b

    def set_sel_b(self, sel_b):
        self.sel_b = sel_b
        self._sel_b_callback(self.sel_b)
        self.sel_blk_b.set_input_index(self.sel_b)

    def get_sel_a(self):
        return self.sel_a

    def set_sel_a(self, sel_a):
        self.sel_a = sel_a
        self._sel_a_callback(self.sel_a)
        self.sel_blk_a.set_input_index(self.sel_a)

    def get_lo(self):
        return self.lo

    def set_lo(self, lo):
        self.lo = lo
        self.fft_a.set_frequency_range(self.lo, self.ch_rate)
        self.fft_b.set_frequency_range(self.lo, self.ch_rate)

    def get_ch_rate(self):
        return self.ch_rate

    def set_ch_rate(self, ch_rate):
        self.ch_rate = ch_rate
        self.fft_a.set_frequency_range(self.lo, self.ch_rate)
        self.fft_b.set_frequency_range(self.lo, self.ch_rate)

    def get_avg_len(self):
        return self.avg_len

    def set_avg_len(self, avg_len):
        self.avg_len = avg_len
        self.mavg_a.set_length_and_scale(self.avg_len, 1.0/self.avg_len)
        self.mavg_b.set_length_and_scale(self.avg_len, 1.0/self.avg_len)
        self.dec_a.set_n(self.avg_len)
        self.dec_b.set_n(self.avg_len)




def main(top_block_cls=soak_2stream, options=None):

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
