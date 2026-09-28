#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: Phase 0 TX/RX capture - 1:16 PFB channelizer validation
# Author: avgarde
# Description: Transmits four tones placed in channels 3, 6, 10, 13 of a 16-channel split (spacing samp_rate/16, each tone offset a quarter channel off centre) and captures the received IQ to file. Channels 0 and 8 are deliberately unused; the empty channels are the isolation reference.
# GNU Radio version: 3.8.5.0

from distutils.version import StrictVersion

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
from gnuradio import gr
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation
from gnuradio import uhd
import time

from gnuradio import qtgui

class phase0_txrx_capture(gr.top_block, Qt.QWidget):

    def __init__(self):
        gr.top_block.__init__(self, "Phase 0 TX/RX capture - 1:16 PFB channelizer validation")
        Qt.QWidget.__init__(self)
        self.setWindowTitle("Phase 0 TX/RX capture - 1:16 PFB channelizer validation")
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

        self.settings = Qt.QSettings("GNU Radio", "phase0_txrx_capture")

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
        self.samp_rate = samp_rate = 2e+06
        self.nchan = nchan = 16
        self.spacing = spacing = samp_rate/nchan
        self.offset = offset = 0.25*spacing
        self.tone_ampl = tone_ampl = 0.1
        self.skip_samps = skip_samps = 200000
        self.nsamps = nsamps = 262144
        self.f_ch6 = f_ch6 = 6*spacing + offset
        self.f_ch3 = f_ch3 = 3*spacing + offset
        self.f_ch13 = f_ch13 = -3*spacing + offset
        self.f_ch10 = f_ch10 = -6*spacing + offset
        self.center_freq = center_freq = 4.46e+08

        ##################################################
        # Blocks
        ##################################################
        self.uhd_usrp_source_0 = uhd.usrp_source(
            ",".join(("addr=192.168.10.2", '')),
            uhd.stream_args(
                cpu_format="fc32",
                args='',
                channels=[0],
            ),
        )
        self.uhd_usrp_source_0.set_subdev_spec("B:0", 0)
        self.uhd_usrp_source_0.set_center_freq(center_freq, 0)
        self.uhd_usrp_source_0.set_gain(20, 0)
        self.uhd_usrp_source_0.set_antenna("RX2", 0)
        self.uhd_usrp_source_0.set_samp_rate(samp_rate)
        self.uhd_usrp_source_0.set_time_unknown_pps(uhd.time_spec())
        self.uhd_usrp_sink_0 = uhd.usrp_sink(
            ",".join(("addr=192.168.10.2", '')),
            uhd.stream_args(
                cpu_format="fc32",
                args='',
                channels=[0],
            ),
            "",
        )
        self.uhd_usrp_sink_0.set_subdev_spec("A:0", 0)
        self.uhd_usrp_sink_0.set_center_freq(center_freq, 0)
        self.uhd_usrp_sink_0.set_gain(0, 0)
        self.uhd_usrp_sink_0.set_antenna("TX/RX", 0)
        self.uhd_usrp_sink_0.set_samp_rate(samp_rate)
        self.uhd_usrp_sink_0.set_time_unknown_pps(uhd.time_spec())
        self.tx_trim = blocks.multiply_const_cc(1)
        self.tone_ch6 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, f_ch6, tone_ampl*1, 0, 0)
        self.tone_ch3 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, f_ch3, tone_ampl*1, 0, 0)
        self.tone_ch13 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, f_ch13, tone_ampl*1, 0, 0)
        self.tone_ch10 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, f_ch10, tone_ampl*1, 0, 0)
        self.qtgui_freq_sink_rx = qtgui.freq_sink_c(
            1024, #size
            firdes.WIN_BLACKMAN_hARRIS, #wintype
            center_freq, #fc
            samp_rate, #bw
            "Received spectrum - check tones land in ch 3, 6, 10, 13", #name
            1
        )
        self.qtgui_freq_sink_rx.set_update_time(0.10)
        self.qtgui_freq_sink_rx.set_y_axis(-140, 10)
        self.qtgui_freq_sink_rx.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_rx.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_rx.enable_autoscale(True)
        self.qtgui_freq_sink_rx.enable_grid(False)
        self.qtgui_freq_sink_rx.set_fft_average(1.0)
        self.qtgui_freq_sink_rx.enable_axis_labels(True)
        self.qtgui_freq_sink_rx.enable_control_panel(False)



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
                self.qtgui_freq_sink_rx.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_rx.set_line_label(i, labels[i])
            self.qtgui_freq_sink_rx.set_line_width(i, widths[i])
            self.qtgui_freq_sink_rx.set_line_color(i, colors[i])
            self.qtgui_freq_sink_rx.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_rx_win = sip.wrapinstance(self.qtgui_freq_sink_rx.pyqwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_rx_win, 1, 0, 1, 1)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.blocks_skiphead_0 = blocks.skiphead(gr.sizeof_gr_complex*1, skip_samps)
        self.blocks_head_0 = blocks.head(gr.sizeof_gr_complex*1, nsamps)
        self.blocks_file_sink_0 = blocks.file_sink(gr.sizeof_gr_complex*1, '/home/avgarde/MyAV/cap_grc_6.fc32', False)
        self.blocks_file_sink_0.set_unbuffered(False)
        self.blocks_add_xx_0 = blocks.add_vcc(1)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.blocks_add_xx_0, 0), (self.tx_trim, 0))
        self.connect((self.blocks_head_0, 0), (self.blocks_file_sink_0, 0))
        self.connect((self.blocks_skiphead_0, 0), (self.blocks_head_0, 0))
        self.connect((self.tone_ch10, 0), (self.blocks_add_xx_0, 2))
        self.connect((self.tone_ch13, 0), (self.blocks_add_xx_0, 3))
        self.connect((self.tone_ch3, 0), (self.blocks_add_xx_0, 0))
        self.connect((self.tone_ch6, 0), (self.blocks_add_xx_0, 1))
        self.connect((self.tx_trim, 0), (self.uhd_usrp_sink_0, 0))
        self.connect((self.uhd_usrp_source_0, 0), (self.blocks_skiphead_0, 0))
        self.connect((self.uhd_usrp_source_0, 0), (self.qtgui_freq_sink_rx, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "phase0_txrx_capture")
        self.settings.setValue("geometry", self.saveGeometry())
        event.accept()

    def get_samp_rate(self):
        return self.samp_rate

    def set_samp_rate(self, samp_rate):
        self.samp_rate = samp_rate
        self.set_spacing(self.samp_rate/self.nchan)
        self.qtgui_freq_sink_rx.set_frequency_range(self.center_freq, self.samp_rate)
        self.tone_ch10.set_sampling_freq(self.samp_rate)
        self.tone_ch13.set_sampling_freq(self.samp_rate)
        self.tone_ch3.set_sampling_freq(self.samp_rate)
        self.tone_ch6.set_sampling_freq(self.samp_rate)
        self.uhd_usrp_sink_0.set_samp_rate(self.samp_rate)
        self.uhd_usrp_source_0.set_samp_rate(self.samp_rate)

    def get_nchan(self):
        return self.nchan

    def set_nchan(self, nchan):
        self.nchan = nchan
        self.set_spacing(self.samp_rate/self.nchan)

    def get_spacing(self):
        return self.spacing

    def set_spacing(self, spacing):
        self.spacing = spacing
        self.set_f_ch10(-6*self.spacing + self.offset)
        self.set_f_ch13(-3*self.spacing + self.offset)
        self.set_f_ch3(3*self.spacing + self.offset)
        self.set_f_ch6(6*self.spacing + self.offset)
        self.set_offset(0.25*self.spacing)

    def get_offset(self):
        return self.offset

    def set_offset(self, offset):
        self.offset = offset
        self.set_f_ch10(-6*self.spacing + self.offset)
        self.set_f_ch13(-3*self.spacing + self.offset)
        self.set_f_ch3(3*self.spacing + self.offset)
        self.set_f_ch6(6*self.spacing + self.offset)

    def get_tone_ampl(self):
        return self.tone_ampl

    def set_tone_ampl(self, tone_ampl):
        self.tone_ampl = tone_ampl
        self.tone_ch10.set_amplitude(self.tone_ampl*1)
        self.tone_ch13.set_amplitude(self.tone_ampl*1)
        self.tone_ch3.set_amplitude(self.tone_ampl*1)
        self.tone_ch6.set_amplitude(self.tone_ampl*1)

    def get_skip_samps(self):
        return self.skip_samps

    def set_skip_samps(self, skip_samps):
        self.skip_samps = skip_samps

    def get_nsamps(self):
        return self.nsamps

    def set_nsamps(self, nsamps):
        self.nsamps = nsamps
        self.blocks_head_0.set_length(self.nsamps)

    def get_f_ch6(self):
        return self.f_ch6

    def set_f_ch6(self, f_ch6):
        self.f_ch6 = f_ch6
        self.tone_ch6.set_frequency(self.f_ch6)

    def get_f_ch3(self):
        return self.f_ch3

    def set_f_ch3(self, f_ch3):
        self.f_ch3 = f_ch3
        self.tone_ch3.set_frequency(self.f_ch3)

    def get_f_ch13(self):
        return self.f_ch13

    def set_f_ch13(self, f_ch13):
        self.f_ch13 = f_ch13
        self.tone_ch13.set_frequency(self.f_ch13)

    def get_f_ch10(self):
        return self.f_ch10

    def set_f_ch10(self, f_ch10):
        self.f_ch10 = f_ch10
        self.tone_ch10.set_frequency(self.f_ch10)

    def get_center_freq(self):
        return self.center_freq

    def set_center_freq(self, center_freq):
        self.center_freq = center_freq
        self.qtgui_freq_sink_rx.set_frequency_range(self.center_freq, self.samp_rate)
        self.uhd_usrp_sink_0.set_center_freq(self.center_freq, 0)
        self.uhd_usrp_source_0.set_center_freq(self.center_freq, 0)





def main(top_block_cls=phase0_txrx_capture, options=None):

    if StrictVersion("4.5.0") <= StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
        style = gr.prefs().get_string('qtgui', 'style', 'raster')
        Qt.QApplication.setGraphicsSystem(style)
    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls()

    tb.start()

    tb.show()

    def sig_handler(sig=None, frame=None):
        Qt.QApplication.quit()

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)

    timer = Qt.QTimer()
    timer.start(500)
    timer.timeout.connect(lambda: None)

    def quitting():
        tb.stop()
        tb.wait()

    qapp.aboutToQuit.connect(quitting)
    qapp.exec_()

if __name__ == '__main__':
    main()
