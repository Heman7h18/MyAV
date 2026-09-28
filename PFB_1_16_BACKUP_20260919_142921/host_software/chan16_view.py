#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: 1:16 PFB Channelizer - 12.5 kHz channels - live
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

class chan16_view(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "1:16 PFB Channelizer - 12.5 kHz channels - live", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("1:16 PFB Channelizer - 12.5 kHz channels - live")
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

        self.settings = Qt.QSettings("GNU Radio", "chan16_view")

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
        self.zeromq_sub_source_0 = zeromq.sub_source(gr.sizeof_gr_complex, 1, 'tcp://127.0.0.1:5555', 100, False, -1, '')
        self.qtgui_freq_sink_x_9 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446017506, #fc
            ch_rate, #bw
            "ch 9  446.01751 MHz  PMR446 analog 2", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_9.set_update_time(0.10)
        self.qtgui_freq_sink_x_9.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_9.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_9.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_9.enable_autoscale(False)
        self.qtgui_freq_sink_x_9.enable_grid(True)
        self.qtgui_freq_sink_x_9.set_fft_average(0.2)
        self.qtgui_freq_sink_x_9.enable_axis_labels(True)
        self.qtgui_freq_sink_x_9.enable_control_panel(False)
        self.qtgui_freq_sink_x_9.set_fft_window_normalized(False)



        labels = ['ch 9', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_9.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_9.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_9.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_9.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_9.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_9_win = sip.wrapinstance(self.qtgui_freq_sink_x_9.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_9_win, 2, 1, 1, 1)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_8 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446005006, #fc
            ch_rate, #bw
            "ch 8  446.00501 MHz  PMR446 analog 1", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_8.set_update_time(0.10)
        self.qtgui_freq_sink_x_8.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_8.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_8.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_8.enable_autoscale(False)
        self.qtgui_freq_sink_x_8.enable_grid(True)
        self.qtgui_freq_sink_x_8.set_fft_average(0.2)
        self.qtgui_freq_sink_x_8.enable_axis_labels(True)
        self.qtgui_freq_sink_x_8.enable_control_panel(False)
        self.qtgui_freq_sink_x_8.set_fft_window_normalized(False)



        labels = ['ch 8', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_8.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_8.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_8.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_8.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_8.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_8_win = sip.wrapinstance(self.qtgui_freq_sink_x_8.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_8_win, 2, 0, 1, 1)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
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
        self.qtgui_freq_sink_x_15 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446092506, #fc
            ch_rate, #bw
            "ch 15  446.09251 MHz  PMR446 analog 8", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_15.set_update_time(0.10)
        self.qtgui_freq_sink_x_15.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_15.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_15.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_15.enable_autoscale(False)
        self.qtgui_freq_sink_x_15.enable_grid(True)
        self.qtgui_freq_sink_x_15.set_fft_average(0.2)
        self.qtgui_freq_sink_x_15.enable_axis_labels(True)
        self.qtgui_freq_sink_x_15.enable_control_panel(False)
        self.qtgui_freq_sink_x_15.set_fft_window_normalized(False)



        labels = ['ch 15', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_15.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_15.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_15.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_15.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_15.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_15_win = sip.wrapinstance(self.qtgui_freq_sink_x_15.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_15_win, 3, 3, 1, 1)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_14 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446080006, #fc
            ch_rate, #bw
            "ch 14  446.08001 MHz  PMR446 analog 7", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_14.set_update_time(0.10)
        self.qtgui_freq_sink_x_14.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_14.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_14.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_14.enable_autoscale(False)
        self.qtgui_freq_sink_x_14.enable_grid(True)
        self.qtgui_freq_sink_x_14.set_fft_average(0.2)
        self.qtgui_freq_sink_x_14.enable_axis_labels(True)
        self.qtgui_freq_sink_x_14.enable_control_panel(False)
        self.qtgui_freq_sink_x_14.set_fft_window_normalized(False)



        labels = ['ch 14', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_14.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_14.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_14.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_14.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_14.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_14_win = sip.wrapinstance(self.qtgui_freq_sink_x_14.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_14_win, 3, 2, 1, 1)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_13 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446067506, #fc
            ch_rate, #bw
            "ch 13  446.06751 MHz  PMR446 analog 6", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_13.set_update_time(0.10)
        self.qtgui_freq_sink_x_13.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_13.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_13.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_13.enable_autoscale(False)
        self.qtgui_freq_sink_x_13.enable_grid(True)
        self.qtgui_freq_sink_x_13.set_fft_average(0.2)
        self.qtgui_freq_sink_x_13.enable_axis_labels(True)
        self.qtgui_freq_sink_x_13.enable_control_panel(False)
        self.qtgui_freq_sink_x_13.set_fft_window_normalized(False)



        labels = ['ch 13', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_13.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_13.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_13.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_13.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_13.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_13_win = sip.wrapinstance(self.qtgui_freq_sink_x_13.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_13_win, 3, 1, 1, 1)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_12 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446055006, #fc
            ch_rate, #bw
            "ch 12  446.05501 MHz  PMR446 analog 5", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_12.set_update_time(0.10)
        self.qtgui_freq_sink_x_12.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_12.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_12.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_12.enable_autoscale(False)
        self.qtgui_freq_sink_x_12.enable_grid(True)
        self.qtgui_freq_sink_x_12.set_fft_average(0.2)
        self.qtgui_freq_sink_x_12.enable_axis_labels(True)
        self.qtgui_freq_sink_x_12.enable_control_panel(False)
        self.qtgui_freq_sink_x_12.set_fft_window_normalized(False)



        labels = ['ch 12', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_12.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_12.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_12.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_12.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_12.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_12_win = sip.wrapinstance(self.qtgui_freq_sink_x_12.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_12_win, 3, 0, 1, 1)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_11 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446042506, #fc
            ch_rate, #bw
            "ch 11  446.04251 MHz  PMR446 analog 4", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_11.set_update_time(0.10)
        self.qtgui_freq_sink_x_11.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_11.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_11.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_11.enable_autoscale(False)
        self.qtgui_freq_sink_x_11.enable_grid(True)
        self.qtgui_freq_sink_x_11.set_fft_average(0.2)
        self.qtgui_freq_sink_x_11.enable_axis_labels(True)
        self.qtgui_freq_sink_x_11.enable_control_panel(False)
        self.qtgui_freq_sink_x_11.set_fft_window_normalized(False)



        labels = ['ch 11', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_11.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_11.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_11.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_11.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_11.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_11_win = sip.wrapinstance(self.qtgui_freq_sink_x_11.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_11_win, 2, 3, 1, 1)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_10 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            446030006, #fc
            ch_rate, #bw
            "ch 10  446.03001 MHz  PMR446 analog 3", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_10.set_update_time(0.10)
        self.qtgui_freq_sink_x_10.set_y_axis(-140, 0)
        self.qtgui_freq_sink_x_10.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_10.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_10.enable_autoscale(False)
        self.qtgui_freq_sink_x_10.enable_grid(True)
        self.qtgui_freq_sink_x_10.set_fft_average(0.2)
        self.qtgui_freq_sink_x_10.enable_axis_labels(True)
        self.qtgui_freq_sink_x_10.enable_control_panel(False)
        self.qtgui_freq_sink_x_10.set_fft_window_normalized(False)



        labels = ['ch 10', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_10.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_10.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_10.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_10.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_10.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_10_win = sip.wrapinstance(self.qtgui_freq_sink_x_10.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_10_win, 2, 2, 1, 1)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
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
        self.blocks_deinterleave_0 = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.blocks_deinterleave_0, 0), (self.qtgui_freq_sink_x_0, 0))
        self.connect((self.blocks_deinterleave_0, 1), (self.qtgui_freq_sink_x_1, 0))
        self.connect((self.blocks_deinterleave_0, 10), (self.qtgui_freq_sink_x_10, 0))
        self.connect((self.blocks_deinterleave_0, 11), (self.qtgui_freq_sink_x_11, 0))
        self.connect((self.blocks_deinterleave_0, 12), (self.qtgui_freq_sink_x_12, 0))
        self.connect((self.blocks_deinterleave_0, 13), (self.qtgui_freq_sink_x_13, 0))
        self.connect((self.blocks_deinterleave_0, 14), (self.qtgui_freq_sink_x_14, 0))
        self.connect((self.blocks_deinterleave_0, 15), (self.qtgui_freq_sink_x_15, 0))
        self.connect((self.blocks_deinterleave_0, 2), (self.qtgui_freq_sink_x_2, 0))
        self.connect((self.blocks_deinterleave_0, 3), (self.qtgui_freq_sink_x_3, 0))
        self.connect((self.blocks_deinterleave_0, 4), (self.qtgui_freq_sink_x_4, 0))
        self.connect((self.blocks_deinterleave_0, 5), (self.qtgui_freq_sink_x_5, 0))
        self.connect((self.blocks_deinterleave_0, 6), (self.qtgui_freq_sink_x_6, 0))
        self.connect((self.blocks_deinterleave_0, 7), (self.qtgui_freq_sink_x_7, 0))
        self.connect((self.blocks_deinterleave_0, 8), (self.qtgui_freq_sink_x_8, 0))
        self.connect((self.blocks_deinterleave_0, 9), (self.qtgui_freq_sink_x_9, 0))
        self.connect((self.zeromq_sub_source_0, 0), (self.blocks_deinterleave_0, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "chan16_view")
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
        self.qtgui_freq_sink_x_1.set_frequency_range(446117506, self.ch_rate)
        self.qtgui_freq_sink_x_10.set_frequency_range(446030006, self.ch_rate)
        self.qtgui_freq_sink_x_11.set_frequency_range(446042506, self.ch_rate)
        self.qtgui_freq_sink_x_12.set_frequency_range(446055006, self.ch_rate)
        self.qtgui_freq_sink_x_13.set_frequency_range(446067506, self.ch_rate)
        self.qtgui_freq_sink_x_14.set_frequency_range(446080006, self.ch_rate)
        self.qtgui_freq_sink_x_15.set_frequency_range(446092506, self.ch_rate)
        self.qtgui_freq_sink_x_2.set_frequency_range(446130006, self.ch_rate)
        self.qtgui_freq_sink_x_3.set_frequency_range(446142506, self.ch_rate)
        self.qtgui_freq_sink_x_4.set_frequency_range(446155006, self.ch_rate)
        self.qtgui_freq_sink_x_5.set_frequency_range(446167506, self.ch_rate)
        self.qtgui_freq_sink_x_6.set_frequency_range(446180006, self.ch_rate)
        self.qtgui_freq_sink_x_7.set_frequency_range(446192506, self.ch_rate)
        self.qtgui_freq_sink_x_8.set_frequency_range(446005006, self.ch_rate)
        self.qtgui_freq_sink_x_9.set_frequency_range(446017506, self.ch_rate)




def main(top_block_cls=chan16_view, options=None):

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
