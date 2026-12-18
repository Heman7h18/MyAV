#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: v6 operator -- 1:4 PFB x 4 lanes, 2 links (rx_channelize_v6)
# Author: Avgarde Systems
# Description: v6 operator window, 4 lanes / 2 x 10 GbE: status per lane, link load, start proof, controls, one channel viewer
# GNU Radio version: 3.10.12.0

from PyQt5 import Qt
from gnuradio import qtgui
from PyQt5 import QtCore
from PyQt5.QtCore import QObject, pyqtSlot
from gnuradio import blocks
from gnuradio import eng_notation
import quad_v6_operator_src as src  # embedded python block
import quad_v6_operator_v6link as v6link  # embedded python block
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
    self._raster_0_win.setMinimumWidth(1)
    self._bars_0_win.setMinimumWidth(1)
    self._raster_1_win.setMinimumWidth(1)
    self._bars_1_win.setMinimumWidth(1)
    self._raster_2_win.setMinimumWidth(1)
    self._bars_2_win.setMinimumWidth(1)
    self._raster_3_win.setMinimumWidth(1)
    self._bars_3_win.setMinimumWidth(1)
    self._bars_link_win.setMinimumWidth(1)

def snipfcn_follow_host(self):
    self._v6_follow = Qt.QTimer()
    def _v6_follow_host():
        lo, bw = self.v6link.lo_of(self.vlane), self.v6link.bw_of(self.vlane)
        if lo != self.hlo_v:
            self.set_hlo_v(lo)
        if bw != self.hbw_v:
            self.set_hbw_v(bw)
        for k, v in self.v6link.take_adopt().items():
            getattr(self, 'set_' + k)(v)
    self._v6_follow.timeout.connect(_v6_follow_host)
    self._v6_follow.start(500)


def snippets_main_after_init(tb):
    snipfcn_follow_host(tb)
    snipfcn_raster_width(tb)

