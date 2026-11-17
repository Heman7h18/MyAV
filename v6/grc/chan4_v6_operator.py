#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: v6 operator -- 1:4 PFB x 2 lanes (rx_channelize_v6)
# Author: Avgarde Systems
# Description: v6 operator window: status, start proof, LO / BW / gain / threshold, per-lane channel view
# GNU Radio version: 3.10.12.0

from PyQt5 import Qt
from gnuradio import qtgui
from PyQt5 import QtCore
from PyQt5.QtCore import QObject, pyqtSlot
from gnuradio import blocks
from gnuradio import eng_notation
import chan4_v6_operator_src_a as src_a  # embedded python block
import chan4_v6_operator_src_b as src_b  # embedded python block
import chan4_v6_operator_v6link as v6link  # embedded python block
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
    self._bars_a_win.setMinimumWidth(1)
    self._bars_b_win.setMinimumWidth(1)

def snipfcn_follow_host(self):
    self._v6_follow = Qt.QTimer()
    def _v6_follow_host():
        for s in 'ab':
            for k in ('lo', 'bw'):
                v = getattr(self.v6link, '%s_%s' % (k, s))()
                if v != getattr(self, 'h%s_%s' % (k, s)):
                    getattr(self, 'set_h%s_%s' % (k, s))(v)
    self._v6_follow.timeout.connect(_v6_follow_host)
    self._v6_follow.start(500)


def snippets_main_after_init(tb):
    snipfcn_follow_host(tb)
    snipfcn_raster_width(tb)

