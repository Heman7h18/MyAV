#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: v4.5 gated channelizer -- validation (2 antennas). Start/Stop/bandwidth also affect a running DMR decoder
# Author: HemP
# Description: Per-channel power, selected-channel spectrum, host status and live controls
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
from gnuradio import eng_notation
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
from gnuradio import zeromq
from gnuradio.qtgui import Range, RangeWidget
from PyQt5 import QtCore
import time
import threading



from gnuradio import qtgui

class chan16_v45_validate(gr.top_block, Qt.QWidget):

    def __init__(self, ant_a=0, ant_b=2, ctl='tcp://127.0.0.1:5560', data_a='tcp://127.0.0.1:5555', data_b='tcp://127.0.0.1:5556', lo=446105006, meta='tcp://127.0.0.1:5561'):
        gr.top_block.__init__(self, "v4.5 gated channelizer -- validation (2 antennas). Start/Stop/bandwidth also affect a running DMR decoder", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("v4.5 gated channelizer -- validation (2 antennas). Start/Stop/bandwidth also affect a running DMR decoder")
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

        self.settings = Qt.QSettings("GNU Radio", "chan16_v45_validate")

        try:
            if StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
                self.restoreGeometry(self.settings.value("geometry").toByteArray())
            else:
                self.restoreGeometry(self.settings.value("geometry"))
        except:
            pass

        ##################################################
        # Parameters
        ##################################################
        self.ant_a = ant_a
        self.ant_b = ant_b
        self.ctl = ctl
        self.data_a = data_a
        self.data_b = data_b
        self.lo = lo
        self.meta = meta

        ##################################################
        # Variables
        ##################################################
        self.bw_b = bw_b = 200e3
        self.bw_a = bw_a = 200e3
        self.st_b = st_b = 'waiting for the host...'
        self.st_a = st_a = 'waiting for the host...'
        self.spacing_b = spacing_b = bw_b / 16.0
        self.spacing_a = spacing_a = bw_a / 16.0
        self.sel_b = sel_b = 0
        self.sel_a = sel_a = 0
        self.ev_b = ev_b = ''
        self.ev_a = ev_a = ''
        self.al_b = al_b = ''
        self.al_a = al_a = ''
        self.thr_b = thr_b = 9.0
        self.thr_a = thr_a = 9.0
        self.stop_b = stop_b = 0
        self.stop_a = stop_a = 0
        self.start_b = start_b = 0
        self.start_a = start_a = 0
        self.reset_b = reset_b = 0
        self.reset_a = reset_a = 0
        self.resend_b = resend_b = 0
        self.resend_a = resend_a = 0
        self.lbl_ev_b = lbl_ev_b = ev_b
        self.lbl_ev_a = lbl_ev_a = ev_a
        self.lbl_b = lbl_b = st_b
        self.lbl_al_b = lbl_al_b = al_b
        self.lbl_al_a = lbl_al_a = al_a
        self.lbl_a = lbl_a = st_a
        self.keep_n_b = keep_n_b = max(1, int(bw_b / 8.0 / 10.0))
        self.keep_n_a = keep_n_a = max(1, int(bw_a / 8.0 / 10.0))
        self.fc_b = fc_b = lo + (sel_b if sel_b < 8 else sel_b - 16) * spacing_b
        self.fc_a = fc_a = lo + (sel_a if sel_a < 8 else sel_a - 16) * spacing_a
        self.ch_rate_b = ch_rate_b = 2.0 * bw_b / 16.0
        self.ch_rate_a = ch_rate_a = 2.0 * bw_a / 16.0

        ##################################################
        # Blocks
        ##################################################
        self._sel_b_range = Range(0, 15, 1, 0, 150)
        self._sel_b_win = RangeWidget(self._sel_b_range, self.set_sel_b, "B (2nd --ant) channel to inspect", "counter_slider", int, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._sel_b_win, 11, 1, 1, 1)
        for r in range(11, 12):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._sel_a_range = Range(0, 15, 1, 0, 150)
        self._sel_a_win = RangeWidget(self._sel_a_range, self.set_sel_a, "A (1st --ant) channel to inspect", "counter_slider", int, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._sel_a_win, 11, 0, 1, 1)
        for r in range(11, 12):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.zmq_b = zeromq.sub_source(gr.sizeof_gr_complex, 1, data_b, 100, False, 64, '')
        self.zmq_a = zeromq.sub_source(gr.sizeof_gr_complex, 1, data_a, 100, False, 64, '')
        self._thr_b_range = Range(6.0, 24.0, 0.5, 9.0, 150)
        self._thr_b_win = RangeWidget(self._thr_b_range, self.set_thr_b, "B (2nd --ant) threshold [dB over floor]", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thr_b_win, 9, 1, 1, 1)
        for r in range(9, 10):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._thr_a_range = Range(6.0, 24.0, 0.5, 9.0, 150)
        self._thr_a_win = RangeWidget(self._thr_a_range, self.set_thr_a, "A (1st --ant) threshold [dB over floor]", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thr_a_win, 9, 0, 1, 1)
        for r in range(9, 10):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        _stop_b_push_button = Qt.QPushButton('B (2nd --ant) Stop')
        _stop_b_push_button = Qt.QPushButton('B (2nd --ant) Stop')
        self._stop_b_choices = {'Pressed': 1, 'Released': 0}
        _stop_b_push_button.pressed.connect(lambda: self.set_stop_b(self._stop_b_choices['Pressed']))
        _stop_b_push_button.released.connect(lambda: self.set_stop_b(self._stop_b_choices['Released']))
        self.top_grid_layout.addWidget(_stop_b_push_button, 13, 1, 1, 1)
        for r in range(13, 14):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _stop_a_push_button = Qt.QPushButton('A (1st --ant) Stop')
        _stop_a_push_button = Qt.QPushButton('A (1st --ant) Stop')
        self._stop_a_choices = {'Pressed': 1, 'Released': 0}
        _stop_a_push_button.pressed.connect(lambda: self.set_stop_a(self._stop_a_choices['Pressed']))
        _stop_a_push_button.released.connect(lambda: self.set_stop_a(self._stop_a_choices['Released']))
        self.top_grid_layout.addWidget(_stop_a_push_button, 13, 0, 1, 1)
        for r in range(13, 14):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        _start_b_push_button = Qt.QPushButton('B (2nd --ant) Start (stop, drain, reset, start)')
        _start_b_push_button = Qt.QPushButton('B (2nd --ant) Start (stop, drain, reset, start)')
        self._start_b_choices = {'Pressed': 1, 'Released': 0}
        _start_b_push_button.pressed.connect(lambda: self.set_start_b(self._start_b_choices['Pressed']))
        _start_b_push_button.released.connect(lambda: self.set_start_b(self._start_b_choices['Released']))
        self.top_grid_layout.addWidget(_start_b_push_button, 12, 1, 1, 1)
        for r in range(12, 13):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _start_a_push_button = Qt.QPushButton('A (1st --ant) Start (stop, drain, reset, start)')
        _start_a_push_button = Qt.QPushButton('A (1st --ant) Start (stop, drain, reset, start)')
        self._start_a_choices = {'Pressed': 1, 'Released': 0}
        _start_a_push_button.pressed.connect(lambda: self.set_start_a(self._start_a_choices['Pressed']))
        _start_a_push_button.released.connect(lambda: self.set_start_a(self._start_a_choices['Released']))
        self.top_grid_layout.addWidget(_start_a_push_button, 12, 0, 1, 1)
        for r in range(12, 13):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        def _st_b_probe():
          while True:

            val = self.v45_b.status()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st_b,val))
              except AttributeError:
                self.set_st_b(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st_b_thread = threading.Thread(target=_st_b_probe)
        _st_b_thread.daemon = True
        _st_b_thread.start()
        def _st_a_probe():
          while True:

            val = self.v45_a.status()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st_a,val))
              except AttributeError:
                self.set_st_a(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st_a_thread = threading.Thread(target=_st_a_probe)
        _st_a_thread.daemon = True
        _st_a_thread.start()
        self.spec_b = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_b, #fc
            ch_rate_b, #bw
            'B (2nd --ant) selected channel', #name
            1,
            None # parent
        )
        self.spec_b.set_update_time(0.25)
        self.spec_b.set_y_axis(-140, 10)
        self.spec_b.set_y_label('Relative Gain', 'dB')
        self.spec_b.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.spec_b.enable_autoscale(False)
        self.spec_b.enable_grid(True)
        self.spec_b.set_fft_average(0.2)
        self.spec_b.enable_axis_labels(True)
        self.spec_b.enable_control_panel(False)
        self.spec_b.set_fft_window_normalized(False)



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
                self.spec_b.set_line_label(i, "Data {0}".format(i))
            else:
                self.spec_b.set_line_label(i, labels[i])
            self.spec_b.set_line_width(i, widths[i])
            self.spec_b.set_line_color(i, colors[i])
            self.spec_b.set_line_alpha(i, alphas[i])

        self._spec_b_win = sip.wrapinstance(self.spec_b.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._spec_b_win, 7, 1, 2, 1)
        for r in range(7, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.spec_a_0_1 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_a, #fc
            ch_rate_a, #bw
            'A (1st --ant) img', #name
            8,
            None # parent
        )
        self.spec_a_0_1.set_update_time(0.25)
        self.spec_a_0_1.set_y_axis(-140, 10)
        self.spec_a_0_1.set_y_label('Relative Gain', 'dB')
        self.spec_a_0_1.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.spec_a_0_1.enable_autoscale(False)
        self.spec_a_0_1.enable_grid(True)
        self.spec_a_0_1.set_fft_average(0.2)
        self.spec_a_0_1.enable_axis_labels(True)
        self.spec_a_0_1.enable_control_panel(False)
        self.spec_a_0_1.set_fft_window_normalized(False)



        labels = ['', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(8):
            if len(labels[i]) == 0:
                self.spec_a_0_1.set_line_label(i, "Data {0}".format(i))
            else:
                self.spec_a_0_1.set_line_label(i, labels[i])
            self.spec_a_0_1.set_line_width(i, widths[i])
            self.spec_a_0_1.set_line_color(i, colors[i])
            self.spec_a_0_1.set_line_alpha(i, alphas[i])

        self._spec_a_0_1_win = sip.wrapinstance(self.spec_a_0_1.qwidget(), Qt.QWidget)
        self.top_layout.addWidget(self._spec_a_0_1_win)
        self.spec_a_0_0 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_a, #fc
            ch_rate_a, #bw
            'B (2st --ant) ', #name
            8,
            None # parent
        )
        self.spec_a_0_0.set_update_time(0.25)
        self.spec_a_0_0.set_y_axis(-140, 10)
        self.spec_a_0_0.set_y_label('Relative Gain', 'dB')
        self.spec_a_0_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.spec_a_0_0.enable_autoscale(False)
        self.spec_a_0_0.enable_grid(True)
        self.spec_a_0_0.set_fft_average(0.2)
        self.spec_a_0_0.enable_axis_labels(True)
        self.spec_a_0_0.enable_control_panel(False)
        self.spec_a_0_0.set_fft_window_normalized(False)



        labels = ['', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(8):
            if len(labels[i]) == 0:
                self.spec_a_0_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.spec_a_0_0.set_line_label(i, labels[i])
            self.spec_a_0_0.set_line_width(i, widths[i])
            self.spec_a_0_0.set_line_color(i, colors[i])
            self.spec_a_0_0.set_line_alpha(i, alphas[i])

        self._spec_a_0_0_win = sip.wrapinstance(self.spec_a_0_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._spec_a_0_0_win, 22, 0, 2, 1)
        for r in range(22, 24):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.spec_a_0 = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_a, #fc
            ch_rate_a, #bw
            'A (1st --ant) ', #name
            8,
            None # parent
        )
        self.spec_a_0.set_update_time(0.25)
        self.spec_a_0.set_y_axis(-140, 10)
        self.spec_a_0.set_y_label('Relative Gain', 'dB')
        self.spec_a_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.spec_a_0.enable_autoscale(False)
        self.spec_a_0.enable_grid(True)
        self.spec_a_0.set_fft_average(0.2)
        self.spec_a_0.enable_axis_labels(True)
        self.spec_a_0.enable_control_panel(False)
        self.spec_a_0.set_fft_window_normalized(False)



        labels = ['', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(8):
            if len(labels[i]) == 0:
                self.spec_a_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.spec_a_0.set_line_label(i, labels[i])
            self.spec_a_0.set_line_width(i, widths[i])
            self.spec_a_0.set_line_color(i, colors[i])
            self.spec_a_0.set_line_alpha(i, alphas[i])

        self._spec_a_0_win = sip.wrapinstance(self.spec_a_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._spec_a_0_win, 20, 0, 2, 1)
        for r in range(20, 22):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.spec_a = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_a, #fc
            ch_rate_a, #bw
            'A (1st --ant) selected channel', #name
            1,
            None # parent
        )
        self.spec_a.set_update_time(0.25)
        self.spec_a.set_y_axis(-140, 10)
        self.spec_a.set_y_label('Relative Gain', 'dB')
        self.spec_a.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.spec_a.enable_autoscale(False)
        self.spec_a.enable_grid(True)
        self.spec_a.set_fft_average(0.2)
        self.spec_a.enable_axis_labels(True)
        self.spec_a.enable_control_panel(False)
        self.spec_a.set_fft_window_normalized(False)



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
                self.spec_a.set_line_label(i, "Data {0}".format(i))
            else:
                self.spec_a.set_line_label(i, labels[i])
            self.spec_a.set_line_width(i, widths[i])
            self.spec_a.set_line_color(i, colors[i])
            self.spec_a.set_line_alpha(i, alphas[i])

        self._spec_a_win = sip.wrapinstance(self.spec_a.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._spec_a_win, 7, 0, 2, 1)
        for r in range(7, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        _reset_b_push_button = Qt.QPushButton('B (2nd --ant) Reset (only while stopped)')
        _reset_b_push_button = Qt.QPushButton('B (2nd --ant) Reset (only while stopped)')
        self._reset_b_choices = {'Pressed': 1, 'Released': 0}
        _reset_b_push_button.pressed.connect(lambda: self.set_reset_b(self._reset_b_choices['Pressed']))
        _reset_b_push_button.released.connect(lambda: self.set_reset_b(self._reset_b_choices['Released']))
        self.top_grid_layout.addWidget(_reset_b_push_button, 14, 1, 1, 1)
        for r in range(14, 15):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _reset_a_push_button = Qt.QPushButton('A (1st --ant) Reset (only while stopped)')
        _reset_a_push_button = Qt.QPushButton('A (1st --ant) Reset (only while stopped)')
        self._reset_a_choices = {'Pressed': 1, 'Released': 0}
        _reset_a_push_button.pressed.connect(lambda: self.set_reset_a(self._reset_a_choices['Pressed']))
        _reset_a_push_button.released.connect(lambda: self.set_reset_a(self._reset_a_choices['Released']))
        self.top_grid_layout.addWidget(_reset_a_push_button, 14, 0, 1, 1)
        for r in range(14, 15):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        _resend_b_push_button = Qt.QPushButton('B (2nd --ant) Resend threshold + bandwidth')
        _resend_b_push_button = Qt.QPushButton('B (2nd --ant) Resend threshold + bandwidth')
        self._resend_b_choices = {'Pressed': 1, 'Released': 0}
        _resend_b_push_button.pressed.connect(lambda: self.set_resend_b(self._resend_b_choices['Pressed']))
        _resend_b_push_button.released.connect(lambda: self.set_resend_b(self._resend_b_choices['Released']))
        self.top_grid_layout.addWidget(_resend_b_push_button, 15, 1, 1, 1)
        for r in range(15, 16):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _resend_a_push_button = Qt.QPushButton('A (1st --ant) Resend threshold + bandwidth')
        _resend_a_push_button = Qt.QPushButton('A (1st --ant) Resend threshold + bandwidth')
        self._resend_a_choices = {'Pressed': 1, 'Released': 0}
        _resend_a_push_button.pressed.connect(lambda: self.set_resend_a(self._resend_a_choices['Pressed']))
        _resend_a_push_button.released.connect(lambda: self.set_resend_a(self._resend_a_choices['Released']))
        self.top_grid_layout.addWidget(_resend_a_push_button, 15, 0, 1, 1)
        for r in range(15, 16):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_time_sink_x_0_0 = qtgui.time_sink_c(
            1024, #size
            ch_rate_a, #samp_rate
            "ant 1", #name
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


        for i in range(10):
            if len(labels[i]) == 0:
                if (i % 2 == 0):
                    self.qtgui_time_sink_x_0_0.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.qtgui_time_sink_x_0_0.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.qtgui_time_sink_x_0_0.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_0_0.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_0_0.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_0_0.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_0_0.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_0_0.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_0_0_win = sip.wrapinstance(self.qtgui_time_sink_x_0_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_time_sink_x_0_0_win, 22, 1, 2, 1)
        for r in range(22, 24):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_time_sink_x_0 = qtgui.time_sink_c(
            1024, #size
            ch_rate_a, #samp_rate
            "ant 1", #name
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


        for i in range(10):
            if len(labels[i]) == 0:
                if (i % 2 == 0):
                    self.qtgui_time_sink_x_0.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.qtgui_time_sink_x_0.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.qtgui_time_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_0.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_0.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_0.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_0.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_0.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_0_win = sip.wrapinstance(self.qtgui_time_sink_x_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_time_sink_x_0_win, 20, 1, 2, 1)
        for r in range(20, 22):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_ev_b_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_ev_b_formatter = None
        else:
            self._lbl_ev_b_formatter = lambda x: str(x)

        self._lbl_ev_b_tool_bar.addWidget(Qt.QLabel("B last"))
        self._lbl_ev_b_label = Qt.QLabel(str(self._lbl_ev_b_formatter(self.lbl_ev_b)))
        self._lbl_ev_b_tool_bar.addWidget(self._lbl_ev_b_label)
        self.top_grid_layout.addWidget(self._lbl_ev_b_tool_bar, 5, 0, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_ev_a_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_ev_a_formatter = None
        else:
            self._lbl_ev_a_formatter = lambda x: str(x)

        self._lbl_ev_a_tool_bar.addWidget(Qt.QLabel("A last"))
        self._lbl_ev_a_label = Qt.QLabel(str(self._lbl_ev_a_formatter(self.lbl_ev_a)))
        self._lbl_ev_a_tool_bar.addWidget(self._lbl_ev_a_label)
        self.top_grid_layout.addWidget(self._lbl_ev_a_tool_bar, 2, 0, 1, 2)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_b_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_b_formatter = None
        else:
            self._lbl_b_formatter = lambda x: str(x)

        self._lbl_b_tool_bar.addWidget(Qt.QLabel("B"))
        self._lbl_b_label = Qt.QLabel(str(self._lbl_b_formatter(self.lbl_b)))
        self._lbl_b_tool_bar.addWidget(self._lbl_b_label)
        self.top_grid_layout.addWidget(self._lbl_b_tool_bar, 3, 0, 1, 2)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_al_b_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_al_b_formatter = None
        else:
            self._lbl_al_b_formatter = lambda x: str(x)

        self._lbl_al_b_tool_bar.addWidget(Qt.QLabel("B alerts"))
        self._lbl_al_b_label = Qt.QLabel(str(self._lbl_al_b_formatter(self.lbl_al_b)))
        self._lbl_al_b_tool_bar.addWidget(self._lbl_al_b_label)
        self.top_grid_layout.addWidget(self._lbl_al_b_tool_bar, 4, 0, 1, 2)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_al_a_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_al_a_formatter = None
        else:
            self._lbl_al_a_formatter = lambda x: str(x)

        self._lbl_al_a_tool_bar.addWidget(Qt.QLabel("A alerts"))
        self._lbl_al_a_label = Qt.QLabel(str(self._lbl_al_a_formatter(self.lbl_al_a)))
        self._lbl_al_a_tool_bar.addWidget(self._lbl_al_a_label)
        self.top_grid_layout.addWidget(self._lbl_al_a_tool_bar, 1, 0, 1, 2)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_a_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_a_formatter = None
        else:
            self._lbl_a_formatter = lambda x: str(x)

        self._lbl_a_tool_bar.addWidget(Qt.QLabel("A"))
        self._lbl_a_label = Qt.QLabel(str(self._lbl_a_formatter(self.lbl_a)))
        self._lbl_a_tool_bar.addWidget(self._lbl_a_label)
        self.top_grid_layout.addWidget(self._lbl_a_tool_bar, 0, 0, 1, 2)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        def _ev_b_probe():
          while True:

            val = self.v45_b.last_msg()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_ev_b,val))
              except AttributeError:
                self.set_ev_b(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _ev_b_thread = threading.Thread(target=_ev_b_probe)
        _ev_b_thread.daemon = True
        _ev_b_thread.start()
        def _ev_a_probe():
          while True:

            val = self.v45_a.last_msg()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_ev_a,val))
              except AttributeError:
                self.set_ev_a(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _ev_a_thread = threading.Thread(target=_ev_a_probe)
        _ev_a_thread.daemon = True
        _ev_a_thread.start()
        self.deint_b = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.deint_a = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.chsel_b = blocks.selector(gr.sizeof_gr_complex*1,sel_b,0)
        self.chsel_b.set_enabled(True)
        self.chsel_a = blocks.selector(gr.sizeof_gr_complex*1,sel_a,0)
        self.chsel_a.set_enabled(True)
        # Create the options list
        self._bw_b_options = [100000.0, 200000.0, 400000.0, 1000000.0, 2000000.0]
        # Create the labels list
        self._bw_b_labels = ['100 kS/s', '200 kS/s (PMR446, decoder)', '400 kS/s', '1 MS/s', '2 MS/s']
        # Create the combo box
        self._bw_b_tool_bar = Qt.QToolBar(self)
        self._bw_b_tool_bar.addWidget(Qt.QLabel("B (2nd --ant) bandwidth (DDC rate) [S/s]" + ": "))
        self._bw_b_combo_box = Qt.QComboBox()
        self._bw_b_tool_bar.addWidget(self._bw_b_combo_box)
        for _label in self._bw_b_labels: self._bw_b_combo_box.addItem(_label)
        self._bw_b_callback = lambda i: Qt.QMetaObject.invokeMethod(self._bw_b_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._bw_b_options.index(i)))
        self._bw_b_callback(self.bw_b)
        self._bw_b_combo_box.currentIndexChanged.connect(
            lambda i: self.set_bw_b(self._bw_b_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._bw_b_tool_bar, 10, 1, 1, 1)
        for r in range(10, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._bw_a_options = [100000.0, 200000.0, 400000.0, 1000000.0, 2000000.0]
        # Create the labels list
        self._bw_a_labels = ['100 kS/s', '200 kS/s (PMR446, decoder)', '400 kS/s', '1 MS/s', '2 MS/s']
        # Create the combo box
        self._bw_a_tool_bar = Qt.QToolBar(self)
        self._bw_a_tool_bar.addWidget(Qt.QLabel("A (1st --ant) bandwidth (DDC rate) [S/s]" + ": "))
        self._bw_a_combo_box = Qt.QComboBox()
        self._bw_a_tool_bar.addWidget(self._bw_a_combo_box)
        for _label in self._bw_a_labels: self._bw_a_combo_box.addItem(_label)
        self._bw_a_callback = lambda i: Qt.QMetaObject.invokeMethod(self._bw_a_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._bw_a_options.index(i)))
        self._bw_a_callback(self.bw_a)
        self._bw_a_combo_box.currentIndexChanged.connect(
            lambda i: self.set_bw_a(self._bw_a_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._bw_a_tool_bar, 10, 0, 1, 1)
        for r in range(10, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        def _al_b_probe():
          while True:

            val = self.v45_b.alerts()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_al_b,val))
              except AttributeError:
                self.set_al_b(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _al_b_thread = threading.Thread(target=_al_b_probe)
        _al_b_thread.daemon = True
        _al_b_thread.start()
        def _al_a_probe():
          while True:

            val = self.v45_a.alerts()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_al_a,val))
              except AttributeError:
                self.set_al_a(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _al_a_thread = threading.Thread(target=_al_a_probe)
        _al_a_thread.daemon = True
        _al_a_thread.start()


        ##################################################
        # Connections
        ##################################################
        self.connect((self.chsel_a, 0), (self.spec_a, 0))
        self.connect((self.chsel_b, 0), (self.spec_b, 0))
        self.connect((self.deint_a, 6), (self.chsel_a, 6))
        self.connect((self.deint_a, 9), (self.chsel_a, 9))
        self.connect((self.deint_a, 0), (self.chsel_a, 0))
        self.connect((self.deint_a, 8), (self.chsel_a, 8))
        self.connect((self.deint_a, 10), (self.chsel_a, 10))
        self.connect((self.deint_a, 13), (self.chsel_a, 13))
        self.connect((self.deint_a, 3), (self.chsel_a, 3))
        self.connect((self.deint_a, 5), (self.chsel_a, 5))
        self.connect((self.deint_a, 15), (self.chsel_a, 15))
        self.connect((self.deint_a, 4), (self.chsel_a, 4))
        self.connect((self.deint_a, 11), (self.chsel_a, 11))
        self.connect((self.deint_a, 12), (self.chsel_a, 12))
        self.connect((self.deint_a, 2), (self.chsel_a, 2))
        self.connect((self.deint_a, 1), (self.chsel_a, 1))
        self.connect((self.deint_a, 14), (self.chsel_a, 14))
        self.connect((self.deint_a, 7), (self.chsel_a, 7))
        self.connect((self.deint_a, 3), (self.qtgui_time_sink_x_0, 3))
        self.connect((self.deint_a, 0), (self.qtgui_time_sink_x_0, 0))
        self.connect((self.deint_a, 1), (self.qtgui_time_sink_x_0, 1))
        self.connect((self.deint_a, 2), (self.qtgui_time_sink_x_0, 2))
        self.connect((self.deint_a, 4), (self.qtgui_time_sink_x_0, 4))
        self.connect((self.deint_a, 3), (self.spec_a_0, 3))
        self.connect((self.deint_a, 5), (self.spec_a_0, 5))
        self.connect((self.deint_a, 4), (self.spec_a_0, 4))
        self.connect((self.deint_a, 7), (self.spec_a_0, 7))
        self.connect((self.deint_a, 0), (self.spec_a_0, 0))
        self.connect((self.deint_a, 6), (self.spec_a_0, 6))
        self.connect((self.deint_a, 2), (self.spec_a_0, 2))
        self.connect((self.deint_a, 1), (self.spec_a_0, 1))
        self.connect((self.deint_a, 11), (self.spec_a_0_1, 3))
        self.connect((self.deint_a, 9), (self.spec_a_0_1, 1))
        self.connect((self.deint_a, 8), (self.spec_a_0_1, 0))
        self.connect((self.deint_a, 14), (self.spec_a_0_1, 6))
        self.connect((self.deint_a, 15), (self.spec_a_0_1, 7))
        self.connect((self.deint_a, 13), (self.spec_a_0_1, 5))
        self.connect((self.deint_a, 12), (self.spec_a_0_1, 4))
        self.connect((self.deint_a, 10), (self.spec_a_0_1, 2))
        self.connect((self.deint_b, 10), (self.chsel_b, 10))
        self.connect((self.deint_b, 14), (self.chsel_b, 14))
        self.connect((self.deint_b, 15), (self.chsel_b, 15))
        self.connect((self.deint_b, 4), (self.chsel_b, 4))
        self.connect((self.deint_b, 6), (self.chsel_b, 6))
        self.connect((self.deint_b, 1), (self.chsel_b, 1))
        self.connect((self.deint_b, 9), (self.chsel_b, 9))
        self.connect((self.deint_b, 5), (self.chsel_b, 5))
        self.connect((self.deint_b, 0), (self.chsel_b, 0))
        self.connect((self.deint_b, 3), (self.chsel_b, 3))
        self.connect((self.deint_b, 13), (self.chsel_b, 13))
        self.connect((self.deint_b, 11), (self.chsel_b, 11))
        self.connect((self.deint_b, 8), (self.chsel_b, 8))
        self.connect((self.deint_b, 2), (self.chsel_b, 2))
        self.connect((self.deint_b, 7), (self.chsel_b, 7))
        self.connect((self.deint_b, 12), (self.chsel_b, 12))
        self.connect((self.deint_b, 3), (self.qtgui_time_sink_x_0_0, 3))
        self.connect((self.deint_b, 1), (self.qtgui_time_sink_x_0_0, 1))
        self.connect((self.deint_b, 4), (self.qtgui_time_sink_x_0_0, 4))
        self.connect((self.deint_b, 2), (self.qtgui_time_sink_x_0_0, 2))
        self.connect((self.deint_b, 0), (self.qtgui_time_sink_x_0_0, 0))
        self.connect((self.deint_b, 2), (self.spec_a_0_0, 2))
        self.connect((self.deint_b, 5), (self.spec_a_0_0, 5))
        self.connect((self.deint_b, 7), (self.spec_a_0_0, 7))
        self.connect((self.deint_b, 6), (self.spec_a_0_0, 6))
        self.connect((self.deint_b, 4), (self.spec_a_0_0, 4))
        self.connect((self.deint_b, 0), (self.spec_a_0_0, 0))
        self.connect((self.deint_b, 1), (self.spec_a_0_0, 1))
        self.connect((self.deint_b, 3), (self.spec_a_0_0, 3))
        self.connect((self.zmq_a, 0), (self.deint_a, 0))
        self.connect((self.zmq_b, 0), (self.deint_b, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "chan16_v45_validate")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_ant_a(self):
        return self.ant_a

    def set_ant_a(self, ant_a):
        self.ant_a = ant_a

    def get_ant_b(self):
        return self.ant_b

    def set_ant_b(self, ant_b):
        self.ant_b = ant_b

    def get_ctl(self):
        return self.ctl

    def set_ctl(self, ctl):
        self.ctl = ctl

    def get_data_a(self):
        return self.data_a

    def set_data_a(self, data_a):
        self.data_a = data_a

    def get_data_b(self):
        return self.data_b

    def set_data_b(self, data_b):
        self.data_b = data_b

    def get_lo(self):
        return self.lo

    def set_lo(self, lo):
        self.lo = lo
        self.set_fc_a(self.lo + (self.sel_a if self.sel_a < 8 else self.sel_a - 16) * self.spacing_a)
        self.set_fc_b(self.lo + (self.sel_b if self.sel_b < 8 else self.sel_b - 16) * self.spacing_b)

    def get_meta(self):
        return self.meta

    def set_meta(self, meta):
        self.meta = meta

    def get_bw_b(self):
        return self.bw_b

    def set_bw_b(self, bw_b):
        self.bw_b = bw_b
        self._bw_b_callback(self.bw_b)
        self.set_ch_rate_b(2.0 * self.bw_b / 16.0)
        self.set_keep_n_b(max(1, int(self.bw_b / 8.0 / 10.0)))
        self.set_spacing_b(self.bw_b / 16.0)

    def get_bw_a(self):
        return self.bw_a

    def set_bw_a(self, bw_a):
        self.bw_a = bw_a
        self._bw_a_callback(self.bw_a)
        self.set_ch_rate_a(2.0 * self.bw_a / 16.0)
        self.set_keep_n_a(max(1, int(self.bw_a / 8.0 / 10.0)))
        self.set_spacing_a(self.bw_a / 16.0)

    def get_st_b(self):
        return self.st_b

    def set_st_b(self, st_b):
        self.st_b = st_b
        self.set_lbl_b(self.st_b)

    def get_st_a(self):
        return self.st_a

    def set_st_a(self, st_a):
        self.st_a = st_a
        self.set_lbl_a(self.st_a)

    def get_spacing_b(self):
        return self.spacing_b

    def set_spacing_b(self, spacing_b):
        self.spacing_b = spacing_b
        self.set_fc_b(self.lo + (self.sel_b if self.sel_b < 8 else self.sel_b - 16) * self.spacing_b)

    def get_spacing_a(self):
        return self.spacing_a

    def set_spacing_a(self, spacing_a):
        self.spacing_a = spacing_a
        self.set_fc_a(self.lo + (self.sel_a if self.sel_a < 8 else self.sel_a - 16) * self.spacing_a)

    def get_sel_b(self):
        return self.sel_b

    def set_sel_b(self, sel_b):
        self.sel_b = sel_b
        self.set_fc_b(self.lo + (self.sel_b if self.sel_b < 8 else self.sel_b - 16) * self.spacing_b)
        self.chsel_b.set_input_index(self.sel_b)

    def get_sel_a(self):
        return self.sel_a

    def set_sel_a(self, sel_a):
        self.sel_a = sel_a
        self.set_fc_a(self.lo + (self.sel_a if self.sel_a < 8 else self.sel_a - 16) * self.spacing_a)
        self.chsel_a.set_input_index(self.sel_a)

    def get_ev_b(self):
        return self.ev_b

    def set_ev_b(self, ev_b):
        self.ev_b = ev_b
        self.set_lbl_ev_b(self.ev_b)

    def get_ev_a(self):
        return self.ev_a

    def set_ev_a(self, ev_a):
        self.ev_a = ev_a
        self.set_lbl_ev_a(self.ev_a)

    def get_al_b(self):
        return self.al_b

    def set_al_b(self, al_b):
        self.al_b = al_b
        self.set_lbl_al_b(self.al_b)

    def get_al_a(self):
        return self.al_a

    def set_al_a(self, al_a):
        self.al_a = al_a
        self.set_lbl_al_a(self.al_a)

    def get_thr_b(self):
        return self.thr_b

    def set_thr_b(self, thr_b):
        self.thr_b = thr_b

    def get_thr_a(self):
        return self.thr_a

    def set_thr_a(self, thr_a):
        self.thr_a = thr_a

    def get_stop_b(self):
        return self.stop_b

    def set_stop_b(self, stop_b):
        self.stop_b = stop_b

    def get_stop_a(self):
        return self.stop_a

    def set_stop_a(self, stop_a):
        self.stop_a = stop_a

    def get_start_b(self):
        return self.start_b

    def set_start_b(self, start_b):
        self.start_b = start_b

    def get_start_a(self):
        return self.start_a

    def set_start_a(self, start_a):
        self.start_a = start_a

    def get_reset_b(self):
        return self.reset_b

    def set_reset_b(self, reset_b):
        self.reset_b = reset_b

    def get_reset_a(self):
        return self.reset_a

    def set_reset_a(self, reset_a):
        self.reset_a = reset_a

    def get_resend_b(self):
        return self.resend_b

    def set_resend_b(self, resend_b):
        self.resend_b = resend_b

    def get_resend_a(self):
        return self.resend_a

    def set_resend_a(self, resend_a):
        self.resend_a = resend_a

    def get_lbl_ev_b(self):
        return self.lbl_ev_b

    def set_lbl_ev_b(self, lbl_ev_b):
        self.lbl_ev_b = lbl_ev_b
        Qt.QMetaObject.invokeMethod(self._lbl_ev_b_label, "setText", Qt.Q_ARG("QString", str(self._lbl_ev_b_formatter(self.lbl_ev_b))))

    def get_lbl_ev_a(self):
        return self.lbl_ev_a

    def set_lbl_ev_a(self, lbl_ev_a):
        self.lbl_ev_a = lbl_ev_a
        Qt.QMetaObject.invokeMethod(self._lbl_ev_a_label, "setText", Qt.Q_ARG("QString", str(self._lbl_ev_a_formatter(self.lbl_ev_a))))

    def get_lbl_b(self):
        return self.lbl_b

    def set_lbl_b(self, lbl_b):
        self.lbl_b = lbl_b
        Qt.QMetaObject.invokeMethod(self._lbl_b_label, "setText", Qt.Q_ARG("QString", str(self._lbl_b_formatter(self.lbl_b))))

    def get_lbl_al_b(self):
        return self.lbl_al_b

    def set_lbl_al_b(self, lbl_al_b):
        self.lbl_al_b = lbl_al_b
        Qt.QMetaObject.invokeMethod(self._lbl_al_b_label, "setText", Qt.Q_ARG("QString", str(self._lbl_al_b_formatter(self.lbl_al_b))))

    def get_lbl_al_a(self):
        return self.lbl_al_a

    def set_lbl_al_a(self, lbl_al_a):
        self.lbl_al_a = lbl_al_a
        Qt.QMetaObject.invokeMethod(self._lbl_al_a_label, "setText", Qt.Q_ARG("QString", str(self._lbl_al_a_formatter(self.lbl_al_a))))

    def get_lbl_a(self):
        return self.lbl_a

    def set_lbl_a(self, lbl_a):
        self.lbl_a = lbl_a
        Qt.QMetaObject.invokeMethod(self._lbl_a_label, "setText", Qt.Q_ARG("QString", str(self._lbl_a_formatter(self.lbl_a))))

    def get_keep_n_b(self):
        return self.keep_n_b

    def set_keep_n_b(self, keep_n_b):
        self.keep_n_b = keep_n_b

    def get_keep_n_a(self):
        return self.keep_n_a

    def set_keep_n_a(self, keep_n_a):
        self.keep_n_a = keep_n_a

    def get_fc_b(self):
        return self.fc_b

    def set_fc_b(self, fc_b):
        self.fc_b = fc_b
        self.spec_b.set_frequency_range(self.fc_b, self.ch_rate_b)

    def get_fc_a(self):
        return self.fc_a

    def set_fc_a(self, fc_a):
        self.fc_a = fc_a
        self.spec_a.set_frequency_range(self.fc_a, self.ch_rate_a)
        self.spec_a_0.set_frequency_range(self.fc_a, self.ch_rate_a)
        self.spec_a_0_0.set_frequency_range(self.fc_a, self.ch_rate_a)
        self.spec_a_0_1.set_frequency_range(self.fc_a, self.ch_rate_a)

    def get_ch_rate_b(self):
        return self.ch_rate_b

    def set_ch_rate_b(self, ch_rate_b):
        self.ch_rate_b = ch_rate_b
        self.spec_b.set_frequency_range(self.fc_b, self.ch_rate_b)

    def get_ch_rate_a(self):
        return self.ch_rate_a

    def set_ch_rate_a(self, ch_rate_a):
        self.ch_rate_a = ch_rate_a
        self.qtgui_time_sink_x_0.set_samp_rate(self.ch_rate_a)
        self.qtgui_time_sink_x_0_0.set_samp_rate(self.ch_rate_a)
        self.spec_a.set_frequency_range(self.fc_a, self.ch_rate_a)
        self.spec_a_0.set_frequency_range(self.fc_a, self.ch_rate_a)
        self.spec_a_0_0.set_frequency_range(self.fc_a, self.ch_rate_a)
        self.spec_a_0_1.set_frequency_range(self.fc_a, self.ch_rate_a)



def argument_parser():
    description = 'Per-channel power, selected-channel spectrum, host status and live controls'
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--ant-a", dest="ant_a", type=intx, default=0,
        help="Set antenna of the first --ant [default=%(default)r]")
    parser.add_argument(
        "--ant-b", dest="ant_b", type=intx, default=2,
        help="Set antenna of the second --ant [default=%(default)r]")
    parser.add_argument(
        "--ctl", dest="ctl", type=str, default='tcp://127.0.0.1:5560',
        help="Set host control [default=%(default)r]")
    parser.add_argument(
        "--data-a", dest="data_a", type=str, default='tcp://127.0.0.1:5555',
        help="Set data stream, first --ant [default=%(default)r]")
    parser.add_argument(
        "--data-b", dest="data_b", type=str, default='tcp://127.0.0.1:5556',
        help="Set data stream, second --ant [default=%(default)r]")
    parser.add_argument(
        "--lo", dest="lo", type=intx, default=446105006,
        help="Set RX LO in Hz for the frequency axis (the host publishes its achieved LO) [default=%(default)r]")
    parser.add_argument(
        "--meta", dest="meta", type=str, default='tcp://127.0.0.1:5561',
        help="Set host metadata [default=%(default)r]")
    return parser


def main(top_block_cls=chan16_v45_validate, options=None):
    if options is None:
        options = argument_parser().parse_args()

    if StrictVersion("4.5.0") <= StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
        style = gr.prefs().get_string('qtgui', 'style', 'raster')
        Qt.QApplication.setGraphicsSystem(style)
    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(ant_a=options.ant_a, ant_b=options.ant_b, ctl=options.ctl, data_a=options.data_a, data_b=options.data_b, lo=options.lo, meta=options.meta)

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
