#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: v5 operator -- 16-channel PFB x 2 chains, coherent start, antenna switch
# Author: HemP
# Description: Operator window for rx_channelize_v5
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
from gnuradio import filter
from gnuradio import gr
from gnuradio.fft import window
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import zeromq
from gnuradio.qtgui import Range, RangeWidget
from PyQt5 import QtCore
import chan16_v5_operator_probe_a as probe_a  # embedded python block
import chan16_v5_operator_probe_b as probe_b  # embedded python block
import chan16_v5_operator_v5link as v5link  # embedded python block
import chan16_v5_operator_xcorr as xcorr  # embedded python block
import time
import threading


def snipfcn_raster_width(self):
    self._raster_a_win.setMinimumWidth(1)
    self._raster_b_win.setMinimumWidth(1)


def snippets_main_after_init(tb):
    snipfcn_raster_width(tb)

from gnuradio import qtgui

class chan16_v5_operator(gr.top_block, Qt.QWidget):

    def __init__(self, data_a='tcp://127.0.0.1:5555', data_b='tcp://127.0.0.1:5556', pairs='tcp://127.0.0.1:5559', meta='tcp://127.0.0.1:5561', ctl='tcp://127.0.0.1:5560', rx_a=0, rx_b=2):
        gr.top_block.__init__(self, "v5 operator -- 16-channel PFB x 2 chains, coherent start, antenna switch", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("v5 operator -- 16-channel PFB x 2 chains, coherent start, antenna switch")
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

        self.settings = Qt.QSettings("GNU Radio", "chan16_v5_operator")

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
        self.data_a = data_a
        self.data_b = data_b
        self.pairs = pairs
        self.meta = meta
        self.ctl = ctl
        self.rx_a = rx_a
        self.rx_b = rx_b

        ##################################################
        # Variables
        ##################################################
        self.freq_mhz = freq_mhz = 446.10625
        self.bw = bw = 200e3
        self.xs = xs = ''
        self.sw = sw = ''
        self.st = st = 'waiting for the host...'
        self.spacing = spacing = bw / 16.0
        self.sel = sel = 0
        self.rs = rs = ''
        self.pl_b = pl_b = ''
        self.pl_a = pl_a = ''
        self.lo = lo = freq_mhz * 1e6
        self.ev = ev = ''
        self.ch_rate = ch_rate = 2.0 * bw / 16.0
        self.al = al = ''
        self.a8 = a8 = 0
        self.a7 = a7 = 0
        self.a6 = a6 = 0
        self.a5 = a5 = 0
        self.a4 = a4 = 0
        self.a3 = a3 = 0
        self.a2 = a2 = 0
        self.a1 = a1 = 0
        self.x_win = x_win = 2048
        self.thr = thr = 9.0
        self.sw_mask = sw_mask = a1 * 1 + a2 * 2 + a3 * 4 + a4 * 8 + a5 * 16 + a6 * 32 + a7 * 64 + a8 * 128
        self.lbl_xs = lbl_xs = xs
        self.lbl_sw = lbl_sw = sw
        self.lbl_st = lbl_st = st
        self.lbl_rs = lbl_rs = rs
        self.lbl_pl_b = lbl_pl_b = pl_b
        self.lbl_pl_a = lbl_pl_a = pl_a
        self.lbl_ev = lbl_ev = ev
        self.lbl_al = lbl_al = al
        self.keep_n = keep_n = max(1, int(bw / 8.0 / 10.0))
        self.gain = gain = 30
        self.fc_sel = fc_sel = lo + (sel if sel < 8 else sel - 16) * spacing
        self.btn_stop = btn_stop = 0
        self.btn_start = btn_start = 0
        self.btn_resync = btn_resync = 0
        self.avg_n = avg_n = max(8, int(ch_rate * 0.01))

        ##################################################
        # Blocks
        ##################################################
        self._thr_range = Range(6.0, 24.0, 0.5, 9.0, 110)
        self._thr_win = RangeWidget(self._thr_range, self.set_thr, "Threshold dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thr_win, 5, 6, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._sel_range = Range(0, 15, 1, 0, 110)
        self._sel_win = RangeWidget(self._sel_range, self.set_sel, "Channel", "counter_slider", int, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._sel_win, 6, 0, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._gain_range = Range(0, 31.5, 0.5, 30, 110)
        self._gain_win = RangeWidget(self._gain_range, self.set_gain, "RX gain dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._gain_win, 5, 4, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._freq_mhz_tool_bar = Qt.QToolBar(self)
        self._freq_mhz_tool_bar.addWidget(Qt.QLabel("LO MHz (Enter)" + ": "))
        self._freq_mhz_line_edit = Qt.QLineEdit(str(self.freq_mhz))
        self._freq_mhz_tool_bar.addWidget(self._freq_mhz_line_edit)
        self._freq_mhz_line_edit.returnPressed.connect(
            lambda: self.set_freq_mhz(eng_notation.str_to_num(str(self._freq_mhz_line_edit.text()))))
        self.top_grid_layout.addWidget(self._freq_mhz_tool_bar, 5, 0, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._bw_options = [100000.0, 200000.0, 400000.0, 1000000.0, 2000000.0, 5000000.0]
        # Create the labels list
        self._bw_labels = ['100k (6.25k ch)', '200k (12.5k ch)', '400k (25k ch)', '1M (62.5k ch)', '2M (125k ch)', '5M (312.5k ch)']
        # Create the combo box
        self._bw_tool_bar = Qt.QToolBar(self)
        self._bw_tool_bar.addWidget(Qt.QLabel("Bandwidth" + ": "))
        self._bw_combo_box = Qt.QComboBox()
        self._bw_tool_bar.addWidget(self._bw_combo_box)
        for _label in self._bw_labels: self._bw_combo_box.addItem(_label)
        self._bw_callback = lambda i: Qt.QMetaObject.invokeMethod(self._bw_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._bw_options.index(i)))
        self._bw_callback(self.bw)
        self._bw_combo_box.currentIndexChanged.connect(
            lambda i: self.set_bw(self._bw_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._bw_tool_bar, 5, 2, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_stop_push_button = Qt.QPushButton('STOP')
        _btn_stop_push_button = Qt.QPushButton('STOP')
        self._btn_stop_choices = {'Pressed': 1, 'Released': 0}
        _btn_stop_push_button.pressed.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Pressed']))
        _btn_stop_push_button.released.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Released']))
        self.top_grid_layout.addWidget(_btn_stop_push_button, 6, 4, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_start_push_button = Qt.QPushButton('START (coherent)')
        _btn_start_push_button = Qt.QPushButton('START (coherent)')
        self._btn_start_choices = {'Pressed': 1, 'Released': 0}
        _btn_start_push_button.pressed.connect(lambda: self.set_btn_start(self._btn_start_choices['Pressed']))
        _btn_start_push_button.released.connect(lambda: self.set_btn_start(self._btn_start_choices['Released']))
        self.top_grid_layout.addWidget(_btn_start_push_button, 6, 2, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_resync_push_button = Qt.QPushButton('RESYNC (coherent restart)')
        _btn_resync_push_button = Qt.QPushButton('RESYNC (coherent restart)')
        self._btn_resync_choices = {'Pressed': 1, 'Released': 0}
        _btn_resync_push_button.pressed.connect(lambda: self.set_btn_resync(self._btn_resync_choices['Pressed']))
        _btn_resync_push_button.released.connect(lambda: self.set_btn_resync(self._btn_resync_choices['Released']))
        self.top_grid_layout.addWidget(_btn_resync_push_button, 6, 6, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.xcorr = xcorr.blk(window=x_win, max_lag=16)
        self.v5link = v5link.blk(meta_addr=meta, ctl_addr=ctl, rx_a=rx_a, rx_b=rx_b, thr=thr, gain=gain, bw=bw, freq_mhz=freq_mhz, sw_mask=sw_mask, xch=sel, btn_start=btn_start, btn_stop=btn_stop, btn_resync=btn_resync, timeout_s=20.0, armed=1)
        self.tabs = Qt.QTabWidget()
        self.tabs_widget_0 = Qt.QWidget()
        self.tabs_layout_0 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_0)
        self.tabs_grid_layout_0 = Qt.QGridLayout()
        self.tabs_layout_0.addLayout(self.tabs_grid_layout_0)
        self.tabs.addTab(self.tabs_widget_0, 'Activity (power + raster)')
        self.tabs_widget_1 = Qt.QWidget()
        self.tabs_layout_1 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_1)
        self.tabs_grid_layout_1 = Qt.QGridLayout()
        self.tabs_layout_1.addLayout(self.tabs_grid_layout_1)
        self.tabs.addTab(self.tabs_widget_1, 'Channel (spectrum, waterfall, I/Q)')
        self.tabs_widget_2 = Qt.QWidget()
        self.tabs_layout_2 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_2)
        self.tabs_grid_layout_2 = Qt.QGridLayout()
        self.tabs_layout_2.addLayout(self.tabs_grid_layout_2)
        self.tabs.addTab(self.tabs_widget_2, 'A vs B (phase, coherence)')
        self.top_grid_layout.addWidget(self.tabs, 8, 0, 10, 8)
        for r in range(8, 18):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.probe_b = probe_b.blk(name='rx%d' % rx_b, bw=bw, keep_n=keep_n)
        self.probe_a = probe_a.blk(name='rx%d' % rx_a, bw=bw, keep_n=keep_n)
        self.zmq_x = zeromq.sub_source(gr.sizeof_gr_complex, 1, pairs, 100, False, 64, '')
        self.zmq_b = zeromq.sub_source(gr.sizeof_gr_complex, 1, data_b, 100, False, 64, '')
        self.zmq_a = zeromq.sub_source(gr.sizeof_gr_complex, 1, data_a, 100, False, 64, '')
        def _xs_probe():
          while True:

            val = self.xcorr.summary()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_xs,val))
              except AttributeError:
                self.set_xs(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _xs_thread = threading.Thread(target=_xs_probe)
        _xs_thread.daemon = True
        _xs_thread.start()
        self.xab = blocks.multiply_conjugate_cc(1)
        self.wf_b = qtgui.waterfall_sink_c(
            512, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_sel, #fc
            ch_rate, #bw
            'Chain B: selected channel waterfall', #name
            1, #number of inputs
            None # parent
        )
        self.wf_b.set_update_time(0.05)
        self.wf_b.enable_grid(False)
        self.wf_b.enable_axis_labels(True)



        labels = ['', '', '', '', '',
                  '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
                  0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
                  1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.wf_b.set_line_label(i, "Data {0}".format(i))
            else:
                self.wf_b.set_line_label(i, labels[i])
            self.wf_b.set_color_map(i, colors[i])
            self.wf_b.set_line_alpha(i, alphas[i])

        self.wf_b.set_intensity_range(-130, -20)

        self._wf_b_win = sip.wrapinstance(self.wf_b.qwidget(), Qt.QWidget)

        self.tabs_grid_layout_1.addWidget(self._wf_b_win, 1, 1, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.wf_a = qtgui.waterfall_sink_c(
            512, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_sel, #fc
            ch_rate, #bw
            'Chain A: selected channel waterfall', #name
            1, #number of inputs
            None # parent
        )
        self.wf_a.set_update_time(0.05)
        self.wf_a.enable_grid(False)
        self.wf_a.enable_axis_labels(True)



        labels = ['', '', '', '', '',
                  '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
                  0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
                  1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.wf_a.set_line_label(i, "Data {0}".format(i))
            else:
                self.wf_a.set_line_label(i, labels[i])
            self.wf_a.set_color_map(i, colors[i])
            self.wf_a.set_line_alpha(i, alphas[i])

        self.wf_a.set_intensity_range(-130, -20)

        self._wf_a_win = sip.wrapinstance(self.wf_a.qwidget(), Qt.QWidget)

        self.tabs_grid_layout_1.addWidget(self._wf_a_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.v2s_b = blocks.vector_to_stream(gr.sizeof_float*1, 16)
        self.v2s_a = blocks.vector_to_stream(gr.sizeof_float*1, 16)
        def _sw_probe():
          while True:

            val = self.v5link.switch()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_sw,val))
              except AttributeError:
                self.set_sw(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _sw_thread = threading.Thread(target=_sw_probe)
        _sw_thread.daemon = True
        _sw_thread.start()
        def _st_probe():
          while True:

            val = self.v5link.status()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st,val))
              except AttributeError:
                self.set_st(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st_thread = threading.Thread(target=_st_probe)
        _st_thread.daemon = True
        _st_thread.start()
        self.spec_b = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_sel, #fc
            ch_rate, #bw
            'Chain B: selected channel spectrum', #name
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
        self.tabs_grid_layout_1.addWidget(self._spec_b_win, 0, 1, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.spec_a = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_sel, #fc
            ch_rate, #bw
            'Chain A: selected channel spectrum', #name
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
        self.tabs_grid_layout_1.addWidget(self._spec_a_win, 0, 0, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.s2v_b = blocks.stream_to_vector(gr.sizeof_gr_complex*1, 16)
        self.s2v_a = blocks.stream_to_vector(gr.sizeof_gr_complex*1, 16)
        def _rs_probe():
          while True:

            val = self.v5link.restart()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_rs,val))
              except AttributeError:
                self.set_rs(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _rs_thread = threading.Thread(target=_rs_probe)
        _rs_thread.daemon = True
        _rs_thread.start()
        self.raster_b = qtgui.time_raster_sink_f(
            160,
            100,
            16,
            [],
            [],
            'Chain B: channel activity, last 10 s, newest row at the bottom',
            1,
            None
        )

        self.raster_b.set_update_time(0.10)
        self.raster_b.set_intensity_range(-130, 0)
        self.raster_b.enable_grid(False)
        self.raster_b.enable_axis_labels(True)
        self.raster_b.set_x_label('channel')
        self.raster_b.set_x_range(0, 16)
        self.raster_b.set_y_label('seconds ago (0 = now)')
        self.raster_b.set_y_range(0, 10)

        labels = ['', '', '', '', '',
            '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
            0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.raster_b.set_line_label(i, "Data {0}".format(i))
            else:
                self.raster_b.set_line_label(i, labels[i])
            self.raster_b.set_color_map(i, colors[i])
            self.raster_b.set_line_alpha(i, alphas[i])

        self._raster_b_win = sip.wrapinstance(self.raster_b.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._raster_b_win, 1, 1, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.raster_a = qtgui.time_raster_sink_f(
            160,
            100,
            16,
            [],
            [],
            'Chain A: channel activity, last 10 s, newest row at the bottom',
            1,
            None
        )

        self.raster_a.set_update_time(0.10)
        self.raster_a.set_intensity_range(-130, 0)
        self.raster_a.enable_grid(False)
        self.raster_a.enable_axis_labels(True)
        self.raster_a.set_x_label('channel')
        self.raster_a.set_x_range(0, 16)
        self.raster_a.set_y_label('seconds ago (0 = now)')
        self.raster_a.set_y_range(0, 10)

        labels = ['', '', '', '', '',
            '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
            0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.raster_a.set_line_label(i, "Data {0}".format(i))
            else:
                self.raster_a.set_line_label(i, labels[i])
            self.raster_a.set_color_map(i, colors[i])
            self.raster_a.set_line_alpha(i, alphas[i])

        self._raster_a_win = sip.wrapinstance(self.raster_a.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._raster_a_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.pow_b = qtgui.vector_sink_f(
            16,
            0,
            1,
            'channel',
            'power',
            'Chain B: power per channel (silent = -130 dBFS)',
            1, # Number of inputs
            None # parent
        )
        self.pow_b.set_update_time(0.10)
        self.pow_b.set_y_axis(-130, 0)
        self.pow_b.enable_autoscale(False)
        self.pow_b.enable_grid(True)
        self.pow_b.set_x_axis_units('')
        self.pow_b.set_y_axis_units('dBFS')
        self.pow_b.set_ref_level(0)

        labels = ['Chain B', '', '', '', '',
            '', '', '', '', '']
        widths = [2, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.pow_b.set_line_label(i, "Data {0}".format(i))
            else:
                self.pow_b.set_line_label(i, labels[i])
            self.pow_b.set_line_width(i, widths[i])
            self.pow_b.set_line_color(i, colors[i])
            self.pow_b.set_line_alpha(i, alphas[i])

        self._pow_b_win = sip.wrapinstance(self.pow_b.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._pow_b_win, 0, 1, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.pow_a = qtgui.vector_sink_f(
            16,
            0,
            1,
            'channel',
            'power',
            'Chain A: power per channel (silent = -130 dBFS)',
            1, # Number of inputs
            None # parent
        )
        self.pow_a.set_update_time(0.10)
        self.pow_a.set_y_axis(-130, 0)
        self.pow_a.enable_autoscale(False)
        self.pow_a.enable_grid(True)
        self.pow_a.set_x_axis_units('')
        self.pow_a.set_y_axis_units('dBFS')
        self.pow_a.set_ref_level(0)

        labels = ['Chain A', '', '', '', '',
            '', '', '', '', '']
        widths = [2, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.pow_a.set_line_label(i, "Data {0}".format(i))
            else:
                self.pow_a.set_line_label(i, labels[i])
            self.pow_a.set_line_width(i, widths[i])
            self.pow_a.set_line_color(i, colors[i])
            self.pow_a.set_line_alpha(i, alphas[i])

        self._pow_a_win = sip.wrapinstance(self.pow_a.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._pow_a_win, 0, 0, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        def _pl_b_probe():
          while True:

            val = self.probe_b.line()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_pl_b,val))
              except AttributeError:
                self.set_pl_b(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _pl_b_thread = threading.Thread(target=_pl_b_probe)
        _pl_b_thread.daemon = True
        _pl_b_thread.start()
        def _pl_a_probe():
          while True:

            val = self.probe_a.line()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_pl_a,val))
              except AttributeError:
                self.set_pl_a(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _pl_a_thread = threading.Thread(target=_pl_a_probe)
        _pl_a_thread.daemon = True
        _pl_a_thread.start()
        self.phase_view = qtgui.time_sink_f(
            500, #size
            ch_rate / avg_n, #samp_rate
            'Phase A - B, selected channel, 10 ms average [deg] (stable line = fixed phase relation)', #name
            1, #number of inputs
            None # parent
        )
        self.phase_view.set_update_time(0.10)
        self.phase_view.set_y_axis(-180, 180)

        self.phase_view.set_y_label('phase', 'deg')

        self.phase_view.enable_tags(False)
        self.phase_view.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.phase_view.enable_autoscale(False)
        self.phase_view.enable_grid(True)
        self.phase_view.enable_axis_labels(True)
        self.phase_view.enable_control_panel(False)
        self.phase_view.enable_stem_plot(False)


        labels = ['A - B', 'inst1 (ant2)', '', '', '',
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


        for i in range(1):
            if len(labels[i]) == 0:
                self.phase_view.set_line_label(i, "Data {0}".format(i))
            else:
                self.phase_view.set_line_label(i, labels[i])
            self.phase_view.set_line_width(i, widths[i])
            self.phase_view.set_line_color(i, colors[i])
            self.phase_view.set_line_style(i, styles[i])
            self.phase_view.set_line_marker(i, markers[i])
            self.phase_view.set_line_alpha(i, alphas[i])

        self._phase_view_win = sip.wrapinstance(self.phase_view.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_2.addWidget(self._phase_view_win, 2, 0, 1, 1)
        for r in range(2, 3):
            self.tabs_grid_layout_2.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_2.setColumnStretch(c, 1)
        self.p_b = blocks.complex_to_mag_squared(1)
        self.p_a = blocks.complex_to_mag_squared(1)
        self.msq_b = blocks.complex_to_mag_squared(16)
        self.msq_a = blocks.complex_to_mag_squared(16)
        self.mag_ab = blocks.complex_to_mag(1)
        self._lbl_xs_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_xs_formatter = None
        else:
            self._lbl_xs_formatter = lambda x: str(x)

        self._lbl_xs_tool_bar.addWidget(Qt.QLabel("Lag scan"))
        self._lbl_xs_label = Qt.QLabel(str(self._lbl_xs_formatter(self.lbl_xs)))
        self._lbl_xs_tool_bar.addWidget(self._lbl_xs_label)
        self.tabs_grid_layout_2.addWidget(self._lbl_xs_tool_bar, 0, 0, 1, 2)
        for r in range(0, 1):
            self.tabs_grid_layout_2.setRowStretch(r, 1)
        for c in range(0, 2):
            self.tabs_grid_layout_2.setColumnStretch(c, 1)
        self._lbl_sw_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_sw_formatter = None
        else:
            self._lbl_sw_formatter = lambda x: str(x)

        self._lbl_sw_tool_bar.addWidget(Qt.QLabel("Switch"))
        self._lbl_sw_label = Qt.QLabel(str(self._lbl_sw_formatter(self.lbl_sw)))
        self._lbl_sw_tool_bar.addWidget(self._lbl_sw_label)
        self.top_grid_layout.addWidget(self._lbl_sw_tool_bar, 2, 0, 1, 8)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_st_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_st_formatter = None
        else:
            self._lbl_st_formatter = lambda x: str(x)

        self._lbl_st_tool_bar.addWidget(Qt.QLabel("Host"))
        self._lbl_st_label = Qt.QLabel(str(self._lbl_st_formatter(self.lbl_st)))
        self._lbl_st_tool_bar.addWidget(self._lbl_st_label)
        self.top_grid_layout.addWidget(self._lbl_st_tool_bar, 0, 0, 1, 8)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_rs_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_rs_formatter = None
        else:
            self._lbl_rs_formatter = lambda x: str(x)

        self._lbl_rs_tool_bar.addWidget(Qt.QLabel("Restart"))
        self._lbl_rs_label = Qt.QLabel(str(self._lbl_rs_formatter(self.lbl_rs)))
        self._lbl_rs_tool_bar.addWidget(self._lbl_rs_label)
        self.top_grid_layout.addWidget(self._lbl_rs_tool_bar, 1, 0, 1, 8)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_pl_b_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_pl_b_formatter = None
        else:
            self._lbl_pl_b_formatter = lambda x: str(x)

        self._lbl_pl_b_tool_bar.addWidget(Qt.QLabel("Chain B"))
        self._lbl_pl_b_label = Qt.QLabel(str(self._lbl_pl_b_formatter(self.lbl_pl_b)))
        self._lbl_pl_b_tool_bar.addWidget(self._lbl_pl_b_label)
        self.tabs_grid_layout_0.addWidget(self._lbl_pl_b_tool_bar, 2, 1, 1, 1)
        for r in range(2, 3):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self._lbl_pl_a_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_pl_a_formatter = None
        else:
            self._lbl_pl_a_formatter = lambda x: str(x)

        self._lbl_pl_a_tool_bar.addWidget(Qt.QLabel("Chain A"))
        self._lbl_pl_a_label = Qt.QLabel(str(self._lbl_pl_a_formatter(self.lbl_pl_a)))
        self._lbl_pl_a_tool_bar.addWidget(self._lbl_pl_a_label)
        self.tabs_grid_layout_0.addWidget(self._lbl_pl_a_tool_bar, 2, 0, 1, 1)
        for r in range(2, 3):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self._lbl_ev_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_ev_formatter = None
        else:
            self._lbl_ev_formatter = lambda x: str(x)

        self._lbl_ev_tool_bar.addWidget(Qt.QLabel("Last"))
        self._lbl_ev_label = Qt.QLabel(str(self._lbl_ev_formatter(self.lbl_ev)))
        self._lbl_ev_tool_bar.addWidget(self._lbl_ev_label)
        self.top_grid_layout.addWidget(self._lbl_ev_tool_bar, 4, 0, 1, 8)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_al_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_al_formatter = None
        else:
            self._lbl_al_formatter = lambda x: str(x)

        self._lbl_al_tool_bar.addWidget(Qt.QLabel("Alerts"))
        self._lbl_al_label = Qt.QLabel(str(self._lbl_al_formatter(self.lbl_al)))
        self._lbl_al_tool_bar.addWidget(self._lbl_al_label)
        self.top_grid_layout.addWidget(self._lbl_al_tool_bar, 3, 0, 1, 8)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.lag_view = qtgui.vector_sink_f(
            33,
            -16,
            1,
            'lag [frames] (+k: chain B is k frames early)',
            'match',
            'Lag scan: where A and B match best (peak at lag 0 = same frame = coherent start)',
            1, # Number of inputs
            None # parent
        )
        self.lag_view.set_update_time(0.10)
        self.lag_view.set_y_axis(-40, 3)
        self.lag_view.enable_autoscale(False)
        self.lag_view.enable_grid(True)
        self.lag_view.set_x_axis_units('')
        self.lag_view.set_y_axis_units('dB')
        self.lag_view.set_ref_level(0)

        labels = ['A vs B', '', '', '', '',
            '', '', '', '', '']
        widths = [2, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.lag_view.set_line_label(i, "Data {0}".format(i))
            else:
                self.lag_view.set_line_label(i, labels[i])
            self.lag_view.set_line_width(i, widths[i])
            self.lag_view.set_line_color(i, colors[i])
            self.lag_view.set_line_alpha(i, alphas[i])

        self._lag_view_win = sip.wrapinstance(self.lag_view.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_2.addWidget(self._lag_view_win, 1, 0, 1, 2)
        for r in range(1, 2):
            self.tabs_grid_layout_2.setRowStretch(r, 1)
        for c in range(0, 2):
            self.tabs_grid_layout_2.setColumnStretch(c, 1)
        self.keep_b = blocks.keep_one_in_n(gr.sizeof_float*16, keep_n)
        self.keep_a = blocks.keep_one_in_n(gr.sizeof_float*16, keep_n)
        self.iq_b = qtgui.time_sink_c(
            1024, #size
            ch_rate, #samp_rate
            'Chain B: selected channel I/Q', #name
            1, #number of inputs
            None # parent
        )
        self.iq_b.set_update_time(0.10)
        self.iq_b.set_y_axis(-1, 1)

        self.iq_b.set_y_label('channel power (dB)', "")

        self.iq_b.enable_tags(False)
        self.iq_b.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.iq_b.enable_autoscale(True)
        self.iq_b.enable_grid(True)
        self.iq_b.enable_axis_labels(True)
        self.iq_b.enable_control_panel(False)
        self.iq_b.enable_stem_plot(False)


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
                if (i % 2 == 0):
                    self.iq_b.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.iq_b.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.iq_b.set_line_label(i, labels[i])
            self.iq_b.set_line_width(i, widths[i])
            self.iq_b.set_line_color(i, colors[i])
            self.iq_b.set_line_style(i, styles[i])
            self.iq_b.set_line_marker(i, markers[i])
            self.iq_b.set_line_alpha(i, alphas[i])

        self._iq_b_win = sip.wrapinstance(self.iq_b.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_1.addWidget(self._iq_b_win, 2, 1, 1, 1)
        for r in range(2, 3):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.iq_a = qtgui.time_sink_c(
            1024, #size
            ch_rate, #samp_rate
            'Chain A: selected channel I/Q', #name
            1, #number of inputs
            None # parent
        )
        self.iq_a.set_update_time(0.10)
        self.iq_a.set_y_axis(-1, 1)

        self.iq_a.set_y_label('channel power (dB)', "")

        self.iq_a.enable_tags(False)
        self.iq_a.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.iq_a.enable_autoscale(True)
        self.iq_a.enable_grid(True)
        self.iq_a.enable_axis_labels(True)
        self.iq_a.enable_control_panel(False)
        self.iq_a.enable_stem_plot(False)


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
                if (i % 2 == 0):
                    self.iq_a.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.iq_a.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.iq_a.set_line_label(i, labels[i])
            self.iq_a.set_line_width(i, widths[i])
            self.iq_a.set_line_color(i, colors[i])
            self.iq_a.set_line_style(i, styles[i])
            self.iq_a.set_line_marker(i, markers[i])
            self.iq_a.set_line_alpha(i, alphas[i])

        self._iq_a_win = sip.wrapinstance(self.iq_a.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_1.addWidget(self._iq_a_win, 2, 0, 1, 1)
        for r in range(2, 3):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.iir_b = filter.single_pole_iir_filter_ff(0.002, 16)
        self.iir_a = filter.single_pole_iir_filter_ff(0.002, 16)
        self.flp_b = blocks.add_const_ff(1e-24)
        self.flp_a = blocks.add_const_ff(1e-24)
        self.floor_b = blocks.add_const_vff([1e-13] * 16)
        self.floor_a = blocks.add_const_vff([1e-13] * 16)
        self.fl_ab = blocks.add_const_ff(1e-12)
        def _ev_probe():
          while True:

            val = self.v5link.last_msg()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_ev,val))
              except AttributeError:
                self.set_ev(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _ev_thread = threading.Thread(target=_ev_probe)
        _ev_thread.daemon = True
        _ev_thread.start()
        self.deint_x = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.deint_b = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.deint_a = blocks.deinterleave(gr.sizeof_gr_complex*1, 1)
        self.deg_ab = blocks.multiply_const_ff(57.29578)
        self.decp_b = blocks.keep_one_in_n(gr.sizeof_float*1, avg_n)
        self.decp_a = blocks.keep_one_in_n(gr.sizeof_float*1, avg_n)
        self.dec_ab = blocks.keep_one_in_n(gr.sizeof_gr_complex*1, avg_n)
        self.dbp_b = blocks.nlog10_ff(-10, 1, 0)
        self.dbp_a = blocks.nlog10_ff(-10, 1, 0)
        self.db_b = blocks.nlog10_ff(10, 16, 0)
        self.db_ab = blocks.nlog10_ff(20, 1, 0)
        self.db_a = blocks.nlog10_ff(10, 16, 0)
        self.coh_view = qtgui.time_sink_f(
            500, #size
            ch_rate / avg_n, #samp_rate
            'Coherence A-B, selected channel, 10 ms average [dB] (0 = fully coherent)', #name
            1, #number of inputs
            None # parent
        )
        self.coh_view.set_update_time(0.10)
        self.coh_view.set_y_axis(-40, 3)

        self.coh_view.set_y_label('coherence', 'dB')

        self.coh_view.enable_tags(False)
        self.coh_view.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.coh_view.enable_autoscale(False)
        self.coh_view.enable_grid(True)
        self.coh_view.enable_axis_labels(True)
        self.coh_view.enable_control_panel(False)
        self.coh_view.enable_stem_plot(False)


        labels = ['A vs B', 'inst1 (ant2)', '', '', '',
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


        for i in range(1):
            if len(labels[i]) == 0:
                self.coh_view.set_line_label(i, "Data {0}".format(i))
            else:
                self.coh_view.set_line_label(i, labels[i])
            self.coh_view.set_line_width(i, widths[i])
            self.coh_view.set_line_color(i, colors[i])
            self.coh_view.set_line_style(i, styles[i])
            self.coh_view.set_line_marker(i, markers[i])
            self.coh_view.set_line_alpha(i, alphas[i])

        self._coh_view_win = sip.wrapinstance(self.coh_view.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_2.addWidget(self._coh_view_win, 2, 1, 1, 1)
        for r in range(2, 3):
            self.tabs_grid_layout_2.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_2.setColumnStretch(c, 1)
        self.coh = blocks.add_vff(1)
        self.chsel_b = blocks.selector(gr.sizeof_gr_complex*1,sel,0)
        self.chsel_b.set_enabled(True)
        self.chsel_a = blocks.selector(gr.sizeof_gr_complex*1,sel,0)
        self.chsel_a.set_enabled(True)
        self.avgp_b = blocks.moving_average_ff(avg_n, 1.0 / avg_n, 4000, 1)
        self.avgp_a = blocks.moving_average_ff(avg_n, 1.0 / avg_n, 4000, 1)
        self.avg_ab = blocks.moving_average_cc(avg_n, 1.0 / avg_n, 4000, 1)
        self.arg_ab = blocks.complex_to_arg(1)
        def _al_probe():
          while True:

            val = self.v5link.alerts()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_al,val))
              except AttributeError:
                self.set_al(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _al_thread = threading.Thread(target=_al_probe)
        _al_thread.daemon = True
        _al_thread.start()
        _a8_check_box = Qt.QCheckBox("Ant 8 (Y7)")
        self._a8_choices = {True: 1, False: 0}
        self._a8_choices_inv = dict((v,k) for k,v in self._a8_choices.items())
        self._a8_callback = lambda i: Qt.QMetaObject.invokeMethod(_a8_check_box, "setChecked", Qt.Q_ARG("bool", self._a8_choices_inv[i]))
        self._a8_callback(self.a8)
        _a8_check_box.stateChanged.connect(lambda i: self.set_a8(self._a8_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a8_check_box, 7, 7, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(7, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a7_check_box = Qt.QCheckBox("Ant 7 (Y6)")
        self._a7_choices = {True: 1, False: 0}
        self._a7_choices_inv = dict((v,k) for k,v in self._a7_choices.items())
        self._a7_callback = lambda i: Qt.QMetaObject.invokeMethod(_a7_check_box, "setChecked", Qt.Q_ARG("bool", self._a7_choices_inv[i]))
        self._a7_callback(self.a7)
        _a7_check_box.stateChanged.connect(lambda i: self.set_a7(self._a7_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a7_check_box, 7, 6, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 7):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a6_check_box = Qt.QCheckBox("Ant 6 (Y5)")
        self._a6_choices = {True: 1, False: 0}
        self._a6_choices_inv = dict((v,k) for k,v in self._a6_choices.items())
        self._a6_callback = lambda i: Qt.QMetaObject.invokeMethod(_a6_check_box, "setChecked", Qt.Q_ARG("bool", self._a6_choices_inv[i]))
        self._a6_callback(self.a6)
        _a6_check_box.stateChanged.connect(lambda i: self.set_a6(self._a6_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a6_check_box, 7, 5, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(5, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a5_check_box = Qt.QCheckBox("Ant 5 (Y4)")
        self._a5_choices = {True: 1, False: 0}
        self._a5_choices_inv = dict((v,k) for k,v in self._a5_choices.items())
        self._a5_callback = lambda i: Qt.QMetaObject.invokeMethod(_a5_check_box, "setChecked", Qt.Q_ARG("bool", self._a5_choices_inv[i]))
        self._a5_callback(self.a5)
        _a5_check_box.stateChanged.connect(lambda i: self.set_a5(self._a5_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a5_check_box, 7, 4, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 5):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a4_check_box = Qt.QCheckBox("Ant 4 (Y3)")
        self._a4_choices = {True: 1, False: 0}
        self._a4_choices_inv = dict((v,k) for k,v in self._a4_choices.items())
        self._a4_callback = lambda i: Qt.QMetaObject.invokeMethod(_a4_check_box, "setChecked", Qt.Q_ARG("bool", self._a4_choices_inv[i]))
        self._a4_callback(self.a4)
        _a4_check_box.stateChanged.connect(lambda i: self.set_a4(self._a4_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a4_check_box, 7, 3, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a3_check_box = Qt.QCheckBox("Ant 3 (Y2)")
        self._a3_choices = {True: 1, False: 0}
        self._a3_choices_inv = dict((v,k) for k,v in self._a3_choices.items())
        self._a3_callback = lambda i: Qt.QMetaObject.invokeMethod(_a3_check_box, "setChecked", Qt.Q_ARG("bool", self._a3_choices_inv[i]))
        self._a3_callback(self.a3)
        _a3_check_box.stateChanged.connect(lambda i: self.set_a3(self._a3_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a3_check_box, 7, 2, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a2_check_box = Qt.QCheckBox("Ant 2 (Y1)")
        self._a2_choices = {True: 1, False: 0}
        self._a2_choices_inv = dict((v,k) for k,v in self._a2_choices.items())
        self._a2_callback = lambda i: Qt.QMetaObject.invokeMethod(_a2_check_box, "setChecked", Qt.Q_ARG("bool", self._a2_choices_inv[i]))
        self._a2_callback(self.a2)
        _a2_check_box.stateChanged.connect(lambda i: self.set_a2(self._a2_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a2_check_box, 7, 1, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a1_check_box = Qt.QCheckBox("Ant 1 (Y0)")
        self._a1_choices = {True: 1, False: 0}
        self._a1_choices_inv = dict((v,k) for k,v in self._a1_choices.items())
        self._a1_callback = lambda i: Qt.QMetaObject.invokeMethod(_a1_check_box, "setChecked", Qt.Q_ARG("bool", self._a1_choices_inv[i]))
        self._a1_callback(self.a1)
        _a1_check_box.stateChanged.connect(lambda i: self.set_a1(self._a1_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a1_check_box, 7, 0, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.arg_ab, 0), (self.deg_ab, 0))
        self.connect((self.avg_ab, 0), (self.dec_ab, 0))
        self.connect((self.avgp_a, 0), (self.decp_a, 0))
        self.connect((self.avgp_b, 0), (self.decp_b, 0))
        self.connect((self.chsel_a, 0), (self.iq_a, 0))
        self.connect((self.chsel_a, 0), (self.spec_a, 0))
        self.connect((self.chsel_a, 0), (self.wf_a, 0))
        self.connect((self.chsel_b, 0), (self.iq_b, 0))
        self.connect((self.chsel_b, 0), (self.spec_b, 0))
        self.connect((self.chsel_b, 0), (self.wf_b, 0))
        self.connect((self.coh, 0), (self.coh_view, 0))
        self.connect((self.db_a, 0), (self.pow_a, 0))
        self.connect((self.db_a, 0), (self.probe_a, 0))
        self.connect((self.db_a, 0), (self.v2s_a, 0))
        self.connect((self.db_ab, 0), (self.coh, 0))
        self.connect((self.db_b, 0), (self.pow_b, 0))
        self.connect((self.db_b, 0), (self.probe_b, 0))
        self.connect((self.db_b, 0), (self.v2s_b, 0))
        self.connect((self.dbp_a, 0), (self.coh, 1))
        self.connect((self.dbp_b, 0), (self.coh, 2))
        self.connect((self.dec_ab, 0), (self.arg_ab, 0))
        self.connect((self.dec_ab, 0), (self.mag_ab, 0))
        self.connect((self.decp_a, 0), (self.flp_a, 0))
        self.connect((self.decp_b, 0), (self.flp_b, 0))
        self.connect((self.deg_ab, 0), (self.phase_view, 0))
        self.connect((self.deint_a, 9), (self.chsel_a, 9))
        self.connect((self.deint_a, 5), (self.chsel_a, 5))
        self.connect((self.deint_a, 2), (self.chsel_a, 2))
        self.connect((self.deint_a, 0), (self.chsel_a, 0))
        self.connect((self.deint_a, 6), (self.chsel_a, 6))
        self.connect((self.deint_a, 4), (self.chsel_a, 4))
        self.connect((self.deint_a, 14), (self.chsel_a, 14))
        self.connect((self.deint_a, 10), (self.chsel_a, 10))
        self.connect((self.deint_a, 13), (self.chsel_a, 13))
        self.connect((self.deint_a, 12), (self.chsel_a, 12))
        self.connect((self.deint_a, 15), (self.chsel_a, 15))
        self.connect((self.deint_a, 7), (self.chsel_a, 7))
        self.connect((self.deint_a, 8), (self.chsel_a, 8))
        self.connect((self.deint_a, 1), (self.chsel_a, 1))
        self.connect((self.deint_a, 3), (self.chsel_a, 3))
        self.connect((self.deint_a, 11), (self.chsel_a, 11))
        self.connect((self.deint_b, 6), (self.chsel_b, 6))
        self.connect((self.deint_b, 1), (self.chsel_b, 1))
        self.connect((self.deint_b, 3), (self.chsel_b, 3))
        self.connect((self.deint_b, 0), (self.chsel_b, 0))
        self.connect((self.deint_b, 7), (self.chsel_b, 7))
        self.connect((self.deint_b, 14), (self.chsel_b, 14))
        self.connect((self.deint_b, 13), (self.chsel_b, 13))
        self.connect((self.deint_b, 10), (self.chsel_b, 10))
        self.connect((self.deint_b, 4), (self.chsel_b, 4))
        self.connect((self.deint_b, 8), (self.chsel_b, 8))
        self.connect((self.deint_b, 15), (self.chsel_b, 15))
        self.connect((self.deint_b, 12), (self.chsel_b, 12))
        self.connect((self.deint_b, 2), (self.chsel_b, 2))
        self.connect((self.deint_b, 9), (self.chsel_b, 9))
        self.connect((self.deint_b, 5), (self.chsel_b, 5))
        self.connect((self.deint_b, 11), (self.chsel_b, 11))
        self.connect((self.deint_x, 0), (self.p_a, 0))
        self.connect((self.deint_x, 1), (self.p_b, 0))
        self.connect((self.deint_x, 0), (self.v5link, 0))
        self.connect((self.deint_x, 1), (self.xab, 1))
        self.connect((self.deint_x, 0), (self.xab, 0))
        self.connect((self.deint_x, 0), (self.xcorr, 0))
        self.connect((self.deint_x, 1), (self.xcorr, 1))
        self.connect((self.fl_ab, 0), (self.db_ab, 0))
        self.connect((self.floor_a, 0), (self.db_a, 0))
        self.connect((self.floor_b, 0), (self.db_b, 0))
        self.connect((self.flp_a, 0), (self.dbp_a, 0))
        self.connect((self.flp_b, 0), (self.dbp_b, 0))
        self.connect((self.iir_a, 0), (self.keep_a, 0))
        self.connect((self.iir_b, 0), (self.keep_b, 0))
        self.connect((self.keep_a, 0), (self.floor_a, 0))
        self.connect((self.keep_b, 0), (self.floor_b, 0))
        self.connect((self.mag_ab, 0), (self.fl_ab, 0))
        self.connect((self.msq_a, 0), (self.iir_a, 0))
        self.connect((self.msq_b, 0), (self.iir_b, 0))
        self.connect((self.p_a, 0), (self.avgp_a, 0))
        self.connect((self.p_b, 0), (self.avgp_b, 0))
        self.connect((self.s2v_a, 0), (self.msq_a, 0))
        self.connect((self.s2v_b, 0), (self.msq_b, 0))
        self.connect((self.v2s_a, 0), (self.raster_a, 0))
        self.connect((self.v2s_b, 0), (self.raster_b, 0))
        self.connect((self.xab, 0), (self.avg_ab, 0))
        self.connect((self.xcorr, 0), (self.lag_view, 0))
        self.connect((self.zmq_a, 0), (self.deint_a, 0))
        self.connect((self.zmq_a, 0), (self.s2v_a, 0))
        self.connect((self.zmq_b, 0), (self.deint_b, 0))
        self.connect((self.zmq_b, 0), (self.s2v_b, 0))
        self.connect((self.zmq_x, 0), (self.deint_x, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "chan16_v5_operator")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_data_a(self):
        return self.data_a

    def set_data_a(self, data_a):
        self.data_a = data_a

    def get_data_b(self):
        return self.data_b

    def set_data_b(self, data_b):
        self.data_b = data_b

    def get_pairs(self):
        return self.pairs

    def set_pairs(self, pairs):
        self.pairs = pairs

    def get_meta(self):
        return self.meta

    def set_meta(self, meta):
        self.meta = meta

    def get_ctl(self):
        return self.ctl

    def set_ctl(self, ctl):
        self.ctl = ctl

    def get_rx_a(self):
        return self.rx_a

    def set_rx_a(self, rx_a):
        self.rx_a = rx_a

    def get_rx_b(self):
        return self.rx_b

    def set_rx_b(self, rx_b):
        self.rx_b = rx_b

    def get_freq_mhz(self):
        return self.freq_mhz

    def set_freq_mhz(self, freq_mhz):
        self.freq_mhz = freq_mhz
        Qt.QMetaObject.invokeMethod(self._freq_mhz_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.freq_mhz)))
        self.set_lo(self.freq_mhz * 1e6)
        self.v5link.freq_mhz = self.freq_mhz

    def get_bw(self):
        return self.bw

    def set_bw(self, bw):
        self.bw = bw
        self._bw_callback(self.bw)
        self.set_spacing(self.bw / 16.0)
        self.set_ch_rate(2.0 * self.bw / 16.0)
        self.set_keep_n(max(1, int(self.bw / 8.0 / 10.0)))
        self.probe_a.bw = self.bw
        self.probe_b.bw = self.bw
        self.v5link.bw = self.bw

    def get_xs(self):
        return self.xs

    def set_xs(self, xs):
        self.xs = xs
        self.set_lbl_xs(self.xs)

    def get_sw(self):
        return self.sw

    def set_sw(self, sw):
        self.sw = sw
        self.set_lbl_sw(self.sw)

    def get_st(self):
        return self.st

    def set_st(self, st):
        self.st = st
        self.set_lbl_st(self.st)

    def get_spacing(self):
        return self.spacing

    def set_spacing(self, spacing):
        self.spacing = spacing
        self.set_fc_sel(self.lo + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing)

    def get_sel(self):
        return self.sel

    def set_sel(self, sel):
        self.sel = sel
        self.set_fc_sel(self.lo + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing)
        self.chsel_a.set_input_index(self.sel)
        self.chsel_b.set_input_index(self.sel)
        self.v5link.xch = self.sel

    def get_rs(self):
        return self.rs

    def set_rs(self, rs):
        self.rs = rs
        self.set_lbl_rs(self.rs)

    def get_pl_b(self):
        return self.pl_b

    def set_pl_b(self, pl_b):
        self.pl_b = pl_b
        self.set_lbl_pl_b(self.pl_b)

    def get_pl_a(self):
        return self.pl_a

    def set_pl_a(self, pl_a):
        self.pl_a = pl_a
        self.set_lbl_pl_a(self.pl_a)

    def get_lo(self):
        return self.lo

    def set_lo(self, lo):
        self.lo = lo
        self.set_fc_sel(self.lo + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing)

    def get_ev(self):
        return self.ev

    def set_ev(self, ev):
        self.ev = ev
        self.set_lbl_ev(self.ev)

    def get_ch_rate(self):
        return self.ch_rate

    def set_ch_rate(self, ch_rate):
        self.ch_rate = ch_rate
        self.set_avg_n(max(8, int(self.ch_rate * 0.01)))
        self.spec_a.set_frequency_range(self.fc_sel, self.ch_rate)
        self.wf_a.set_frequency_range(self.fc_sel, self.ch_rate)
        self.iq_a.set_samp_rate(self.ch_rate)
        self.spec_b.set_frequency_range(self.fc_sel, self.ch_rate)
        self.wf_b.set_frequency_range(self.fc_sel, self.ch_rate)
        self.iq_b.set_samp_rate(self.ch_rate)
        self.phase_view.set_samp_rate(self.ch_rate / self.avg_n)
        self.coh_view.set_samp_rate(self.ch_rate / self.avg_n)

    def get_al(self):
        return self.al

    def set_al(self, al):
        self.al = al
        self.set_lbl_al(self.al)

    def get_a8(self):
        return self.a8

    def set_a8(self, a8):
        self.a8 = a8
        self._a8_callback(self.a8)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a7(self):
        return self.a7

    def set_a7(self, a7):
        self.a7 = a7
        self._a7_callback(self.a7)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a6(self):
        return self.a6

    def set_a6(self, a6):
        self.a6 = a6
        self._a6_callback(self.a6)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a5(self):
        return self.a5

    def set_a5(self, a5):
        self.a5 = a5
        self._a5_callback(self.a5)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a4(self):
        return self.a4

    def set_a4(self, a4):
        self.a4 = a4
        self._a4_callback(self.a4)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a3(self):
        return self.a3

    def set_a3(self, a3):
        self.a3 = a3
        self._a3_callback(self.a3)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a2(self):
        return self.a2

    def set_a2(self, a2):
        self.a2 = a2
        self._a2_callback(self.a2)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_a1(self):
        return self.a1

    def set_a1(self, a1):
        self.a1 = a1
        self._a1_callback(self.a1)
        self.set_sw_mask(self.a1 * 1 + self.a2 * 2 + self.a3 * 4 + self.a4 * 8 + self.a5 * 16 + self.a6 * 32 + self.a7 * 64 + self.a8 * 128)

    def get_x_win(self):
        return self.x_win

    def set_x_win(self, x_win):
        self.x_win = x_win

    def get_thr(self):
        return self.thr

    def set_thr(self, thr):
        self.thr = thr
        self.v5link.thr = self.thr

    def get_sw_mask(self):
        return self.sw_mask

    def set_sw_mask(self, sw_mask):
        self.sw_mask = sw_mask
        self.v5link.sw_mask = self.sw_mask

    def get_lbl_xs(self):
        return self.lbl_xs

    def set_lbl_xs(self, lbl_xs):
        self.lbl_xs = lbl_xs
        Qt.QMetaObject.invokeMethod(self._lbl_xs_label, "setText", Qt.Q_ARG("QString", str(self._lbl_xs_formatter(self.lbl_xs))))

    def get_lbl_sw(self):
        return self.lbl_sw

    def set_lbl_sw(self, lbl_sw):
        self.lbl_sw = lbl_sw
        Qt.QMetaObject.invokeMethod(self._lbl_sw_label, "setText", Qt.Q_ARG("QString", str(self._lbl_sw_formatter(self.lbl_sw))))

    def get_lbl_st(self):
        return self.lbl_st

    def set_lbl_st(self, lbl_st):
        self.lbl_st = lbl_st
        Qt.QMetaObject.invokeMethod(self._lbl_st_label, "setText", Qt.Q_ARG("QString", str(self._lbl_st_formatter(self.lbl_st))))

    def get_lbl_rs(self):
        return self.lbl_rs

    def set_lbl_rs(self, lbl_rs):
        self.lbl_rs = lbl_rs
        Qt.QMetaObject.invokeMethod(self._lbl_rs_label, "setText", Qt.Q_ARG("QString", str(self._lbl_rs_formatter(self.lbl_rs))))

    def get_lbl_pl_b(self):
        return self.lbl_pl_b

    def set_lbl_pl_b(self, lbl_pl_b):
        self.lbl_pl_b = lbl_pl_b
        Qt.QMetaObject.invokeMethod(self._lbl_pl_b_label, "setText", Qt.Q_ARG("QString", str(self._lbl_pl_b_formatter(self.lbl_pl_b))))

    def get_lbl_pl_a(self):
        return self.lbl_pl_a

    def set_lbl_pl_a(self, lbl_pl_a):
        self.lbl_pl_a = lbl_pl_a
        Qt.QMetaObject.invokeMethod(self._lbl_pl_a_label, "setText", Qt.Q_ARG("QString", str(self._lbl_pl_a_formatter(self.lbl_pl_a))))

    def get_lbl_ev(self):
        return self.lbl_ev

    def set_lbl_ev(self, lbl_ev):
        self.lbl_ev = lbl_ev
        Qt.QMetaObject.invokeMethod(self._lbl_ev_label, "setText", Qt.Q_ARG("QString", str(self._lbl_ev_formatter(self.lbl_ev))))

    def get_lbl_al(self):
        return self.lbl_al

    def set_lbl_al(self, lbl_al):
        self.lbl_al = lbl_al
        Qt.QMetaObject.invokeMethod(self._lbl_al_label, "setText", Qt.Q_ARG("QString", str(self._lbl_al_formatter(self.lbl_al))))

    def get_keep_n(self):
        return self.keep_n

    def set_keep_n(self, keep_n):
        self.keep_n = keep_n
        self.keep_a.set_n(self.keep_n)
        self.probe_a.keep_n = self.keep_n
        self.keep_b.set_n(self.keep_n)
        self.probe_b.keep_n = self.keep_n

    def get_gain(self):
        return self.gain

    def set_gain(self, gain):
        self.gain = gain
        self.v5link.gain = self.gain

    def get_fc_sel(self):
        return self.fc_sel

    def set_fc_sel(self, fc_sel):
        self.fc_sel = fc_sel
        self.spec_a.set_frequency_range(self.fc_sel, self.ch_rate)
        self.wf_a.set_frequency_range(self.fc_sel, self.ch_rate)
        self.spec_b.set_frequency_range(self.fc_sel, self.ch_rate)
        self.wf_b.set_frequency_range(self.fc_sel, self.ch_rate)

    def get_btn_stop(self):
        return self.btn_stop

    def set_btn_stop(self, btn_stop):
        self.btn_stop = btn_stop
        self.v5link.btn_stop = self.btn_stop

    def get_btn_start(self):
        return self.btn_start

    def set_btn_start(self, btn_start):
        self.btn_start = btn_start
        self.v5link.btn_start = self.btn_start

    def get_btn_resync(self):
        return self.btn_resync

    def set_btn_resync(self, btn_resync):
        self.btn_resync = btn_resync
        self.v5link.btn_resync = self.btn_resync

    def get_avg_n(self):
        return self.avg_n

    def set_avg_n(self, avg_n):
        self.avg_n = avg_n
        self.avg_ab.set_length_and_scale(self.avg_n, 1.0 / self.avg_n)
        self.dec_ab.set_n(self.avg_n)
        self.avgp_a.set_length_and_scale(self.avg_n, 1.0 / self.avg_n)
        self.decp_a.set_n(self.avg_n)
        self.avgp_b.set_length_and_scale(self.avg_n, 1.0 / self.avg_n)
        self.decp_b.set_n(self.avg_n)
        self.phase_view.set_samp_rate(self.ch_rate / self.avg_n)
        self.coh_view.set_samp_rate(self.ch_rate / self.avg_n)



def argument_parser():
    description = 'Operator window for rx_channelize_v5'
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--data-a", dest="data_a", type=str, default='tcp://127.0.0.1:5555',
        help="Set data stream of chain A (first --ant) [default=%(default)r]")
    parser.add_argument(
        "--data-b", dest="data_b", type=str, default='tcp://127.0.0.1:5556',
        help="Set data stream of chain B (second --ant) [default=%(default)r]")
    parser.add_argument(
        "--pairs", dest="pairs", type=str, default='tcp://127.0.0.1:5559',
        help="Set host A-B pair stream (frame-aligned) [default=%(default)r]")
    parser.add_argument(
        "--meta", dest="meta", type=str, default='tcp://127.0.0.1:5561',
        help="Set host metadata [default=%(default)r]")
    parser.add_argument(
        "--ctl", dest="ctl", type=str, default='tcp://127.0.0.1:5560',
        help="Set host control [default=%(default)r]")
    parser.add_argument(
        "--rx-a", dest="rx_a", type=intx, default=0,
        help="Set RX chain of A (the host's first --ant) [default=%(default)r]")
    parser.add_argument(
        "--rx-b", dest="rx_b", type=intx, default=2,
        help="Set RX chain of B (the host's second --ant) [default=%(default)r]")
    return parser


def main(top_block_cls=chan16_v5_operator, options=None):
    if options is None:
        options = argument_parser().parse_args()

    if StrictVersion("4.5.0") <= StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
        style = gr.prefs().get_string('qtgui', 'style', 'raster')
        Qt.QApplication.setGraphicsSystem(style)
    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(data_a=options.data_a, data_b=options.data_b, pairs=options.pairs, meta=options.meta, ctl=options.ctl, rx_a=options.rx_a, rx_b=options.rx_b)
    snippets_main_after_init(tb)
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
