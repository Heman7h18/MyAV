#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: Passive_Detector_Sim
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
from gnuradio import analog
from gnuradio import blocks
from gnuradio import fft
from gnuradio.fft import window
from gnuradio import filter
from gnuradio import gr
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation
from gnuradio.filter import pfb
from gnuradio.qtgui import Range, RangeWidget
from PyQt5 import QtCore
import channelizer_trails_epy_block_dynamic_router as epy_block_dynamic_router  # embedded python block



from gnuradio import qtgui

class channelizer_trails(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "Passive_Detector_Sim", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("Passive_Detector_Sim")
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

        self.settings = Qt.QSettings("GNU Radio", "channelizer_trails")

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
        self.samp_rate = samp_rate = 16e6
        self.nchans = nchans = 16
        self.interp = interp = 1
        self.decim = decim = 1
        self.tone_amp = tone_amp = 0.25
        self.noise_amp = noise_amp = 0.02
        self.input_freq2 = input_freq2 = 2e6
        self.input_freq = input_freq = 2e6
        self.fft_len = fft_len = 1024
        self.chan_taps = chan_taps = firdes.low_pass(1.0, samp_rate, 0.490e6, 9e3, window.WIN_HAMMING)
        self.chan_rate = chan_rate = samp_rate*interp/decim/nchans

        ##################################################
        # Blocks
        ##################################################
        self._input_freq2_range = Range(0, 16e6, 1, 2e6, 200)
        self._input_freq2_win = RangeWidget(self._input_freq2_range, self.set_input_freq2, "Input Freq2", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_layout.addWidget(self._input_freq2_win)
        self._input_freq_range = Range(0, 16e6, 1, 2e6, 200)
        self._input_freq_win = RangeWidget(self._input_freq_range, self.set_input_freq, "Input Freq", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_layout.addWidget(self._input_freq_win)
        self.rational_resampler_xxx_0 = filter.rational_resampler_ccc(
                interpolation=interp,
                decimation=decim,
                taps=[],
                fractional_bw=0)
        self.qtgui_time_sink_x_dynamic = qtgui.time_sink_c(
            1024, #size
            samp_rate, #samp_rate
            "Selected Channel Time Domain (16 MS/s)", #name
            1, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_dynamic.set_update_time(0.10)
        self.qtgui_time_sink_x_dynamic.set_y_axis(-1, 1)

        self.qtgui_time_sink_x_dynamic.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_dynamic.enable_tags(True)
        self.qtgui_time_sink_x_dynamic.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_dynamic.enable_autoscale(False)
        self.qtgui_time_sink_x_dynamic.enable_grid(False)
        self.qtgui_time_sink_x_dynamic.enable_axis_labels(True)
        self.qtgui_time_sink_x_dynamic.enable_control_panel(False)
        self.qtgui_time_sink_x_dynamic.enable_stem_plot(False)


        labels = ['Real', 'Imag', 'Signal 3', 'Signal 4', 'Signal 5',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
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


        for i in range(2):
            if len(labels[i]) == 0:
                if (i % 2 == 0):
                    self.qtgui_time_sink_x_dynamic.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.qtgui_time_sink_x_dynamic.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.qtgui_time_sink_x_dynamic.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_dynamic.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_dynamic.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_dynamic.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_dynamic.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_dynamic.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_dynamic_win = sip.wrapinstance(self.qtgui_time_sink_x_dynamic.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_time_sink_x_dynamic_win)
        self.qtgui_time_sink_x_3 = qtgui.time_sink_c(
            1024, #size
            samp_rate, #samp_rate
            "dfghj", #name
            2, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_3.set_update_time(0.10)
        self.qtgui_time_sink_x_3.set_y_axis(-1, 1)

        self.qtgui_time_sink_x_3.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_3.enable_tags(True)
        self.qtgui_time_sink_x_3.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_3.enable_autoscale(False)
        self.qtgui_time_sink_x_3.enable_grid(False)
        self.qtgui_time_sink_x_3.enable_axis_labels(True)
        self.qtgui_time_sink_x_3.enable_control_panel(False)
        self.qtgui_time_sink_x_3.enable_stem_plot(False)


        labels = ['Signal 1', 'Signal 2', 'Signal 3', 'Signal 4', 'Signal 5',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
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


        for i in range(4):
            if len(labels[i]) == 0:
                if (i % 2 == 0):
                    self.qtgui_time_sink_x_3.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.qtgui_time_sink_x_3.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.qtgui_time_sink_x_3.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_3.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_3.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_3.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_3.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_3.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_3_win = sip.wrapinstance(self.qtgui_time_sink_x_3.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_time_sink_x_3_win)
        self.qtgui_time_sink_x_1 = qtgui.time_sink_f(
            1024, #size
            samp_rate, #samp_rate
            "peak 15", #name
            1, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_1.set_update_time(0.10)
        self.qtgui_time_sink_x_1.set_y_axis(-1, 1)

        self.qtgui_time_sink_x_1.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_1.enable_tags(True)
        self.qtgui_time_sink_x_1.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_1.enable_autoscale(False)
        self.qtgui_time_sink_x_1.enable_grid(False)
        self.qtgui_time_sink_x_1.enable_axis_labels(True)
        self.qtgui_time_sink_x_1.enable_control_panel(False)
        self.qtgui_time_sink_x_1.enable_stem_plot(False)


        labels = ['15', 'Signal 2', 'Signal 3', 'Signal 4', 'Signal 5',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['dark green', 'red', 'green', 'black', 'cyan',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_time_sink_x_1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_time_sink_x_1.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_1.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_1.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_1.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_1.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_1.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_1_win = sip.wrapinstance(self.qtgui_time_sink_x_1.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_time_sink_x_1_win)
        self.qtgui_time_sink_x_0_1 = qtgui.time_sink_f(
            1024, #size
            samp_rate, #samp_rate
            "peak 10 to 14", #name
            5, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_0_1.set_update_time(0.10)
        self.qtgui_time_sink_x_0_1.set_y_axis(-1, 1)

        self.qtgui_time_sink_x_0_1.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_0_1.enable_tags(True)
        self.qtgui_time_sink_x_0_1.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_0_1.enable_autoscale(False)
        self.qtgui_time_sink_x_0_1.enable_grid(False)
        self.qtgui_time_sink_x_0_1.enable_axis_labels(True)
        self.qtgui_time_sink_x_0_1.enable_control_panel(False)
        self.qtgui_time_sink_x_0_1.enable_stem_plot(False)


        labels = ['10', '11', '12', '13', '14',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'yellow',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(5):
            if len(labels[i]) == 0:
                self.qtgui_time_sink_x_0_1.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_time_sink_x_0_1.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_0_1.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_0_1.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_0_1.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_0_1.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_0_1.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_0_1_win = sip.wrapinstance(self.qtgui_time_sink_x_0_1.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_time_sink_x_0_1_win)
        self.qtgui_time_sink_x_0_0 = qtgui.time_sink_f(
            1024, #size
            samp_rate, #samp_rate
            "Peak 5 to 9", #name
            5, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_0_0.set_update_time(0.10)
        self.qtgui_time_sink_x_0_0.set_y_axis(-1, 1)

        self.qtgui_time_sink_x_0_0.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_0_0.enable_tags(True)
        self.qtgui_time_sink_x_0_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_0_0.enable_autoscale(False)
        self.qtgui_time_sink_x_0_0.enable_grid(False)
        self.qtgui_time_sink_x_0_0.enable_axis_labels(True)
        self.qtgui_time_sink_x_0_0.enable_control_panel(False)
        self.qtgui_time_sink_x_0_0.enable_stem_plot(False)


        labels = ['5', '6', '7', '8', '9',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'yellow',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(5):
            if len(labels[i]) == 0:
                self.qtgui_time_sink_x_0_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_time_sink_x_0_0.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_0_0.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_0_0.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_0_0.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_0_0.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_0_0.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_0_0_win = sip.wrapinstance(self.qtgui_time_sink_x_0_0.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_time_sink_x_0_0_win)
        self.qtgui_time_sink_x_0 = qtgui.time_sink_f(
            1024, #size
            samp_rate, #samp_rate
            "Peak 0 to 4", #name
            5, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_0.set_update_time(0.10)
        self.qtgui_time_sink_x_0.set_y_axis(-1, 1)

        self.qtgui_time_sink_x_0.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_0.enable_tags(True)
        self.qtgui_time_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_0.enable_autoscale(False)
        self.qtgui_time_sink_x_0.enable_grid(False)
        self.qtgui_time_sink_x_0.enable_axis_labels(True)
        self.qtgui_time_sink_x_0.enable_control_panel(False)
        self.qtgui_time_sink_x_0.enable_stem_plot(False)


        labels = ['0', '1', '2', '3', '4',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'yellow',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(5):
            if len(labels[i]) == 0:
                self.qtgui_time_sink_x_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_time_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_0.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_0.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_0.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_0.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_0.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_0_win = sip.wrapinstance(self.qtgui_time_sink_x_0.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_time_sink_x_0_win)
        self.qtgui_freq_sink_x_dynamic = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            samp_rate, #bw
            "Selected Channel Spectrum (16 MS/s)", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_dynamic.set_update_time(0.10)
        self.qtgui_freq_sink_x_dynamic.set_y_axis(-140, 10)
        self.qtgui_freq_sink_x_dynamic.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_dynamic.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_dynamic.enable_autoscale(False)
        self.qtgui_freq_sink_x_dynamic.enable_grid(False)
        self.qtgui_freq_sink_x_dynamic.set_fft_average(1.0)
        self.qtgui_freq_sink_x_dynamic.enable_axis_labels(True)
        self.qtgui_freq_sink_x_dynamic.enable_control_panel(False)
        self.qtgui_freq_sink_x_dynamic.set_fft_window_normalized(False)



        labels = ["", "", "", "", "",
            "", "", "", "", ""]
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_dynamic.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_dynamic.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_dynamic.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_dynamic.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_dynamic.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_dynamic_win = sip.wrapinstance(self.qtgui_freq_sink_x_dynamic.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_freq_sink_x_dynamic_win)
        self.qtgui_freq_sink_x_0_16 = qtgui.freq_sink_c(
            4096, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            samp_rate, #bw
            "fftfuuuuu", #name
            3,
            None # parent
        )
        self.qtgui_freq_sink_x_0_16.set_update_time(0.10)
        self.qtgui_freq_sink_x_0_16.set_y_axis(-140, 10)
        self.qtgui_freq_sink_x_0_16.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_0_16.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_0_16.enable_autoscale(False)
        self.qtgui_freq_sink_x_0_16.enable_grid(False)
        self.qtgui_freq_sink_x_0_16.set_fft_average(1.0)
        self.qtgui_freq_sink_x_0_16.enable_axis_labels(True)
        self.qtgui_freq_sink_x_0_16.enable_control_panel(False)
        self.qtgui_freq_sink_x_0_16.set_fft_window_normalized(False)



        labels = ['ch', 'sel', 'mult', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(3):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_0_16.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_0_16.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_0_16.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_0_16.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_0_16.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_0_16_win = sip.wrapinstance(self.qtgui_freq_sink_x_0_16.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_freq_sink_x_0_16_win)
        self.qtgui_freq_sink_x_0 = qtgui.freq_sink_c(
            4096, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            samp_rate, #bw
            "input", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_0.set_update_time(0.10)
        self.qtgui_freq_sink_x_0.set_y_axis(-140, 10)
        self.qtgui_freq_sink_x_0.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_0.enable_autoscale(False)
        self.qtgui_freq_sink_x_0.enable_grid(False)
        self.qtgui_freq_sink_x_0.set_fft_average(1.0)
        self.qtgui_freq_sink_x_0.enable_axis_labels(True)
        self.qtgui_freq_sink_x_0.enable_control_panel(False)
        self.qtgui_freq_sink_x_0.set_fft_window_normalized(False)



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
                self.qtgui_freq_sink_x_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_0.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_0.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_0.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_0_win = sip.wrapinstance(self.qtgui_freq_sink_x_0.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._qtgui_freq_sink_x_0_win)
        self.pfb_synthesizer_ccf_0 = filter.pfb_synthesizer_ccf(
            nchans,
            [16 * x for x in chan_taps],
            False)
        self.pfb_synthesizer_ccf_0.set_channel_map([])
        self.pfb_synthesizer_ccf_0.declare_sample_delay(0)
        self.pfb_channelizer_ccf_0 = pfb.channelizer_ccf(
            nchans,
            chan_taps,
            1,
            100)
        self.pfb_channelizer_ccf_0.set_channel_map([])
        self.pfb_channelizer_ccf_0.declare_sample_delay(0)
        self.fft_vxx_0_2 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_1_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_1_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_1 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_2 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_1_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_1_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_1 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_0_1_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_0_1 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_0_0_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_0_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.fft_vxx_0 = fft.fft_vcc(fft_len, True, window.blackmanharris(fft_len), True, 1)
        self.epy_block_dynamic_router = epy_block_dynamic_router.blk(fft_len=fft_len, chan_rate=chan_rate)
        self.blocks_vector_to_stream_0_0_0_3 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_2_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_2 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_1_1 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_1_0_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_1_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_1 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_2 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_1_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_1 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_0_1 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_0_0_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_0_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_vector_to_stream_0_0_0 = blocks.vector_to_stream(gr.sizeof_float*1, fft_len)
        self.blocks_throttle_0 = blocks.throttle(gr.sizeof_gr_complex*1, samp_rate,True)
        self.blocks_stream_to_vector_0_2 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_1_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_1_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_1 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_2 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_1_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_1_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_1 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_0_1_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_0_1 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_0_0_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_0_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_stream_to_vector_0 = blocks.stream_to_vector(gr.sizeof_gr_complex*1, fft_len)
        self.blocks_selector_0_0 = blocks.selector(gr.sizeof_gr_complex*1,0,0)
        self.blocks_selector_0_0.set_enabled(True)
        self.blocks_selector_0 = blocks.selector(gr.sizeof_gr_complex*1,0,0)
        self.blocks_selector_0.set_enabled(True)
        self.blocks_peak_detector_xb_0_0_0_3 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_2_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_2 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_1_1 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_1_0_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_1_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_1 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_2 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_1_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_1 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_0_1 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_0_0_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_0_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_peak_detector_xb_0_0_0 = blocks.peak_detector_fb(80, 90, 16, 0.001)
        self.blocks_multiply_xx_0 = blocks.multiply_vcc(1)
        self.blocks_float_to_complex_0_0 = blocks.float_to_complex(1)
        self.blocks_float_to_complex_0 = blocks.float_to_complex(1)
        self.blocks_complex_to_mag_squared_0_2 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_1_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_1_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_1 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_2 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_1_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_1_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_1 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_0_1_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_0_1 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_0_0_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_0_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_complex_to_mag_squared_0 = blocks.complex_to_mag_squared(fft_len)
        self.blocks_char_to_float_0_0_3 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_2_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_2 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_1_1 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_1_0_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_1_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_1 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_2 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_1_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_1 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_0_1 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_0_0_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_0_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0_0 = blocks.char_to_float(1, 1)
        self.blocks_char_to_float_0_0 = blocks.char_to_float(1, 1)
        self.blocks_add_xx_0 = blocks.add_vcc(1)
        self.analog_sig_source_x_0_1 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, input_freq, tone_amp, 0, 0)
        self.analog_sig_source_x_0_0 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, input_freq2, tone_amp, 0, 0)
        self.analog_sig_source_x_0 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, input_freq, tone_amp, 0, 0)
        self.analog_noise_source_x_0 = analog.noise_source_c(analog.GR_GAUSSIAN, noise_amp, 0)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.analog_noise_source_x_0, 0), (self.blocks_add_xx_0, 2))
        self.connect((self.analog_sig_source_x_0, 0), (self.blocks_add_xx_0, 0))
        self.connect((self.analog_sig_source_x_0_0, 0), (self.blocks_add_xx_0, 1))
        self.connect((self.analog_sig_source_x_0_1, 0), (self.blocks_multiply_xx_0, 1))
        self.connect((self.blocks_add_xx_0, 0), (self.blocks_throttle_0, 0))
        self.connect((self.blocks_char_to_float_0_0, 0), (self.qtgui_time_sink_x_0, 0))
        self.connect((self.blocks_char_to_float_0_0_0, 0), (self.blocks_float_to_complex_0, 0))
        self.connect((self.blocks_char_to_float_0_0_0, 0), (self.qtgui_time_sink_x_0, 1))
        self.connect((self.blocks_char_to_float_0_0_0_0, 0), (self.blocks_float_to_complex_0_0, 0))
        self.connect((self.blocks_char_to_float_0_0_0_0, 0), (self.qtgui_time_sink_x_0, 3))
        self.connect((self.blocks_char_to_float_0_0_0_0_0, 0), (self.qtgui_time_sink_x_0_0, 2))
        self.connect((self.blocks_char_to_float_0_0_0_0_0_0, 0), (self.qtgui_time_sink_x_1, 0))
        self.connect((self.blocks_char_to_float_0_0_0_0_1, 0), (self.qtgui_time_sink_x_0_1, 1))
        self.connect((self.blocks_char_to_float_0_0_0_1, 0), (self.qtgui_time_sink_x_0_0, 0))
        self.connect((self.blocks_char_to_float_0_0_0_1_0, 0), (self.qtgui_time_sink_x_0_1, 3))
        self.connect((self.blocks_char_to_float_0_0_0_2, 0), (self.qtgui_time_sink_x_0_0, 4))
        self.connect((self.blocks_char_to_float_0_0_1, 0), (self.qtgui_time_sink_x_0, 2))
        self.connect((self.blocks_char_to_float_0_0_1_0, 0), (self.qtgui_time_sink_x_0_0, 1))
        self.connect((self.blocks_char_to_float_0_0_1_0_0, 0), (self.qtgui_time_sink_x_0_1, 4))
        self.connect((self.blocks_char_to_float_0_0_1_1, 0), (self.qtgui_time_sink_x_0_1, 0))
        self.connect((self.blocks_char_to_float_0_0_2, 0), (self.qtgui_time_sink_x_0, 4))
        self.connect((self.blocks_char_to_float_0_0_2_0, 0), (self.qtgui_time_sink_x_0_1, 2))
        self.connect((self.blocks_char_to_float_0_0_3, 0), (self.qtgui_time_sink_x_0_0, 3))
        self.connect((self.blocks_complex_to_mag_squared_0, 0), (self.blocks_vector_to_stream_0_0_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0, 0), (self.blocks_vector_to_stream_0_0_0_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_0, 0), (self.blocks_vector_to_stream_0_0_0_1, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_0_0, 0), (self.blocks_vector_to_stream_0_0_0_0_1, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_0_0_0, 0), (self.blocks_vector_to_stream_0_0_0_0_0_1, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_0_0_0_0, 0), (self.blocks_vector_to_stream_0_0_0_0_0_0_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_0_1, 0), (self.blocks_vector_to_stream_0_0_0_3, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_0_1_0, 0), (self.blocks_vector_to_stream_0_0_0_2_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_1, 0), (self.blocks_vector_to_stream_0_0_0_2, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_1_0, 0), (self.blocks_vector_to_stream_0_0_0_1_1, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_1_0_0, 0), (self.blocks_vector_to_stream_0_0_0_1_0_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_0_2, 0), (self.blocks_vector_to_stream_0_0_0_0_0_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_1, 0), (self.blocks_vector_to_stream_0_0_0_0_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_1_0, 0), (self.blocks_vector_to_stream_0_0_0_0_2, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_1_0_0, 0), (self.blocks_vector_to_stream_0_0_0_0_1_0, 0))
        self.connect((self.blocks_complex_to_mag_squared_0_2, 0), (self.blocks_vector_to_stream_0_0_0_1_0, 0))
        self.connect((self.blocks_float_to_complex_0, 0), (self.blocks_selector_0, 1))
        self.connect((self.blocks_float_to_complex_0_0, 0), (self.blocks_selector_0_0, 1))
        self.connect((self.blocks_multiply_xx_0, 0), (self.blocks_selector_0_0, 0))
        self.connect((self.blocks_multiply_xx_0, 0), (self.qtgui_freq_sink_x_0_16, 2))
        self.connect((self.blocks_peak_detector_xb_0_0_0, 0), (self.blocks_char_to_float_0_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0, 0), (self.blocks_char_to_float_0_0_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_0, 0), (self.blocks_char_to_float_0_0_0_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_0_0, 0), (self.blocks_char_to_float_0_0_0_0_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_0_0_0, 0), (self.blocks_char_to_float_0_0_0_0_0_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_0_1, 0), (self.blocks_char_to_float_0_0_0_0_1, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_1, 0), (self.blocks_char_to_float_0_0_0_1, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_1_0, 0), (self.blocks_char_to_float_0_0_0_1_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_0_2, 0), (self.blocks_char_to_float_0_0_0_2, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_1, 0), (self.blocks_char_to_float_0_0_1, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_1_0, 0), (self.blocks_char_to_float_0_0_1_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_1_0_0, 0), (self.blocks_char_to_float_0_0_1_0_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_1_1, 0), (self.blocks_char_to_float_0_0_1_1, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_2, 0), (self.blocks_char_to_float_0_0_2, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_2_0, 0), (self.blocks_char_to_float_0_0_2_0, 0))
        self.connect((self.blocks_peak_detector_xb_0_0_0_3, 0), (self.blocks_char_to_float_0_0_3, 0))
        self.connect((self.blocks_selector_0, 0), (self.qtgui_time_sink_x_3, 0))
        self.connect((self.blocks_selector_0_0, 0), (self.qtgui_freq_sink_x_0_16, 1))
        self.connect((self.blocks_selector_0_0, 0), (self.qtgui_time_sink_x_3, 1))
        self.connect((self.blocks_stream_to_vector_0, 0), (self.fft_vxx_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0, 0), (self.fft_vxx_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_0, 0), (self.fft_vxx_0_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_0_0, 0), (self.fft_vxx_0_0_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_0_0_0, 0), (self.fft_vxx_0_0_0_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_0_0_0_0, 0), (self.fft_vxx_0_0_0_0_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_0_1, 0), (self.fft_vxx_0_0_0_1, 0))
        self.connect((self.blocks_stream_to_vector_0_0_0_1_0, 0), (self.fft_vxx_0_0_0_1_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_1, 0), (self.fft_vxx_0_0_1, 0))
        self.connect((self.blocks_stream_to_vector_0_0_1_0, 0), (self.fft_vxx_0_0_1_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_1_0_0, 0), (self.fft_vxx_0_0_1_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_0_2, 0), (self.fft_vxx_0_0_2, 0))
        self.connect((self.blocks_stream_to_vector_0_1, 0), (self.fft_vxx_0_1, 0))
        self.connect((self.blocks_stream_to_vector_0_1_0, 0), (self.fft_vxx_0_1_0, 0))
        self.connect((self.blocks_stream_to_vector_0_1_0_0, 0), (self.fft_vxx_0_1_0_0, 0))
        self.connect((self.blocks_stream_to_vector_0_2, 0), (self.fft_vxx_0_2, 0))
        self.connect((self.blocks_throttle_0, 0), (self.qtgui_freq_sink_x_0, 0))
        self.connect((self.blocks_throttle_0, 0), (self.rational_resampler_xxx_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0, 0), (self.blocks_peak_detector_xb_0_0_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0, 0), (self.blocks_peak_detector_xb_0_0_0_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_0, 0), (self.blocks_peak_detector_xb_0_0_0_0_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_0_0, 0), (self.blocks_peak_detector_xb_0_0_0_0_0_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_0_0_0, 0), (self.blocks_peak_detector_xb_0_0_0_0_0_0_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_0_1, 0), (self.blocks_peak_detector_xb_0_0_0_0_0_1, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_1, 0), (self.blocks_peak_detector_xb_0_0_0_0_1, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_1_0, 0), (self.blocks_peak_detector_xb_0_0_0_0_1_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_0_2, 0), (self.blocks_peak_detector_xb_0_0_0_0_2, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_1, 0), (self.blocks_peak_detector_xb_0_0_0_1, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_1_0, 0), (self.blocks_peak_detector_xb_0_0_0_1_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_1_0_0, 0), (self.blocks_peak_detector_xb_0_0_0_1_0_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_1_1, 0), (self.blocks_peak_detector_xb_0_0_0_1_1, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_2, 0), (self.blocks_peak_detector_xb_0_0_0_2, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_2_0, 0), (self.blocks_peak_detector_xb_0_0_0_2_0, 0))
        self.connect((self.blocks_vector_to_stream_0_0_0_3, 0), (self.blocks_peak_detector_xb_0_0_0_3, 0))
        self.connect((self.epy_block_dynamic_router, 0), (self.pfb_synthesizer_ccf_0, 0))
        self.connect((self.epy_block_dynamic_router, 2), (self.pfb_synthesizer_ccf_0, 2))
        self.connect((self.epy_block_dynamic_router, 12), (self.pfb_synthesizer_ccf_0, 12))
        self.connect((self.epy_block_dynamic_router, 10), (self.pfb_synthesizer_ccf_0, 10))
        self.connect((self.epy_block_dynamic_router, 13), (self.pfb_synthesizer_ccf_0, 13))
        self.connect((self.epy_block_dynamic_router, 15), (self.pfb_synthesizer_ccf_0, 15))
        self.connect((self.epy_block_dynamic_router, 11), (self.pfb_synthesizer_ccf_0, 11))
        self.connect((self.epy_block_dynamic_router, 3), (self.pfb_synthesizer_ccf_0, 3))
        self.connect((self.epy_block_dynamic_router, 4), (self.pfb_synthesizer_ccf_0, 4))
        self.connect((self.epy_block_dynamic_router, 6), (self.pfb_synthesizer_ccf_0, 6))
        self.connect((self.epy_block_dynamic_router, 14), (self.pfb_synthesizer_ccf_0, 14))
        self.connect((self.epy_block_dynamic_router, 7), (self.pfb_synthesizer_ccf_0, 7))
        self.connect((self.epy_block_dynamic_router, 1), (self.pfb_synthesizer_ccf_0, 1))
        self.connect((self.epy_block_dynamic_router, 8), (self.pfb_synthesizer_ccf_0, 8))
        self.connect((self.epy_block_dynamic_router, 5), (self.pfb_synthesizer_ccf_0, 5))
        self.connect((self.epy_block_dynamic_router, 9), (self.pfb_synthesizer_ccf_0, 9))
        self.connect((self.fft_vxx_0, 0), (self.blocks_complex_to_mag_squared_0, 0))
        self.connect((self.fft_vxx_0_0, 0), (self.blocks_complex_to_mag_squared_0_0, 0))
        self.connect((self.fft_vxx_0_0_0, 0), (self.blocks_complex_to_mag_squared_0_0_0, 0))
        self.connect((self.fft_vxx_0_0_0_0, 0), (self.blocks_complex_to_mag_squared_0_0_0_0, 0))
        self.connect((self.fft_vxx_0_0_0_0_0, 0), (self.blocks_complex_to_mag_squared_0_0_0_0_0, 0))
        self.connect((self.fft_vxx_0_0_0_0_0_0, 0), (self.blocks_complex_to_mag_squared_0_0_0_0_0_0, 0))
        self.connect((self.fft_vxx_0_0_0_1, 0), (self.blocks_complex_to_mag_squared_0_0_0_1, 0))
        self.connect((self.fft_vxx_0_0_0_1_0, 0), (self.blocks_complex_to_mag_squared_0_0_0_1_0, 0))
        self.connect((self.fft_vxx_0_0_1, 0), (self.blocks_complex_to_mag_squared_0_0_1, 0))
        self.connect((self.fft_vxx_0_0_1_0, 0), (self.blocks_complex_to_mag_squared_0_0_1_0, 0))
        self.connect((self.fft_vxx_0_0_1_0_0, 0), (self.blocks_complex_to_mag_squared_0_0_1_0_0, 0))
        self.connect((self.fft_vxx_0_0_2, 0), (self.blocks_complex_to_mag_squared_0_0_2, 0))
        self.connect((self.fft_vxx_0_1, 0), (self.blocks_complex_to_mag_squared_0_1, 0))
        self.connect((self.fft_vxx_0_1_0, 0), (self.blocks_complex_to_mag_squared_0_1_0, 0))
        self.connect((self.fft_vxx_0_1_0_0, 0), (self.blocks_complex_to_mag_squared_0_1_0_0, 0))
        self.connect((self.fft_vxx_0_2, 0), (self.blocks_complex_to_mag_squared_0_2, 0))
        self.connect((self.pfb_channelizer_ccf_0, 3), (self.blocks_multiply_xx_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 1), (self.blocks_selector_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 0), (self.blocks_stream_to_vector_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 1), (self.blocks_stream_to_vector_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 2), (self.blocks_stream_to_vector_0_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 5), (self.blocks_stream_to_vector_0_0_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 11), (self.blocks_stream_to_vector_0_0_0_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 15), (self.blocks_stream_to_vector_0_0_0_0_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 8), (self.blocks_stream_to_vector_0_0_0_1, 0))
        self.connect((self.pfb_channelizer_ccf_0, 12), (self.blocks_stream_to_vector_0_0_0_1_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 4), (self.blocks_stream_to_vector_0_0_1, 0))
        self.connect((self.pfb_channelizer_ccf_0, 10), (self.blocks_stream_to_vector_0_0_1_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 14), (self.blocks_stream_to_vector_0_0_1_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 7), (self.blocks_stream_to_vector_0_0_2, 0))
        self.connect((self.pfb_channelizer_ccf_0, 3), (self.blocks_stream_to_vector_0_1, 0))
        self.connect((self.pfb_channelizer_ccf_0, 9), (self.blocks_stream_to_vector_0_1_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 13), (self.blocks_stream_to_vector_0_1_0_0, 0))
        self.connect((self.pfb_channelizer_ccf_0, 6), (self.blocks_stream_to_vector_0_2, 0))
        self.connect((self.pfb_channelizer_ccf_0, 0), (self.epy_block_dynamic_router, 0))
        self.connect((self.pfb_channelizer_ccf_0, 4), (self.epy_block_dynamic_router, 4))
        self.connect((self.pfb_channelizer_ccf_0, 15), (self.epy_block_dynamic_router, 15))
        self.connect((self.pfb_channelizer_ccf_0, 7), (self.epy_block_dynamic_router, 7))
        self.connect((self.pfb_channelizer_ccf_0, 12), (self.epy_block_dynamic_router, 12))
        self.connect((self.pfb_channelizer_ccf_0, 3), (self.epy_block_dynamic_router, 3))
        self.connect((self.pfb_channelizer_ccf_0, 2), (self.epy_block_dynamic_router, 2))
        self.connect((self.pfb_channelizer_ccf_0, 5), (self.epy_block_dynamic_router, 5))
        self.connect((self.pfb_channelizer_ccf_0, 8), (self.epy_block_dynamic_router, 8))
        self.connect((self.pfb_channelizer_ccf_0, 6), (self.epy_block_dynamic_router, 6))
        self.connect((self.pfb_channelizer_ccf_0, 11), (self.epy_block_dynamic_router, 11))
        self.connect((self.pfb_channelizer_ccf_0, 14), (self.epy_block_dynamic_router, 14))
        self.connect((self.pfb_channelizer_ccf_0, 13), (self.epy_block_dynamic_router, 13))
        self.connect((self.pfb_channelizer_ccf_0, 10), (self.epy_block_dynamic_router, 10))
        self.connect((self.pfb_channelizer_ccf_0, 1), (self.epy_block_dynamic_router, 1))
        self.connect((self.pfb_channelizer_ccf_0, 9), (self.epy_block_dynamic_router, 9))
        self.connect((self.pfb_channelizer_ccf_0, 3), (self.qtgui_freq_sink_x_0_16, 0))
        self.connect((self.pfb_synthesizer_ccf_0, 0), (self.qtgui_freq_sink_x_dynamic, 0))
        self.connect((self.pfb_synthesizer_ccf_0, 0), (self.qtgui_time_sink_x_dynamic, 0))
        self.connect((self.rational_resampler_xxx_0, 0), (self.pfb_channelizer_ccf_0, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "channelizer_trails")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_samp_rate(self):
        return self.samp_rate

    def set_samp_rate(self, samp_rate):
        self.samp_rate = samp_rate
        self.set_chan_rate(self.samp_rate*self.interp/self.decim/self.nchans)
        self.set_chan_taps(firdes.low_pass(1.0, self.samp_rate, 0.490e6, 9e3, window.WIN_HAMMING))
        self.analog_sig_source_x_0.set_sampling_freq(self.samp_rate)
        self.analog_sig_source_x_0_0.set_sampling_freq(self.samp_rate)
        self.analog_sig_source_x_0_1.set_sampling_freq(self.samp_rate)
        self.blocks_throttle_0.set_sample_rate(self.samp_rate)
        self.qtgui_freq_sink_x_0.set_frequency_range(0, self.samp_rate)
        self.qtgui_freq_sink_x_0_16.set_frequency_range(0, self.samp_rate)
        self.qtgui_time_sink_x_0.set_samp_rate(self.samp_rate)
        self.qtgui_time_sink_x_0_0.set_samp_rate(self.samp_rate)
        self.qtgui_time_sink_x_0_1.set_samp_rate(self.samp_rate)
        self.qtgui_time_sink_x_1.set_samp_rate(self.samp_rate)
        self.qtgui_time_sink_x_3.set_samp_rate(self.samp_rate)
        self.qtgui_time_sink_x_dynamic.set_samp_rate(self.samp_rate)
        self.qtgui_freq_sink_x_dynamic.set_frequency_range(0, self.samp_rate)

    def get_nchans(self):
        return self.nchans

    def set_nchans(self, nchans):
        self.nchans = nchans
        self.set_chan_rate(self.samp_rate*self.interp/self.decim/self.nchans)

    def get_interp(self):
        return self.interp

    def set_interp(self, interp):
        self.interp = interp
        self.set_chan_rate(self.samp_rate*self.interp/self.decim/self.nchans)

    def get_decim(self):
        return self.decim

    def set_decim(self, decim):
        self.decim = decim
        self.set_chan_rate(self.samp_rate*self.interp/self.decim/self.nchans)

    def get_tone_amp(self):
        return self.tone_amp

    def set_tone_amp(self, tone_amp):
        self.tone_amp = tone_amp
        self.analog_sig_source_x_0.set_amplitude(self.tone_amp)
        self.analog_sig_source_x_0_0.set_amplitude(self.tone_amp)
        self.analog_sig_source_x_0_1.set_amplitude(self.tone_amp)

    def get_noise_amp(self):
        return self.noise_amp

    def set_noise_amp(self, noise_amp):
        self.noise_amp = noise_amp
        self.analog_noise_source_x_0.set_amplitude(self.noise_amp)

    def get_input_freq2(self):
        return self.input_freq2

    def set_input_freq2(self, input_freq2):
        self.input_freq2 = input_freq2
        self.analog_sig_source_x_0_0.set_frequency(self.input_freq2)

    def get_input_freq(self):
        return self.input_freq

    def set_input_freq(self, input_freq):
        self.input_freq = input_freq
        self.analog_sig_source_x_0.set_frequency(self.input_freq)
        self.analog_sig_source_x_0_1.set_frequency(self.input_freq)

    def get_fft_len(self):
        return self.fft_len

    def set_fft_len(self, fft_len):
        self.fft_len = fft_len
        self.epy_block_dynamic_router.fft_len = self.fft_len

    def get_chan_taps(self):
        return self.chan_taps

    def set_chan_taps(self, chan_taps):
        self.chan_taps = chan_taps
        self.pfb_channelizer_ccf_0.set_taps(self.chan_taps)
        self.pfb_synthesizer_ccf_0.set_taps([16 * x for x in self.chan_taps])

    def get_chan_rate(self):
        return self.chan_rate

    def set_chan_rate(self, chan_rate):
        self.chan_rate = chan_rate
        self.epy_block_dynamic_router.chan_rate = self.chan_rate




def main(top_block_cls=channelizer_trails, options=None):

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
