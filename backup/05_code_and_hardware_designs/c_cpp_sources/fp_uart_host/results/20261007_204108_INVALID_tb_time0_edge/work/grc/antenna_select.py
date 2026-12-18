#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: Antenna select (start antsw_host first)
# Author: HemP
# Description: Live antenna selection: SN74LV8153 via the X310 front-panel UART (antsw_host)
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
from PyQt5.QtCore import QObject, pyqtSlot
from gnuradio import eng_notation
from gnuradio import blocks
from gnuradio import gr
from gnuradio.filter import firdes
import sys
import signal
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
import antsw  # embedded python module
import time
import threading

from gnuradio import qtgui

class antenna_select(gr.top_block, Qt.QWidget):

    def __init__(self, host_addr='tcp://127.0.0.1:5570'):
        gr.top_block.__init__(self, "Antenna select (start antsw_host first)")
        Qt.QWidget.__init__(self)
        self.setWindowTitle("Antenna select (start antsw_host first)")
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

        self.settings = Qt.QSettings("GNU Radio", "antenna_select")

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
        self.host_addr = host_addr

        ##################################################
        # Variables
        ##################################################
        self.ant = ant = 0
        self.sent = sent = antsw.select(ant)
        self.last_cmd = last_cmd = 'no command sent yet'
        self.host_status = host_status = 'waiting for antsw_host'
        self.lbl_status = lbl_status = host_status
        self.lbl_sent = lbl_sent = sent
        self.lbl_last = lbl_last = last_cmd
        self.client = client = antsw.connect(host_addr)

        ##################################################
        # Blocks
        ##################################################
        self._lbl_status_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_status_formatter = None
        else:
            self._lbl_status_formatter = lambda x: str(x)

        self._lbl_status_tool_bar.addWidget(Qt.QLabel('Host' + ": "))
        self._lbl_status_label = Qt.QLabel(str(self._lbl_status_formatter(self.lbl_status)))
        self._lbl_status_tool_bar.addWidget(self._lbl_status_label)
        self.top_grid_layout.addWidget(self._lbl_status_tool_bar, 1, 0, 1, 2)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_sent_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_sent_formatter = None
        else:
            self._lbl_sent_formatter = lambda x: str(x)

        self._lbl_sent_tool_bar.addWidget(Qt.QLabel('GUI' + ": "))
        self._lbl_sent_label = Qt.QLabel(str(self._lbl_sent_formatter(self.lbl_sent)))
        self._lbl_sent_tool_bar.addWidget(self._lbl_sent_label)
        self.top_grid_layout.addWidget(self._lbl_sent_tool_bar, 3, 0, 1, 2)
        for r in range(3, 4):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._lbl_last_tool_bar = Qt.QToolBar(self)

        if None:
            self._lbl_last_formatter = None
        else:
            self._lbl_last_formatter = lambda x: str(x)

        self._lbl_last_tool_bar.addWidget(Qt.QLabel('Last command' + ": "))
        self._lbl_last_label = Qt.QLabel(str(self._lbl_last_formatter(self.lbl_last)))
        self._lbl_last_tool_bar.addWidget(self._lbl_last_label)
        self.top_grid_layout.addWidget(self._lbl_last_tool_bar, 2, 0, 1, 2)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        def _last_cmd_probe():
            while True:

                val = self.client.last()
                try:
                    self.set_last_cmd(val)
                except AttributeError:
                    pass
                time.sleep(1.0 / (2))
        _last_cmd_thread = threading.Thread(target=_last_cmd_probe)
        _last_cmd_thread.daemon = True
        _last_cmd_thread.start()

        self.keepalive_thr = blocks.throttle(gr.sizeof_char*1, 1000,True)
        self.keepalive_src = blocks.null_source(gr.sizeof_char*1)
        self.keepalive_sink = blocks.null_sink(gr.sizeof_char*1)
        def _host_status_probe():
            while True:

                val = self.client.status()
                try:
                    self.set_host_status(val)
                except AttributeError:
                    pass
                time.sleep(1.0 / (2))
        _host_status_thread = threading.Thread(target=_host_status_probe)
        _host_status_thread.daemon = True
        _host_status_thread.start()

        # Create the options list
        self._ant_options = [0, 1, 2, 3, 4, 5, 6, 7, 8]
        # Create the labels list
        self._ant_labels = ['none', 'ant 1', 'ant 2', 'ant 3', 'ant 4', 'ant 5', 'ant 6', 'ant 7', 'ant 8']
        # Create the combo box
        # Create the radio buttons
        self._ant_group_box = Qt.QGroupBox('Antenna (LV8153 Y0 = ant 1 ... Y7 = ant 8)' + ": ")
        self._ant_box = Qt.QHBoxLayout()
        class variable_chooser_button_group(Qt.QButtonGroup):
            def __init__(self, parent=None):
                Qt.QButtonGroup.__init__(self, parent)
            @pyqtSlot(int)
            def updateButtonChecked(self, button_id):
                self.button(button_id).setChecked(True)
        self._ant_button_group = variable_chooser_button_group()
        self._ant_group_box.setLayout(self._ant_box)
        for i, _label in enumerate(self._ant_labels):
            radio_button = Qt.QRadioButton(_label)
            self._ant_box.addWidget(radio_button)
            self._ant_button_group.addButton(radio_button, i)
        self._ant_callback = lambda i: Qt.QMetaObject.invokeMethod(self._ant_button_group, "updateButtonChecked", Qt.Q_ARG("int", self._ant_options.index(i)))
        self._ant_callback(self.ant)
        self._ant_button_group.buttonClicked[int].connect(
            lambda i: self.set_ant(self._ant_options[i]))
        self.top_grid_layout.addWidget(self._ant_group_box, 0, 0, 1, 2)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.keepalive_src, 0), (self.keepalive_thr, 0))
        self.connect((self.keepalive_thr, 0), (self.keepalive_sink, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("GNU Radio", "antenna_select")
        self.settings.setValue("geometry", self.saveGeometry())
        event.accept()

    def get_host_addr(self):
        return self.host_addr

    def set_host_addr(self, host_addr):
        self.host_addr = host_addr
        self.set_client(antsw.connect(self.host_addr))

    def get_ant(self):
        return self.ant

    def set_ant(self, ant):
        self.ant = ant
        self._ant_callback(self.ant)
        self.set_sent(antsw.select(self.ant))

    def get_sent(self):
        return self.sent

    def set_sent(self, sent):
        self.sent = sent
        self.set_lbl_sent(self._lbl_sent_formatter(self.sent))

    def get_last_cmd(self):
        return self.last_cmd

    def set_last_cmd(self, last_cmd):
        self.last_cmd = last_cmd
        self.set_lbl_last(self._lbl_last_formatter(self.last_cmd))

    def get_host_status(self):
        return self.host_status

    def set_host_status(self, host_status):
        self.host_status = host_status
        self.set_lbl_status(self._lbl_status_formatter(self.host_status))

    def get_lbl_status(self):
        return self.lbl_status

    def set_lbl_status(self, lbl_status):
        self.lbl_status = lbl_status
        Qt.QMetaObject.invokeMethod(self._lbl_status_label, "setText", Qt.Q_ARG("QString", self.lbl_status))

    def get_lbl_sent(self):
        return self.lbl_sent

    def set_lbl_sent(self, lbl_sent):
        self.lbl_sent = lbl_sent
        Qt.QMetaObject.invokeMethod(self._lbl_sent_label, "setText", Qt.Q_ARG("QString", self.lbl_sent))

    def get_lbl_last(self):
        return self.lbl_last

    def set_lbl_last(self, lbl_last):
        self.lbl_last = lbl_last
        Qt.QMetaObject.invokeMethod(self._lbl_last_label, "setText", Qt.Q_ARG("QString", self.lbl_last))

    def get_client(self):
        return self.client

    def set_client(self, client):
        self.client = client




def argument_parser():
    description = 'Live antenna selection: SN74LV8153 via the X310 front-panel UART (antsw_host)'
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "--host-addr", dest="host_addr", type=str, default='tcp://127.0.0.1:5570',
        help="Set antsw_host control address [default=%(default)r]")
    return parser


def main(top_block_cls=antenna_select, options=None):
    if options is None:
        options = argument_parser().parse_args()

    if StrictVersion("4.5.0") <= StrictVersion(Qt.qVersion()) < StrictVersion("5.0.0"):
        style = gr.prefs().get_string('qtgui', 'style', 'raster')
        Qt.QApplication.setGraphicsSystem(style)
    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(host_addr=options.host_addr)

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