class quad_v6_operator(gr.top_block, Qt.QWidget):

    def __init__(self, meta='tcp://127.0.0.1:5591', ctl='tcp://127.0.0.1:5590', zhost='127.0.0.1', zbase=5600, zfmt='fc32', lanes='0,1,2,3', mode='df', lo_mhz='446.10625', bw_msps='1.0', gain_db='30', thr_db='9', max_rate='4e6'):
        gr.top_block.__init__(self, "v6 operator -- 1:4 PFB x 4 lanes, 2 links (rx_channelize_v6)", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("v6 operator -- 1:4 PFB x 4 lanes, 2 links (rx_channelize_v6)")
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

        self.settings = Qt.QSettings("gnuradio/flowgraphs", "quad_v6_operator")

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
        self.meta = meta
        self.ctl = ctl
        self.zhost = zhost
        self.zbase = zbase
        self.zfmt = zfmt
        self.lanes = lanes
        self.mode = mode
        self.lo_mhz = lo_mhz
        self.bw_msps = bw_msps
        self.gain_db = gain_db
        self.thr_db = thr_db
        self.max_rate = max_rate

        ##################################################
        # Variables
        ##################################################
        self.start_lo = start_lo = [float(x) for x in str(lo_mhz).split(',')]
        self.start_bw = start_bw = [float(x) for x in str(bw_msps).split(',')]
        self.vsel = vsel = 0
        self.st3 = st3 = 'waiting for the host...'
        self.st2 = st2 = 'waiting for the host...'
        self.st1 = st1 = 'waiting for the host...'
        self.st0 = st0 = 'waiting for the host...'
        self.sp = sp = ''
        self.pm = pm = ''
        self.pl = pl = ''
        self.lk = lk = ''
        self.lane_list = lane_list = [int(x) for x in str(lanes).replace(' ', '').split(',') if x.strip() in ('0', '1', '2', '3')]
        self.hlo_v = hlo_v = float(start_lo[0]) * 1e6
        self.hbw_v = hbw_v = float(start_bw[0]) * 1e6
        self.ev = ev = ''
        self.al = al = ''
        self.vlane = vlane = lane_list[0] if lane_list else 0
        self.view = view = 0
        self.thr = thr = float(thr_db)
        self.rate_v = rate_v = hbw_v / 2.0
        self.mode_sel = mode_sel = mode
        self.lo_mhz_l3 = lo_mhz_l3 = float(start_lo[lane_list.index(3)] if (3 in lane_list and len(start_lo) == len(lane_list)) else start_lo[0])
        self.lo_mhz_l2 = lo_mhz_l2 = float(start_lo[lane_list.index(2)] if (2 in lane_list and len(start_lo) == len(lane_list)) else start_lo[0])
        self.lo_mhz_l1 = lo_mhz_l1 = float(start_lo[lane_list.index(1)] if (1 in lane_list and len(start_lo) == len(lane_list)) else start_lo[0])
        self.lo_mhz_l0 = lo_mhz_l0 = float(start_lo[lane_list.index(0)] if (0 in lane_list and len(start_lo) == len(lane_list)) else start_lo[0])
        self.lo_mhz_all = lo_mhz_all = float(start_lo[0])
        self.lbl_st3 = lbl_st3 = st3
        self.lbl_st2 = lbl_st2 = st2
        self.lbl_st1 = lbl_st1 = st1
        self.lbl_st0 = lbl_st0 = st0
        self.lbl_sp = lbl_sp = sp
        self.lbl_pm = lbl_pm = pm
        self.lbl_pl = lbl_pl = pl
        self.lbl_lk = lbl_lk = lk
        self.lbl_ev = lbl_ev = ev
        self.lbl_al = lbl_al = al
        self.gain = gain = float(gain_db)
        self.fc_v = fc_v = hlo_v + [0.0, 1.0, 2.0, -1.0][vsel] * hbw_v / 4.0
        self.bw_msps_l3 = bw_msps_l3 = float(start_bw[lane_list.index(3)] if (3 in lane_list and len(start_bw) == len(lane_list)) else start_bw[0])
        self.bw_msps_l2 = bw_msps_l2 = float(start_bw[lane_list.index(2)] if (2 in lane_list and len(start_bw) == len(lane_list)) else start_bw[0])
        self.bw_msps_l1 = bw_msps_l1 = float(start_bw[lane_list.index(1)] if (1 in lane_list and len(start_bw) == len(lane_list)) else start_bw[0])
        self.bw_msps_l0 = bw_msps_l0 = float(start_bw[lane_list.index(0)] if (0 in lane_list and len(start_bw) == len(lane_list)) else start_bw[0])
        self.bw_msps_all = bw_msps_all = float(start_bw[0])
        self.btn_stop = btn_stop = 0
        self.btn_start = btn_start = 0
        self.btn_mode = btn_mode = 0

        ##################################################
        # Blocks
        ##################################################

        # Create the options list
        self._vsel_options = [0, 1, 2, 3]
        # Create the labels list
        self._vsel_labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4']
        # Create the combo box
        # Create the radio buttons
        self._vsel_group_box = Qt.QGroupBox("Viewer channel" + ": ")
        self._vsel_box = Qt.QHBoxLayout()
        class variable_chooser_button_group(Qt.QButtonGroup):
            def __init__(self, parent=None):
                Qt.QButtonGroup.__init__(self, parent)
            @pyqtSlot(int)
            def updateButtonChecked(self, button_id):
                self.button(button_id).setChecked(True)
        self._vsel_button_group = variable_chooser_button_group()
        self._vsel_group_box.setLayout(self._vsel_box)
        for i, _label in enumerate(self._vsel_labels):
            radio_button = Qt.QRadioButton(_label)
            self._vsel_box.addWidget(radio_button)
            self._vsel_button_group.addButton(radio_button, i)
        self._vsel_callback = lambda i: Qt.QMetaObject.invokeMethod(self._vsel_button_group, "updateButtonChecked", Qt.Q_ARG("int", self._vsel_options.index(i)))
        self._vsel_callback(self.vsel)
        self._vsel_button_group.buttonClicked[int].connect(
            lambda i: self.set_vsel(self._vsel_options[i]))
        self.top_grid_layout.addWidget(self._vsel_group_box, 9, 3, 1, 4)
        for r in range(9, 10):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 7):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._vlane_options = [0, 1, 2, 3]
        # Create the labels list
        self._vlane_labels = ['lane 0', 'lane 1', 'lane 2', 'lane 3']
        # Create the combo box
        # Create the radio buttons
        self._vlane_group_box = Qt.QGroupBox("Viewer lane" + ": ")
        self._vlane_box = Qt.QHBoxLayout()
        class variable_chooser_button_group(Qt.QButtonGroup):
            def __init__(self, parent=None):
                Qt.QButtonGroup.__init__(self, parent)
            @pyqtSlot(int)
            def updateButtonChecked(self, button_id):
                self.button(button_id).setChecked(True)
        self._vlane_button_group = variable_chooser_button_group()
        self._vlane_group_box.setLayout(self._vlane_box)
        for i, _label in enumerate(self._vlane_labels):
            radio_button = Qt.QRadioButton(_label)
            self._vlane_box.addWidget(radio_button)
            self._vlane_button_group.addButton(radio_button, i)
        self._vlane_callback = lambda i: Qt.QMetaObject.invokeMethod(self._vlane_button_group, "updateButtonChecked", Qt.Q_ARG("int", self._vlane_options.index(i)))
        self._vlane_callback(self.vlane)
        self._vlane_button_group.buttonClicked[int].connect(
            lambda i: self.set_vlane(self._vlane_options[i]))
        self.top_grid_layout.addWidget(self._vlane_group_box, 9, 0, 1, 3)
        for r in range(9, 10):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        _view_check_box = Qt.QCheckBox("View")
        self._view_choices = {True: 1, False: 0}
        self._view_choices_inv = dict((v,k) for k,v in self._view_choices.items())
        self._view_callback = lambda i: Qt.QMetaObject.invokeMethod(_view_check_box, "setChecked", Qt.Q_ARG("bool", self._view_choices_inv[i]))
        self._view_callback(self.view)
        _view_check_box.stateChanged.connect(lambda i: self.set_view(self._view_choices[bool(i)]))
        self.top_grid_layout.addWidget(_view_check_box, 9, 7, 1, 1)
        for r in range(9, 10):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(7, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._thr_range = qtgui.Range(0, 24.0, 0.5, float(thr_db), 110)
        self._thr_win = qtgui.RangeWidget(self._thr_range, self.set_thr, "Threshold dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thr_win, 10, 6, 1, 2)
        for r in range(10, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._mode_sel_options = ['df', 'mon']
        # Create the labels list
        self._mode_sel_labels = ['DF (one LO / BW, one start)', 'MON (per lane)']
        # Create the combo box
        # Create the radio buttons
        self._mode_sel_group_box = Qt.QGroupBox("Mode" + ": ")
        self._mode_sel_box = Qt.QHBoxLayout()
        class variable_chooser_button_group(Qt.QButtonGroup):
            def __init__(self, parent=None):
                Qt.QButtonGroup.__init__(self, parent)
            @pyqtSlot(int)
            def updateButtonChecked(self, button_id):
                self.button(button_id).setChecked(True)
        self._mode_sel_button_group = variable_chooser_button_group()
        self._mode_sel_group_box.setLayout(self._mode_sel_box)
        for i, _label in enumerate(self._mode_sel_labels):
            radio_button = Qt.QRadioButton(_label)
            self._mode_sel_box.addWidget(radio_button)
            self._mode_sel_button_group.addButton(radio_button, i)
        self._mode_sel_callback = lambda i: Qt.QMetaObject.invokeMethod(self._mode_sel_button_group, "updateButtonChecked", Qt.Q_ARG("int", self._mode_sel_options.index(i)))
        self._mode_sel_callback(self.mode_sel)
        self._mode_sel_button_group.buttonClicked[int].connect(
            lambda i: self.set_mode_sel(self._mode_sel_options[i]))
        self.top_grid_layout.addWidget(self._mode_sel_group_box, 14, 0, 1, 2)
        for r in range(14, 15):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_l3_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_l3_tool_bar.addWidget(Qt.QLabel("LO lane3 MHz (MON)" + ": "))
        self._lo_mhz_l3_line_edit = Qt.QLineEdit(str(self.lo_mhz_l3))
        self._lo_mhz_l3_tool_bar.addWidget(self._lo_mhz_l3_line_edit)
        self._lo_mhz_l3_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_l3(eng_notation.str_to_num(str(self._lo_mhz_l3_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_l3_tool_bar, 13, 4, 1, 2)
        for r in range(13, 14):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_l2_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_l2_tool_bar.addWidget(Qt.QLabel("LO lane2 MHz (MON)" + ": "))
        self._lo_mhz_l2_line_edit = Qt.QLineEdit(str(self.lo_mhz_l2))
        self._lo_mhz_l2_tool_bar.addWidget(self._lo_mhz_l2_line_edit)
        self._lo_mhz_l2_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_l2(eng_notation.str_to_num(str(self._lo_mhz_l2_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_l2_tool_bar, 13, 0, 1, 2)
        for r in range(13, 14):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_l1_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_l1_tool_bar.addWidget(Qt.QLabel("LO lane1 MHz (MON)" + ": "))
        self._lo_mhz_l1_line_edit = Qt.QLineEdit(str(self.lo_mhz_l1))
        self._lo_mhz_l1_tool_bar.addWidget(self._lo_mhz_l1_line_edit)
        self._lo_mhz_l1_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_l1(eng_notation.str_to_num(str(self._lo_mhz_l1_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_l1_tool_bar, 12, 4, 1, 2)
        for r in range(12, 13):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_l0_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_l0_tool_bar.addWidget(Qt.QLabel("LO lane0 MHz (MON)" + ": "))
        self._lo_mhz_l0_line_edit = Qt.QLineEdit(str(self.lo_mhz_l0))
        self._lo_mhz_l0_tool_bar.addWidget(self._lo_mhz_l0_line_edit)
        self._lo_mhz_l0_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_l0(eng_notation.str_to_num(str(self._lo_mhz_l0_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_l0_tool_bar, 12, 0, 1, 2)
        for r in range(12, 13):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_all_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_all_tool_bar.addWidget(Qt.QLabel("LO MHz all lanes (DF)" + ": "))
        self._lo_mhz_all_line_edit = Qt.QLineEdit(str(self.lo_mhz_all))
        self._lo_mhz_all_tool_bar.addWidget(self._lo_mhz_all_line_edit)
        self._lo_mhz_all_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_all(eng_notation.str_to_num(str(self._lo_mhz_all_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_all_tool_bar, 10, 0, 1, 2)
        for r in range(10, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._gain_range = qtgui.Range(0, 93, 0.5, float(gain_db), 110)
        self._gain_win = qtgui.RangeWidget(self._gain_range, self.set_gain, "RX gain dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._gain_win, 10, 4, 1, 2)
        for r in range(10, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_l3_tool_bar = Qt.QToolBar(self)
        self._bw_msps_l3_tool_bar.addWidget(Qt.QLabel("BW lane3 MS/s (MON)" + ": "))
        self._bw_msps_l3_line_edit = Qt.QLineEdit(str(self.bw_msps_l3))
        self._bw_msps_l3_tool_bar.addWidget(self._bw_msps_l3_line_edit)
        self._bw_msps_l3_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_l3(eng_notation.str_to_num(str(self._bw_msps_l3_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_l3_tool_bar, 13, 6, 1, 2)
        for r in range(13, 14):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_l2_tool_bar = Qt.QToolBar(self)
        self._bw_msps_l2_tool_bar.addWidget(Qt.QLabel("BW lane2 MS/s (MON)" + ": "))
        self._bw_msps_l2_line_edit = Qt.QLineEdit(str(self.bw_msps_l2))
        self._bw_msps_l2_tool_bar.addWidget(self._bw_msps_l2_line_edit)
        self._bw_msps_l2_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_l2(eng_notation.str_to_num(str(self._bw_msps_l2_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_l2_tool_bar, 13, 2, 1, 2)
        for r in range(13, 14):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_l1_tool_bar = Qt.QToolBar(self)
        self._bw_msps_l1_tool_bar.addWidget(Qt.QLabel("BW lane1 MS/s (MON)" + ": "))
        self._bw_msps_l1_line_edit = Qt.QLineEdit(str(self.bw_msps_l1))
        self._bw_msps_l1_tool_bar.addWidget(self._bw_msps_l1_line_edit)
        self._bw_msps_l1_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_l1(eng_notation.str_to_num(str(self._bw_msps_l1_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_l1_tool_bar, 12, 6, 1, 2)
        for r in range(12, 13):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_l0_tool_bar = Qt.QToolBar(self)
        self._bw_msps_l0_tool_bar.addWidget(Qt.QLabel("BW lane0 MS/s (MON)" + ": "))
        self._bw_msps_l0_line_edit = Qt.QLineEdit(str(self.bw_msps_l0))
        self._bw_msps_l0_tool_bar.addWidget(self._bw_msps_l0_line_edit)
        self._bw_msps_l0_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_l0(eng_notation.str_to_num(str(self._bw_msps_l0_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_l0_tool_bar, 12, 2, 1, 2)
        for r in range(12, 13):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_all_tool_bar = Qt.QToolBar(self)
        self._bw_msps_all_tool_bar.addWidget(Qt.QLabel("BW MS/s all lanes (DF)" + ": "))
        self._bw_msps_all_line_edit = Qt.QLineEdit(str(self.bw_msps_all))
        self._bw_msps_all_tool_bar.addWidget(self._bw_msps_all_line_edit)
        self._bw_msps_all_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_all(eng_notation.str_to_num(str(self._bw_msps_all_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_all_tool_bar, 10, 2, 1, 2)
        for r in range(10, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_stop_push_button = Qt.QPushButton('STOP')
        _btn_stop_push_button = Qt.QPushButton('STOP')
        self._btn_stop_choices = {'Pressed': 1, 'Released': 0}
        _btn_stop_push_button.pressed.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Pressed']))
        _btn_stop_push_button.released.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Released']))
        self.top_grid_layout.addWidget(_btn_stop_push_button, 11, 4, 1, 4)
        for r in range(11, 12):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_start_push_button = Qt.QPushButton('START / RESTART (coherent)')
        _btn_start_push_button = Qt.QPushButton('START / RESTART (coherent)')
        self._btn_start_choices = {'Pressed': 1, 'Released': 0}
        _btn_start_push_button.pressed.connect(lambda: self.set_btn_start(self._btn_start_choices['Pressed']))
        _btn_start_push_button.released.connect(lambda: self.set_btn_start(self._btn_start_choices['Released']))
        self.top_grid_layout.addWidget(_btn_start_push_button, 11, 0, 1, 4)
        for r in range(11, 12):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_mode_push_button = Qt.QPushButton('APPLY MODE')
        _btn_mode_push_button = Qt.QPushButton('APPLY MODE')
        self._btn_mode_choices = {'Pressed': 1, 'Released': 0}
        _btn_mode_push_button.pressed.connect(lambda: self.set_btn_mode(self._btn_mode_choices['Pressed']))
        _btn_mode_push_button.released.connect(lambda: self.set_btn_mode(self._btn_mode_choices['Released']))
        self.top_grid_layout.addWidget(_btn_mode_push_button, 14, 2, 1, 1)
        for r in range(14, 15):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.v6link = v6link.blk(meta_addr=meta, ctl_addr=ctl, lanes=lanes, mode=mode, thr=thr, gain=gain, lo_mhz_all=lo_mhz_all, bw_msps_all=bw_msps_all, lo_mhz_l0=lo_mhz_l0, lo_mhz_l1=lo_mhz_l1, lo_mhz_l2=lo_mhz_l2, lo_mhz_l3=lo_mhz_l3, bw_msps_l0=bw_msps_l0, bw_msps_l1=bw_msps_l1, bw_msps_l2=bw_msps_l2, bw_msps_l3=bw_msps_l3, btn_start=btn_start, btn_stop=btn_stop, timeout_s=20.0, armed=1, mode_sel=mode_sel, btn_mode=btn_mode)
        self.tabs = Qt.QTabWidget()
        self.tabs_widget_0 = Qt.QWidget()
        self.tabs_layout_0 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_0)
        self.tabs_grid_layout_0 = Qt.QGridLayout()
        self.tabs_layout_0.addLayout(self.tabs_grid_layout_0)
        self.tabs.addTab(self.tabs_widget_0, 'Activity (open % per lane x channel from the FPGA detector; link load)')
        self.tabs_widget_1 = Qt.QWidget()
        self.tabs_layout_1 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_1)
        self.tabs_grid_layout_1 = Qt.QGridLayout()
        self.tabs_layout_1.addLayout(self.tabs_grid_layout_1)
        self.tabs.addTab(self.tabs_widget_1, 'Channel (one viewer: spectrum, waterfall, I/Q)')
        self.top_grid_layout.addWidget(self.tabs, 15, 0, 10, 8)
        for r in range(15, 25):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.src = src.blk(host=zhost, zbase=zbase, lane=vlane if vlane in lane_list else -1, ch=vsel, on=view, zfmt=zfmt, max_rate=float(max_rate), expect=rate_v, armed=1)
        self.wf = qtgui.waterfall_sink_c(
            512, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_v, #fc
            rate_v, #bw
            'viewer: waterfall', #name
            1, #number of inputs
            None # parent
        )
        self.wf.set_update_time(0.05)
        self.wf.enable_grid(False)
        self.wf.enable_axis_labels(True)



        labels = ['', '', '', '', '',
                  '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
                  0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
                  1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.wf.set_line_label(i, "Data {0}".format(i))
            else:
                self.wf.set_line_label(i, labels[i])
            self.wf.set_color_map(i, colors[i])
            self.wf.set_line_alpha(i, alphas[i])

        self.wf.set_intensity_range(-130, -20)

        self._wf_win = sip.wrapinstance(self.wf.qwidget(), Qt.QWidget)

        self.tabs_grid_layout_1.addWidget(self._wf_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        self.vs_link = blocks.vector_to_streams(gr.sizeof_float*1, 2)
        self.vs_3 = blocks.vector_to_streams(gr.sizeof_float*1, 4)
        self.vs_2 = blocks.vector_to_streams(gr.sizeof_float*1, 4)
        self.vs_1 = blocks.vector_to_streams(gr.sizeof_float*1, 4)
        self.vs_0 = blocks.vector_to_streams(gr.sizeof_float*1, 4)
        self.v2s_3 = blocks.vector_to_stream(gr.sizeof_float*1, 4)
        self.v2s_2 = blocks.vector_to_stream(gr.sizeof_float*1, 4)
        self.v2s_1 = blocks.vector_to_stream(gr.sizeof_float*1, 4)
        self.v2s_0 = blocks.vector_to_stream(gr.sizeof_float*1, 4)
        def _st3_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.status_lane(3)
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st3,val))
              except AttributeError:
                self.set_st3(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st3_thread = threading.Thread(target=_st3_probe)
        _st3_thread.daemon = True
        _st3_thread.start()
        def _st2_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.status_lane(2)
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st2,val))
              except AttributeError:
                self.set_st2(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st2_thread = threading.Thread(target=_st2_probe)
        _st2_thread.daemon = True
        _st2_thread.start()
        def _st1_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.status_lane(1)
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st1,val))
              except AttributeError:
                self.set_st1(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st1_thread = threading.Thread(target=_st1_probe)
        _st1_thread.daemon = True
        _st1_thread.start()
        def _st0_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.status_lane(0)
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_st0,val))
              except AttributeError:
                self.set_st0(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _st0_thread = threading.Thread(target=_st0_probe)
        _st0_thread.daemon = True
        _st0_thread.start()
        self.spec = qtgui.freq_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_v, #fc
            rate_v, #bw
            'viewer: selected channel spectrum', #name
            1,
            None # parent
        )
        self.spec.set_update_time(0.25)
        self.spec.set_y_axis((-140), 10)
        self.spec.set_y_label('Relative Gain', 'dB')
        self.spec.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.spec.enable_autoscale(False)
        self.spec.enable_grid(True)
        self.spec.set_fft_average(0.2)
        self.spec.enable_axis_labels(True)
        self.spec.enable_control_panel(False)
        self.spec.set_fft_window_normalized(False)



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
                self.spec.set_line_label(i, "Data {0}".format(i))
            else:
                self.spec.set_line_label(i, labels[i])
            self.spec.set_line_width(i, widths[i])
            self.spec.set_line_color(i, colors[i])
            self.spec.set_line_alpha(i, alphas[i])

        self._spec_win = sip.wrapinstance(self.spec.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_1.addWidget(self._spec_win, 0, 0, 1, 2)
        for r in range(0, 1):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(0, 2):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        def _sp_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.start_line()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_sp,val))
              except AttributeError:
                self.set_sp(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _sp_thread = threading.Thread(target=_sp_probe)
        _sp_thread.daemon = True
        _sp_thread.start()
        self.raster_3 = qtgui.time_raster_sink_f(
            16,
            120,
            4,
            [],
            [],
            'Lane 3: open %, last 30 s, newest at the bottom',
            1,
            None
        )

        self.raster_3.set_update_time(0.25)
        self.raster_3.set_intensity_range(0, 100)
        self.raster_3.enable_grid(False)
        self.raster_3.enable_axis_labels(True)
        self.raster_3.set_x_label('channel')
        self.raster_3.set_x_range(0, 4)
        self.raster_3.set_y_label('s ago')
        self.raster_3.set_y_range(0, 30)

        labels = ['', '', '', '', '',
            '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
            0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.raster_3.set_line_label(i, "Data {0}".format(i))
            else:
                self.raster_3.set_line_label(i, labels[i])
            self.raster_3.set_color_map(i, colors[i])
            self.raster_3.set_line_alpha(i, alphas[i])

        self._raster_3_win = sip.wrapinstance(self.raster_3.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._raster_3_win, 1, 3, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(3, 4):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.raster_2 = qtgui.time_raster_sink_f(
            16,
            120,
            4,
            [],
            [],
            'Lane 2: open %, last 30 s, newest at the bottom',
            1,
            None
        )

        self.raster_2.set_update_time(0.25)
        self.raster_2.set_intensity_range(0, 100)
        self.raster_2.enable_grid(False)
        self.raster_2.enable_axis_labels(True)
        self.raster_2.set_x_label('channel')
        self.raster_2.set_x_range(0, 4)
        self.raster_2.set_y_label('s ago')
        self.raster_2.set_y_range(0, 30)

        labels = ['', '', '', '', '',
            '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
            0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.raster_2.set_line_label(i, "Data {0}".format(i))
            else:
                self.raster_2.set_line_label(i, labels[i])
            self.raster_2.set_color_map(i, colors[i])
            self.raster_2.set_line_alpha(i, alphas[i])

        self._raster_2_win = sip.wrapinstance(self.raster_2.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._raster_2_win, 1, 2, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(2, 3):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.raster_1 = qtgui.time_raster_sink_f(
            16,
            120,
            4,
            [],
            [],
            'Lane 1: open %, last 30 s, newest at the bottom',
            1,
            None
        )

        self.raster_1.set_update_time(0.25)
        self.raster_1.set_intensity_range(0, 100)
        self.raster_1.enable_grid(False)
        self.raster_1.enable_axis_labels(True)
        self.raster_1.set_x_label('channel')
        self.raster_1.set_x_range(0, 4)
        self.raster_1.set_y_label('s ago')
        self.raster_1.set_y_range(0, 30)

        labels = ['', '', '', '', '',
            '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
            0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.raster_1.set_line_label(i, "Data {0}".format(i))
            else:
                self.raster_1.set_line_label(i, labels[i])
            self.raster_1.set_color_map(i, colors[i])
            self.raster_1.set_line_alpha(i, alphas[i])

        self._raster_1_win = sip.wrapinstance(self.raster_1.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._raster_1_win, 1, 1, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.raster_0 = qtgui.time_raster_sink_f(
            16,
            120,
            4,
            [],
            [],
            'Lane 0: open %, last 30 s, newest at the bottom',
            1,
            None
        )

        self.raster_0.set_update_time(0.25)
        self.raster_0.set_intensity_range(0, 100)
        self.raster_0.enable_grid(False)
        self.raster_0.enable_axis_labels(True)
        self.raster_0.set_x_label('channel')
        self.raster_0.set_x_range(0, 4)
        self.raster_0.set_y_label('s ago')
        self.raster_0.set_y_range(0, 30)

        labels = ['', '', '', '', '',
            '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
            0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.raster_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.raster_0.set_line_label(i, labels[i])
            self.raster_0.set_color_map(i, colors[i])
            self.raster_0.set_line_alpha(i, alphas[i])

        self._raster_0_win = sip.wrapinstance(self.raster_0.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._raster_0_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        def _pm_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.mode_now()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_pm,val))
              except AttributeError:
                self.set_pm(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _pm_thread = threading.Thread(target=_pm_probe)
        _pm_thread.daemon = True
        _pm_thread.start()
        def _pl_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.src.line()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_pl,val))
              except AttributeError:
                self.set_pl(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (2))
        _pl_thread = threading.Thread(target=_pl_probe)
        _pl_thread.daemon = True
        _pl_thread.start()
        def _lk_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.links_line()
            try:
              try:
                self.doc.add_next_tick_callback(functools.partial(self.set_lk,val))
              except AttributeError:
                self.set_lk(val)
            except AttributeError:
              pass
            time.sleep(1.0 / (4))
        _lk_thread = threading.Thread(target=_lk_probe)
        _lk_thread.daemon = True
        _lk_thread.start()
        self._lbl_st3_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_st3_formatter = None
        else:
            self._lbl_st3_formatter = lambda x: str(x)

        self._lbl_st3_tool_bar.addWidget(Qt.QLabel("Lane 3:"))
        self._lbl_st3_label = Qt.QLabel(str(self._lbl_st3_formatter(self.lbl_st3)))
        self._lbl_st3_tool_bar.addWidget(self._lbl_st3_label)
        self.top_grid_layout.addWidget(self._lbl_st3_tool_bar, 3, 0, 1, 8)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_st2_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_st2_formatter = None
        else:
            self._lbl_st2_formatter = lambda x: str(x)

        self._lbl_st2_tool_bar.addWidget(Qt.QLabel("Lane 2:"))
        self._lbl_st2_label = Qt.QLabel(str(self._lbl_st2_formatter(self.lbl_st2)))
        self._lbl_st2_tool_bar.addWidget(self._lbl_st2_label)
        self.top_grid_layout.addWidget(self._lbl_st2_tool_bar, 2, 0, 1, 8)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_st1_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_st1_formatter = None
        else:
            self._lbl_st1_formatter = lambda x: str(x)

        self._lbl_st1_tool_bar.addWidget(Qt.QLabel("Lane 1:"))
        self._lbl_st1_label = Qt.QLabel(str(self._lbl_st1_formatter(self.lbl_st1)))
        self._lbl_st1_tool_bar.addWidget(self._lbl_st1_label)
        self.top_grid_layout.addWidget(self._lbl_st1_tool_bar, 1, 0, 1, 8)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_st0_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_st0_formatter = None
        else:
            self._lbl_st0_formatter = lambda x: str(x)

        self._lbl_st0_tool_bar.addWidget(Qt.QLabel("Lane 0:"))
        self._lbl_st0_label = Qt.QLabel(str(self._lbl_st0_formatter(self.lbl_st0)))
        self._lbl_st0_tool_bar.addWidget(self._lbl_st0_label)
        self.top_grid_layout.addWidget(self._lbl_st0_tool_bar, 0, 0, 1, 8)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_sp_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_sp_formatter = None
        else:
            self._lbl_sp_formatter = lambda x: str(x)

        self._lbl_sp_tool_bar.addWidget(Qt.QLabel("Start:"))
        self._lbl_sp_label = Qt.QLabel(str(self._lbl_sp_formatter(self.lbl_sp)))
        self._lbl_sp_tool_bar.addWidget(self._lbl_sp_label)
        self.top_grid_layout.addWidget(self._lbl_sp_tool_bar, 5, 0, 1, 8)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_pm_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_pm_formatter = None
        else:
            self._lbl_pm_formatter = lambda x: str(x)

        self._lbl_pm_tool_bar.addWidget(Qt.QLabel("Mode now:"))
        self._lbl_pm_label = Qt.QLabel(str(self._lbl_pm_formatter(self.lbl_pm)))
        self._lbl_pm_tool_bar.addWidget(self._lbl_pm_label)
        self.top_grid_layout.addWidget(self._lbl_pm_tool_bar, 14, 3, 1, 5)
        for r in range(14, 15):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_pl_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_pl_formatter = None
        else:
            self._lbl_pl_formatter = lambda x: str(x)

        self._lbl_pl_tool_bar.addWidget(Qt.QLabel("Viewer:"))
        self._lbl_pl_label = Qt.QLabel(str(self._lbl_pl_formatter(self.lbl_pl)))
        self._lbl_pl_tool_bar.addWidget(self._lbl_pl_label)
        self.top_grid_layout.addWidget(self._lbl_pl_tool_bar, 8, 0, 1, 8)
        for r in range(8, 9):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_lk_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_lk_formatter = None
        else:
            self._lbl_lk_formatter = lambda x: str(x)

        self._lbl_lk_tool_bar.addWidget(Qt.QLabel("Links:"))
        self._lbl_lk_label = Qt.QLabel(str(self._lbl_lk_formatter(self.lbl_lk)))
        self._lbl_lk_tool_bar.addWidget(self._lbl_lk_label)
        self.top_grid_layout.addWidget(self._lbl_lk_tool_bar, 4, 0, 1, 8)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_ev_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_ev_formatter = None
        else:
            self._lbl_ev_formatter = lambda x: str(x)

        self._lbl_ev_tool_bar.addWidget(Qt.QLabel("Last:"))
        self._lbl_ev_label = Qt.QLabel(str(self._lbl_ev_formatter(self.lbl_ev)))
        self._lbl_ev_tool_bar.addWidget(self._lbl_ev_label)
        self.top_grid_layout.addWidget(self._lbl_ev_tool_bar, 7, 0, 1, 8)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_al_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_al_formatter = None
        else:
            self._lbl_al_formatter = lambda x: str(x)

        self._lbl_al_tool_bar.addWidget(Qt.QLabel("Alerts:"))
        self._lbl_al_label = Qt.QLabel(str(self._lbl_al_formatter(self.lbl_al)))
        self._lbl_al_tool_bar.addWidget(self._lbl_al_label)
        self.top_grid_layout.addWidget(self._lbl_al_tool_bar, 6, 0, 1, 8)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.keep_3 = blocks.keep_one_in_n(gr.sizeof_float*4, 1000)
        self.keep_2 = blocks.keep_one_in_n(gr.sizeof_float*4, 1000)
        self.keep_1 = blocks.keep_one_in_n(gr.sizeof_float*4, 1000)
        self.keep_0 = blocks.keep_one_in_n(gr.sizeof_float*4, 1000)
        self.iq = qtgui.time_sink_c(
            1024, #size
            rate_v, #samp_rate
            'viewer: I/Q', #name
            1, #number of inputs
            None # parent
        )
        self.iq.set_update_time(0.10)
        self.iq.set_y_axis(-1, 1)

        self.iq.set_y_label('I / Q (full scale 1)', '')

        self.iq.enable_tags(False)
        self.iq.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.iq.enable_autoscale(True)
        self.iq.enable_grid(True)
        self.iq.enable_axis_labels(True)
        self.iq.enable_control_panel(False)
        self.iq.enable_stem_plot(False)


        labels = ['I', 'Q', '', '', '',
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
                    self.iq.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.iq.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.iq.set_line_label(i, labels[i])
            self.iq.set_line_width(i, widths[i])
            self.iq.set_line_color(i, colors[i])
            self.iq.set_line_style(i, styles[i])
            self.iq.set_line_marker(i, markers[i])
            self.iq.set_line_alpha(i, alphas[i])

        self._iq_win = sip.wrapinstance(self.iq.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_1.addWidget(self._iq_win, 1, 1, 1, 1)
        for r in range(1, 2):
            self.tabs_grid_layout_1.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_1.setColumnStretch(c, 1)
        def _ev_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.last_msg()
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
        self.bars_link = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            2,
            None # parent
        )
        self.bars_link.set_update_time(0.25)
        self.bars_link.set_title('Link load, % of 10 Gb/s (sum of the lanes on each link, host S lines)')

        labels = ['link A (--addr)', 'link B (--addr2)', '', '', '',
            '', '', '', '', '']
        units = ['%', '%', '', '', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(2):
            self.bars_link.set_min(i, 0)
            self.bars_link.set_max(i, 100)
            self.bars_link.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_link.set_label(i, "Data {0}".format(i))
            else:
                self.bars_link.set_label(i, labels[i])
            self.bars_link.set_unit(i, units[i])
            self.bars_link.set_factor(i, factor[i])

        self.bars_link.enable_autoscale(False)
        self._bars_link_win = sip.wrapinstance(self.bars_link.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_link_win, 2, 0, 1, 4)
        for r in range(2, 3):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 4):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.bars_3 = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            4,
            None # parent
        )
        self.bars_3.set_update_time(0.25)
        self.bars_3.set_title('Lane 3: open % (last s)')

        labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4', '',
            '', '', '', '', '']
        units = ['%', '%', '%', '%', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(4):
            self.bars_3.set_min(i, 0)
            self.bars_3.set_max(i, 100)
            self.bars_3.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_3.set_label(i, "Data {0}".format(i))
            else:
                self.bars_3.set_label(i, labels[i])
            self.bars_3.set_unit(i, units[i])
            self.bars_3.set_factor(i, factor[i])

        self.bars_3.enable_autoscale(False)
        self._bars_3_win = sip.wrapinstance(self.bars_3.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_3_win, 0, 3, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(3, 4):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.bars_2 = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            4,
            None # parent
        )
        self.bars_2.set_update_time(0.25)
        self.bars_2.set_title('Lane 2: open % (last s)')

        labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4', '',
            '', '', '', '', '']
        units = ['%', '%', '%', '%', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(4):
            self.bars_2.set_min(i, 0)
            self.bars_2.set_max(i, 100)
            self.bars_2.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_2.set_label(i, "Data {0}".format(i))
            else:
                self.bars_2.set_label(i, labels[i])
            self.bars_2.set_unit(i, units[i])
            self.bars_2.set_factor(i, factor[i])

        self.bars_2.enable_autoscale(False)
        self._bars_2_win = sip.wrapinstance(self.bars_2.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_2_win, 0, 2, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(2, 3):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.bars_1 = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            4,
            None # parent
        )
        self.bars_1.set_update_time(0.25)
        self.bars_1.set_title('Lane 1: open % (last s)')

        labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4', '',
            '', '', '', '', '']
        units = ['%', '%', '%', '%', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(4):
            self.bars_1.set_min(i, 0)
            self.bars_1.set_max(i, 100)
            self.bars_1.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_1.set_label(i, "Data {0}".format(i))
            else:
                self.bars_1.set_label(i, labels[i])
            self.bars_1.set_unit(i, units[i])
            self.bars_1.set_factor(i, factor[i])

        self.bars_1.enable_autoscale(False)
        self._bars_1_win = sip.wrapinstance(self.bars_1.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_1_win, 0, 1, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.bars_0 = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            4,
            None # parent
        )
        self.bars_0.set_update_time(0.25)
        self.bars_0.set_title('Lane 0: open % (last s)')

        labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4', '',
            '', '', '', '', '']
        units = ['%', '%', '%', '%', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(4):
            self.bars_0.set_min(i, 0)
            self.bars_0.set_max(i, 100)
            self.bars_0.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_0.set_label(i, "Data {0}".format(i))
            else:
                self.bars_0.set_label(i, labels[i])
            self.bars_0.set_unit(i, units[i])
            self.bars_0.set_factor(i, factor[i])

        self.bars_0.enable_autoscale(False)
        self._bars_0_win = sip.wrapinstance(self.bars_0.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_0_win, 0, 0, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(0, 1):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        def _al_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.alerts()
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


        ##################################################
        # Connections
        ##################################################
        self.connect((self.keep_0, 0), (self.v2s_0, 0))
        self.connect((self.keep_1, 0), (self.v2s_1, 0))
        self.connect((self.keep_2, 0), (self.v2s_2, 0))
        self.connect((self.keep_3, 0), (self.v2s_3, 0))
        self.connect((self.src, 0), (self.iq, 0))
        self.connect((self.src, 0), (self.spec, 0))
        self.connect((self.src, 0), (self.wf, 0))
        self.connect((self.v2s_0, 0), (self.raster_0, 0))
        self.connect((self.v2s_1, 0), (self.raster_1, 0))
        self.connect((self.v2s_2, 0), (self.raster_2, 0))
        self.connect((self.v2s_3, 0), (self.raster_3, 0))
        self.connect((self.v6link, 0), (self.keep_0, 0))
        self.connect((self.v6link, 1), (self.keep_1, 0))
        self.connect((self.v6link, 2), (self.keep_2, 0))
        self.connect((self.v6link, 3), (self.keep_3, 0))
        self.connect((self.v6link, 0), (self.vs_0, 0))
        self.connect((self.v6link, 1), (self.vs_1, 0))
        self.connect((self.v6link, 2), (self.vs_2, 0))
        self.connect((self.v6link, 3), (self.vs_3, 0))
        self.connect((self.v6link, 4), (self.vs_link, 0))
        self.connect((self.vs_0, 0), (self.bars_0, 0))
        self.connect((self.vs_0, 3), (self.bars_0, 3))
        self.connect((self.vs_0, 1), (self.bars_0, 1))
        self.connect((self.vs_0, 2), (self.bars_0, 2))
        self.connect((self.vs_1, 1), (self.bars_1, 1))
        self.connect((self.vs_1, 0), (self.bars_1, 0))
        self.connect((self.vs_1, 2), (self.bars_1, 2))
        self.connect((self.vs_1, 3), (self.bars_1, 3))
        self.connect((self.vs_2, 0), (self.bars_2, 0))
        self.connect((self.vs_2, 3), (self.bars_2, 3))
        self.connect((self.vs_2, 2), (self.bars_2, 2))
        self.connect((self.vs_2, 1), (self.bars_2, 1))
        self.connect((self.vs_3, 1), (self.bars_3, 1))
        self.connect((self.vs_3, 0), (self.bars_3, 0))
        self.connect((self.vs_3, 3), (self.bars_3, 3))
        self.connect((self.vs_3, 2), (self.bars_3, 2))
        self.connect((self.vs_link, 1), (self.bars_link, 1))
        self.connect((self.vs_link, 0), (self.bars_link, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("gnuradio/flowgraphs", "quad_v6_operator")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_meta(self):
        return self.meta

    def set_meta(self, meta):
        self.meta = meta

    def get_ctl(self):
        return self.ctl

    def set_ctl(self, ctl):
        self.ctl = ctl

    def get_zhost(self):
        return self.zhost

    def set_zhost(self, zhost):
        self.zhost = zhost

    def get_zbase(self):
        return self.zbase

    def set_zbase(self, zbase):
        self.zbase = zbase

    def get_zfmt(self):
        return self.zfmt

    def set_zfmt(self, zfmt):
        self.zfmt = zfmt

    def get_lanes(self):
        return self.lanes

    def set_lanes(self, lanes):
        self.lanes = lanes
        self.set_lane_list([int(x) for x in str(self.lanes).replace(' ', '').split(',') if x.strip() in ('0', '1', '2', '3')])

    def get_mode(self):
        return self.mode

    def set_mode(self, mode):
        self.mode = mode
        self.set_mode_sel(self.mode)

    def get_lo_mhz(self):
        return self.lo_mhz

    def set_lo_mhz(self, lo_mhz):
        self.lo_mhz = lo_mhz
        self.set_start_lo([float(x) for x in str(self.lo_mhz).split(',')])

    def get_bw_msps(self):
        return self.bw_msps

    def set_bw_msps(self, bw_msps):
        self.bw_msps = bw_msps
        self.set_start_bw([float(x) for x in str(self.bw_msps).split(',')])

    def get_gain_db(self):
        return self.gain_db

    def set_gain_db(self, gain_db):
        self.gain_db = gain_db
        self.set_gain(float(self.gain_db))

    def get_thr_db(self):
        return self.thr_db

    def set_thr_db(self, thr_db):
        self.thr_db = thr_db
        self.set_thr(float(self.thr_db))

    def get_max_rate(self):
        return self.max_rate

    def set_max_rate(self, max_rate):
        self.max_rate = max_rate
        self.src.max_rate = float(self.max_rate)

    def get_start_lo(self):
        return self.start_lo

    def set_start_lo(self, start_lo):
        self.start_lo = start_lo
        self.set_lo_mhz_all(float(self.start_lo[0]))
        self.set_lo_mhz_l0(float(self.start_lo[lane_list.index(0)] if (0 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_lo_mhz_l1(float(self.start_lo[lane_list.index(1)] if (1 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_lo_mhz_l2(float(self.start_lo[lane_list.index(2)] if (2 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_lo_mhz_l3(float(self.start_lo[lane_list.index(3)] if (3 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_hlo_v(float(self.start_lo[0]) * 1e6)

    def get_start_bw(self):
        return self.start_bw

    def set_start_bw(self, start_bw):
        self.start_bw = start_bw
        self.set_bw_msps_all(float(self.start_bw[0]))
        self.set_bw_msps_l0(float(self.start_bw[lane_list.index(0)] if (0 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_bw_msps_l1(float(self.start_bw[lane_list.index(1)] if (1 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_bw_msps_l2(float(self.start_bw[lane_list.index(2)] if (2 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_bw_msps_l3(float(self.start_bw[lane_list.index(3)] if (3 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_hbw_v(float(self.start_bw[0]) * 1e6)

    def get_vsel(self):
        return self.vsel

    def set_vsel(self, vsel):
        self.vsel = vsel
        self._vsel_callback(self.vsel)
        self.set_fc_v(self.hlo_v + [0.0, 1.0, 2.0, -1.0][self.vsel] * self.hbw_v / 4.0)
        self.src.ch = self.vsel

    def get_st3(self):
        return self.st3

    def set_st3(self, st3):
        self.st3 = st3
        self.set_lbl_st3(self.st3)

    def get_st2(self):
        return self.st2

    def set_st2(self, st2):
        self.st2 = st2
        self.set_lbl_st2(self.st2)

    def get_st1(self):
        return self.st1

    def set_st1(self, st1):
        self.st1 = st1
        self.set_lbl_st1(self.st1)

    def get_st0(self):
        return self.st0

    def set_st0(self, st0):
        self.st0 = st0
        self.set_lbl_st0(self.st0)

    def get_sp(self):
        return self.sp

    def set_sp(self, sp):
        self.sp = sp
        self.set_lbl_sp(self.sp)

    def get_pm(self):
        return self.pm

    def set_pm(self, pm):
        self.pm = pm
        self.set_lbl_pm(self.pm)

    def get_pl(self):
        return self.pl

    def set_pl(self, pl):
        self.pl = pl
        self.set_lbl_pl(self.pl)

    def get_lk(self):
        return self.lk

    def set_lk(self, lk):
        self.lk = lk
        self.set_lbl_lk(self.lk)

    def get_lane_list(self):
        return self.lane_list

    def set_lane_list(self, lane_list):
        self.lane_list = lane_list
        self.set_vlane(self.lane_list[0] if self.lane_list else 0)
        self.set_lo_mhz_l0(float(self.start_lo[lane_list.index(0)] if (0 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_bw_msps_l0(float(self.start_bw[lane_list.index(0)] if (0 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_lo_mhz_l1(float(self.start_lo[lane_list.index(1)] if (1 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_bw_msps_l1(float(self.start_bw[lane_list.index(1)] if (1 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_lo_mhz_l2(float(self.start_lo[lane_list.index(2)] if (2 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_bw_msps_l2(float(self.start_bw[lane_list.index(2)] if (2 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.set_lo_mhz_l3(float(self.start_lo[lane_list.index(3)] if (3 in self.lane_list and len(self.start_lo) == len(self.lane_list)) else self.start_lo[0]))
        self.set_bw_msps_l3(float(self.start_bw[lane_list.index(3)] if (3 in self.lane_list and len(self.start_bw) == len(self.lane_list)) else self.start_bw[0]))
        self.src.lane = self.vlane if self.vlane in self.lane_list else -1

    def get_hlo_v(self):
        return self.hlo_v

    def set_hlo_v(self, hlo_v):
        self.hlo_v = hlo_v
        self.set_fc_v(self.hlo_v + [0.0, 1.0, 2.0, -1.0][self.vsel] * self.hbw_v / 4.0)

    def get_hbw_v(self):
        return self.hbw_v

    def set_hbw_v(self, hbw_v):
        self.hbw_v = hbw_v
        self.set_rate_v(self.hbw_v / 2.0)
        self.set_fc_v(self.hlo_v + [0.0, 1.0, 2.0, -1.0][self.vsel] * self.hbw_v / 4.0)

    def get_ev(self):
        return self.ev

    def set_ev(self, ev):
        self.ev = ev
        self.set_lbl_ev(self.ev)

    def get_al(self):
        return self.al

    def set_al(self, al):
        self.al = al
        self.set_lbl_al(self.al)

    def get_vlane(self):
        return self.vlane

    def set_vlane(self, vlane):
        self.vlane = vlane
        self._vlane_callback(self.vlane)
        self.src.lane = self.vlane if self.vlane in self.lane_list else -1

    def get_view(self):
        return self.view

    def set_view(self, view):
        self.view = view
        self._view_callback(self.view)
        self.src.on = self.view

    def get_thr(self):
        return self.thr

    def set_thr(self, thr):
        self.thr = thr
        self.v6link.thr = self.thr

    def get_rate_v(self):
        return self.rate_v

    def set_rate_v(self, rate_v):
        self.rate_v = rate_v
        self.src.expect = self.rate_v
        self.spec.set_frequency_range(self.fc_v, self.rate_v)
        self.wf.set_frequency_range(self.fc_v, self.rate_v)
        self.iq.set_samp_rate(self.rate_v)

    def get_mode_sel(self):
        return self.mode_sel

    def set_mode_sel(self, mode_sel):
        self.mode_sel = mode_sel
        self._mode_sel_callback(self.mode_sel)
        self.v6link.mode_sel = self.mode_sel

    def get_lo_mhz_l3(self):
        return self.lo_mhz_l3

    def set_lo_mhz_l3(self, lo_mhz_l3):
        self.lo_mhz_l3 = lo_mhz_l3
        Qt.QMetaObject.invokeMethod(self._lo_mhz_l3_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_l3)))
        self.v6link.lo_mhz_l3 = self.lo_mhz_l3

    def get_lo_mhz_l2(self):
        return self.lo_mhz_l2

    def set_lo_mhz_l2(self, lo_mhz_l2):
        self.lo_mhz_l2 = lo_mhz_l2
        Qt.QMetaObject.invokeMethod(self._lo_mhz_l2_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_l2)))
        self.v6link.lo_mhz_l2 = self.lo_mhz_l2

    def get_lo_mhz_l1(self):
        return self.lo_mhz_l1

    def set_lo_mhz_l1(self, lo_mhz_l1):
        self.lo_mhz_l1 = lo_mhz_l1
        Qt.QMetaObject.invokeMethod(self._lo_mhz_l1_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_l1)))
        self.v6link.lo_mhz_l1 = self.lo_mhz_l1

    def get_lo_mhz_l0(self):
        return self.lo_mhz_l0

    def set_lo_mhz_l0(self, lo_mhz_l0):
        self.lo_mhz_l0 = lo_mhz_l0
        Qt.QMetaObject.invokeMethod(self._lo_mhz_l0_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_l0)))
        self.v6link.lo_mhz_l0 = self.lo_mhz_l0

    def get_lo_mhz_all(self):
        return self.lo_mhz_all

    def set_lo_mhz_all(self, lo_mhz_all):
        self.lo_mhz_all = lo_mhz_all
        Qt.QMetaObject.invokeMethod(self._lo_mhz_all_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_all)))
        self.v6link.lo_mhz_all = self.lo_mhz_all

    def get_lbl_st3(self):
        return self.lbl_st3

    def set_lbl_st3(self, lbl_st3):
        self.lbl_st3 = lbl_st3
        Qt.QMetaObject.invokeMethod(self._lbl_st3_label, "setText", Qt.Q_ARG("QString", str(self._lbl_st3_formatter(self.lbl_st3))))

    def get_lbl_st2(self):
        return self.lbl_st2

    def set_lbl_st2(self, lbl_st2):
        self.lbl_st2 = lbl_st2
        Qt.QMetaObject.invokeMethod(self._lbl_st2_label, "setText", Qt.Q_ARG("QString", str(self._lbl_st2_formatter(self.lbl_st2))))

    def get_lbl_st1(self):
        return self.lbl_st1

    def set_lbl_st1(self, lbl_st1):
        self.lbl_st1 = lbl_st1
        Qt.QMetaObject.invokeMethod(self._lbl_st1_label, "setText", Qt.Q_ARG("QString", str(self._lbl_st1_formatter(self.lbl_st1))))

    def get_lbl_st0(self):
        return self.lbl_st0

    def set_lbl_st0(self, lbl_st0):
        self.lbl_st0 = lbl_st0
        Qt.QMetaObject.invokeMethod(self._lbl_st0_label, "setText", Qt.Q_ARG("QString", str(self._lbl_st0_formatter(self.lbl_st0))))

    def get_lbl_sp(self):
        return self.lbl_sp

    def set_lbl_sp(self, lbl_sp):
        self.lbl_sp = lbl_sp
        Qt.QMetaObject.invokeMethod(self._lbl_sp_label, "setText", Qt.Q_ARG("QString", str(self._lbl_sp_formatter(self.lbl_sp))))

    def get_lbl_pm(self):
        return self.lbl_pm

    def set_lbl_pm(self, lbl_pm):
        self.lbl_pm = lbl_pm
        Qt.QMetaObject.invokeMethod(self._lbl_pm_label, "setText", Qt.Q_ARG("QString", str(self._lbl_pm_formatter(self.lbl_pm))))

    def get_lbl_pl(self):
        return self.lbl_pl

    def set_lbl_pl(self, lbl_pl):
        self.lbl_pl = lbl_pl
        Qt.QMetaObject.invokeMethod(self._lbl_pl_label, "setText", Qt.Q_ARG("QString", str(self._lbl_pl_formatter(self.lbl_pl))))

    def get_lbl_lk(self):
        return self.lbl_lk

    def set_lbl_lk(self, lbl_lk):
        self.lbl_lk = lbl_lk
        Qt.QMetaObject.invokeMethod(self._lbl_lk_label, "setText", Qt.Q_ARG("QString", str(self._lbl_lk_formatter(self.lbl_lk))))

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

    def get_gain(self):
        return self.gain

    def set_gain(self, gain):
        self.gain = gain
        self.v6link.gain = self.gain

    def get_fc_v(self):
        return self.fc_v

    def set_fc_v(self, fc_v):
        self.fc_v = fc_v
        self.spec.set_frequency_range(self.fc_v, self.rate_v)
        self.wf.set_frequency_range(self.fc_v, self.rate_v)

    def get_bw_msps_l3(self):
        return self.bw_msps_l3

    def set_bw_msps_l3(self, bw_msps_l3):
        self.bw_msps_l3 = bw_msps_l3
        Qt.QMetaObject.invokeMethod(self._bw_msps_l3_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_l3)))
        self.v6link.bw_msps_l3 = self.bw_msps_l3

    def get_bw_msps_l2(self):
        return self.bw_msps_l2

    def set_bw_msps_l2(self, bw_msps_l2):
        self.bw_msps_l2 = bw_msps_l2
        Qt.QMetaObject.invokeMethod(self._bw_msps_l2_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_l2)))
        self.v6link.bw_msps_l2 = self.bw_msps_l2

    def get_bw_msps_l1(self):
        return self.bw_msps_l1

    def set_bw_msps_l1(self, bw_msps_l1):
        self.bw_msps_l1 = bw_msps_l1
        Qt.QMetaObject.invokeMethod(self._bw_msps_l1_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_l1)))
        self.v6link.bw_msps_l1 = self.bw_msps_l1

    def get_bw_msps_l0(self):
        return self.bw_msps_l0

    def set_bw_msps_l0(self, bw_msps_l0):
        self.bw_msps_l0 = bw_msps_l0
        Qt.QMetaObject.invokeMethod(self._bw_msps_l0_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_l0)))
        self.v6link.bw_msps_l0 = self.bw_msps_l0

    def get_bw_msps_all(self):
        return self.bw_msps_all

    def set_bw_msps_all(self, bw_msps_all):
        self.bw_msps_all = bw_msps_all
        Qt.QMetaObject.invokeMethod(self._bw_msps_all_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_all)))
        self.v6link.bw_msps_all = self.bw_msps_all

    def get_btn_stop(self):
        return self.btn_stop

    def set_btn_stop(self, btn_stop):
        self.btn_stop = btn_stop
        self.v6link.btn_stop = self.btn_stop

    def get_btn_start(self):
        return self.btn_start

    def set_btn_start(self, btn_start):
        self.btn_start = btn_start
        self.v6link.btn_start = self.btn_start

    def get_btn_mode(self):
        return self.btn_mode

    def set_btn_mode(self, btn_mode):
        self.btn_mode = btn_mode
        self.v6link.btn_mode = self.btn_mode



def argument_parser():
    description = 'v6 operator window, 4 lanes / 2 x 10 GbE: status per lane, link load, start proof, controls, one channel viewer'
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--meta", dest="meta", type=str, default='tcp://127.0.0.1:5591',
        help="Set host metadata (S/T/G/E lines) [default=%(default)r]")
    parser.add_argument(
        "--ctl", dest="ctl", type=str, default='tcp://127.0.0.1:5590',
        help="Set host control [default=%(default)r]")
    parser.add_argument(
        "--zhost", dest="zhost", type=str, default='127.0.0.1',
        help="Set host of the channel streams [default=%(default)r]")
    parser.add_argument(
        "--zbase", dest="zbase", type=intx, default=5600,
        help="Set first channel port (--zbase) [default=%(default)r]")
    parser.add_argument(
        "--zfmt", dest="zfmt", type=str, default='fc32',
        help="Set channel sample format (--zfmt) [default=%(default)r]")
    parser.add_argument(
        "--lanes", dest="lanes", type=str, default='0,1,2,3',
        help="Set lanes the host runs (= host --lanes) [default=%(default)r]")
    parser.add_argument(
        "--mode", dest="mode", type=str, default='df',
        help="Set host mode: df or mon (--mode) [default=%(default)r]")
    parser.add_argument(
        "--lo-mhz", dest="lo_mhz", type=str, default='446.10625',
        help="Set start LO MHz (= host --freq; MON: list in --lanes order) [default=%(default)r]")
    parser.add_argument(
        "--bw-msps", dest="bw_msps", type=str, default='1.0',
        help="Set start BW MS/s (= host --bw; MON: list in --lanes order) [default=%(default)r]")
    parser.add_argument(
        "--gain-db", dest="gain_db", type=str, default='30',
        help="Set start gain dB (= host --gain) [default=%(default)r]")
    parser.add_argument(
        "--thr-db", dest="thr_db", type=str, default='9',
        help="Set start threshold dB (= host --thr-db) [default=%(default)r]")
    parser.add_argument(
        "--max-rate", dest="max_rate", type=str, default='4e6',
        help="Set GUI channel rate cap S/s [default=%(default)r]")
    return parser


def main(top_block_cls=quad_v6_operator, options=None):
    if options is None:
        options = argument_parser().parse_args()

    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(meta=options.meta, ctl=options.ctl, zhost=options.zhost, zbase=options.zbase, zfmt=options.zfmt, lanes=options.lanes, mode=options.mode, lo_mhz=options.lo_mhz, bw_msps=options.bw_msps, gain_db=options.gain_db, thr_db=options.thr_db, max_rate=options.max_rate)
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
