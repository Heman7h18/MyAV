#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: Radar Pulse Envelope & Peak Detector Lab
# Author: Antigravity
# Description: Switch between Single Tone, Narrowband, Wideband, LFM, NLFM, and Barker-13 pulses; tune freq, BW, amp, phase, and envelope/peak detector logic.
# GNU Radio version: 3.10.12.0

from PyQt5 import Qt
from gnuradio import qtgui
from PyQt5 import QtCore
from PyQt5.QtCore import QObject, pyqtSlot
from gnuradio import blocks
import radar_envelope_detector_lab_epy_block_det as epy_block_det  # embedded python block
import radar_envelope_detector_lab_epy_block_sig as epy_block_sig  # embedded python block
import sip
import threading
from gnuradio import gr
from gnuradio.filter import firdes
from gnuradio.fft import window
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation




class radar_envelope_detector_lab(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "Radar Pulse Envelope & Peak Detector Lab", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("Radar Pulse Envelope & Peak Detector Lab")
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

        self.settings = Qt.QSettings("gnuradio/flowgraphs", "radar_envelope_detector_lab")

        try:
            geometry = self.settings.value("geometry")
            if geometry:
                self.restoreGeometry(geometry)
        except BaseException as exc:
            print(f"Qt GUI: Could not restore geometry: {str(exc)}", file=sys.stderr)
        self.flowgraph_started = threading.Event()

        ##################################################
        # Variables
        ##################################################
        self.thresh_fixed = thresh_fixed = 0.35
        self.smooth_len = smooth_len = 8
        self.sig_type = sig_type = 3
        self.samp_rate = samp_rate = 1000000
        self.pulse_width_ms = pulse_width_ms = 0.25
        self.phase_deg = phase_deg = 0
        self.noise_amp = noise_amp = 0.05
        self.env_mode = env_mode = 0
        self.det_mode = det_mode = 3
        self.decay = decay = 0.985
        self.cfar_mult = cfar_mult = 3.0
        self.center_freq = center_freq = 100000
        self.bw_hz = bw_hz = 200000
        self.amp = amp = 0.8

        ##################################################
        # Blocks
        ##################################################

        self._thresh_fixed_range = qtgui.Range(0.05, 1.5, 0.02, 0.35, 200)
        self._thresh_fixed_win = qtgui.RangeWidget(self._thresh_fixed_range, self.set_thresh_fixed, "Fixed / Hysteresis High Thresh", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._thresh_fixed_win, 3, 0, 1, 2)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._smooth_len_range = qtgui.Range(1, 64, 1, 8, 200)
        self._smooth_len_win = qtgui.RangeWidget(self._smooth_len_range, self.set_smooth_len, "Envelope Smoothing (samples)", "counter_slider", int, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._smooth_len_win, 4, 0, 1, 2)
        for r in range(4, 5):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._sig_type_options = [0, 1, 2, 3, 4, 5]
        # Create the labels list
        self._sig_type_labels = ['0: Single Tone (CW)', '1: Narrowband Pulse', '2: Wideband Pulse', '3: LFM Chirp', '4: NLFM Chirp', '5: Barker-13']
        # Create the combo box
        self._sig_type_tool_bar = Qt.QToolBar(self)
        self._sig_type_tool_bar.addWidget(Qt.QLabel("Signal Type" + ": "))
        self._sig_type_combo_box = Qt.QComboBox()
        self._sig_type_tool_bar.addWidget(self._sig_type_combo_box)
        for _label in self._sig_type_labels: self._sig_type_combo_box.addItem(_label)
        self._sig_type_callback = lambda i: Qt.QMetaObject.invokeMethod(self._sig_type_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._sig_type_options.index(i)))
        self._sig_type_callback(self.sig_type)
        self._sig_type_combo_box.currentIndexChanged.connect(
            lambda i: self.set_sig_type(self._sig_type_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._sig_type_tool_bar, 0, 0, 1, 2)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._pulse_width_ms_range = qtgui.Range(0.05, 1.5, 0.05, 0.25, 200)
        self._pulse_width_ms_win = qtgui.RangeWidget(self._pulse_width_ms_range, self.set_pulse_width_ms, "Pulse Width (ms)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._pulse_width_ms_win, 2, 2, 1, 2)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._phase_deg_range = qtgui.Range(-180, 180, 5, 0, 200)
        self._phase_deg_win = qtgui.RangeWidget(self._phase_deg_range, self.set_phase_deg, "Phase (deg)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._phase_deg_win, 2, 0, 1, 2)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._noise_amp_range = qtgui.Range(0.0, 0.5, 0.01, 0.05, 200)
        self._noise_amp_win = qtgui.RangeWidget(self._noise_amp_range, self.set_noise_amp, "Noise Amplitude", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._noise_amp_win, 2, 4, 1, 2)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._env_mode_options = [0, 1, 2, 3]
        # Create the labels list
        self._env_mode_labels = ['0: |x| (Magnitude)', '1: |x|^2 (Power)', '2: Moving Avg(|x|)', '3: Log Power (dB scaled)']
        # Create the combo box
        self._env_mode_tool_bar = Qt.QToolBar(self)
        self._env_mode_tool_bar.addWidget(Qt.QLabel("Envelope Mode" + ": "))
        self._env_mode_combo_box = Qt.QComboBox()
        self._env_mode_tool_bar.addWidget(self._env_mode_combo_box)
        for _label in self._env_mode_labels: self._env_mode_combo_box.addItem(_label)
        self._env_mode_callback = lambda i: Qt.QMetaObject.invokeMethod(self._env_mode_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._env_mode_options.index(i)))
        self._env_mode_callback(self.env_mode)
        self._env_mode_combo_box.currentIndexChanged.connect(
            lambda i: self.set_env_mode(self._env_mode_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._env_mode_tool_bar, 0, 2, 1, 2)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        # Create the options list
        self._det_mode_options = [0, 1, 2, 3]
        # Create the labels list
        self._det_mode_labels = ['0: Fixed Threshold', '1: Adaptive CFAR', '2: Schmitt Hysteresis', '3: Peak-Hold + Decay']
        # Create the combo box
        self._det_mode_tool_bar = Qt.QToolBar(self)
        self._det_mode_tool_bar.addWidget(Qt.QLabel("Peak Detector Logic" + ": "))
        self._det_mode_combo_box = Qt.QComboBox()
        self._det_mode_tool_bar.addWidget(self._det_mode_combo_box)
        for _label in self._det_mode_labels: self._det_mode_combo_box.addItem(_label)
        self._det_mode_callback = lambda i: Qt.QMetaObject.invokeMethod(self._det_mode_combo_box, "setCurrentIndex", Qt.Q_ARG("int", self._det_mode_options.index(i)))
        self._det_mode_callback(self.det_mode)
        self._det_mode_combo_box.currentIndexChanged.connect(
            lambda i: self.set_det_mode(self._det_mode_options[i]))
        # Create the radio buttons
        self.top_grid_layout.addWidget(self._det_mode_tool_bar, 0, 4, 1, 2)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._decay_range = qtgui.Range(0.900, 0.999, 0.002, 0.985, 200)
        self._decay_win = qtgui.RangeWidget(self._decay_range, self.set_decay, "Peak-Hold Decay", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._decay_win, 3, 4, 1, 2)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._cfar_mult_range = qtgui.Range(1.5, 8.0, 0.25, 3.0, 200)
        self._cfar_mult_win = qtgui.RangeWidget(self._cfar_mult_range, self.set_cfar_mult, "CFAR Multiplier (x Noise)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._cfar_mult_win, 3, 2, 1, 2)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._center_freq_range = qtgui.Range(-400000, 400000, 5000, 100000, 200)
        self._center_freq_win = qtgui.RangeWidget(self._center_freq_range, self.set_center_freq, "Center Freq (Hz)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._center_freq_win, 1, 0, 1, 2)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._bw_hz_range = qtgui.Range(10000, 500000, 5000, 200000, 200)
        self._bw_hz_win = qtgui.RangeWidget(self._bw_hz_range, self.set_bw_hz, "Bandwidth (Hz)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._bw_hz_win, 1, 2, 1, 2)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(2, 4):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._amp_range = qtgui.Range(0.05, 1.5, 0.05, 0.8, 200)
        self._amp_win = qtgui.RangeWidget(self._amp_range, self.set_amp, "Amplitude", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._amp_win, 1, 4, 1, 2)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(4, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_time_sink_x_0 = qtgui.time_sink_f(
            1024, #size
            samp_rate, #samp_rate
            "Envelope & Peak Detector Time View", #name
            4, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_0.set_update_time(0.05)
        self.qtgui_time_sink_x_0.set_y_axis(-1.5, 1.6)

        self.qtgui_time_sink_x_0.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_0.enable_tags(True)
        self.qtgui_time_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_AUTO, qtgui.TRIG_SLOPE_POS, 0.2, 0.0002, 1, "")
        self.qtgui_time_sink_x_0.enable_autoscale(False)
        self.qtgui_time_sink_x_0.enable_grid(True)
        self.qtgui_time_sink_x_0.enable_axis_labels(True)
        self.qtgui_time_sink_x_0.enable_control_panel(True)
        self.qtgui_time_sink_x_0.enable_stem_plot(False)


        labels = ['Real(IQ)', 'Envelope', 'Thresh / Peak-Hold', 'Pulse Gate (0/1)', 'Signal 5',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
        widths = [1, 2, 2, 2, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'cyan',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [0.6, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 2, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(4):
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
        self.top_grid_layout.addWidget(self._qtgui_time_sink_x_0_win, 5, 0, 3, 6)
        for r in range(5, 8):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_0 = qtgui.freq_sink_c(
            2048, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            0, #fc
            samp_rate, #bw
            "Signal Spectrum (Check BW & Center Freq)", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_0.set_update_time(0.05)
        self.qtgui_freq_sink_x_0.set_y_axis((-100), 10)
        self.qtgui_freq_sink_x_0.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_0.enable_autoscale(False)
        self.qtgui_freq_sink_x_0.enable_grid(True)
        self.qtgui_freq_sink_x_0.set_fft_average(0.2)
        self.qtgui_freq_sink_x_0.enable_axis_labels(True)
        self.qtgui_freq_sink_x_0.enable_control_panel(False)
        self.qtgui_freq_sink_x_0.set_fft_window_normalized(False)



        labels = ['Radar Signal Spectrum', 'None', 'None', 'None', 'None',
            'None', 'None', 'None', 'None', 'None']
        widths = [2, 1, 1, 1, 1,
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
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_0_win, 8, 0, 3, 6)
        for r in range(8, 11):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 6):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.epy_block_sig = epy_block_sig.blk(samp_rate=samp_rate, sig_type=sig_type, center_freq=center_freq, bw_hz=bw_hz, amp=amp, phase_deg=phase_deg, pulse_width_ms=pulse_width_ms, noise_amp=noise_amp)
        self.epy_block_det = epy_block_det.blk(env_mode=env_mode, det_mode=det_mode, smooth_len=smooth_len, thresh_fixed=thresh_fixed, cfar_mult=cfar_mult, decay=decay)
        self.blocks_throttle_0 = blocks.throttle(gr.sizeof_gr_complex*1, samp_rate,True)
        self.blocks_complex_to_real_0 = blocks.complex_to_real(1)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.blocks_complex_to_real_0, 0), (self.qtgui_time_sink_x_0, 0))
        self.connect((self.blocks_throttle_0, 0), (self.blocks_complex_to_real_0, 0))
        self.connect((self.blocks_throttle_0, 0), (self.epy_block_det, 0))
        self.connect((self.blocks_throttle_0, 0), (self.qtgui_freq_sink_x_0, 0))
        self.connect((self.epy_block_det, 0), (self.qtgui_time_sink_x_0, 1))
        self.connect((self.epy_block_det, 2), (self.qtgui_time_sink_x_0, 3))
        self.connect((self.epy_block_det, 1), (self.qtgui_time_sink_x_0, 2))
        self.connect((self.epy_block_sig, 0), (self.blocks_throttle_0, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("gnuradio/flowgraphs", "radar_envelope_detector_lab")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_thresh_fixed(self):
        return self.thresh_fixed

    def set_thresh_fixed(self, thresh_fixed):
        self.thresh_fixed = thresh_fixed
        self.epy_block_det.thresh_fixed = self.thresh_fixed

    def get_smooth_len(self):
        return self.smooth_len

    def set_smooth_len(self, smooth_len):
        self.smooth_len = smooth_len
        self.epy_block_det.smooth_len = self.smooth_len

    def get_sig_type(self):
        return self.sig_type

    def set_sig_type(self, sig_type):
        self.sig_type = sig_type
        self._sig_type_callback(self.sig_type)
        self.epy_block_sig.sig_type = self.sig_type

    def get_samp_rate(self):
        return self.samp_rate

    def set_samp_rate(self, samp_rate):
        self.samp_rate = samp_rate
        self.blocks_throttle_0.set_sample_rate(self.samp_rate)
        self.epy_block_sig.samp_rate = self.samp_rate
        self.qtgui_freq_sink_x_0.set_frequency_range(0, self.samp_rate)
        self.qtgui_time_sink_x_0.set_samp_rate(self.samp_rate)

    def get_pulse_width_ms(self):
        return self.pulse_width_ms

    def set_pulse_width_ms(self, pulse_width_ms):
        self.pulse_width_ms = pulse_width_ms
        self.epy_block_sig.pulse_width_ms = self.pulse_width_ms

    def get_phase_deg(self):
        return self.phase_deg

    def set_phase_deg(self, phase_deg):
        self.phase_deg = phase_deg
        self.epy_block_sig.phase_deg = self.phase_deg

    def get_noise_amp(self):
        return self.noise_amp

    def set_noise_amp(self, noise_amp):
        self.noise_amp = noise_amp
        self.epy_block_sig.noise_amp = self.noise_amp

    def get_env_mode(self):
        return self.env_mode

    def set_env_mode(self, env_mode):
        self.env_mode = env_mode
        self._env_mode_callback(self.env_mode)
        self.epy_block_det.env_mode = self.env_mode

    def get_det_mode(self):
        return self.det_mode

    def set_det_mode(self, det_mode):
        self.det_mode = det_mode
        self._det_mode_callback(self.det_mode)
        self.epy_block_det.det_mode = self.det_mode

    def get_decay(self):
        return self.decay

    def set_decay(self, decay):
        self.decay = decay
        self.epy_block_det.decay = self.decay

    def get_cfar_mult(self):
        return self.cfar_mult

    def set_cfar_mult(self, cfar_mult):
        self.cfar_mult = cfar_mult
        self.epy_block_det.cfar_mult = self.cfar_mult

    def get_center_freq(self):
        return self.center_freq

    def set_center_freq(self, center_freq):
        self.center_freq = center_freq
        self.epy_block_sig.center_freq = self.center_freq

    def get_bw_hz(self):
        return self.bw_hz

    def set_bw_hz(self, bw_hz):
        self.bw_hz = bw_hz
        self.epy_block_sig.bw_hz = self.bw_hz

    def get_amp(self):
        return self.amp

    def set_amp(self, amp):
        self.amp = amp
        self.epy_block_sig.amp = self.amp




def main(top_block_cls=radar_envelope_detector_lab, options=None):

    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls()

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
