#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: v5 MON / DF -- 16-channel PFB x 2 chains
# Author: Avgarde Systems
# Description: MON (own LO and BW per chain, look lists) and DF (one LO and BW, coherent start, start telemetry)
# GNU Radio version: 3.10.12.0

from PyQt5 import Qt
from gnuradio import qtgui
from PyQt5 import QtCore
from PyQt5.QtCore import QObject, pyqtSlot
from gnuradio import blocks
from gnuradio import eng_notation
from gnuradio import filter
from gnuradio import zeromq
import chan16_v5_mondf_probe_a as probe_a  # embedded python block
import chan16_v5_mondf_probe_b as probe_b  # embedded python block
import chan16_v5_mondf_tdelay as tdelay  # embedded python block
import chan16_v5_mondf_v5link as v5link  # embedded python block
import chan16_v5_mondf_xcorr as xcorr  # embedded python block
import sip
import threading
import time
from gnuradio import gr
from gnuradio.filter import firdes
from gnuradio.fft import window
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation



def snipfcn_raster_width(self):
    self._raster_a_win.setMinimumWidth(1)
    self._raster_b_win.setMinimumWidth(1)


def snippets_main_after_init(tb):
    snipfcn_raster_width(tb)

class chan16_v5_mondf(gr.top_block, Qt.QWidget):

    def __init__(self, ctl='tcp://127.0.0.1:5560', data_a='tcp://127.0.0.1:5555', data_b='tcp://127.0.0.1:5556', meta='tcp://127.0.0.1:5561', pairs='tcp://127.0.0.1:5559', rx_a=0, rx_b=2):
        gr.top_block.__init__(self, "v5 MON / DF -- 16-channel PFB x 2 chains", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("v5 MON / DF -- 16-channel PFB x 2 chains")
        qtgui.util.check_set_qss()
        try:
            self.setWindowIcon(Qt.QIcon.fromTheme('gnuradio-grc'))
        except BaseException as exc:
            print(f"Qt GUI: Could not set Icon: {str(exc)}", file=sys.stderr)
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

        self.settings = Qt.QSettings("gnuradio/flowgraphs", "chan16_v5_mondf")

        try:
            geometry = self.settings.value("geometry")
            if geometry:
                self.restoreGeometry(geometry)
        except BaseException as exc:
            print(f"Qt GUI: Could not restore geometry: {str(exc)}", file=sys.stderr)
        self.flowgraph_started = threading.Event()

        ##################################################
        # Parameters
        ##################################################
        self.ctl = ctl
        self.data_a = data_a
        self.data_b = data_b
        self.meta = meta
        self.pairs = pairs
        self.rx_a = rx_a
        self.rx_b = rx_b

        ##################################################
        # Variables
        ##################################################
        self.bw_khz_b = bw_khz_b = 200
        self.bw_khz_a = bw_khz_a = 200
        self.freq_mhz_b = freq_mhz_b = 446.10625
        self.freq_mhz_a = freq_mhz_a = 446.10625
        self.bw_b = bw_b = bw_khz_b * 1e3 if bw_khz_b < 100000 else bw_khz_b
        self.bw_a = bw_a = bw_khz_a * 1e3 if bw_khz_a < 100000 else bw_khz_a
        self.xs = xs = ''
        self.tel6 = tel6 = ''
        self.tel5 = tel5 = ''
        self.tel4 = tel4 = ''
        self.tel3 = tel3 = ''
        self.tel2 = tel2 = ''
        self.tel1 = tel1 = ''
        self.td = td = ''
        self.sw = sw = ''
        self.st = st = 'waiting for the host...'
        self.spacing_b = spacing_b = bw_b / 16.0
        self.spacing_a = spacing_a = bw_a / 16.0
        self.sel = sel = 0
        self.rs = rs = ''
        self.pl_b = pl_b = ''
        self.pl_a = pl_a = ''
        self.lo_b = lo_b = freq_mhz_b * 1e6
        self.lo_a = lo_a = freq_mhz_a * 1e6
        self.lks = lks = ''
        self.ev = ev = ''
        self.ch_rate_a = ch_rate_a = 2.0 * bw_a / 16.0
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
        self.scan_b = scan_b = 0
        self.scan_a = scan_a = 0
        self.op_mode = op_mode = 2
        self.look_b = look_b = '881.5:5000:2, 942.5:5000:2, 1842.5:5000:2, 2140:5000:2, 2350:5000:2, 3485:5000:2'
        self.look_a = look_a = '420:200:2, 446.006:200:2, 450:200:2, 451:200:2, 1090:2000:2'
        self.lbl_xs = lbl_xs = xs
        self.lbl_tel6 = lbl_tel6 = tel6
        self.lbl_tel5 = lbl_tel5 = tel5
        self.lbl_tel4 = lbl_tel4 = tel4
        self.lbl_tel3 = lbl_tel3 = tel3
        self.lbl_tel2 = lbl_tel2 = tel2
        self.lbl_tel1 = lbl_tel1 = tel1
        self.lbl_td = lbl_td = td
        self.lbl_sw = lbl_sw = sw
        self.lbl_st = lbl_st = st
        self.lbl_rs = lbl_rs = rs
        self.lbl_pl_b = lbl_pl_b = pl_b
        self.lbl_pl_a = lbl_pl_a = pl_a
        self.lbl_lks = lbl_lks = lks
        self.lbl_ev = lbl_ev = ev
        self.lbl_al = lbl_al = al
        self.keep_n_b = keep_n_b = max(1, int(bw_b / 8.0 / 10.0))
        self.keep_n_a = keep_n_a = max(1, int(bw_a / 8.0 / 10.0))
        self.gain = gain = 30
        self.fc_sel_b = fc_sel_b = lo_b + (sel if sel < 8 else sel - 16) * spacing_b
        self.fc_sel_a = fc_sel_a = lo_a + (sel if sel < 8 else sel - 16) * spacing_a
        self.ch_rate_b = ch_rate_b = 2.0 * bw_b / 16.0
        self.btn_stop = btn_stop = 0
        self.btn_start = btn_start = 0
        self.btn_resync = btn_resync = 0
        self.btn_mode = btn_mode = 0
        self.avg_n = avg_n = max(8, int(ch_rate_a * 0.01))

        ##################################################
        # Blocks
        ##################################################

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
        self.tabs_widget_3 = Qt.QWidget()
        self.tabs_layout_3 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_3)
        self.tabs_grid_layout_3 = Qt.QGridLayout()
        self.tabs_layout_3.addLayout(self.tabs_grid_layout_3)
        self.tabs.addTab(self.tabs_widget_3, 'MON looks + start telemetry')
        self.top_grid_layout.addWidget(self.tabs, 9, 0, 10, 8)
        for r in range(9, 19):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._thr_range = qtgui.Range(6.0, 24.0, 0.5, 9.0, 110)
        self._thr_win = qtgui.RangeWidget(self._thr_range, self.set_thr, "Threshold dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thr_win, 6, 2, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._sel_range = qtgui.Range(0, 15, 1, 0, 110)
        self._sel_win = qtgui.RangeWidget(self._sel_range, self.set_sel, "Channel", "counter_slider", int, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._sel_win, 6, 4, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        _scan_b_check_box = Qt.QCheckBox("Scan B (MON)")
        self._scan_b_choices = {True: 1, False: 0}
        self._scan_b_choices_inv = dict((v,k) for k,v in self._scan_b_choices.items())
        self._scan_b_callback = lambda i: Qt.QMetaObject.invokeMethod(_scan_b_check_box, "setChecked", Qt.Q_ARG("bool", self._scan_b_choices_inv[i]))
        self._scan_b_callback(self.scan_b)
        _scan_b_check_box.stateChanged.connect(lambda i: self.set_scan_b(self._scan_b_choices[bool(i)]))
        self.tabs_grid_layout_3.addWidget(_scan_b_check_box, 8, 3, 1, 1)
        for r in range(8, 9):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(3, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        _scan_a_check_box = Qt.QCheckBox("Scan A (MON)")
        self._scan_a_choices = {True: 1, False: 0}
        self._scan_a_choices_inv = dict((v,k) for k,v in self._scan_a_choices.items())
        self._scan_a_callback = lambda i: Qt.QMetaObject.invokeMethod(_scan_a_check_box, "setChecked", Qt.Q_ARG("bool", self._scan_a_choices_inv[i]))
        self._scan_a_callback(self.scan_a)
        _scan_a_check_box.stateChanged.connect(lambda i: self.set_scan_a(self._scan_a_choices[bool(i)]))
        self.tabs_grid_layout_3.addWidget(_scan_a_check_box, 7, 3, 1, 1)
        for r in range(7, 8):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(3, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        # Create the options list
        self._op_mode_options = [1, 2]
        # Create the labels list
        self._op_mode_labels = ['MON', 'DF']
        # Create the combo box
        self._op_mode_tool_bar = Qt.QToolBar(self)
        self._op_mode_tool_bar.addWidget(Qt.QLabel("Mode" + ": "))
        self._op_mode_combo_box = Qt.QComboBox()
        self._op_mode_tool_bar.addWidget(self._op_mode_combo_box)
        for _label in self._op_mode_labels: self._op_mode_combo_box.addItem(_label)
        self._op_mode_callback = lambda i: Qt.QMetaObject.invokeMethod(self._op_mode_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._op_mode_options.index(i)))
        self._op_mode_callback(self.op_mode)
        self._op_mode_combo_box.currentIndexChanged.connect(
            lambda i: self.set_op_mode(self._op_mode_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._op_mode_tool_bar, 7, 6, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 7):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._look_b_tool_bar = Qt.QToolBar(self)
        self._look_b_tool_bar.addWidget(Qt.QLabel("Looks B  MHz:kHz:s (Enter)" + ": "))
        self._look_b_line_edit = Qt.QLineEdit(str(self.look_b))
        self._look_b_tool_bar.addWidget(self._look_b_line_edit)
        self._look_b_line_edit.editingFinished.connect(
            lambda: self.set_look_b(str(str(self._look_b_line_edit.text()))))
        self.tabs_grid_layout_3.addWidget(self._look_b_tool_bar, 8, 0, 1, 3)
        for r in range(8, 9):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 3):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._look_a_tool_bar = Qt.QToolBar(self)
        self._look_a_tool_bar.addWidget(Qt.QLabel("Looks A  MHz:kHz:s (Enter)" + ": "))
        self._look_a_line_edit = Qt.QLineEdit(str(self.look_a))
        self._look_a_tool_bar.addWidget(self._look_a_line_edit)
        self._look_a_line_edit.editingFinished.connect(
            lambda: self.set_look_a(str(str(self._look_a_line_edit.text()))))
        self.tabs_grid_layout_3.addWidget(self._look_a_tool_bar, 7, 0, 1, 3)
        for r in range(7, 8):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 3):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._gain_range = qtgui.Range(0, 31.5, 0.5, 30, 110)
        self._gain_win = qtgui.RangeWidget(self._gain_range, self.set_gain, "RX gain dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._gain_win, 6, 0, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._freq_mhz_b_tool_bar = Qt.QToolBar(self)
        self._freq_mhz_b_tool_bar.addWidget(Qt.QLabel("LO B MHz (MON only)" + ": "))
        self._freq_mhz_b_line_edit = Qt.QLineEdit(str(self.freq_mhz_b))
        self._freq_mhz_b_tool_bar.addWidget(self._freq_mhz_b_line_edit)
        self._freq_mhz_b_line_edit.editingFinished.connect(
            lambda: self.set_freq_mhz_b(eng_notation.str_to_num(str(self._freq_mhz_b_line_edit.text()))))
        self.top_grid_layout.addWidget(self._freq_mhz_b_tool_bar, 5, 4, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._freq_mhz_a_tool_bar = Qt.QToolBar(self)
        self._freq_mhz_a_tool_bar.addWidget(Qt.QLabel("LO A MHz (Enter)" + ": "))
        self._freq_mhz_a_line_edit = Qt.QLineEdit(str(self.freq_mhz_a))
        self._freq_mhz_a_tool_bar.addWidget(self._freq_mhz_a_line_edit)
        self._freq_mhz_a_line_edit.editingFinished.connect(
            lambda: self.set_freq_mhz_a(eng_notation.str_to_num(str(self._freq_mhz_a_line_edit.text()))))
        self.top_grid_layout.addWidget(self._freq_mhz_a_tool_bar, 5, 0, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_stop_push_button = Qt.QPushButton('STOP')
        _btn_stop_push_button = Qt.QPushButton('STOP')
        self._btn_stop_choices = {'Pressed': 1, 'Released': 0}
        _btn_stop_push_button.pressed.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Pressed']))
        _btn_stop_push_button.released.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Released']))
        self.top_grid_layout.addWidget(_btn_stop_push_button, 7, 2, 1, 2)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_start_push_button = Qt.QPushButton('START (coherent)')
        _btn_start_push_button = Qt.QPushButton('START (coherent)')
        self._btn_start_choices = {'Pressed': 1, 'Released': 0}
        _btn_start_push_button.pressed.connect(lambda: self.set_btn_start(self._btn_start_choices['Pressed']))
        _btn_start_push_button.released.connect(lambda: self.set_btn_start(self._btn_start_choices['Released']))
        self.top_grid_layout.addWidget(_btn_start_push_button, 7, 0, 1, 2)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_resync_push_button = Qt.QPushButton('RESYNC (restart)')
        _btn_resync_push_button = Qt.QPushButton('RESYNC (restart)')
        self._btn_resync_choices = {'Pressed': 1, 'Released': 0}
        _btn_resync_push_button.pressed.connect(lambda: self.set_btn_resync(self._btn_resync_choices['Pressed']))
        _btn_resync_push_button.released.connect(lambda: self.set_btn_resync(self._btn_resync_choices['Released']))
        self.top_grid_layout.addWidget(_btn_resync_push_button, 7, 4, 1, 2)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_mode_push_button = Qt.QPushButton('APPLY MODE')
        _btn_mode_push_button = Qt.QPushButton('APPLY MODE')
        self._btn_mode_choices = {'Pressed': 1, 'Released': 0}
        _btn_mode_push_button.pressed.connect(lambda: self.set_btn_mode(self._btn_mode_choices['Pressed']))
        _btn_mode_push_button.released.connect(lambda: self.set_btn_mode(self._btn_mode_choices['Released']))
        self.top_grid_layout.addWidget(_btn_mode_push_button, 7, 7, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(7, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.xcorr = xcorr.blk(window=x_win, max_lag=16)
        self.v5link = v5link.blk(meta_addr=meta, ctl_addr=ctl, rx_a=rx_a, rx_b=rx_b, thr=thr, gain=gain, bw_a=bw_a, bw_b=bw_b, freq_mhz_a=freq_mhz_a, freq_mhz_b=freq_mhz_b, sw_mask=sw_mask, xch=sel, btn_start=btn_start, btn_stop=btn_stop, btn_resync=btn_resync, timeout_s=20.0, armed=1, op_mode=op_mode, btn_mode=btn_mode, look_a=look_a, look_b=look_b, scan_a=scan_a, scan_b=scan_b)
        self.probe_b = probe_b.blk(name='rx%d' % rx_b, bw=bw_b, keep_n=keep_n_b)
        self.probe_a = probe_a.blk(name='rx%d' % rx_a, bw=bw_a, keep_n=keep_n_a)
        self.zmq_x = zeromq.sub_source(gr.sizeof_gr_complex, 1, pairs, 100, False, 64, '', False)
        self.zmq_b = zeromq.sub_source(gr.sizeof_gr_complex, 1, data_b, 100, False, 64, '', False)
        self.zmq_a = zeromq.sub_source(gr.sizeof_gr_complex, 1, data_a, 100, False, 64, '', False)
        def _xs_probe():
          self.flowgraph_started.wait()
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
            fc_sel_b, #fc
            ch_rate_b, #bw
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
            fc_sel_a, #fc
            ch_rate_a, #bw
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
        def _tel6_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.tel6()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_tel6,val))
              except AttributeError:
                self.set_tel6(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _tel6_thread = threading.Thread(target=_tel6_probe)
        _tel6_thread.daemon = True
        _tel6_thread.start()
        def _tel5_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.tel5()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_tel5,val))
              except AttributeError:
                self.set_tel5(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _tel5_thread = threading.Thread(target=_tel5_probe)
        _tel5_thread.daemon = True
        _tel5_thread.start()
        def _tel4_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.tel4()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_tel4,val))
              except AttributeError:
                self.set_tel4(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _tel4_thread = threading.Thread(target=_tel4_probe)
        _tel4_thread.daemon = True
        _tel4_thread.start()
        def _tel3_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.tel3()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_tel3,val))
              except AttributeError:
                self.set_tel3(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _tel3_thread = threading.Thread(target=_tel3_probe)
        _tel3_thread.daemon = True
        _tel3_thread.start()
        def _tel2_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.tel2()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_tel2,val))
              except AttributeError:
                self.set_tel2(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _tel2_thread = threading.Thread(target=_tel2_probe)
        _tel2_thread.daemon = True
        _tel2_thread.start()
        def _tel1_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.tel1()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_tel1,val))
              except AttributeError:
                self.set_tel1(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _tel1_thread = threading.Thread(target=_tel1_probe)
        _tel1_thread.daemon = True
        _tel1_thread.start()
        self.tdelay = tdelay.blk(fs=2.0 * (200e6 / max(3, round(200e6 / bw_a))) / 16.0, secs=4.0, every=1.0, xch=sel)
        def _td_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.tdelay.summary()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_td,val))
              except AttributeError:
                self.set_td(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _td_thread = threading.Thread(target=_td_probe)
        _td_thread.daemon = True
        _td_thread.start()
        def _sw_probe():
          self.flowgraph_started.wait()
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
          self.flowgraph_started.wait()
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
            fc_sel_b, #fc
            ch_rate_b, #bw
            'Chain B: selected channel spectrum', #name
            1,
            None # parent
        )
        self.spec_b.set_update_time(0.25)
        self.spec_b.set_y_axis((-140), 10)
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
            fc_sel_a, #fc
            ch_rate_a, #bw
            'Chain A: selected channel spectrum', #name
            1,
            None # parent
        )
        self.spec_a.set_update_time(0.25)
        self.spec_a.set_y_axis((-140), 10)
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
          self.flowgraph_started.wait()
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
        self.raster_b.set_intensity_range((-130), 0)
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
        self.tabs_grid_layout_0.addWidget(self._raster_b_win, 0, 1, 1, 1)
        for r in range(0, 1):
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
        self.raster_a.set_intensity_range((-130), 0)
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
        self.tabs_grid_layout_0.addWidget(self._raster_a_win, 0, 0, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        def _pl_b_probe():
          self.flowgraph_started.wait()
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
          self.flowgraph_started.wait()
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
            ch_rate_a / avg_n, #samp_rate
            'Phase A - B, selected channel [deg]', #name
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
        def _lks_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v5link.looks()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_lks,val))
              except AttributeError:
                self.set_lks(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _lks_thread = threading.Thread(target=_lks_probe)
        _lks_thread.daemon = True
        _lks_thread.start()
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
        self._lbl_tel6_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_tel6_formatter = None
        else:
            self._lbl_tel6_formatter = lambda x: str(x)

        self._lbl_tel6_tool_bar.addWidget(Qt.QLabel("T6"))
        self._lbl_tel6_label = Qt.QLabel(str(self._lbl_tel6_formatter(self.lbl_tel6)))
        self._lbl_tel6_tool_bar.addWidget(self._lbl_tel6_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_tel6_tool_bar, 5, 0, 1, 4)
        for r in range(5, 6):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._lbl_tel5_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_tel5_formatter = None
        else:
            self._lbl_tel5_formatter = lambda x: str(x)

        self._lbl_tel5_tool_bar.addWidget(Qt.QLabel("T5"))
        self._lbl_tel5_label = Qt.QLabel(str(self._lbl_tel5_formatter(self.lbl_tel5)))
        self._lbl_tel5_tool_bar.addWidget(self._lbl_tel5_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_tel5_tool_bar, 4, 0, 1, 4)
        for r in range(4, 5):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._lbl_tel4_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_tel4_formatter = None
        else:
            self._lbl_tel4_formatter = lambda x: str(x)

        self._lbl_tel4_tool_bar.addWidget(Qt.QLabel("T4"))
        self._lbl_tel4_label = Qt.QLabel(str(self._lbl_tel4_formatter(self.lbl_tel4)))
        self._lbl_tel4_tool_bar.addWidget(self._lbl_tel4_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_tel4_tool_bar, 3, 0, 1, 4)
        for r in range(3, 4):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._lbl_tel3_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_tel3_formatter = None
        else:
            self._lbl_tel3_formatter = lambda x: str(x)

        self._lbl_tel3_tool_bar.addWidget(Qt.QLabel("T3"))
        self._lbl_tel3_label = Qt.QLabel(str(self._lbl_tel3_formatter(self.lbl_tel3)))
        self._lbl_tel3_tool_bar.addWidget(self._lbl_tel3_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_tel3_tool_bar, 2, 0, 1, 4)
        for r in range(2, 3):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._lbl_tel2_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_tel2_formatter = None
        else:
            self._lbl_tel2_formatter = lambda x: str(x)

        self._lbl_tel2_tool_bar.addWidget(Qt.QLabel("T2"))
        self._lbl_tel2_label = Qt.QLabel(str(self._lbl_tel2_formatter(self.lbl_tel2)))
        self._lbl_tel2_tool_bar.addWidget(self._lbl_tel2_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_tel2_tool_bar, 1, 0, 1, 4)
        for r in range(1, 2):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._lbl_tel1_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_tel1_formatter = None
        else:
            self._lbl_tel1_formatter = lambda x: str(x)

        self._lbl_tel1_tool_bar.addWidget(Qt.QLabel("Start"))
        self._lbl_tel1_label = Qt.QLabel(str(self._lbl_tel1_formatter(self.lbl_tel1)))
        self._lbl_tel1_tool_bar.addWidget(self._lbl_tel1_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_tel1_tool_bar, 0, 0, 1, 4)
        for r in range(0, 1):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
        self._lbl_td_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_td_formatter = None
        else:
            self._lbl_td_formatter = lambda x: str(x)

        self._lbl_td_tool_bar.addWidget(Qt.QLabel("RF timing"))
        self._lbl_td_label = Qt.QLabel(str(self._lbl_td_formatter(self.lbl_td)))
        self._lbl_td_tool_bar.addWidget(self._lbl_td_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_td_tool_bar, 6, 0, 1, 4)
        for r in range(6, 7):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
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
        self._lbl_lks_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_lks_formatter = None
        else:
            self._lbl_lks_formatter = lambda x: str(x)

        self._lbl_lks_tool_bar.addWidget(Qt.QLabel("Looks"))
        self._lbl_lks_label = Qt.QLabel(str(self._lbl_lks_formatter(self.lbl_lks)))
        self._lbl_lks_tool_bar.addWidget(self._lbl_lks_label)
        self.tabs_grid_layout_3.addWidget(self._lbl_lks_tool_bar, 9, 0, 1, 4)
        for r in range(9, 10):
            self.tabs_grid_layout_3.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_3.setColumnStretch(c, 1)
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
            (-16),
            1,
            'lag [frames]',
            'match',
            'Lag scan: where A and B match best',
            1, # Number of inputs
            None # parent
        )
        self.lag_view.set_update_time(0.10)
        self.lag_view.set_y_axis((-40), 3)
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
        self.keep_b = blocks.keep_one_in_n(gr.sizeof_float*16, keep_n_b)
        self.keep_a = blocks.keep_one_in_n(gr.sizeof_float*16, keep_n_a)
        self.iq_b = qtgui.time_sink_c(
            1024, #size
            ch_rate_b, #samp_rate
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
            ch_rate_a, #samp_rate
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
        self.flp_b = blocks.add_const_ff((1e-24))
        self.flp_a = blocks.add_const_ff((1e-24))
        self.floor_b = blocks.add_const_vff([1e-13] * 16)
        self.floor_a = blocks.add_const_vff([1e-13] * 16)
        self.fl_ab = blocks.add_const_ff((1e-12))
        def _ev_probe():
          self.flowgraph_started.wait()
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
        self.dbp_b = blocks.nlog10_ff((-10), 1, 0)
        self.dbp_a = blocks.nlog10_ff((-10), 1, 0)
        self.db_b = blocks.nlog10_ff(10, 16, 0)
        self.db_ab = blocks.nlog10_ff(20, 1, 0)
        self.db_a = blocks.nlog10_ff(10, 16, 0)
        self.coh_view = qtgui.time_sink_f(
            500, #size
            ch_rate_a / avg_n, #samp_rate
            'Coherence A - B, selected channel [dB]', #name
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
        self._bw_khz_b_tool_bar = Qt.QToolBar(self)
        self._bw_khz_b_tool_bar.addWidget(Qt.QLabel("BW B kHz (MON only)" + ": "))
        self._bw_khz_b_line_edit = Qt.QLineEdit(str(self.bw_khz_b))
        self._bw_khz_b_tool_bar.addWidget(self._bw_khz_b_line_edit)
        self._bw_khz_b_line_edit.editingFinished.connect(
            lambda: self.set_bw_khz_b(eng_notation.str_to_num(str(self._bw_khz_b_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_khz_b_tool_bar, 5, 6, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_khz_a_tool_bar = Qt.QToolBar(self)
        self._bw_khz_a_tool_bar.addWidget(Qt.QLabel("BW A kHz (Enter)" + ": "))
        self._bw_khz_a_line_edit = Qt.QLineEdit(str(self.bw_khz_a))
        self._bw_khz_a_tool_bar.addWidget(self._bw_khz_a_line_edit)
        self._bw_khz_a_line_edit.editingFinished.connect(
            lambda: self.set_bw_khz_a(eng_notation.str_to_num(str(self._bw_khz_a_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_khz_a_tool_bar, 5, 2, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.avgp_b = blocks.moving_average_ff(avg_n, (1.0 / avg_n), 4000, 1)
        self.avgp_a = blocks.moving_average_ff(avg_n, (1.0 / avg_n), 4000, 1)
        self.avg_ab = blocks.moving_average_cc(avg_n, 1.0 / avg_n, 4000, 1)
        self.arg_ab = blocks.complex_to_arg(1)
        def _al_probe():
          self.flowgraph_started.wait()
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
        self.top_grid_layout.addWidget(_a8_check_box, 8, 7, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(7, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a7_check_box = Qt.QCheckBox("Ant 7 (Y6)")
        self._a7_choices = {True: 1, False: 0}
        self._a7_choices_inv = dict((v,k) for k,v in self._a7_choices.items())
        self._a7_callback = lambda i: Qt.QMetaObject.invokeMethod(_a7_check_box, "setChecked", Qt.Q_ARG("bool", self._a7_choices_inv[i]))
        self._a7_callback(self.a7)
        _a7_check_box.stateChanged.connect(lambda i: self.set_a7(self._a7_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a7_check_box, 8, 6, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 7):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a6_check_box = Qt.QCheckBox("Ant 6 (Y5)")
        self._a6_choices = {True: 1, False: 0}
        self._a6_choices_inv = dict((v,k) for k,v in self._a6_choices.items())
        self._a6_callback = lambda i: Qt.QMetaObject.invokeMethod(_a6_check_box, "setChecked", Qt.Q_ARG("bool", self._a6_choices_inv[i]))
        self._a6_callback(self.a6)
        _a6_check_box.stateChanged.connect(lambda i: self.set_a6(self._a6_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a6_check_box, 8, 5, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(5, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a5_check_box = Qt.QCheckBox("Ant 5 (Y4)")
        self._a5_choices = {True: 1, False: 0}
        self._a5_choices_inv = dict((v,k) for k,v in self._a5_choices.items())
        self._a5_callback = lambda i: Qt.QMetaObject.invokeMethod(_a5_check_box, "setChecked", Qt.Q_ARG("bool", self._a5_choices_inv[i]))
        self._a5_callback(self.a5)
        _a5_check_box.stateChanged.connect(lambda i: self.set_a5(self._a5_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a5_check_box, 8, 4, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 5):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a4_check_box = Qt.QCheckBox("Ant 4 (Y3)")
        self._a4_choices = {True: 1, False: 0}
        self._a4_choices_inv = dict((v,k) for k,v in self._a4_choices.items())
        self._a4_callback = lambda i: Qt.QMetaObject.invokeMethod(_a4_check_box, "setChecked", Qt.Q_ARG("bool", self._a4_choices_inv[i]))
        self._a4_callback(self.a4)
        _a4_check_box.stateChanged.connect(lambda i: self.set_a4(self._a4_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a4_check_box, 8, 3, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a3_check_box = Qt.QCheckBox("Ant 3 (Y2)")
        self._a3_choices = {True: 1, False: 0}
        self._a3_choices_inv = dict((v,k) for k,v in self._a3_choices.items())
        self._a3_callback = lambda i: Qt.QMetaObject.invokeMethod(_a3_check_box, "setChecked", Qt.Q_ARG("bool", self._a3_choices_inv[i]))
        self._a3_callback(self.a3)
        _a3_check_box.stateChanged.connect(lambda i: self.set_a3(self._a3_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a3_check_box, 8, 2, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a2_check_box = Qt.QCheckBox("Ant 2 (Y1)")
        self._a2_choices = {True: 1, False: 0}
        self._a2_choices_inv = dict((v,k) for k,v in self._a2_choices.items())
        self._a2_callback = lambda i: Qt.QMetaObject.invokeMethod(_a2_check_box, "setChecked", Qt.Q_ARG("bool", self._a2_choices_inv[i]))
        self._a2_callback(self.a2)
        _a2_check_box.stateChanged.connect(lambda i: self.set_a2(self._a2_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a2_check_box, 8, 1, 1, 1)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        _a1_check_box = Qt.QCheckBox("Ant 1 (Y0)")
        self._a1_choices = {True: 1, False: 0}
        self._a1_choices_inv = dict((v,k) for k,v in self._a1_choices.items())
        self._a1_callback = lambda i: Qt.QMetaObject.invokeMethod(_a1_check_box, "setChecked", Qt.Q_ARG("bool", self._a1_choices_inv[i]))
        self._a1_callback(self.a1)
        _a1_check_box.stateChanged.connect(lambda i: self.set_a1(self._a1_choices[bool(i)]))
        self.top_grid_layout.addWidget(_a1_check_box, 8, 0, 1, 1)
        for r in range(8, 9):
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
        self.connect((self.db_a, 0), (self.probe_a, 0))
        self.connect((self.db_a, 0), (self.v2s_a, 0))
        self.connect((self.db_ab, 0), (self.coh, 0))
        self.connect((self.db_b, 0), (self.probe_b, 0))
        self.connect((self.db_b, 0), (self.v2s_b, 0))
        self.connect((self.dbp_a, 0), (self.coh, 1))
        self.connect((self.dbp_b, 0), (self.coh, 2))
        self.connect((self.dec_ab, 0), (self.arg_ab, 0))
        self.connect((self.dec_ab, 0), (self.mag_ab, 0))
        self.connect((self.decp_a, 0), (self.flp_a, 0))
        self.connect((self.decp_b, 0), (self.flp_b, 0))
        self.connect((self.deg_ab, 0), (self.phase_view, 0))
        self.connect((self.deint_a, 3), (self.chsel_a, 3))
        self.connect((self.deint_a, 1), (self.chsel_a, 1))
        self.connect((self.deint_a, 11), (self.chsel_a, 11))
        self.connect((self.deint_a, 0), (self.chsel_a, 0))
        self.connect((self.deint_a, 5), (self.chsel_a, 5))
        self.connect((self.deint_a, 14), (self.chsel_a, 14))
        self.connect((self.deint_a, 9), (self.chsel_a, 9))
        self.connect((self.deint_a, 6), (self.chsel_a, 6))
        self.connect((self.deint_a, 15), (self.chsel_a, 15))
        self.connect((self.deint_a, 2), (self.chsel_a, 2))
        self.connect((self.deint_a, 4), (self.chsel_a, 4))
        self.connect((self.deint_a, 10), (self.chsel_a, 10))
        self.connect((self.deint_a, 8), (self.chsel_a, 8))
        self.connect((self.deint_a, 13), (self.chsel_a, 13))
        self.connect((self.deint_a, 7), (self.chsel_a, 7))
        self.connect((self.deint_a, 12), (self.chsel_a, 12))
        self.connect((self.deint_b, 6), (self.chsel_b, 6))
        self.connect((self.deint_b, 0), (self.chsel_b, 0))
        self.connect((self.deint_b, 14), (self.chsel_b, 14))
        self.connect((self.deint_b, 10), (self.chsel_b, 10))
        self.connect((self.deint_b, 8), (self.chsel_b, 8))
        self.connect((self.deint_b, 1), (self.chsel_b, 1))
        self.connect((self.deint_b, 5), (self.chsel_b, 5))
        self.connect((self.deint_b, 2), (self.chsel_b, 2))
        self.connect((self.deint_b, 15), (self.chsel_b, 15))
        self.connect((self.deint_b, 11), (self.chsel_b, 11))
        self.connect((self.deint_b, 9), (self.chsel_b, 9))
        self.connect((self.deint_b, 12), (self.chsel_b, 12))
        self.connect((self.deint_b, 4), (self.chsel_b, 4))
        self.connect((self.deint_b, 13), (self.chsel_b, 13))
        self.connect((self.deint_b, 3), (self.chsel_b, 3))
        self.connect((self.deint_b, 7), (self.chsel_b, 7))
        self.connect((self.deint_x, 0), (self.p_a, 0))
        self.connect((self.deint_x, 1), (self.p_b, 0))
        self.connect((self.deint_x, 0), (self.tdelay, 0))
        self.connect((self.deint_x, 1), (self.tdelay, 1))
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
        self.settings = Qt.QSettings("gnuradio/flowgraphs", "chan16_v5_mondf")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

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

    def get_meta(self):
        return self.meta

    def set_meta(self, meta):
        self.meta = meta

    def get_pairs(self):
        return self.pairs

    def set_pairs(self, pairs):
        self.pairs = pairs

    def get_rx_a(self):
        return self.rx_a

    def set_rx_a(self, rx_a):
        self.rx_a = rx_a

    def get_rx_b(self):
        return self.rx_b

    def set_rx_b(self, rx_b):
        self.rx_b = rx_b

    def get_bw_khz_b(self):
        return self.bw_khz_b

    def set_bw_khz_b(self, bw_khz_b):
        self.bw_khz_b = bw_khz_b
        self.set_bw_b(self.bw_khz_b * 1e3 if self.bw_khz_b < 100000 else self.bw_khz_b)
        Qt.QMetaObject.invokeMethod(self._bw_khz_b_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_khz_b)))

    def get_bw_khz_a(self):
        return self.bw_khz_a

    def set_bw_khz_a(self, bw_khz_a):
        self.bw_khz_a = bw_khz_a
        self.set_bw_a(self.bw_khz_a * 1e3 if self.bw_khz_a < 100000 else self.bw_khz_a)
        Qt.QMetaObject.invokeMethod(self._bw_khz_a_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_khz_a)))

    def get_freq_mhz_b(self):
        return self.freq_mhz_b

    def set_freq_mhz_b(self, freq_mhz_b):
        self.freq_mhz_b = freq_mhz_b
        Qt.QMetaObject.invokeMethod(self._freq_mhz_b_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.freq_mhz_b)))
        self.set_lo_b(self.freq_mhz_b * 1e6)
        self.v5link.freq_mhz_b = self.freq_mhz_b

    def get_freq_mhz_a(self):
        return self.freq_mhz_a

    def set_freq_mhz_a(self, freq_mhz_a):
        self.freq_mhz_a = freq_mhz_a
        Qt.QMetaObject.invokeMethod(self._freq_mhz_a_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.freq_mhz_a)))
        self.set_lo_a(self.freq_mhz_a * 1e6)
        self.v5link.freq_mhz_a = self.freq_mhz_a

    def get_bw_b(self):
        return self.bw_b

    def set_bw_b(self, bw_b):
        self.bw_b = bw_b
        self.set_ch_rate_b(2.0 * self.bw_b / 16.0)
        self.set_keep_n_b(max(1, int(self.bw_b / 8.0 / 10.0)))
        self.set_spacing_b(self.bw_b / 16.0)
        self.probe_b.bw = self.bw_b
        self.v5link.bw_b = self.bw_b

    def get_bw_a(self):
        return self.bw_a

    def set_bw_a(self, bw_a):
        self.bw_a = bw_a
        self.set_ch_rate_a(2.0 * self.bw_a / 16.0)
        self.set_keep_n_a(max(1, int(self.bw_a / 8.0 / 10.0)))
        self.set_spacing_a(self.bw_a / 16.0)
        self.probe_a.bw = self.bw_a
        self.v5link.bw_a = self.bw_a
        self.tdelay.fs = 2.0 * (200e6 / max(3, round(200e6 / self.bw_a))) / 16.0

    def get_xs(self):
        return self.xs

    def set_xs(self, xs):
        self.xs = xs
        self.set_lbl_xs(self.xs)

    def get_tel6(self):
        return self.tel6

    def set_tel6(self, tel6):
        self.tel6 = tel6
        self.set_lbl_tel6(self.tel6)

    def get_tel5(self):
        return self.tel5

    def set_tel5(self, tel5):
        self.tel5 = tel5
        self.set_lbl_tel5(self.tel5)

    def get_tel4(self):
        return self.tel4

    def set_tel4(self, tel4):
        self.tel4 = tel4
        self.set_lbl_tel4(self.tel4)

    def get_tel3(self):
        return self.tel3

    def set_tel3(self, tel3):
        self.tel3 = tel3
        self.set_lbl_tel3(self.tel3)

    def get_tel2(self):
        return self.tel2

    def set_tel2(self, tel2):
        self.tel2 = tel2
        self.set_lbl_tel2(self.tel2)

    def get_tel1(self):
        return self.tel1

    def set_tel1(self, tel1):
        self.tel1 = tel1
        self.set_lbl_tel1(self.tel1)

    def get_td(self):
        return self.td

    def set_td(self, td):
        self.td = td
        self.set_lbl_td(self.td)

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

    def get_spacing_b(self):
        return self.spacing_b

    def set_spacing_b(self, spacing_b):
        self.spacing_b = spacing_b
        self.set_fc_sel_b(self.lo_b + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing_b)

    def get_spacing_a(self):
        return self.spacing_a

    def set_spacing_a(self, spacing_a):
        self.spacing_a = spacing_a
        self.set_fc_sel_a(self.lo_a + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing_a)

    def get_sel(self):
        return self.sel

    def set_sel(self, sel):
        self.sel = sel
        self.set_fc_sel_a(self.lo_a + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing_a)
        self.set_fc_sel_b(self.lo_b + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing_b)
        self.chsel_a.set_input_index(self.sel)
        self.chsel_b.set_input_index(self.sel)
        self.v5link.xch = self.sel
        self.tdelay.xch = self.sel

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

    def get_lo_b(self):
        return self.lo_b

    def set_lo_b(self, lo_b):
        self.lo_b = lo_b
        self.set_fc_sel_b(self.lo_b + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing_b)

    def get_lo_a(self):
        return self.lo_a

    def set_lo_a(self, lo_a):
        self.lo_a = lo_a
        self.set_fc_sel_a(self.lo_a + (self.sel if self.sel < 8 else self.sel - 16) * self.spacing_a)

    def get_lks(self):
        return self.lks

    def set_lks(self, lks):
        self.lks = lks
        self.set_lbl_lks(self.lks)

    def get_ev(self):
        return self.ev

    def set_ev(self, ev):
        self.ev = ev
        self.set_lbl_ev(self.ev)

    def get_ch_rate_a(self):
        return self.ch_rate_a

    def set_ch_rate_a(self, ch_rate_a):
        self.ch_rate_a = ch_rate_a
        self.set_avg_n(max(8, int(self.ch_rate_a * 0.01)))
        self.coh_view.set_samp_rate(self.ch_rate_a / self.avg_n)
        self.iq_a.set_samp_rate(self.ch_rate_a)
        self.phase_view.set_samp_rate(self.ch_rate_a / self.avg_n)
        self.spec_a.set_frequency_range(self.fc_sel_a, self.ch_rate_a)
        self.wf_a.set_frequency_range(self.fc_sel_a, self.ch_rate_a)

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

    def get_scan_b(self):
        return self.scan_b

    def set_scan_b(self, scan_b):
        self.scan_b = scan_b
        self.v5link.scan_b = self.scan_b
        self._scan_b_callback(self.scan_b)

    def get_scan_a(self):
        return self.scan_a

    def set_scan_a(self, scan_a):
        self.scan_a = scan_a
        self.v5link.scan_a = self.scan_a
        self._scan_a_callback(self.scan_a)

    def get_op_mode(self):
        return self.op_mode

    def set_op_mode(self, op_mode):
        self.op_mode = op_mode
        self.v5link.op_mode = self.op_mode
        self._op_mode_callback(self.op_mode)

    def get_look_b(self):
        return self.look_b

    def set_look_b(self, look_b):
        self.look_b = look_b
        self.v5link.look_b = self.look_b
        Qt.QMetaObject.invokeMethod(self._look_b_line_edit, "setText", Qt.Q_ARG("QString", str(self.look_b)))

    def get_look_a(self):
        return self.look_a

    def set_look_a(self, look_a):
        self.look_a = look_a
        self.v5link.look_a = self.look_a
        Qt.QMetaObject.invokeMethod(self._look_a_line_edit, "setText", Qt.Q_ARG("QString", str(self.look_a)))

    def get_lbl_xs(self):
        return self.lbl_xs

    def set_lbl_xs(self, lbl_xs):
        self.lbl_xs = lbl_xs
        Qt.QMetaObject.invokeMethod(self._lbl_xs_label, "setText", Qt.Q_ARG("QString", str(self._lbl_xs_formatter(self.lbl_xs))))

    def get_lbl_tel6(self):
        return self.lbl_tel6

    def set_lbl_tel6(self, lbl_tel6):
        self.lbl_tel6 = lbl_tel6
        Qt.QMetaObject.invokeMethod(self._lbl_tel6_label, "setText", Qt.Q_ARG("QString", str(self._lbl_tel6_formatter(self.lbl_tel6))))

    def get_lbl_tel5(self):
        return self.lbl_tel5

    def set_lbl_tel5(self, lbl_tel5):
        self.lbl_tel5 = lbl_tel5
        Qt.QMetaObject.invokeMethod(self._lbl_tel5_label, "setText", Qt.Q_ARG("QString", str(self._lbl_tel5_formatter(self.lbl_tel5))))

    def get_lbl_tel4(self):
        return self.lbl_tel4

    def set_lbl_tel4(self, lbl_tel4):
        self.lbl_tel4 = lbl_tel4
        Qt.QMetaObject.invokeMethod(self._lbl_tel4_label, "setText", Qt.Q_ARG("QString", str(self._lbl_tel4_formatter(self.lbl_tel4))))

    def get_lbl_tel3(self):
        return self.lbl_tel3

    def set_lbl_tel3(self, lbl_tel3):
        self.lbl_tel3 = lbl_tel3
        Qt.QMetaObject.invokeMethod(self._lbl_tel3_label, "setText", Qt.Q_ARG("QString", str(self._lbl_tel3_formatter(self.lbl_tel3))))

    def get_lbl_tel2(self):
        return self.lbl_tel2

    def set_lbl_tel2(self, lbl_tel2):
        self.lbl_tel2 = lbl_tel2
        Qt.QMetaObject.invokeMethod(self._lbl_tel2_label, "setText", Qt.Q_ARG("QString", str(self._lbl_tel2_formatter(self.lbl_tel2))))

    def get_lbl_tel1(self):
        return self.lbl_tel1

    def set_lbl_tel1(self, lbl_tel1):
        self.lbl_tel1 = lbl_tel1
        Qt.QMetaObject.invokeMethod(self._lbl_tel1_label, "setText", Qt.Q_ARG("QString", str(self._lbl_tel1_formatter(self.lbl_tel1))))

    def get_lbl_td(self):
        return self.lbl_td

    def set_lbl_td(self, lbl_td):
        self.lbl_td = lbl_td
        Qt.QMetaObject.invokeMethod(self._lbl_td_label, "setText", Qt.Q_ARG("QString", str(self._lbl_td_formatter(self.lbl_td))))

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

    def get_lbl_lks(self):
        return self.lbl_lks

    def set_lbl_lks(self, lbl_lks):
        self.lbl_lks = lbl_lks
        Qt.QMetaObject.invokeMethod(self._lbl_lks_label, "setText", Qt.Q_ARG("QString", str(self._lbl_lks_formatter(self.lbl_lks))))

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

    def get_keep_n_b(self):
        return self.keep_n_b

    def set_keep_n_b(self, keep_n_b):
        self.keep_n_b = keep_n_b
        self.keep_b.set_n(self.keep_n_b)
        self.probe_b.keep_n = self.keep_n_b

    def get_keep_n_a(self):
        return self.keep_n_a

    def set_keep_n_a(self, keep_n_a):
        self.keep_n_a = keep_n_a
        self.keep_a.set_n(self.keep_n_a)
        self.probe_a.keep_n = self.keep_n_a

    def get_gain(self):
        return self.gain

    def set_gain(self, gain):
        self.gain = gain
        self.v5link.gain = self.gain

    def get_fc_sel_b(self):
        return self.fc_sel_b

    def set_fc_sel_b(self, fc_sel_b):
        self.fc_sel_b = fc_sel_b
        self.spec_b.set_frequency_range(self.fc_sel_b, self.ch_rate_b)
        self.wf_b.set_frequency_range(self.fc_sel_b, self.ch_rate_b)

    def get_fc_sel_a(self):
        return self.fc_sel_a

    def set_fc_sel_a(self, fc_sel_a):
        self.fc_sel_a = fc_sel_a
        self.spec_a.set_frequency_range(self.fc_sel_a, self.ch_rate_a)
        self.wf_a.set_frequency_range(self.fc_sel_a, self.ch_rate_a)

    def get_ch_rate_b(self):
        return self.ch_rate_b

    def set_ch_rate_b(self, ch_rate_b):
        self.ch_rate_b = ch_rate_b
        self.iq_b.set_samp_rate(self.ch_rate_b)
        self.spec_b.set_frequency_range(self.fc_sel_b, self.ch_rate_b)
        self.wf_b.set_frequency_range(self.fc_sel_b, self.ch_rate_b)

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

    def get_btn_mode(self):
        return self.btn_mode

    def set_btn_mode(self, btn_mode):
        self.btn_mode = btn_mode
        self.v5link.btn_mode = self.btn_mode

    def get_avg_n(self):
        return self.avg_n

    def set_avg_n(self, avg_n):
        self.avg_n = avg_n
        self.avg_ab.set_length_and_scale(self.avg_n, 1.0 / self.avg_n)
        self.avgp_a.set_length_and_scale(self.avg_n, (1.0 / self.avg_n))
        self.avgp_b.set_length_and_scale(self.avg_n, (1.0 / self.avg_n))
        self.coh_view.set_samp_rate(self.ch_rate_a / self.avg_n)
        self.dec_ab.set_n(self.avg_n)
        self.decp_a.set_n(self.avg_n)
        self.decp_b.set_n(self.avg_n)
        self.phase_view.set_samp_rate(self.ch_rate_a / self.avg_n)



def argument_parser():
    description = 'MON (own LO and BW per chain, look lists) and DF (one LO and BW, coherent start, start telemetry)'
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--ctl", dest="ctl", type=str, default='tcp://127.0.0.1:5560',
        help="Set host control [default=%(default)r]")
    parser.add_argument(
        "--data-a", dest="data_a", type=str, default='tcp://127.0.0.1:5555',
        help="Set data stream of chain A (first --ant) [default=%(default)r]")
    parser.add_argument(
        "--data-b", dest="data_b", type=str, default='tcp://127.0.0.1:5556',
        help="Set data stream of chain B (second --ant) [default=%(default)r]")
    parser.add_argument(
        "--meta", dest="meta", type=str, default='tcp://127.0.0.1:5561',
        help="Set host metadata [default=%(default)r]")
    parser.add_argument(
        "--pairs", dest="pairs", type=str, default='tcp://127.0.0.1:5559',
        help="Set host A-B pair stream (frame-aligned) [default=%(default)r]")
    parser.add_argument(
        "--rx-a", dest="rx_a", type=intx, default=0,
        help="Set RX chain of A (the host's first --ant) [default=%(default)r]")
    parser.add_argument(
        "--rx-b", dest="rx_b", type=intx, default=2,
        help="Set RX chain of B (the host's second --ant) [default=%(default)r]")
    return parser


def main(top_block_cls=chan16_v5_mondf, options=None):
    if options is None:
        options = argument_parser().parse_args()

    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(ctl=options.ctl, data_a=options.data_a, data_b=options.data_b, meta=options.meta, pairs=options.pairs, rx_a=options.rx_a, rx_b=options.rx_b)
    snippets_main_after_init(tb)
    tb.start()
    tb.flowgraph_started.set()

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
