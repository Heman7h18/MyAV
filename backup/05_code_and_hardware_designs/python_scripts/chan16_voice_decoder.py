#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: 1:16 PFB Channelizer & Voice Decoder
# Author: HemP
# Description: Live 16-channel spectrum with real-time audio voice demodulation and decoding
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
from gnuradio import analog
import math
from gnuradio import audio
from gnuradio import blocks
from gnuradio import filter
from gnuradio import gr
from gnuradio.fft import window
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation
from gnuradio import zeromq
from gnuradio.qtgui import Range, RangeWidget
from PyQt5 import QtCore



from gnuradio import qtgui

class chan16_voice_decoder(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "1:16 PFB Channelizer & Voice Decoder", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("1:16 PFB Channelizer & Voice Decoder")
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

        self.settings = Qt.QSettings("GNU Radio", "chan16_voice_decoder")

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
        self.volume = volume = 1.0
        self.squelch_thresh = squelch_thresh = -50.0
        self.selected_ch = selected_ch = 4
        self.lo = lo = 446105006
        self.gain_demod = gain_demod = 3.0
        self.ch_rate = ch_rate = 25000

        ##################################################
        # Blocks
        ##################################################
        self._volume_range = Range(0.0, 5.0, 0.1, 1.0, 150)
        self._volume_win = RangeWidget(self._volume_range, self.set_volume, "Audio Volume", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._volume_win, 4, 4, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 5):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._squelch_thresh_range = Range(-100.0, 0.0, 1.0, -50.0, 150)
        self._squelch_thresh_win = RangeWidget(self._squelch_thresh_range, self.set_squelch_thresh, "Squelch (dB)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._squelch_thresh_win, 4, 2, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._selected_ch_options = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
        # Create the labels list
        self._selected_ch_labels = ['Ch 0 (446.105 MHz)', 'Ch 1 (446.117 MHz)', 'Ch 2 (446.130 MHz)', 'Ch 3 (446.142 MHz)', 'Ch 4 (446.156 MHz - Walkie)', 'Ch 5 (446.168 MHz)', 'Ch 6 (446.181 MHz)', 'Ch 7 (446.193 MHz)', 'Ch 8 (446.005 MHz)', 'Ch 9 (446.017 MHz)', 'Ch 10 (446.030 MHz)', 'Ch 11 (446.042 MHz)', 'Ch 12 (446.055 MHz)', 'Ch 13 (446.067 MHz)', 'Ch 14 (446.080 MHz)', 'Ch 15 (446.092 MHz)']
        # Create the combo box
        self._selected_ch_tool_bar = Qt.QToolBar(self)
        self._selected_ch_tool_bar.addWidget(Qt.QLabel("Listen Channel (0-15)" + ": "))
        self._selected_ch_combo_box = Qt.QComboBox()
        self._selected_ch_tool_bar.addWidget(self._selected_ch_combo_box)
        for _label in self._selected_ch_labels: self._selected_ch_combo_box.addItem(_label)
        self._selected_ch_callback = lambda i: Qt.QMetaObject.invokeMethod(self._selected_ch_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._selected_ch_options.index(i)))
        self._selected_ch_callback(self.selected_ch)
        self._selected_ch_combo_box.currentIndexChanged.connect(
            lambda i: self.set_selected_ch(self._selected_ch_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._selected_ch_tool_bar, 4, 0, 1, 2)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._gain_demod_range = Range(0.5, 10.0, 0.5, 3.0, 150)
        self._gain_demod_win = RangeWidget(self._gain_demod_range, self.set_gain_demod, "FM Demod Gain", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._gain_demod_win, 4, 3, 1, 1)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.zeromq_sub_source_0 = zeromq.sub_source(gr.sizeof_gr_complex, 1, 'tcp://127.0.0.1:5555', 100, False, -1, '')
        self.rational_resampler_xxx_0 = filter.rational_resampler_ccf(
                interpolation=48,
                decimation=25,
                taps=[],
                fractional_bw=0.4)
        self.qtgui_time_sink_x_voice = qtgui.time_sink_f(
            1024, #size
            48000, #samp_rate
            "Decoded Voice Audio Waveform", #name
            1, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_voice.set_update_time(0.10)
        self.qtgui_time_sink_x_voice.set_y_axis(-1.0, 1.0)

        self.qtgui_time_sink_x_voice.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_voice.enable_tags(True)
        self.qtgui_time_sink_x_voice.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_voice.enable_autoscale(False)
        self.qtgui_time_sink_x_voice.enable_grid(True)
        self.qtgui_time_sink_x_voice.enable_axis_labels(True)
        self.qtgui_time_sink_x_voice.enable_control_panel(False)
        self.qtgui_time_sink_x_voice.enable_stem_plot(False)


        labels = ['Decoded Audio Waveform', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'cyan',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_time_sink_x_voice.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_time_sink_x_voice.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_voice.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_voice.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_voice.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_voice.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_voice.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_voice_win = sip.wrapinstance(self.qtgui_time_sink_x_voice.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_time_sink_x_voice_win, 5, 0, 1, 5)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 5):
            self.top_grid_layout.setColumnStretch(c, 1)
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
        self.low_pass_filter_0 = filter.fir_filter_ccf(
            1,
            firdes.low_pass(
                1.0,
                48000,
                6250,
                2000,
                window.WIN_HAMMING,
                6.76))
        self.blocks_selector_0 = blocks.selector(gr.sizeof_gr_complex*1,selected_ch,0)
        self.blocks_selector_0.set_enabled(True)
        self.blocks_multiply_const_vxx_0 = blocks.multiply_const_ff(volume)
        self.blocks_deinterleave_0 = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.audio_sink_0 = audio.sink(48000, '', True)
        self.analog_simple_squelch_cc_0 = analog.simple_squelch_cc(squelch_thresh, 0.05)
        self.analog_quadrature_demod_cf_0 = analog.quadrature_demod_cf(gain_demod)
        self.analog_fm_deemph_0 = analog.fm_deemph(fs=48000, tau=300e-6)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.analog_fm_deemph_0, 0), (self.blocks_multiply_const_vxx_0, 0))
        self.connect((self.analog_quadrature_demod_cf_0, 0), (self.analog_fm_deemph_0, 0))
        self.connect((self.analog_simple_squelch_cc_0, 0), (self.analog_quadrature_demod_cf_0, 0))
        self.connect((self.blocks_deinterleave_0, 8), (self.blocks_selector_0, 8))
        self.connect((self.blocks_deinterleave_0, 14), (self.blocks_selector_0, 14))
        self.connect((self.blocks_deinterleave_0, 10), (self.blocks_selector_0, 10))
        self.connect((self.blocks_deinterleave_0, 12), (self.blocks_selector_0, 12))
        self.connect((self.blocks_deinterleave_0, 11), (self.blocks_selector_0, 11))
        self.connect((self.blocks_deinterleave_0, 7), (self.blocks_selector_0, 7))
        self.connect((self.blocks_deinterleave_0, 1), (self.blocks_selector_0, 1))
        self.connect((self.blocks_deinterleave_0, 2), (self.blocks_selector_0, 2))
        self.connect((self.blocks_deinterleave_0, 4), (self.blocks_selector_0, 4))
        self.connect((self.blocks_deinterleave_0, 15), (self.blocks_selector_0, 15))
        self.connect((self.blocks_deinterleave_0, 5), (self.blocks_selector_0, 5))
        self.connect((self.blocks_deinterleave_0, 3), (self.blocks_selector_0, 3))
        self.connect((self.blocks_deinterleave_0, 9), (self.blocks_selector_0, 9))
        self.connect((self.blocks_deinterleave_0, 6), (self.blocks_selector_0, 6))
        self.connect((self.blocks_deinterleave_0, 0), (self.blocks_selector_0, 0))
        self.connect((self.blocks_deinterleave_0, 13), (self.blocks_selector_0, 13))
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
        self.connect((self.blocks_multiply_const_vxx_0, 0), (self.audio_sink_0, 0))
        self.connect((self.blocks_multiply_const_vxx_0, 0), (self.qtgui_time_sink_x_voice, 0))
        self.connect((self.blocks_selector_0, 0), (self.rational_resampler_xxx_0, 0))
        self.connect((self.low_pass_filter_0, 0), (self.analog_simple_squelch_cc_0, 0))
        self.connect((self.rational_resampler_xxx_0, 0), (self.low_pass_filter_0, 0))
        self.connect((self.zeromq_sub_source_0, 0), (self.blocks_deinterleave_0, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "chan16_voice_decoder")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_volume(self):
        return self.volume

    def set_volume(self, volume):
        self.volume = volume
        self.blocks_multiply_const_vxx_0.set_k(self.volume)

    def get_squelch_thresh(self):
        return self.squelch_thresh

    def set_squelch_thresh(self, squelch_thresh):
        self.squelch_thresh = squelch_thresh
        self.analog_simple_squelch_cc_0.set_threshold(self.squelch_thresh)

    def get_selected_ch(self):
        return self.selected_ch

    def set_selected_ch(self, selected_ch):
        self.selected_ch = selected_ch
        self._selected_ch_callback(self.selected_ch)
        self.blocks_selector_0.set_input_index(self.selected_ch)

    def get_lo(self):
        return self.lo

    def set_lo(self, lo):
        self.lo = lo

    def get_gain_demod(self):
        return self.gain_demod

    def set_gain_demod(self, gain_demod):
        self.gain_demod = gain_demod
        self.analog_quadrature_demod_cf_0.set_gain(self.gain_demod)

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




def main(top_block_cls=chan16_voice_decoder, options=None):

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