class chan4_v6_operator(gr.top_block, Qt.QWidget):

    def __init__(self, meta='tcp://127.0.0.1:5591', ctl='tcp://127.0.0.1:5590', zhost='127.0.0.1', zbase=5600, zfmt='fc32', lane_a=0, lane_b=2, mode='df', lo_mhz='446.10625', bw_msps='1.0', gain_db='30', thr_db='9', max_rate='4e6'):
        gr.top_block.__init__(self, "v6 operator -- 1:4 PFB x 2 lanes (rx_channelize_v6)", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("v6 operator -- 1:4 PFB x 2 lanes (rx_channelize_v6)")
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

        self.settings = Qt.QSettings("gnuradio/flowgraphs", "chan4_v6_operator")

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
        self.lane_a = lane_a
        self.lane_b = lane_b
        self.mode = mode
        self.lo_mhz = lo_mhz
        self.bw_msps = bw_msps
        self.gain_db = gain_db
        self.thr_db = thr_db
        self.max_rate = max_rate

        ##################################################
        # Variables
        ##################################################
        self.st = st = 'waiting for the host...'
        self.sp = sp = ''
        self.sel_b = sel_b = 0
        self.sel_a = sel_a = 0
        self.pl_b = pl_b = ''
        self.pl_a = pl_a = ''
        self.hlo_b = hlo_b = float(lo_mhz) * 1e6
        self.hlo_a = hlo_a = float(lo_mhz) * 1e6
        self.hbw_b = hbw_b = float(bw_msps) * 1e6
        self.hbw_a = hbw_a = float(bw_msps) * 1e6
        self.ev = ev = ''
        self.al = al = ''
        self.view_b = view_b = 0
        self.view_a = view_a = 0
        self.thr = thr = float(thr_db)
        self.rate_b = rate_b = hbw_b / 2.0
        self.rate_a = rate_a = hbw_a / 2.0
        self.lo_mhz_b = lo_mhz_b = float(lo_mhz)
        self.lo_mhz_a = lo_mhz_a = float(lo_mhz)
        self.lbl_st = lbl_st = st
        self.lbl_sp = lbl_sp = sp
        self.lbl_pl_b = lbl_pl_b = pl_b
        self.lbl_pl_a = lbl_pl_a = pl_a
        self.lbl_ev = lbl_ev = ev
        self.lbl_al = lbl_al = al
        self.gain = gain = float(gain_db)
        self.fc_b = fc_b = hlo_b + [0.0, 1.0, 2.0, -1.0][sel_b] * hbw_b / 4.0
        self.fc_a = fc_a = hlo_a + [0.0, 1.0, 2.0, -1.0][sel_a] * hbw_a / 4.0
        self.bw_msps_b = bw_msps_b = float(bw_msps)
        self.bw_msps_a = bw_msps_a = float(bw_msps)
        self.btn_stop = btn_stop = 0
        self.btn_start = btn_start = 0

        ##################################################
        # Blocks
        ##################################################

        _view_b_check_box = Qt.QCheckBox("View B")
        self._view_b_choices = {True: 1, False: 0}
        self._view_b_choices_inv = dict((v,k) for k,v in self._view_b_choices.items())
        self._view_b_callback = lambda i: Qt.QMetaObject.invokeMethod(_view_b_check_box, "setChecked", Qt.Q_ARG("bool", self._view_b_choices_inv[i]))
        self._view_b_callback(self.view_b)
        _view_b_check_box.stateChanged.connect(lambda i: self.set_view_b(self._view_b_choices[bool(i)]))
        self.top_grid_layout.addWidget(_view_b_check_box, 7, 7, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(7, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        _view_a_check_box = Qt.QCheckBox("View A")
        self._view_a_choices = {True: 1, False: 0}
        self._view_a_choices_inv = dict((v,k) for k,v in self._view_a_choices.items())
        self._view_a_callback = lambda i: Qt.QMetaObject.invokeMethod(_view_a_check_box, "setChecked", Qt.Q_ARG("bool", self._view_a_choices_inv[i]))
        self._view_a_callback(self.view_a)
        _view_a_check_box.stateChanged.connect(lambda i: self.set_view_a(self._view_a_choices[bool(i)]))
        self.top_grid_layout.addWidget(_view_a_check_box, 7, 3, 1, 1)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(3, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._thr_range = qtgui.Range(0, 24.0, 0.5, float(thr_db), 110)
        self._thr_win = qtgui.RangeWidget(self._thr_range, self.set_thr, "Threshold dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thr_win, 6, 2, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._sel_b_options = [0, 1, 2, 3]
        # Create the labels list
        self._sel_b_labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4']
        # Create the combo box
        # Create the radio buttons
        self._sel_b_group_box = Qt.QGroupBox("Lane B channel" + ": ")
        self._sel_b_box = Qt.QHBoxLayout()
        class variable_chooser_button_group(Qt.QButtonGroup):
            def __init__(self, parent=None):
                Qt.QButtonGroup.__init__(self, parent)
            @pyqtSlot(int)
            def updateButtonChecked(self, button_id):
                self.button(button_id).setChecked(True)
        self._sel_b_button_group = variable_chooser_button_group()
        self._sel_b_group_box.setLayout(self._sel_b_box)
        for i, _label in enumerate(self._sel_b_labels):
            radio_button = Qt.QRadioButton(_label)
            self._sel_b_box.addWidget(radio_button)
            self._sel_b_button_group.addButton(radio_button, i)
        self._sel_b_callback = lambda i: Qt.QMetaObject.invokeMethod(self._sel_b_button_group, "updateButtonChecked", Qt.Q_ARG("int", self._sel_b_options.index(i)))
        self._sel_b_callback(self.sel_b)
        self._sel_b_button_group.buttonClicked[int].connect(
            lambda i: self.set_sel_b(self._sel_b_options[i]))
        self.top_grid_layout.addWidget(self._sel_b_group_box, 7, 4, 1, 3)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 7):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._sel_a_options = [0, 1, 2, 3]
        # Create the labels list
        self._sel_a_labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4']
        # Create the combo box
        # Create the radio buttons
        self._sel_a_group_box = Qt.QGroupBox("Lane A channel" + ": ")
        self._sel_a_box = Qt.QHBoxLayout()
        class variable_chooser_button_group(Qt.QButtonGroup):
            def __init__(self, parent=None):
                Qt.QButtonGroup.__init__(self, parent)
            @pyqtSlot(int)
            def updateButtonChecked(self, button_id):
                self.button(button_id).setChecked(True)
        self._sel_a_button_group = variable_chooser_button_group()
        self._sel_a_group_box.setLayout(self._sel_a_box)
        for i, _label in enumerate(self._sel_a_labels):
            radio_button = Qt.QRadioButton(_label)
            self._sel_a_box.addWidget(radio_button)
            self._sel_a_button_group.addButton(radio_button, i)
        self._sel_a_callback = lambda i: Qt.QMetaObject.invokeMethod(self._sel_a_button_group, "updateButtonChecked", Qt.Q_ARG("int", self._sel_a_options.index(i)))
        self._sel_a_callback(self.sel_a)
        self._sel_a_button_group.buttonClicked[int].connect(
            lambda i: self.set_sel_a(self._sel_a_options[i]))
        self.top_grid_layout.addWidget(self._sel_a_group_box, 7, 0, 1, 3)
        for r in range(7, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 3):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_b_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_b_tool_bar.addWidget(Qt.QLabel("LO B MHz (Enter, MON only)" + ": "))
        self._lo_mhz_b_line_edit = Qt.QLineEdit(str(self.lo_mhz_b))
        self._lo_mhz_b_tool_bar.addWidget(self._lo_mhz_b_line_edit)
        self._lo_mhz_b_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_b(eng_notation.str_to_num(str(self._lo_mhz_b_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_b_tool_bar, 5, 4, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lo_mhz_a_tool_bar = Qt.QToolBar(self)
        self._lo_mhz_a_tool_bar.addWidget(Qt.QLabel("LO A MHz (Enter)" + ": "))
        self._lo_mhz_a_line_edit = Qt.QLineEdit(str(self.lo_mhz_a))
        self._lo_mhz_a_tool_bar.addWidget(self._lo_mhz_a_line_edit)
        self._lo_mhz_a_line_edit.editingFinished.connect(
            lambda: self.set_lo_mhz_a(eng_notation.str_to_num(str(self._lo_mhz_a_line_edit.text()))))
        self.top_grid_layout.addWidget(self._lo_mhz_a_tool_bar, 5, 0, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._gain_range = qtgui.Range(0, 31.5, 0.5, float(gain_db), 110)
        self._gain_win = qtgui.RangeWidget(self._gain_range, self.set_gain, "RX gain dB", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._gain_win, 6, 0, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_b_tool_bar = Qt.QToolBar(self)
        self._bw_msps_b_tool_bar.addWidget(Qt.QLabel("BW B MS/s (Enter, MON only)" + ": "))
        self._bw_msps_b_line_edit = Qt.QLineEdit(str(self.bw_msps_b))
        self._bw_msps_b_tool_bar.addWidget(self._bw_msps_b_line_edit)
        self._bw_msps_b_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_b(eng_notation.str_to_num(str(self._bw_msps_b_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_b_tool_bar, 5, 6, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_msps_a_tool_bar = Qt.QToolBar(self)
        self._bw_msps_a_tool_bar.addWidget(Qt.QLabel("BW A MS/s (Enter)" + ": "))
        self._bw_msps_a_line_edit = Qt.QLineEdit(str(self.bw_msps_a))
        self._bw_msps_a_tool_bar.addWidget(self._bw_msps_a_line_edit)
        self._bw_msps_a_line_edit.editingFinished.connect(
            lambda: self.set_bw_msps_a(eng_notation.str_to_num(str(self._bw_msps_a_line_edit.text()))))
        self.top_grid_layout.addWidget(self._bw_msps_a_tool_bar, 5, 2, 1, 2)
        for r in range(5, 6):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_stop_push_button = Qt.QPushButton('STOP')
        _btn_stop_push_button = Qt.QPushButton('STOP')
        self._btn_stop_choices = {'Pressed': 1, 'Released': 0}
        _btn_stop_push_button.pressed.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Pressed']))
        _btn_stop_push_button.released.connect(lambda: self.set_btn_stop(self._btn_stop_choices['Released']))
        self.top_grid_layout.addWidget(_btn_stop_push_button, 6, 6, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(6, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        _btn_start_push_button = Qt.QPushButton('START / RESTART (coherent)')
        _btn_start_push_button = Qt.QPushButton('START / RESTART (coherent)')
        self._btn_start_choices = {'Pressed': 1, 'Released': 0}
        _btn_start_push_button.pressed.connect(lambda: self.set_btn_start(self._btn_start_choices['Pressed']))
        _btn_start_push_button.released.connect(lambda: self.set_btn_start(self._btn_start_choices['Released']))
        self.top_grid_layout.addWidget(_btn_start_push_button, 6, 4, 1, 2)
        for r in range(6, 7):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.v6link = v6link.blk(meta_addr=meta, ctl_addr=ctl, lane_a=lane_a, lane_b=lane_b, mode=mode, thr=thr, gain=gain, lo_mhz_a=lo_mhz_a, lo_mhz_b=lo_mhz_b, bw_msps_a=bw_msps_a, bw_msps_b=bw_msps_b, btn_start=btn_start, btn_stop=btn_stop, timeout_s=20.0, armed=1)
        self.tabs = Qt.QTabWidget()
        self.tabs_widget_0 = Qt.QWidget()
        self.tabs_layout_0 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_0)
        self.tabs_grid_layout_0 = Qt.QGridLayout()
        self.tabs_layout_0.addLayout(self.tabs_grid_layout_0)
        self.tabs.addTab(self.tabs_widget_0, 'Activity (open % per channel, from the FPGA detector)')
        self.tabs_widget_1 = Qt.QWidget()
        self.tabs_layout_1 = Qt.QBoxLayout(Qt.QBoxLayout.TopToBottom, self.tabs_widget_1)
        self.tabs_grid_layout_1 = Qt.QGridLayout()
        self.tabs_layout_1.addLayout(self.tabs_grid_layout_1)
        self.tabs.addTab(self.tabs_widget_1, 'Channel (spectrum, waterfall, I/Q)')
        self.top_grid_layout.addWidget(self.tabs, 8, 0, 10, 8)
        for r in range(8, 18):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.src_b = src_b.blk(host=zhost, zbase=zbase, lane=lane_b, ch=sel_b, on=view_b, zfmt=zfmt, max_rate=float(max_rate), expect=rate_b, armed=1)
        self.src_a = src_a.blk(host=zhost, zbase=zbase, lane=lane_a, ch=sel_a, on=view_a, zfmt=zfmt, max_rate=float(max_rate), expect=rate_a, armed=1)
        self.wf_b = qtgui.waterfall_sink_c(
            512, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            fc_b, #fc
            rate_b, #bw
            'Lane B: selected channel waterfall', #name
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
            fc_a, #fc
            rate_a, #bw
            'Lane A: selected channel waterfall', #name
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
        self.vs_b = blocks.vector_to_streams(gr.sizeof_float*1, 4)
        self.vs_a = blocks.vector_to_streams(gr.sizeof_float*1, 4)
        self.v2s_b = blocks.vector_to_stream(gr.sizeof_float*1, 4)
        self.v2s_a = blocks.vector_to_stream(gr.sizeof_float*1, 4)
        def _st_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.v6link.status()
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
            fc_b, #fc
            rate_b, #bw
            'Lane B: selected channel spectrum', #name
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
            fc_a, #fc
            rate_a, #bw
            'Lane A: selected channel spectrum', #name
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
        self.raster_b = qtgui.time_raster_sink_f(
            16,
            120,
            4,
            [],
            [],
            'Lane B: open %, last 30 s, newest row at the bottom',
            1,
            None
        )

        self.raster_b.set_update_time(0.25)
        self.raster_b.set_intensity_range(0, 100)
        self.raster_b.enable_grid(False)
        self.raster_b.enable_axis_labels(True)
        self.raster_b.set_x_label('channel')
        self.raster_b.set_x_range(0, 4)
        self.raster_b.set_y_label('seconds ago (0 = now)')
        self.raster_b.set_y_range(0, 30)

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
            16,
            120,
            4,
            [],
            [],
            'Lane A: open %, last 30 s, newest row at the bottom',
            1,
            None
        )

        self.raster_a.set_update_time(0.25)
        self.raster_a.set_intensity_range(0, 100)
        self.raster_a.enable_grid(False)
        self.raster_a.enable_axis_labels(True)
        self.raster_a.set_x_label('channel')
        self.raster_a.set_x_range(0, 4)
        self.raster_a.set_y_label('seconds ago (0 = now)')
        self.raster_a.set_y_range(0, 30)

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
        def _pl_b_probe():
          self.flowgraph_started.wait()
          while True:

            val = self.src_b.line()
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

            val = self.src_a.line()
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
        self._lbl_sp_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_sp_formatter = None
        else:
            self._lbl_sp_formatter = lambda x: str(x)

        self._lbl_sp_tool_bar.addWidget(Qt.QLabel("Start"))
        self._lbl_sp_label = Qt.QLabel(str(self._lbl_sp_formatter(self.lbl_sp)))
        self._lbl_sp_tool_bar.addWidget(self._lbl_sp_label)
        self.top_grid_layout.addWidget(self._lbl_sp_tool_bar, 1, 0, 1, 8)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_pl_b_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_pl_b_formatter = None
        else:
            self._lbl_pl_b_formatter = lambda x: str(x)

        self._lbl_pl_b_tool_bar.addWidget(Qt.QLabel("Lane B"))
        self._lbl_pl_b_label = Qt.QLabel(str(self._lbl_pl_b_formatter(self.lbl_pl_b)))
        self._lbl_pl_b_tool_bar.addWidget(self._lbl_pl_b_label)
        self.top_grid_layout.addWidget(self._lbl_pl_b_tool_bar, 4, 4, 1, 4)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_pl_a_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_pl_a_formatter = None
        else:
            self._lbl_pl_a_formatter = lambda x: str(x)

        self._lbl_pl_a_tool_bar.addWidget(Qt.QLabel("Lane A"))
        self._lbl_pl_a_label = Qt.QLabel(str(self._lbl_pl_a_formatter(self.lbl_pl_a)))
        self._lbl_pl_a_tool_bar.addWidget(self._lbl_pl_a_label)
        self.top_grid_layout.addWidget(self._lbl_pl_a_tool_bar, 4, 0, 1, 4)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_ev_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_ev_formatter = None
        else:
            self._lbl_ev_formatter = lambda x: str(x)

        self._lbl_ev_tool_bar.addWidget(Qt.QLabel("Last"))
        self._lbl_ev_label = Qt.QLabel(str(self._lbl_ev_formatter(self.lbl_ev)))
        self._lbl_ev_tool_bar.addWidget(self._lbl_ev_label)
        self.top_grid_layout.addWidget(self._lbl_ev_tool_bar, 3, 0, 1, 8)
        for r in range(3, 4):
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
        self.top_grid_layout.addWidget(self._lbl_al_tool_bar, 2, 0, 1, 8)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 8):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.keep_b = blocks.keep_one_in_n(gr.sizeof_float*4, 1000)
        self.keep_a = blocks.keep_one_in_n(gr.sizeof_float*4, 1000)
        self.iq_b = qtgui.time_sink_c(
            1024, #size
            rate_b, #samp_rate
            'Lane B: selected channel I/Q', #name
            1, #number of inputs
            None # parent
        )
        self.iq_b.set_update_time(0.10)
        self.iq_b.set_y_axis(-1, 1)

        self.iq_b.set_y_label('coherence', 'dB')

        self.iq_b.enable_tags(False)
        self.iq_b.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.iq_b.enable_autoscale(True)
        self.iq_b.enable_grid(True)
        self.iq_b.enable_axis_labels(True)
        self.iq_b.enable_control_panel(False)
        self.iq_b.enable_stem_plot(False)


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
            rate_a, #samp_rate
            'Lane A: selected channel I/Q', #name
            1, #number of inputs
            None # parent
        )
        self.iq_a.set_update_time(0.10)
        self.iq_a.set_y_axis(-1, 1)

        self.iq_a.set_y_label('coherence', 'dB')

        self.iq_a.enable_tags(False)
        self.iq_a.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.iq_a.enable_autoscale(True)
        self.iq_a.enable_grid(True)
        self.iq_a.enable_axis_labels(True)
        self.iq_a.enable_control_panel(False)
        self.iq_a.enable_stem_plot(False)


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
        self.bars_b = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            4,
            None # parent
        )
        self.bars_b.set_update_time(0.25)
        self.bars_b.set_title('Lane B: open % (last s)')

        labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4', '',
            '', '', '', '', '']
        units = ['%', '%', '%', '%', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(4):
            self.bars_b.set_min(i, 0)
            self.bars_b.set_max(i, 100)
            self.bars_b.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_b.set_label(i, "Data {0}".format(i))
            else:
                self.bars_b.set_label(i, labels[i])
            self.bars_b.set_unit(i, units[i])
            self.bars_b.set_factor(i, factor[i])

        self.bars_b.enable_autoscale(False)
        self._bars_b_win = sip.wrapinstance(self.bars_b.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_b_win, 0, 1, 1, 1)
        for r in range(0, 1):
            self.tabs_grid_layout_0.setRowStretch(r, 1)
        for c in range(1, 2):
            self.tabs_grid_layout_0.setColumnStretch(c, 1)
        self.bars_a = qtgui.number_sink(
            gr.sizeof_float,
            0,
            qtgui.NUM_GRAPH_HORIZ,
            4,
            None # parent
        )
        self.bars_a.set_update_time(0.25)
        self.bars_a.set_title('Lane A: open % (last s)')

        labels = ['ch0 centre', 'ch1 +BW/4', 'ch2 band edge', 'ch3 -BW/4', '',
            '', '', '', '', '']
        units = ['%', '%', '%', '%', '',
            '', '', '', '', '']
        colors = [("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"),
            ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black"), ("black", "black")]
        factor = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]

        for i in range(4):
            self.bars_a.set_min(i, 0)
            self.bars_a.set_max(i, 100)
            self.bars_a.set_color(i, colors[i][0], colors[i][1])
            if len(labels[i]) == 0:
                self.bars_a.set_label(i, "Data {0}".format(i))
            else:
                self.bars_a.set_label(i, labels[i])
            self.bars_a.set_unit(i, units[i])
            self.bars_a.set_factor(i, factor[i])

        self.bars_a.enable_autoscale(False)
        self._bars_a_win = sip.wrapinstance(self.bars_a.qwidget(), Qt.QWidget)
        self.tabs_grid_layout_0.addWidget(self._bars_a_win, 0, 0, 1, 1)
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
        self.connect((self.keep_a, 0), (self.v2s_a, 0))
        self.connect((self.keep_b, 0), (self.v2s_b, 0))
        self.connect((self.src_a, 0), (self.iq_a, 0))
        self.connect((self.src_a, 0), (self.spec_a, 0))
        self.connect((self.src_a, 0), (self.wf_a, 0))
        self.connect((self.src_b, 0), (self.iq_b, 0))
        self.connect((self.src_b, 0), (self.spec_b, 0))
        self.connect((self.src_b, 0), (self.wf_b, 0))
        self.connect((self.v2s_a, 0), (self.raster_a, 0))
        self.connect((self.v2s_b, 0), (self.raster_b, 0))
        self.connect((self.v6link, 0), (self.keep_a, 0))
        self.connect((self.v6link, 1), (self.keep_b, 0))
        self.connect((self.v6link, 0), (self.vs_a, 0))
        self.connect((self.v6link, 1), (self.vs_b, 0))
        self.connect((self.vs_a, 0), (self.bars_a, 0))
        self.connect((self.vs_a, 3), (self.bars_a, 3))
        self.connect((self.vs_a, 1), (self.bars_a, 1))
        self.connect((self.vs_a, 2), (self.bars_a, 2))
        self.connect((self.vs_b, 2), (self.bars_b, 2))
        self.connect((self.vs_b, 3), (self.bars_b, 3))
        self.connect((self.vs_b, 0), (self.bars_b, 0))
        self.connect((self.vs_b, 1), (self.bars_b, 1))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("gnuradio/flowgraphs", "chan4_v6_operator")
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

    def get_lane_a(self):
        return self.lane_a

    def set_lane_a(self, lane_a):
        self.lane_a = lane_a
        self.src_a.lane = self.lane_a

    def get_lane_b(self):
        return self.lane_b

    def set_lane_b(self, lane_b):
        self.lane_b = lane_b
        self.src_b.lane = self.lane_b

    def get_mode(self):
        return self.mode

    def set_mode(self, mode):
        self.mode = mode

    def get_lo_mhz(self):
        return self.lo_mhz

    def set_lo_mhz(self, lo_mhz):
        self.lo_mhz = lo_mhz
        self.set_lo_mhz_a(float(self.lo_mhz))
        self.set_lo_mhz_b(float(self.lo_mhz))
        self.set_hlo_a(float(self.lo_mhz) * 1e6)
        self.set_hlo_b(float(self.lo_mhz) * 1e6)

    def get_bw_msps(self):
        return self.bw_msps

    def set_bw_msps(self, bw_msps):
        self.bw_msps = bw_msps
        self.set_bw_msps_a(float(self.bw_msps))
        self.set_bw_msps_b(float(self.bw_msps))
        self.set_hbw_a(float(self.bw_msps) * 1e6)
        self.set_hbw_b(float(self.bw_msps) * 1e6)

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
        self.src_a.max_rate = float(self.max_rate)
        self.src_b.max_rate = float(self.max_rate)

    def get_st(self):
        return self.st

    def set_st(self, st):
        self.st = st
        self.set_lbl_st(self.st)

    def get_sp(self):
        return self.sp

    def set_sp(self, sp):
        self.sp = sp
        self.set_lbl_sp(self.sp)

    def get_sel_b(self):
        return self.sel_b

    def set_sel_b(self, sel_b):
        self.sel_b = sel_b
        self._sel_b_callback(self.sel_b)
        self.set_fc_b(self.hlo_b + [0.0, 1.0, 2.0, -1.0][self.sel_b] * self.hbw_b / 4.0)
        self.src_b.ch = self.sel_b

    def get_sel_a(self):
        return self.sel_a

    def set_sel_a(self, sel_a):
        self.sel_a = sel_a
        self._sel_a_callback(self.sel_a)
        self.set_fc_a(self.hlo_a + [0.0, 1.0, 2.0, -1.0][self.sel_a] * self.hbw_a / 4.0)
        self.src_a.ch = self.sel_a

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

    def get_hlo_b(self):
        return self.hlo_b

    def set_hlo_b(self, hlo_b):
        self.hlo_b = hlo_b
        self.set_fc_b(self.hlo_b + [0.0, 1.0, 2.0, -1.0][self.sel_b] * self.hbw_b / 4.0)

    def get_hlo_a(self):
        return self.hlo_a

    def set_hlo_a(self, hlo_a):
        self.hlo_a = hlo_a
        self.set_fc_a(self.hlo_a + [0.0, 1.0, 2.0, -1.0][self.sel_a] * self.hbw_a / 4.0)

    def get_hbw_b(self):
        return self.hbw_b

    def set_hbw_b(self, hbw_b):
        self.hbw_b = hbw_b
        self.set_rate_b(self.hbw_b / 2.0)
        self.set_fc_b(self.hlo_b + [0.0, 1.0, 2.0, -1.0][self.sel_b] * self.hbw_b / 4.0)

    def get_hbw_a(self):
        return self.hbw_a

    def set_hbw_a(self, hbw_a):
        self.hbw_a = hbw_a
        self.set_rate_a(self.hbw_a / 2.0)
        self.set_fc_a(self.hlo_a + [0.0, 1.0, 2.0, -1.0][self.sel_a] * self.hbw_a / 4.0)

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

    def get_view_b(self):
        return self.view_b

    def set_view_b(self, view_b):
        self.view_b = view_b
        self._view_b_callback(self.view_b)
        self.src_b.on = self.view_b

    def get_view_a(self):
        return self.view_a

    def set_view_a(self, view_a):
        self.view_a = view_a
        self._view_a_callback(self.view_a)
        self.src_a.on = self.view_a

    def get_thr(self):
        return self.thr

    def set_thr(self, thr):
        self.thr = thr
        self.v6link.thr = self.thr

    def get_rate_b(self):
        return self.rate_b

    def set_rate_b(self, rate_b):
        self.rate_b = rate_b
        self.src_b.expect = self.rate_b
        self.spec_b.set_frequency_range(self.fc_b, self.rate_b)
        self.wf_b.set_frequency_range(self.fc_b, self.rate_b)
        self.iq_b.set_samp_rate(self.rate_b)

    def get_rate_a(self):
        return self.rate_a

    def set_rate_a(self, rate_a):
        self.rate_a = rate_a
        self.src_a.expect = self.rate_a
        self.spec_a.set_frequency_range(self.fc_a, self.rate_a)
        self.wf_a.set_frequency_range(self.fc_a, self.rate_a)
        self.iq_a.set_samp_rate(self.rate_a)

    def get_lo_mhz_b(self):
        return self.lo_mhz_b

    def set_lo_mhz_b(self, lo_mhz_b):
        self.lo_mhz_b = lo_mhz_b
        Qt.QMetaObject.invokeMethod(self._lo_mhz_b_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_b)))
        self.v6link.lo_mhz_b = self.lo_mhz_b

    def get_lo_mhz_a(self):
        return self.lo_mhz_a

    def set_lo_mhz_a(self, lo_mhz_a):
        self.lo_mhz_a = lo_mhz_a
        Qt.QMetaObject.invokeMethod(self._lo_mhz_a_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.lo_mhz_a)))
        self.v6link.lo_mhz_a = self.lo_mhz_a

    def get_lbl_st(self):
        return self.lbl_st

    def set_lbl_st(self, lbl_st):
        self.lbl_st = lbl_st
        Qt.QMetaObject.invokeMethod(self._lbl_st_label, "setText", Qt.Q_ARG("QString", str(self._lbl_st_formatter(self.lbl_st))))

    def get_lbl_sp(self):
        return self.lbl_sp

    def set_lbl_sp(self, lbl_sp):
        self.lbl_sp = lbl_sp
        Qt.QMetaObject.invokeMethod(self._lbl_sp_label, "setText", Qt.Q_ARG("QString", str(self._lbl_sp_formatter(self.lbl_sp))))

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

    def get_gain(self):
        return self.gain

    def set_gain(self, gain):
        self.gain = gain
        self.v6link.gain = self.gain

    def get_fc_b(self):
        return self.fc_b

    def set_fc_b(self, fc_b):
        self.fc_b = fc_b
        self.spec_b.set_frequency_range(self.fc_b, self.rate_b)
        self.wf_b.set_frequency_range(self.fc_b, self.rate_b)

    def get_fc_a(self):
        return self.fc_a

    def set_fc_a(self, fc_a):
        self.fc_a = fc_a
        self.spec_a.set_frequency_range(self.fc_a, self.rate_a)
        self.wf_a.set_frequency_range(self.fc_a, self.rate_a)

    def get_bw_msps_b(self):
        return self.bw_msps_b

    def set_bw_msps_b(self, bw_msps_b):
        self.bw_msps_b = bw_msps_b
        Qt.QMetaObject.invokeMethod(self._bw_msps_b_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_b)))
        self.v6link.bw_msps_b = self.bw_msps_b

    def get_bw_msps_a(self):
        return self.bw_msps_a

    def set_bw_msps_a(self, bw_msps_a):
        self.bw_msps_a = bw_msps_a
        Qt.QMetaObject.invokeMethod(self._bw_msps_a_line_edit, "setText", Qt.Q_ARG("QString", eng_notation.num_to_str(self.bw_msps_a)))
        self.v6link.bw_msps_a = self.bw_msps_a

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



def argument_parser():
    description = 'v6 operator window: status, start proof, LO / BW / gain / threshold, per-lane channel view'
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
        "--lane-a", dest="lane_a", type=intx, default=0,
        help="Set lane shown as A (first of --lanes) [default=%(default)r]")
    parser.add_argument(
        "--lane-b", dest="lane_b", type=intx, default=2,
        help="Set lane shown as B (second of --lanes; -1 = one lane only) [default=%(default)r]")
    parser.add_argument(
        "--mode", dest="mode", type=str, default='df',
        help="Set host mode: df or mon (--mode) [default=%(default)r]")
    parser.add_argument(
        "--lo-mhz", dest="lo_mhz", type=str, default='446.10625',
        help="Set start LO MHz (= host --freq) [default=%(default)r]")
    parser.add_argument(
        "--bw-msps", dest="bw_msps", type=str, default='1.0',
        help="Set start BW MS/s (= host --bw) [default=%(default)r]")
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


def main(top_block_cls=chan4_v6_operator, options=None):
    if options is None:
        options = argument_parser().parse_args()

    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(meta=options.meta, ctl=options.ctl, zhost=options.zhost, zbase=options.zbase, zfmt=options.zfmt, lane_a=options.lane_a, lane_b=options.lane_b, mode=options.mode, lo_mhz=options.lo_mhz, bw_msps=options.bw_msps, gain_db=options.gain_db, thr_db=options.thr_db, max_rate=options.max_rate)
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
