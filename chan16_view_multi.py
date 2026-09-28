#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: 1:16 Channelizer -- 2 instances (ZMQ 5555..5556)
# Author: HemP
# Description: Live 16-channel view, 12.5 kHz channels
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

class chan16_view_multi(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "1:16 Channelizer -- 2 instances (ZMQ 5555..5556)", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("1:16 Channelizer -- 2 instances (ZMQ 5555..5556)")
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

        self.settings = Qt.QSettings("GNU Radio", "chan16_view_multi")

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
        self.lo = lo = 446105006
        self.ch_rate = ch_rate = 25000

        ##################################################
        # Blocks
        ##################################################
        self.zeromq_sub_source_0_i1 = zeromq.sub_source(gr.sizeof_gr_complex, 1, 'tcp://127.0.0.1:5556', 100, False, -1, '')
        self.zeromq_sub_source_0 = zeromq.sub_source(gr.sizeof_gr_complex, 1, 'tcp://127.0.0.1:5555', 100, False, -1, '')
        self.qtgui_freq_sink_x_7_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446192506, #fc
            ch_rate, #bw
            '"ch 7  446.19251 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_7_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_7_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_7_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_7_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_7_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_7_i1.enable_grid(True)
        self.qtgui_freq_sink_x_7_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_7_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_7_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_7_i1.set_fft_window_normalized(False)



        labels = ['ch 7', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_7_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_7_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_7_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_7_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_7_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_7_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_7_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_7_i1_win, 5, 3, 1, 1)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_7 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446192506, #fc
            ch_rate, #bw
            "ch 7  446.19251 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_7.set_update_time(0.10)
        self.qtgui_freq_sink_x_7.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_7.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_7.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_7.enable_autoscale(False)
        self.qtgui_freq_sink_x_7.enable_grid(True)
        self.qtgui_freq_sink_x_7.set_fft_average(0.2)
        self.qtgui_freq_sink_x_7.enable_axis_labels(True)
        self.qtgui_freq_sink_x_7.enable_control_panel(False)
        self.qtgui_freq_sink_x_7.set_fft_window_normalized(False)



        labels = ['ch 7', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_7.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_7.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_7.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_7.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_7.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_7_win = sip.wrapinstance(self.qtgui_freq_sink_x_7.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_7_win, 1, 3, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_6_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446180006, #fc
            ch_rate, #bw
            '"ch 6  446.18001 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_6_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_6_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_6_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_6_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_6_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_6_i1.enable_grid(True)
        self.qtgui_freq_sink_x_6_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_6_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_6_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_6_i1.set_fft_window_normalized(False)



        labels = ['ch 6', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_6_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_6_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_6_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_6_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_6_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_6_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_6_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_6_i1_win, 5, 2, 1, 1)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_6 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446180006, #fc
            ch_rate, #bw
            "ch 6  446.18001 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_6.set_update_time(0.10)
        self.qtgui_freq_sink_x_6.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_6.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_6.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_6.enable_autoscale(False)
        self.qtgui_freq_sink_x_6.enable_grid(True)
        self.qtgui_freq_sink_x_6.set_fft_average(0.2)
        self.qtgui_freq_sink_x_6.enable_axis_labels(True)
        self.qtgui_freq_sink_x_6.enable_control_panel(False)
        self.qtgui_freq_sink_x_6.set_fft_window_normalized(False)



        labels = ['ch 6', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_6.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_6.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_6.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_6.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_6.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_6_win = sip.wrapinstance(self.qtgui_freq_sink_x_6.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_6_win, 1, 2, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_5_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446167506, #fc
            ch_rate, #bw
            '"ch 5  446.16751 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_5_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_5_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_5_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_5_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_5_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_5_i1.enable_grid(True)
        self.qtgui_freq_sink_x_5_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_5_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_5_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_5_i1.set_fft_window_normalized(False)



        labels = ['ch 5', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_5_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_5_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_5_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_5_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_5_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_5_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_5_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_5_i1_win, 5, 1, 1, 1)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_5 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446167506, #fc
            ch_rate, #bw
            "ch 5  446.16751 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_5.set_update_time(0.10)
        self.qtgui_freq_sink_x_5.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_5.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_5.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_5.enable_autoscale(False)
        self.qtgui_freq_sink_x_5.enable_grid(True)
        self.qtgui_freq_sink_x_5.set_fft_average(0.2)
        self.qtgui_freq_sink_x_5.enable_axis_labels(True)
        self.qtgui_freq_sink_x_5.enable_control_panel(False)
        self.qtgui_freq_sink_x_5.set_fft_window_normalized(False)



        labels = ['ch 5', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_5.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_5.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_5.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_5.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_5.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_5_win = sip.wrapinstance(self.qtgui_freq_sink_x_5.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_5_win, 1, 1, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_4_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446155006, #fc
            ch_rate, #bw
            '"ch 4  446.15501 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_4_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_4_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_4_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_4_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_4_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_4_i1.enable_grid(True)
        self.qtgui_freq_sink_x_4_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_4_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_4_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_4_i1.set_fft_window_normalized(False)



        labels = ['ch 4', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_4_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_4_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_4_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_4_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_4_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_4_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_4_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_4_i1_win, 5, 0, 1, 1)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_4 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446155006, #fc
            ch_rate, #bw
            "ch 4  446.15501 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_4.set_update_time(0.10)
        self.qtgui_freq_sink_x_4.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_4.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_4.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_4.enable_autoscale(False)
        self.qtgui_freq_sink_x_4.enable_grid(True)
        self.qtgui_freq_sink_x_4.set_fft_average(0.2)
        self.qtgui_freq_sink_x_4.enable_axis_labels(True)
        self.qtgui_freq_sink_x_4.enable_control_panel(False)
        self.qtgui_freq_sink_x_4.set_fft_window_normalized(False)



        labels = ['ch 4', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_4.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_4.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_4.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_4.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_4.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_4_win = sip.wrapinstance(self.qtgui_freq_sink_x_4.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_4_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_3_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446142506, #fc
            ch_rate, #bw
            '"ch 3  446.14251 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_3_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_3_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_3_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_3_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_3_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_3_i1.enable_grid(True)
        self.qtgui_freq_sink_x_3_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_3_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_3_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_3_i1.set_fft_window_normalized(False)



        labels = ['ch 3', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_3_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_3_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_3_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_3_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_3_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_3_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_3_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_3_i1_win, 4, 3, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_3 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446142506, #fc
            ch_rate, #bw
            "ch 3  446.14251 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_3.set_update_time(0.10)
        self.qtgui_freq_sink_x_3.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_3.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_3.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_3.enable_autoscale(False)
        self.qtgui_freq_sink_x_3.enable_grid(True)
        self.qtgui_freq_sink_x_3.set_fft_average(0.2)
        self.qtgui_freq_sink_x_3.enable_axis_labels(True)
        self.qtgui_freq_sink_x_3.enable_control_panel(False)
        self.qtgui_freq_sink_x_3.set_fft_window_normalized(False)



        labels = ['ch 3', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_3.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_3.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_3.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_3.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_3.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_3_win = sip.wrapinstance(self.qtgui_freq_sink_x_3.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_3_win, 0, 3, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_2_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446130006, #fc
            ch_rate, #bw
            '"ch 2  446.13001 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_2_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_2_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_2_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_2_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_2_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_2_i1.enable_grid(True)
        self.qtgui_freq_sink_x_2_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_2_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_2_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_2_i1.set_fft_window_normalized(False)



        labels = ['ch 2', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_2_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_2_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_2_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_2_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_2_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_2_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_2_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_2_i1_win, 4, 2, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_2 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446130006, #fc
            ch_rate, #bw
            "ch 2  446.13001 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_2.set_update_time(0.10)
        self.qtgui_freq_sink_x_2.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_2.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_2.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_2.enable_autoscale(False)
        self.qtgui_freq_sink_x_2.enable_grid(True)
        self.qtgui_freq_sink_x_2.set_fft_average(0.2)
        self.qtgui_freq_sink_x_2.enable_axis_labels(True)
        self.qtgui_freq_sink_x_2.enable_control_panel(False)
        self.qtgui_freq_sink_x_2.set_fft_window_normalized(False)



        labels = ['ch 2', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_2.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_2.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_2.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_2.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_2.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_2_win = sip.wrapinstance(self.qtgui_freq_sink_x_2.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_2_win, 0, 2, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_1_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446117506, #fc
            ch_rate, #bw
            '"ch 1  446.11751 MHz  digital band" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_1_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_1_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_1_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_1_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_1_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_1_i1.enable_grid(True)
        self.qtgui_freq_sink_x_1_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_1_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_1_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_1_i1.set_fft_window_normalized(False)



        labels = ['ch 1', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_1_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_1_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_1_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_1_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_1_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_1_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_1_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_1_i1_win, 4, 1, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446117506, #fc
            ch_rate, #bw
            "ch 1  446.11751 MHz  digital band", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_1.set_update_time(0.10)
        self.qtgui_freq_sink_x_1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_1.enable_autoscale(False)
        self.qtgui_freq_sink_x_1.enable_grid(True)
        self.qtgui_freq_sink_x_1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_1.enable_control_panel(False)
        self.qtgui_freq_sink_x_1.set_fft_window_normalized(False)



        labels = ['ch 1', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_1_win = sip.wrapinstance(self.qtgui_freq_sink_x_1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_1_win, 0, 1, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_0_i1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446105006, #fc
            ch_rate, #bw
            '"ch 0  446.10501 MHz  digital band + DC SPUR" [i1]', #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_0_i1.set_update_time(0.10)
        self.qtgui_freq_sink_x_0_i1.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_0_i1.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_0_i1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_0_i1.enable_autoscale(False)
        self.qtgui_freq_sink_x_0_i1.enable_grid(True)
        self.qtgui_freq_sink_x_0_i1.set_fft_average(0.2)
        self.qtgui_freq_sink_x_0_i1.enable_axis_labels(True)
        self.qtgui_freq_sink_x_0_i1.enable_control_panel(False)
        self.qtgui_freq_sink_x_0_i1.set_fft_window_normalized(False)



        labels = ['ch 0', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_0_i1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_0_i1.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_0_i1.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_0_i1.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_0_i1.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_0_i1_win = sip.wrapinstance(self.qtgui_freq_sink_x_0_i1.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_0_i1_win, 4, 0, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_0 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446105006, #fc
            ch_rate, #bw
            "ch 0  446.10501 MHz  digital band + DC SPUR", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_0.set_update_time(0.10)
        self.qtgui_freq_sink_x_0.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_0.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_0.enable_autoscale(False)
        self.qtgui_freq_sink_x_0.enable_grid(True)
        self.qtgui_freq_sink_x_0.set_fft_average(0.2)
        self.qtgui_freq_sink_x_0.enable_axis_labels(True)
        self.qtgui_freq_sink_x_0.enable_control_panel(False)
        self.qtgui_freq_sink_x_0.set_fft_window_normalized(False)



        labels = ['ch 0', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_0.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_0.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_0.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_0_win = sip.wrapinstance(self.qtgui_freq_sink_x_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_0_win, 0, 0, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.blocks_null_sink_0 = blocks.null_sink(gr.sizeof_gr_complex*1)
        self.blocks_deinterleave_0_i1 = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.blocks_deinterleave_0 = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.blocks_deinterleave_0, 14), (self.blocks_null_sink_0, 14))
        self.connect((self.blocks_deinterleave_0, 1), (self.blocks_null_sink_0, 1))
        self.connect((self.blocks_deinterleave_0, 11), (self.blocks_null_sink_0, 11))
        self.connect((self.blocks_deinterleave_0, 5), (self.blocks_null_sink_0, 5))
        self.connect((self.blocks_deinterleave_0, 10), (self.blocks_null_sink_0, 10))
        self.connect((self.blocks_deinterleave_0, 3), (self.blocks_null_sink_0, 3))
        self.connect((self.blocks_deinterleave_0, 4), (self.blocks_null_sink_0, 4))
        self.connect((self.blocks_deinterleave_0, 7), (self.blocks_null_sink_0, 7))
        self.connect((self.blocks_deinterleave_0, 8), (self.blocks_null_sink_0, 8))
        self.connect((self.blocks_deinterleave_0, 2), (self.blocks_null_sink_0, 2))
        self.connect((self.blocks_deinterleave_0, 0), (self.blocks_null_sink_0, 0))
        self.connect((self.blocks_deinterleave_0, 9), (self.blocks_null_sink_0, 9))
        self.connect((self.blocks_deinterleave_0, 12), (self.blocks_null_sink_0, 12))
        self.connect((self.blocks_deinterleave_0, 15), (self.blocks_null_sink_0, 15))
        self.connect((self.blocks_deinterleave_0, 13), (self.blocks_null_sink_0, 13))
        self.connect((self.blocks_deinterleave_0, 6), (self.blocks_null_sink_0, 6))
        self.connect((self.blocks_deinterleave_0, 0), (self.qtgui_freq_sink_x_0, 0))
        self.connect((self.blocks_deinterleave_0, 1), (self.qtgui_freq_sink_x_1, 0))
        self.connect((self.blocks_deinterleave_0, 2), (self.qtgui_freq_sink_x_2, 0))
        self.connect((self.blocks_deinterleave_0, 3), (self.qtgui_freq_sink_x_3, 0))
        self.connect((self.blocks_deinterleave_0, 4), (self.qtgui_freq_sink_x_4, 0))
        self.connect((self.blocks_deinterleave_0, 5), (self.qtgui_freq_sink_x_5, 0))
        self.connect((self.blocks_deinterleave_0, 6), (self.qtgui_freq_sink_x_6, 0))
        self.connect((self.blocks_deinterleave_0, 7), (self.qtgui_freq_sink_x_7, 0))
        self.connect((self.blocks_deinterleave_0_i1, 5), (self.blocks_null_sink_0, 21))
        self.connect((self.blocks_deinterleave_0_i1, 2), (self.blocks_null_sink_0, 18))
        self.connect((self.blocks_deinterleave_0_i1, 13), (self.blocks_null_sink_0, 29))
        self.connect((self.blocks_deinterleave_0_i1, 0), (self.blocks_null_sink_0, 16))
        self.connect((self.blocks_deinterleave_0_i1, 12), (self.blocks_null_sink_0, 28))
        self.connect((self.blocks_deinterleave_0_i1, 8), (self.blocks_null_sink_0, 24))
        self.connect((self.blocks_deinterleave_0_i1, 14), (self.blocks_null_sink_0, 30))
        self.connect((self.blocks_deinterleave_0_i1, 15), (self.blocks_null_sink_0, 31))
        self.connect((self.blocks_deinterleave_0_i1, 6), (self.blocks_null_sink_0, 22))
        self.connect((self.blocks_deinterleave_0_i1, 7), (self.blocks_null_sink_0, 23))
        self.connect((self.blocks_deinterleave_0_i1, 9), (self.blocks_null_sink_0, 25))
        self.connect((self.blocks_deinterleave_0_i1, 1), (self.blocks_null_sink_0, 17))
        self.connect((self.blocks_deinterleave_0_i1, 10), (self.blocks_null_sink_0, 26))
        self.connect((self.blocks_deinterleave_0_i1, 4), (self.blocks_null_sink_0, 20))
        self.connect((self.blocks_deinterleave_0_i1, 3), (self.blocks_null_sink_0, 19))
        self.connect((self.blocks_deinterleave_0_i1, 11), (self.blocks_null_sink_0, 27))
        self.connect((self.blocks_deinterleave_0_i1, 0), (self.qtgui_freq_sink_x_0_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 1), (self.qtgui_freq_sink_x_1_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 2), (self.qtgui_freq_sink_x_2_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 3), (self.qtgui_freq_sink_x_3_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 4), (self.qtgui_freq_sink_x_4_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 5), (self.qtgui_freq_sink_x_5_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 6), (self.qtgui_freq_sink_x_6_i1, 0))
        self.connect((self.blocks_deinterleave_0_i1, 7), (self.qtgui_freq_sink_x_7_i1, 0))
        self.connect((self.zeromq_sub_source_0, 0), (self.blocks_deinterleave_0, 0))
        self.connect((self.zeromq_sub_source_0_i1, 0), (self.blocks_deinterleave_0_i1, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "chan16_view_multi")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_lo(self):
        return self.lo

    def set_lo(self, lo):
        self.lo = lo

    def get_ch_rate(self):
        return self.ch_rate

    def set_ch_rate(self, ch_rate):
        self.ch_rate = ch_rate
        self.qtgui_freq_sink_x_0.set_frequency_range(446105006, self.ch_rate)
        self.qtgui_freq_sink_x_0_i1.set_frequency_range(446105006, self.ch_rate)
        self.qtgui_freq_sink_x_1.set_frequency_range(446117506, self.ch_rate)
        self.qtgui_freq_sink_x_1_i1.set_frequency_range(446117506, self.ch_rate)
        self.qtgui_freq_sink_x_2.set_frequency_range(446130006, self.ch_rate)
        self.qtgui_freq_sink_x_2_i1.set_frequency_range(446130006, self.ch_rate)
        self.qtgui_freq_sink_x_3.set_frequency_range(446142506, self.ch_rate)
        self.qtgui_freq_sink_x_3_i1.set_frequency_range(446142506, self.ch_rate)
        self.qtgui_freq_sink_x_4.set_frequency_range(446155006, self.ch_rate)
        self.qtgui_freq_sink_x_4_i1.set_frequency_range(446155006, self.ch_rate)
        self.qtgui_freq_sink_x_5.set_frequency_range(446167506, self.ch_rate)
        self.qtgui_freq_sink_x_5_i1.set_frequency_range(446167506, self.ch_rate)
        self.qtgui_freq_sink_x_6.set_frequency_range(446180006, self.ch_rate)
        self.qtgui_freq_sink_x_6_i1.set_frequency_range(446180006, self.ch_rate)
        self.qtgui_freq_sink_x_7.set_frequency_range(446192506, self.ch_rate)
        self.qtgui_freq_sink_x_7_i1.set_frequency_range(446192506, self.ch_rate)




def main(top_block_cls=chan16_view_multi, options=None):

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
