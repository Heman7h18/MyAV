#!/usr/bin/env python3
"""fpga_ui -- v6 FPGA operator UI (manual debug / verification of the USRP-2945 v6 image: 4 x DDC + 4 x pfbquad).

The frequency scheduler (core, mon_scheduler) stays the primary controller; this window is for checking and driving the FPGA
layer by hand. It talks to:
  rx_channelize_v6 (the USRP host)   control REQ tcp://127.0.0.1:5590 (status, start, stop, thr, gain, freq, bw, mode, ant,
                                      pwr, info, regs), status SUB tcp://127.0.0.1:5591 (S / T / G / N / E lines),
                                      IQ SUB tcp://127.0.0.1:<5600 + 4 lane + ch> (the viewer; only while "View" is ticked)
  the core (when running)            feed tcp://127.0.0.1:5310: HOLD = "DISABLE <lane>" (the scheduler leaves that lane alone),
                                      THR / ANT / GAIN go through it so its own state stays right
  config/lanes.conf                  start-time settings: laneL_raw (Bypass), laneL_enabled (En), oversubscribe; applied by
                                      "run_all.sh restart-core" (USRP host + core restart, modules keep running)
Rules (HemP 2026-12-07): DF (shared LO) = every lane through the channelizer, no bypass; nothing here pops up a modal window.
Run: ./run.sh   (system python3: PyQt6 + pyzmq + numpy; X11/xcb so the main UI can embed it)
"""
import json
import math
import os
import re
import subprocess
import sys
import threading
import time

os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
os.environ.setdefault("RESOURCE_NAME", "fpga_ui")          # WM_CLASS instance: the main UI finds the window by it
import numpy as np                                           # noqa: E402
import zmq                                                   # noqa: E402
from PyQt6.QtCore import QEvent, QObject, QThread, QTimer, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtGui import QColor, QFont, QPainter, QPen          # noqa: E402
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket        # noqa: E402
from PyQt6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFrame, QGridLayout, QGroupBox,  # noqa: E402
                             QHBoxLayout, QLabel, QMainWindow, QPlainTextEdit, QProgressBar, QPushButton, QScrollArea,
                             QSizePolicy, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LANES_CONF = os.path.join(ROOT, "config", "lanes.conf")
RUN_ALL = os.path.join(ROOT, "run_all.sh")
HACKRF_TX = os.path.expanduser("~/MyAV/v5/tools/hackrf_tx.py")
UHD_PROBE = os.path.expanduser("~/miniforge3/envs/rfnoc3/bin/uhd_usrp_probe")
CTL, META, IQ_BASE, CORE_PORT = "tcp://127.0.0.1:5590", "tcp://127.0.0.1:5591", 5600, 5310
PORTS = ["A/RX1", "A/RX2", "B/RX1", "B/RX2"]
ROLE = ["drone", "terrestrial / air", "radar", "cellular / IMSI"]
LINK_GBPS = 10.0
OK_C, WARN_C, ERR_C, MUTED_C = "#2e9e4f", "#c98a00", "#d03a2f", "#808890"


def kv(line):
    """key=value fields of a status line -> dict"""
    return dict(m.groups() for m in re.finditer(r"(\w+)=(\S+)", line))


def read_conf():
    c = {}
    try:
        for ln in open(LANES_CONF):
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                c[k.strip()] = v.strip()
    except OSError:
        pass
    return c


def write_conf(values):
    """set keys in lanes.conf, keeping every other line (comments, other keys) as it is"""
    lines = open(LANES_CONF).read().split("\n") if os.path.exists(LANES_CONF) else []
    left = dict(values)
    for i, ln in enumerate(lines):
        s = ln.strip()
        if s and not s.startswith("#") and "=" in s:
            k = s.split("=", 1)[0].strip()
            if k in left:
                lines[i] = "%s=%s" % (k, left.pop(k))
    while lines and lines[-1] == "":
        lines.pop()
    lines += ["%s=%s" % kv_ for kv_ in left.items()]
    tmp = LANES_CONF + ".tmp_fpga_ui"
    with open(tmp, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, LANES_CONF)


# ------------------------------------------------------------------------------------------------ background workers
class HostCtl(QObject):
    """one REQ socket in its own thread; commands are queued, replies come back as signals (a command never blocks the UI)"""
    reply = pyqtSignal(str, str, float)          # command, reply ("ERR timeout ..." when the host does not answer), ms

    def __init__(self):
        super().__init__()
        self.q, self.cv, self.stop = [], threading.Condition(), False
        self.th = threading.Thread(target=self.run, daemon=True)
        self.th.start()

    def send(self, cmd, timeout_ms=4000):
        with self.cv:
            self.q.append((cmd, timeout_ms))
            self.cv.notify()

    def run(self):
        ctx = zmq.Context.instance()
        sock = None
        while not self.stop:
            with self.cv:
                while not self.q and not self.stop:
                    self.cv.wait(0.5)
                if self.stop:
                    break
                cmd, tmo = self.q.pop(0)
            if sock is None:
                sock = ctx.socket(zmq.REQ)
                sock.setsockopt(zmq.LINGER, 0)
                sock.connect(CTL)
            t = time.time()
            try:
                sock.send_string(cmd)
                if sock.poll(tmo):
                    r = sock.recv_string()
                else:
                    r = "ERR timeout: the USRP host (rx_channelize_v6) did not answer in %.1f s" % (tmo / 1e3)
                    sock.close(); sock = None            # a REQ socket that lost its reply is unusable: a new one
            except zmq.ZMQError as e:
                r = "ERR %s" % e
                sock.close(); sock = None
            self.reply.emit(cmd, r, (time.time() - t) * 1e3)


class MetaSub(QObject):
    line = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.stop = False
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        s = zmq.Context.instance().socket(zmq.SUB)
        s.setsockopt(zmq.LINGER, 0)
        s.setsockopt(zmq.RCVTIMEO, 300)
        s.setsockopt_string(zmq.SUBSCRIBE, "")
        s.connect(META)
        while not self.stop:
            try:
                self.line.emit(s.recv().decode(errors="replace"))
            except zmq.Again:
                continue


class Viewer(QObject):
    """latest IQ message of one (lane, channel) port -> spectrum + I/Q at ~8 Hz; subscribes only while active"""
    frame = pyqtSignal(object, object, float, int)   # spectrum dB (fftshifted), iq sample (complex64), power dBFS, samples/s seen

    def __init__(self):
        super().__init__()
        self.port, self.active, self.stop = None, False, False
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        ctx = zmq.Context.instance()
        sock, cur = None, None
        n_fft, win = 2048, np.hanning(2048).astype(np.float32)
        while not self.stop:
            want = self.port if self.active else None
            if want != cur:
                if sock is not None:
                    sock.close(); sock = None
                cur = want
                if want is not None:
                    sock = ctx.socket(zmq.SUB)
                    sock.setsockopt(zmq.LINGER, 0)
                    sock.setsockopt(zmq.CONFLATE, 1)          # keep only the newest message: the viewer never slows the host
                    sock.setsockopt(zmq.RCVTIMEO, 200)
                    sock.setsockopt_string(zmq.SUBSCRIBE, "")
                    sock.connect("tcp://127.0.0.1:%d" % want)
            if sock is None:
                time.sleep(0.1); continue
            try:
                m = sock.recv()
            except zmq.Again:
                self.frame.emit(None, None, float("nan"), 0)
                continue
            x = np.frombuffer(m, np.complex64)
            if x.size < 64:
                continue
            pw = float(np.mean(np.abs(x) ** 2))
            seg = x[:n_fft] if x.size >= n_fft else np.pad(x, (0, n_fft - x.size))
            sp = np.fft.fftshift(np.abs(np.fft.fft(seg * win)) ** 2) / (np.sum(win) ** 2)
            self.frame.emit(10 * np.log10(sp + 1e-20), x[:512].copy(), 10 * math.log10(pw + 1e-20), int(x.size))
            time.sleep(0.12)


# ------------------------------------------------------------------------------------------------ small widgets
class Plot(QWidget):
    """spectrum (dB vs frequency) or I/Q (two traces vs sample) without any plotting library"""

    def __init__(self, kind):
        super().__init__()
        self.kind, self.data, self.note, self.thr = kind, None, "View off", None
        self.setMinimumHeight(220)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set(self, data, note, thr=None):
        self.data, self.note, self.thr = data, note, thr
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#0f141a"))
        p.setPen(QPen(QColor("#2a333d"), 1))
        for i in range(1, 5):
            p.drawLine(0, int(h * i / 5), w, int(h * i / 5))
        p.setFont(QFont("monospace", 9))
        if self.data is None:
            p.setPen(QColor(MUTED_C))
            p.drawText(12, h // 2, self.note)
            return
        if self.kind == "fft":
            d = self.data
            lo, hi = -120.0, 0.0
            step = max(1, d.size // max(1, w))
            ys = d[: d.size // step * step].reshape(-1, step).max(axis=1)
            p.setPen(QPen(QColor("#4aa3ff"), 1.4))
            prev = None
            for i, v in enumerate(ys):
                x = int(i * w / len(ys))
                y = int(h * (hi - min(hi, max(lo, v))) / (hi - lo))
                if prev:
                    p.drawLine(prev[0], prev[1], x, y)
                prev = (x, y)
            p.setPen(QColor("#c8d0d8"))
            p.drawText(8, 14, self.note + "   (scale 0 .. -120 dB)")
        else:
            x = self.data
            pk = float(np.max(np.abs(np.concatenate([x.real, x.imag])))) if x.size else 0.0
            # y scale: the next power of 2 above the peak (a weak signal is not a flat line), never more than full scale 1.0
            fs = min(1.0, 2.0 ** math.ceil(math.log2(max(pk, 2.0 ** -15) * 1.05)))
            for comp, col in ((x.real, "#4aa3ff"), (x.imag, "#3fbf6f")):
                p.setPen(QPen(QColor(col), 1.2))
                prev = None
                for i, v in enumerate(comp):
                    xx = int(i * w / len(comp))
                    yy = int(h / 2 - max(-1.0, min(1.0, float(v) / fs)) * h * 0.45)
                    if prev:
                        p.drawLine(prev[0], prev[1], xx, yy)
                    prev = (xx, yy)
            p.setPen(QColor(ERR_C if pk >= 0.99 else "#c8d0d8"))
            p.drawText(8, 14, "I (blue) / Q (green)  scale +-%.3g  peak %.3f of full scale 1.0 (%.1f dBFS)%s"
                       % (fs, pk, 20 * math.log10(max(pk, 1e-9)), "  CLIPPING" if pk >= 0.99 else ""))


def pill(text, color):
    return "<span style='color:%s;font-weight:600'>%s</span>" % (color, text)


# ------------------------------------------------------------------------------------------------ the window
class FpgaWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("v6 FPGA operator (debug / verification)")
        self.host = HostCtl()
        self.host.reply.connect(self.on_reply)
        self.meta = MetaSub()
        self.meta.line.connect(self.on_meta)
        self.viewer = Viewer()
        self.viewer.frame.connect(self.on_frame)
        self.core = QTcpSocket(self)
        self.core.readyRead.connect(self.on_core)
        self.core_buf, self.core_status, self.core_t = b"", {}, 0.0
        self.S = [dict() for _ in range(4)]          # newest S line per lane
        self.S_t = [0.0] * 4
        self.T = [""] * 4                            # newest T / G proof line per lane
        self.G = ""
        self.info, self.info_t = {}, 0.0
        self.quiet, self.quiet_err = [], ""          # background polls in flight (not logged), last failed poll reply
        self.conf = read_conf()
        self.chan_rate = {l: float(self.conf["lane%d_rate" % l]) for l in range(4)
                          if self.conf.get("lane%d_raw" % l, "0") != "1" and self.conf.get("lane%d_rate" % l, "").replace(".", "").isdigit()}
        self.pending = {}                            # start-time settings changed here, not yet applied
        self.confirm_apply = False
        self.restart_proc = None
        self.burst_proc = None
        self.mode_want = None
        self.build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(1000)
        QTimer.singleShot(200, self.tick)
        self.poll("info")
        self.refresh_proof()

    # ---------------------------------------------------------------- layout
    def build(self):
        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(8, 8, 8, 8)
        outer.setSpacing(8)

        # top bar
        top = QGroupBox()
        tl = QVBoxLayout(top)
        r1 = QHBoxLayout()
        self.badge = QLabel("FPGA ? (host not answering)")
        self.badge.setTextFormat(Qt.TextFormat.RichText)
        self.badge.setStyleSheet("font-family:monospace;padding:3px 8px;border:1px solid #556;border-radius:4px")
        self.btn_probe = QPushButton("Probe image")
        self.btn_probe.setToolTip("Host running: asks it (info). Host stopped: runs uhd_usrp_probe on the USRP (rfnoc3, ~15 s)")
        self.btn_probe.clicked.connect(self.probe)
        self.run_badge = QLabel("?")
        self.run_badge.setTextFormat(Qt.TextFormat.RichText)
        self.run_badge.setStyleSheet("font-family:monospace;padding:3px 8px;border:1px solid #556;border-radius:4px")
        self.btn_mon = QPushButton("MON")
        self.btn_df = QPushButton("DF (shared LO)")
        for b in (self.btn_mon, self.btn_df):
            b.setCheckable(True)
        self.btn_mon.clicked.connect(lambda: self.set_mode("mon"))
        self.btn_df.clicked.connect(lambda: self.set_mode("df"))
        self.btn_start = QPushButton("Start")
        self.btn_restart = QPushButton("Coherent restart")
        self.btn_stop = QPushButton("Stop")
        self.btn_start.setToolTip("host 'start': halt, then a timed coherent start of every lane group with its start proof")
        self.btn_restart.setToolTip("the same 'start' while running: every group restarts at one radio time T (proof lines in tab 3)")
        self.btn_stop.setToolTip("host 'stop': every lane halts and drains (refused while the frequency scheduler runs)")
        self.btn_start.clicked.connect(lambda: self.cmd("start", 8000))
        self.btn_restart.clicked.connect(lambda: self.cmd("start", 8000))
        self.btn_stop.clicked.connect(self.stop_host)
        for wdg in (self.badge, self.btn_probe, self.run_badge):
            r1.addWidget(wdg)
        r1.addStretch(1)
        for wdg in (self.btn_mon, self.btn_df, self.btn_start, self.btn_restart, self.btn_stop):
            r1.addWidget(wdg)
        tl.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(QLabel("Thr (SR_THRESH_T):"))
        self.thr = QSlider(Qt.Orientation.Horizontal)
        self.thr.setRange(0, 48)                     # 0.5 dB steps
        try:
            self.thr.setValue(int(round(max(0.0, min(24.0, float(self.conf.get("thr_db", "9")))) * 2)))
        except ValueError:
            self.thr.setValue(18)
        self.thr.setFixedWidth(150)
        self.thr_lbl = QLabel("%.1f dB" % (self.thr.value() / 2))
        self.thr_lbl.setMinimumWidth(56)
        self.thr_timer = QTimer(self)                # a click on the groove / arrow keys: sent 0.4 s after the last step
        self.thr_timer.setSingleShot(True)
        self.thr_timer.setInterval(400)
        self.thr_timer.timeout.connect(self.send_thr)
        self.thr.valueChanged.connect(self.thr_moved)
        self.thr.sliderReleased.connect(self.send_thr)
        self.thr.setToolTip("activity detector threshold of every lane (dB over the floor); sent when you release the slider "
                            "(or 0.4 s after a click on the groove / an arrow key)")
        r2.addWidget(self.thr)
        r2.addWidget(self.thr_lbl)
        r2.addSpacing(12)
        r2.addWidget(QLabel("All-lane gain:"))
        self.gain_all = QDoubleSpinBox()
        self.gain_all.setRange(0, 93)
        self.gain_all.setDecimals(1)
        self.gain_all.setValue(25)
        self.gain_all.setKeyboardTracking(False)
        b = QPushButton("Set")
        b.clicked.connect(self.send_gain_all)
        r2.addWidget(self.gain_all)
        r2.addWidget(b)
        r2.addSpacing(12)
        r2.addWidget(QLabel("Ant (switch byte):"))
        self.ant = []
        for i in range(1, 8):
            c = QCheckBox(str(i))
            c.toggled.connect(self.ant_changed)
            self.ant.append(c)
            r2.addWidget(c)
        ba, bn = QPushButton("All"), QPushButton("None")
        ba.clicked.connect(lambda: self.ant_all(True))
        bn.clicked.connect(lambda: self.ant_all(False))
        r2.addWidget(ba)
        r2.addWidget(bn)
        self.ant_timer = QTimer(self)
        self.ant_timer.setSingleShot(True)
        self.ant_timer.timeout.connect(self.send_ant)
        r2.addSpacing(12)
        self.oversub = QCheckBox("--oversubscribe")
        self.oversub.setToolTip("Raises the host's admission cap per 10 GbE link from 90 % (9.0 Gb/s) to 100 % (10.0 Gb/s);\n"
                                "the FPGA activity gate (threshold) must then keep the real traffic below 10 Gb/s.\n"
                                "Start-time setting: lanes.conf 'oversubscribe', applied by Apply start settings (host restart).")
        self.oversub.setChecked(self.conf.get("oversubscribe", "0") == "1")
        self.oversub.toggled.connect(lambda v: self.set_pending("oversubscribe", "1" if v else "0"))
        r2.addWidget(self.oversub)
        r2.addStretch(1)
        tl.addLayout(r2)

        r3 = QHBoxLayout()
        self.link_bar, self.link_lbl = [], []
        for i, name in enumerate(["Link A (enp101s0, .40.2: lanes 0, 1)", "Link B (enp180s0, .30.2: lanes 2, 3)"]):
            box = QVBoxLayout()
            lbl = QLabel(name + ": -")
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            box.addWidget(lbl)
            box.addWidget(bar)
            r3.addLayout(box, 1)
            self.link_bar.append(bar)
            self.link_lbl.append(lbl)
        tl.addLayout(r3)
        outer.addWidget(top)

        # scheduler banner + DF bar + pending start settings
        self.banner = QLabel()
        self.banner.setWordWrap(True)
        self.banner.setTextFormat(Qt.TextFormat.RichText)
        outer.addWidget(self.banner)
        self.dfbar = QGroupBox("DF coherent group: shared LO, every lane through the channelizer (no bypass in DF)")
        dl = QHBoxLayout(self.dfbar)
        dl.addWidget(QLabel("Shared LO (MHz):"))
        self.df_lo = QDoubleSpinBox()
        self.df_lo.setRange(10, 6000)
        self.df_lo.setDecimals(4)
        self.df_lo.setValue(2412.0)
        self.df_lo.setKeyboardTracking(False)
        dl.addWidget(self.df_lo)
        dl.addWidget(QLabel("Shared lane BW (MS/s):"))
        self.df_bw = QDoubleSpinBox()
        self.df_bw.setRange(0.1, 100)
        self.df_bw.setDecimals(3)
        self.df_bw.setValue(20.0)                  # HemP 2026-12-15: DF lane BW 20 MHz = 5 MHz per channel
        self.df_bw.setKeyboardTracking(False)
        dl.addWidget(self.df_bw)
        b = QPushButton("Apply DF tune")
        b.clicked.connect(self.apply_df)
        dl.addWidget(b)
        dl.addStretch(1)
        self.dfbar.setVisible(False)
        self.df_manual = False                       # 2026-12-15: the bar was opened by hand (DF button, core down)
        outer.addWidget(self.dfbar)
        self.pend_bar = QFrame()
        pl = QHBoxLayout(self.pend_bar)
        pl.setContentsMargins(6, 2, 6, 2)
        self.pend_lbl = QLabel()
        self.pend_lbl.setWordWrap(True)
        self.btn_apply = QPushButton("Apply start settings (restart USRP host + core)")
        self.btn_apply.clicked.connect(self.apply_start)
        self.btn_discard = QPushButton("Discard")
        self.btn_discard.clicked.connect(self.discard_pending)
        pl.addWidget(self.pend_lbl, 1)
        pl.addWidget(self.btn_apply)
        pl.addWidget(self.btn_discard)
        outer.addWidget(self.pend_bar)
        self.refresh_pending()

        # lane table (persistent widgets: updates touch labels only, never a field you are typing in)
        lanes = QGroupBox("v6 FPGA lanes 0..3 - Channelizer = Radio -> DDC -> resampler -> 1:4 PFB (lane BW = 4 x channel rate); "
                          "Bypass (v6.1, live) = Radio -> DDC -> resampler -> host, the whole lane band (rate = lane BW); DF always channelizer")
        g = QGridLayout(lanes)
        g.setHorizontalSpacing(10)
        heads = ["Lane / port", "En", "Hold", "FPGA path", "LO (MHz)", "Lane BW (MS/s)", "Gain (dB)", "DDC N / r", "Wire / pkts",
                 "Health"]
        for i, h in enumerate(heads):
            lb = QLabel("<b>%s</b>" % h)
            g.addWidget(lb, 0, i)
        self.L = []
        for l in range(4):
            w = {}
            w["name"] = QLabel("<b>Lane %d</b> (%s)<br><span style='color:%s'>%s, link %s</span>" % (l, PORTS[l], MUTED_C, ROLE[l], "AB"[0 if l < 2 else 1]))
            w["en"] = QCheckBox()
            w["en"].setChecked(self.conf.get("lane%d_enabled" % l, "1") == "1")
            w["en"].setToolTip("lanes.conf lane%d_enabled: an off lane is not scanned or read by the core (start-time setting)" % l)
            w["en"].toggled.connect(lambda v, l=l: self.set_pending("lane%d_enabled" % l, "1" if v else "0"))
            w["hold"] = QCheckBox()
            w["hold"].setToolTip("Take this lane from the frequency scheduler (core DISABLE / ENABLE) so manual LO / BW / gain stay")
            w["hold"].clicked.connect(lambda v, l=l: self.hold(l, v))
            pr = QHBoxLayout()
            w["chan"] = QPushButton("Channelizer")
            w["byp"] = QPushButton("Bypass (raw)")
            for b in (w["chan"], w["byp"]):
                b.setCheckable(True)
            w["chan"].clicked.connect(lambda _, l=l: self.set_path(l, False))
            w["byp"].clicked.connect(lambda _, l=l: self.set_path(l, True))
            pr.addWidget(w["chan"])
            pr.addWidget(w["byp"])
            pw = QWidget()
            pw.setLayout(pr)
            pr.setContentsMargins(0, 0, 0, 0)
            w["lo"] = QDoubleSpinBox()
            w["lo"].setRange(10, 6000)
            w["lo"].setDecimals(4)
            w["lo"].setKeyboardTracking(False)
            w["lo_set"] = QPushButton("Set")
            w["lo_set"].clicked.connect(lambda _, l=l: self.send_lo(l))
            w["bw"] = QDoubleSpinBox()
            w["bw"].setRange(0.1, 100)
            w["bw"].setDecimals(3)
            w["bw"].setKeyboardTracking(False)
            w["bw_set"] = QPushButton("Set")
            w["bw_set"].clicked.connect(lambda _, l=l: self.send_bw(l))
            w["gain"] = QDoubleSpinBox()
            w["gain"].setRange(0, 93)
            w["gain"].setDecimals(1)
            w["gain"].setKeyboardTracking(False)
            w["gain_set"] = QPushButton("Set")
            w["gain_set"].clicked.connect(lambda _, l=l: self.send_gain(l))
            for k in ("lo", "bw", "gain"):
                w[k].valueChanged.connect(lambda _v, w=w: w.__setitem__("edit_t", time.time()))
                w[k].lineEdit().returnPressed.connect(lambda k=k, l=l: {"lo": self.send_lo, "bw": self.send_bw, "gain": self.send_gain}[k](l))
            for k, wd in (("lo", 112), ("bw", 92), ("gain", 70)):
                w[k].setFixedWidth(wd)
                w[k + "_set"].setFixedWidth(44)
            w["ddc"], w["wire"], w["health"] = QLabel("-"), QLabel("-"), QLabel("-")
            for k in ("ddc", "wire", "health"):
                w[k].setTextFormat(Qt.TextFormat.RichText)
                w[k].setStyleSheet("font-family:monospace")
            row = l + 1
            g.addWidget(w["name"], row, 0)
            g.addWidget(w["en"], row, 1)
            g.addWidget(w["hold"], row, 2)
            g.addWidget(pw, row, 3)
            for col, k in ((4, "lo"), (5, "bw"), (6, "gain")):
                cell = QHBoxLayout()
                cell.addWidget(w[k])
                cell.addWidget(w[k + "_set"])
                cw = QWidget()
                cw.setLayout(cell)
                cell.setContentsMargins(0, 0, 0, 0)
                g.addWidget(cw, row, col)
            g.addWidget(w["ddc"], row, 7)
            g.addWidget(w["wire"], row, 8)
            g.addWidget(w["health"], row, 9)
            w["seeded"] = False
            self.L.append(w)
        g.setColumnStretch(9, 1)
        outer.addWidget(lanes)

        # tabs
        self.tabs = QTabWidget()
        # 1. activity
        act = QWidget()
        al = QVBoxLayout(act)
        hdr = QHBoxLayout()
        hl = QLabel("FPGA activity-gate open % per channel (ch0 = LO, ch1 = LO + BW/4, ch2 = LO +- BW/2, ch3 = LO - BW/4). "
                    "A bypassed lane streams its whole band (100 %).")
        hl.setWordWrap(True)
        hdr.addWidget(hl, 1)
        hdr.addWidget(QLabel("Test burst on lane:"))
        self.burst_lane = QComboBox()
        self.burst_lane.addItems(["Lane %d" % l for l in range(4)])
        hdr.addWidget(self.burst_lane)
        self.btn_burst = QPushButton("HackRF test burst (5 s, ch1)")
        self.btn_burst.setToolTip("Runs v5/tools/hackrf_tx.py at the lane's ch1 centre (LO + BW/4), 0.5 s on / 0.5 s off for 5 s,\n"
                                  "VGA 0, amp off (the HackRF is cabled through the splitter). Watch ch1 open in this tab.")
        self.btn_burst.clicked.connect(self.test_burst)
        hdr.addWidget(self.btn_burst)
        al.addLayout(hdr)
        grid = QGridLayout()
        self.act = []
        for l in range(4):
            box = QGroupBox("Lane %d (%s)" % (l, PORTS[l]))
            bl = QVBoxLayout(box)
            head = QLabel("-")
            head.setTextFormat(Qt.TextFormat.RichText)
            bl.addWidget(head)
            bars = []
            for c in range(4):
                rl = QHBoxLayout()
                lab = QLabel("ch%d" % c)
                lab.setFixedWidth(36)
                bar = QProgressBar()
                bar.setRange(0, 100)
                bar.setFormat("%v %")
                rl.addWidget(lab)
                rl.addWidget(bar)
                bl.addLayout(rl)
                bars.append((lab, bar))
            grid.addWidget(box, 0, l)
            self.act.append((head, bars))
        al.addLayout(grid)
        al.addStretch(1)
        self.tabs.addTab(act, "1. FPGA activity (4 x 4 gate)")
        # 2. viewer
        vw = QWidget()
        vl = QVBoxLayout(vw)
        vr = QHBoxLayout()
        vr.addWidget(QLabel("Lane:"))
        self.v_lane = QComboBox()
        self.v_lane.addItems(["Lane %d (%s)" % (l, PORTS[l]) for l in range(4)])
        self.v_lane.setCurrentIndex(3)
        vr.addWidget(self.v_lane)
        vr.addWidget(QLabel("Channel:"))
        self.v_ch = QComboBox()
        self.v_ch.addItems(["ch0 (LO)", "ch1 (+BW/4)", "ch2 (+-BW/2)", "ch3 (-BW/4)"])
        vr.addWidget(self.v_ch)
        self.v_on = QCheckBox("View stream (one channel)")
        self.v_on.setToolTip("Subscribes to that channel's IQ port only while ticked (the host converts subscribed channels only)")
        vr.addWidget(self.v_on)
        self.v_stats = QLabel("View off (no subscription, no load on the host)")
        self.v_stats.setStyleSheet("font-family:monospace")
        vr.addWidget(self.v_stats, 1)
        vl.addLayout(vr)
        pr2 = QHBoxLayout()
        self.p_fft, self.p_iq = Plot("fft"), Plot("iq")
        pr2.addWidget(self.p_fft, 1)
        pr2.addWidget(self.p_iq, 1)
        vl.addLayout(pr2, 1)
        for wdg in (self.v_lane, self.v_ch):
            wdg.currentIndexChanged.connect(self.view_changed)
        self.v_on.toggled.connect(self.view_changed)
        self.tabs.addTab(vw, "2. Live FFT and I/Q viewer")
        # 3. proof + registers
        rg = QWidget()
        rl3 = QHBoxLayout(rg)
        left = QVBoxLayout()
        rr = QHBoxLayout()
        rr.addWidget(QLabel("Registers of lane:"))
        self.r_lane = QComboBox()
        self.r_lane.addItems(["Lane %d" % l for l in range(4)])
        rr.addWidget(self.r_lane)
        b = QPushButton("Read now")
        b.clicked.connect(lambda: self.cmd("regs %d" % self.r_lane.currentIndex(), 3000))
        rr.addWidget(b)
        self.r_auto = QCheckBox("every 2 s")
        rr.addWidget(self.r_auto)
        rr.addStretch(1)
        left.addLayout(rr)
        self.proof = QPlainTextEdit()
        self.proof.setReadOnly(True)
        self.proof.setStyleSheet("font-family:monospace")
        left.addWidget(QLabel("<b>Last coherent start proof (T / G lines) and register readback</b>"))
        left.addWidget(self.proof, 1)
        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Command and status log (5590 / 5591)</b>"))
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(800)
        self.log.setStyleSheet("font-family:monospace")
        right.addWidget(self.log, 1)
        rl3.addLayout(left, 1)
        rl3.addLayout(right, 1)
        self.tabs.addTab(rg, "3. Coherent proof and SR / RB registers")
        self.regs_txt = ""
        outer.addWidget(self.tabs, 1)

        self.status = QLabel("ready: replies and refusals appear here (full history: tab 3, command log)")
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-family:monospace;padding:3px")
        outer.addWidget(self.status)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(root)
        self.setCentralWidget(sa)
        self.resize(1680, 970)

    # ---------------------------------------------------------------- helpers
    def say(self, text, level="ok"):
        col = {"ok": OK_C, "warn": WARN_C, "err": ERR_C}[level]
        self.status.setText("<span style='color:%s'>%s</span>  %s" % (col, time.strftime("%H:%M:%S"), text.replace("<", "&lt;")))
        self.logline(("! " if level != "ok" else "") + text)

    def logline(self, text):
        self.log.appendPlainText("%s %s" % (time.strftime("%H:%M:%S"), text))

    def host_up(self):
        return any(time.time() - t < 3.5 for t in self.S_t)

    def core_up(self):
        return self.core.state() == QAbstractSocket.SocketState.ConnectedState and time.time() - self.core_t < 5

    def lane_raw(self, l):
        s = self.S[l]
        if s:
            return s.get("raw") == "1" or s.get("path") == "raw"      # v6.1: the live path (DF: always chan)
        return self.conf.get("lane%d_raw" % l, "0") == "1"

    def live_path(self, l):
        """v6.1 host (S line has path=): Bypass / Channelizer is the LIVE switch (mode <lane> raw|chan), no restart (2026-12-15)"""
        s = self.S[l]
        return bool(s) and "path" in s and s.get("raw") != "1"

    def held(self, l):
        dis = self.core_status.get("disabled")
        return bool(dis and l < len(dis) and dis[l])

    def mode(self):
        for s in self.S:
            if s.get("mode"):
                return s["mode"]
        return "?"

    def cmd(self, text, tmo=4000):
        if not self.host_up() and text not in ("info",):
            self.say("not sent (%s): the USRP host is not running (no status lines on 5591). Start the stack (run_all.sh start) "
                     "with the USRP on." % text, "err")
            return
        self.logline("-> host: " + text)
        self.host.send(text, tmo)

    def core_cmd(self, text):
        if not self.core_up():
            return False
        self.core.write((text + "\n").encode())
        self.logline("-> core: " + text)
        return True

    # ---------------------------------------------------------------- actions
    def probe(self):
        if self.host_up():
            self.cmd("info", 3000)
            return
        if not os.path.exists(UHD_PROBE):
            self.say("host not running and %s not found" % UHD_PROBE, "err")
            return
        self.say("host not running: running uhd_usrp_probe on 192.168.40.2 (~15 s) ...", "warn")

        def run():
            try:
                out = subprocess.run([UHD_PROBE, "--args", "addr=192.168.40.2"], capture_output=True, text=True, timeout=60).stdout
            except Exception as e:  # noqa: BLE001
                out = "ERR %s" % e
            fv = re.search(r"FPGA Version:\s*(\S+)", out)
            blocks = sorted(set(re.findall(r"\* (?:0/)?(DDC_\d|pfbquad_\d)", out)))
            txt = "probe: FPGA %s, blocks %s" % (fv.group(1) if fv else "?", ",".join(blocks) or "none found")
            QTimer.singleShot(0, lambda: self.say(txt, "ok" if fv and len(blocks) == 8 else "err"))
        threading.Thread(target=run, daemon=True).start()

    def stop_host(self):
        if self.core_up():
            self.say("Stop refused: the frequency scheduler (core) is running and reads these lanes. Stop it with run_all.sh stop "
                     "(or Operations tab) first; Coherent restart works while it runs.", "err")
            return
        self.cmd("stop", 6000)

    def set_mode(self, m):
        self.btn_mon.setChecked(self.mode() == "mon")
        self.btn_df.setChecked(self.mode() == "df")
        if m == self.mode():
            self.df_manual = False
            self.dfbar.setVisible(m == "df")
            return
        if self.core_up():
            self.say("MON / DF switching refused here: the frequency scheduler (core) runs DF itself (DF requests, Operations tab). "
                     "Stop the core for manual DF.", "err")
            return
        if m == "df":
            raw = [l for l in range(4) if (self.lane_raw(l) and not self.live_path(l)) or self.pending.get("lane%d_raw" % l) == "1"]
            if raw:
                self.say("DF refused: DF (shared LO) needs every lane through the channelizer; lane(s) %s are in Bypass. Set them to "
                         "Channelizer and Apply start settings first." % ",".join(map(str, raw)), "err")
                return
            self.df_manual = True
            self.dfbar.setVisible(True)
            self.say("DF: set the shared LO and BW, then Apply DF tune", "warn")
            return
        self.df_manual = False
        self.cmd("mode mon", 6000)

    def apply_df(self):
        if self.core_up():
            self.set_mode("df")
            return
        if any(self.lane_raw(l) and not self.live_path(l) for l in range(4)):
            self.set_mode("df")
            return
        self.cmd("mode df %.0f %.0f" % (self.df_lo.value() * 1e6, self.df_bw.value() * 1e6), 8000)

    def thr_moved(self, v):
        self.thr_lbl.setText("%.1f dB" % (v / 2))
        if not self.thr.isSliderDown():
            self.thr_timer.start()

    def seed_thr(self, db):
        """show the threshold that is really set (the core's thr_db, else lanes.conf) unless the slider is being moved"""
        if self.thr.isSliderDown() or self.thr_timer.isActive() or self.thr.hasFocus():
            return
        v = int(round(max(0.0, min(24.0, db)) * 2))
        if v != self.thr.value():
            self.thr.blockSignals(True)
            self.thr.setValue(v)
            self.thr.blockSignals(False)
            self.thr_lbl.setText("%.1f dB" % (v / 2))

    def send_thr(self):
        self.thr_timer.stop()
        db = self.thr.value() / 2
        if self.core_up() and db < 6:
            self.say("threshold %.1f dB refused: the scheduler accepts 6..24 dB (the FPGA detector clamps below 6). Stop the core to "
                     "set the host directly below 6 dB." % db, "err")
            return
        if not self.core_cmd("THR %.1f" % db):
            self.cmd("thr %.1f" % db)

    def ant_changed(self):
        self.ant_timer.start(300)                    # several boxes in a row = one command

    def ant_all(self, on):
        for c in self.ant:
            c.blockSignals(True)
            c.setChecked(on)
            c.blockSignals(False)
        self.ant_timer.start(10)

    def send_ant(self):
        sel = [str(i + 1) for i, c in enumerate(self.ant) if c.isChecked()]
        arg = "all" if len(sel) == 7 else (",".join(sel) if sel else "none")
        if not self.core_cmd("ANT %s" % arg):
            self.cmd("ant %s" % arg)

    def send_gain_all(self):
        g = self.gain_all.value()
        if self.core_up():
            for l in range(4):
                self.core_cmd("GAIN %d %.1f" % (l, g))
        else:
            self.cmd("gain %.1f" % g)

    def manual_ok(self, l, what):
        if self.core_up() and not self.held(l):
            self.say("%s on lane %d refused: the frequency scheduler retunes this lane at its next look. Tick Hold on lane %d "
                     "first (the scheduler then leaves it alone)." % (what, l, l), "err")
            return False
        if self.mode() == "df" and what != "gain" and not self.lane_raw(l):
            self.say("per-lane %s refused in DF (one shared LO / BW for every lane): use the DF bar, or MON" % what, "err")
            return False
        return True

    def send_lo(self, l):
        if self.manual_ok(l, "LO"):
            self.cmd("freq %.0f %d" % (self.L[l]["lo"].value() * 1e6, l), 6000)

    RAW_MAX = 25e6                                   # host raw-lane rule: DDC rate = 100 MHz / N, N 4..1000

    def snap_raw(self, v):
        n = max(1, min(1000, round(100e6 / max(1.0, v))))
        return 100e6 / n, n

    def send_bw(self, l):
        """the field is the LANE BW. Channelized: the core gets channel 0 = BW / 2 samples per second (lanes.conf rate = BW / 2).
        Raw (bypass): rate = BW = 100 MHz / N. With the scheduler (core) running the rate is a start-time setting: it goes to the
        pending bar (Apply restarts host + core); without it the host takes the new BW live."""
        v = self.L[l]["bw"].value() * 1e6
        raw = self.lane_raw(l) or self.pending.get("lane%d_raw" % l) == "1"
        if self.live_path(l) and self.pending.get("lane%d_raw" % l) is None:
            return self.send_bw_live(l, v, self.lane_raw(l))
        if raw:
            v2, n = self.snap_raw(v)
            if abs(v2 - v) > 1:
                self.say("bypass lane %d: rate snapped to 100 MHz / %d = %.3f MS/s (a raw lane is 100 MHz / N, N >= 1: at most 100 MS/s)%s"
                         % (l, n, v2 / 1e6, " - odd N: CIC only, edge droop" if n % 2 else ""), "warn")
            v = v2
        elif not (0.1e6 <= v <= 80e6):
            self.say("lane %d: BW %.3f MS/s refused: 0.1 .. 80 MS/s (the TwinRX analog band)" % (l, v / 1e6), "err")
            return
        rate = v if raw else v / 2
        if self.core_up():
            self.set_pending("lane%d_rate" % l, "%d" % round(rate))
            self.L[l]["bw"].blockSignals(True)
            self.L[l]["bw"].setValue(v / 1e6)
            self.L[l]["bw"].blockSignals(False)
            self.say("lane %d BW %.3f MS/s (core gets %.3f MS/s) is a start-time setting while the scheduler runs: pending, press "
                     "Apply start settings (restarts host + core)" % (l, v / 1e6, rate / 1e6), "warn")
            return
        if not self.manual_ok(l, "BW"):
            return
        self.cmd("bw %.0f %d" % (v, l), 6000)

    def send_bw_live(self, l, v, raw):
        """v6.1 (2026-12-15, HemP: "BW should change in real time, no restarts"): the lane BW changes live. With the scheduler (core)
        running it goes through the core (BW <lane> <Hz>: one host bw, the core re-announces the rate to the lane's modules); without
        it straight to the host. lanes.conf follows (raw: rate = BW, channelizer: rate = BW / 2) so the next start keeps it."""
        if self.mode() == "df":
            self.say("lane %d BW refused in DF (one shared LO / BW for every lane): it applies in MON" % l, "err")
            return
        if not (0.05e6 <= v <= 80e6):
            self.say("lane %d: BW %.3f MS/s refused: 0.05 .. 80 MS/s (the TwinRX analog band)" % (l, v / 1e6), "err")
            return
        if self.core_up():
            self.core_cmd("BW %d %.0f" % (l, v))
        elif self.manual_ok(l, "BW"):
            self.cmd("bw %.0f %d" % (v, l), 6000)
        else:
            return
        rate = v if raw else v / 2
        try:
            write_conf({"lane%d_rate" % l: "%d" % round(rate)})
            self.conf = read_conf()
        except OSError as e:
            self.say("lanes.conf not written (%s): the BW is live but the next start uses the old one" % e, "err")
        self.pending.pop("lane%d_rate" % l, None)
        self.refresh_pending()
        self.L[l]["edit_t"] = time.time()
        self.say("lane %d BW %.3f MS/s LIVE (%s, one lane restart ~0.1 s, no host / core restart); %s gets %.3f MS/s. Saved in lanes.conf."
                 % (l, v / 1e6, "bypass: whole lane band" if raw else "channelizer: channel 0 = BW / 2",
                    "its module" if self.core_up() else "the host stream", rate / 1e6))

    def send_gain(self, l):
        g = self.L[l]["gain"].value()
        if self.core_up():
            if not self.held(l):
                self.core_cmd("GAIN %d %.1f" % (l, g))
                self.say("gain %.1f dB on lane %d sent through the scheduler (it keeps it as the lane's gain override)" % (g, l))
                return
        self.cmd("gain %.1f %d" % (g, l))

    def hold(self, l, on):
        if not self.core_up():
            self.L[l]["hold"].setChecked(False)
            self.say("Hold needs the frequency scheduler (core) running: without it every lane is manual already", "warn")
            return
        self.core_cmd("%s %d" % ("DISABLE" if on else "ENABLE", l))
        self.say("lane %d %s" % (l, "held: the scheduler leaves it alone; manual LO / BW / gain stay" if on else
                                 "given back to the scheduler (it retunes it at its next look)"))

    CHAN_DEFAULT = {0: 40e6, 1: 400e3, 2: 40e6, 3: 10e6}     # lanes.conf rate when a lane goes back to the channelizer (BW / 2)

    def set_path(self, l, raw):
        if raw and (self.mode() == "df" or self.df_manual):
            self.say("Bypass refused: DF (shared LO) needs every lane through the channelizer. Switch to MON first.", "err")
            self.refresh_path(l)
            return
        if self.live_path(l):                                    # v6.1 (2026-12-15, HemP: fast switching): live, no restart
            self.cmd("mode %d %s" % (l, "raw" if raw else "chan"), 3000)
            cur_raw = self.conf.get("lane%d_raw" % l, "0") == "1"
            cur_rate = float(self.conf.get("lane%d_rate" % l, "0") or 0)
            bw = cur_rate if cur_raw else 2 * cur_rate           # the lane BW stays; lanes.conf keeps the path for the next start
            vals = {"lane%d_raw" % l: "1" if raw else "0"}
            if bw > 0:
                vals["lane%d_rate" % l] = "%d" % round(bw if raw else bw / 2)
            try:
                write_conf(vals)
                self.conf = read_conf()
            except OSError as e:
                self.say("lanes.conf not written (%s): the path is live now but the next start uses the old one" % e, "err")
            self.pending.pop("lane%d_raw" % l, None)
            self.pending.pop("lane%d_rate" % l, None)
            self.say("lane %d -> %s LIVE (v6.1 SR_MODE, switches at the next packet, no restart; lane BW %.3f MS/s, %s); "
                     "DF always uses the channelizer and returns the lane to this path. Saved in lanes.conf."
                     % (l, "Bypass (whole lane band)" if raw else "Channelizer (4 x PFB)", bw / 1e6,
                        "modules get %.3f MS/s" % ((bw if raw else bw / 2) / 1e6)), "ok")
            self.refresh_path(l)
            return
        cur_raw = self.conf.get("lane%d_raw" % l, "0") == "1"
        cur_rate = float(self.conf.get("lane%d_rate" % l, "0") or 0)
        if raw:
            bw = cur_rate if cur_raw else 2 * cur_rate        # keep the lane BW the lane has now ...
            rate, n = self.snap_raw(min(self.RAW_MAX, max(100e3, bw)))     # ... as far as a raw lane can
            self.set_pending("lane%d_raw" % l, "1")
            self.set_pending("lane%d_rate" % l, "%d" % round(rate))
            self.say("lane %d -> Bypass (raw DDC, N %d = %.3f MS/s%s) pending%s. Apply start settings restarts the USRP host + core"
                     % (l, n, rate / 1e6, ", odd N: CIC only" if n % 2 else "",
                        " - a raw lane is at most 25 MS/s, so the %.0f MHz channelized BW is reduced" % (bw / 1e6) if bw > rate + 1 else ""), "warn")
        else:
            rate = self.chan_rate.get(l) or self.CHAN_DEFAULT[l]
            self.set_pending("lane%d_raw" % l, "0")
            self.set_pending("lane%d_rate" % l, "%d" % round(rate))
            self.say("lane %d -> Channelizer (4 x PFB, lane BW %.3f MS/s, core gets %.3f MS/s) pending. Apply start settings restarts the "
                     "USRP host + core" % (l, 2 * rate / 1e6, rate / 1e6), "warn")
        self.refresh_path(l)

    def set_pending(self, key, val):
        cur = self.conf.get(key, {"oversubscribe": "0"}.get(key, "1" if key.endswith("_enabled") else "0"))
        if val == cur:
            self.pending.pop(key, None)
        else:
            self.pending[key] = val
        self.confirm_apply = False
        self.refresh_pending()

    def refresh_pending(self):
        if not self.pending:                         # always shown (a bar that appears pushes the lane table under the mouse)
            self.pend_lbl.setText("Start-time settings (Bypass, En, --oversubscribe): no change pending. They live in config/lanes.conf "
                                  "and apply when the USRP host + core restart.")
            self.btn_apply.setText("Apply start settings (restart USRP host + core)")
            self.btn_apply.setEnabled(False)
            self.btn_discard.setEnabled(False)
            self.pend_bar.setStyleSheet("QFrame{border:1px solid #8a8a8a;border-radius:4px}")
            return
        self.btn_apply.setEnabled(True)
        self.btn_discard.setEnabled(True)
        self.pend_bar.setStyleSheet("QFrame{border:1px solid %s;border-radius:4px}" % WARN_C)
        self.pend_lbl.setText("Start-time settings changed here (config/lanes.conf): " + ", ".join(
            "%s=%s" % kv_ for kv_ in sorted(self.pending.items())) + ". They take effect when the USRP host + core restart "
            "(monitoring pauses ~60 s, the modules keep running).")
        self.btn_apply.setText("Confirm: restart now" if self.confirm_apply else "Apply start settings (restart USRP host + core)")
        self.pend_bar.setVisible(True)

    def discard_pending(self):
        self.pending.clear()
        self.confirm_apply = False
        self.conf = read_conf()
        self.oversub.blockSignals(True)
        self.oversub.setChecked(self.conf.get("oversubscribe", "0") == "1")
        self.oversub.blockSignals(False)
        for l in range(4):
            self.L[l]["en"].blockSignals(True)
            self.L[l]["en"].setChecked(self.conf.get("lane%d_enabled" % l, "1") == "1")
            self.L[l]["en"].blockSignals(False)
            self.refresh_path(l)
        self.refresh_pending()
        self.say("pending start settings discarded")

    def apply_start(self):
        if not self.pending:
            return
        if not self.confirm_apply:                   # two clicks, no modal dialog
            self.confirm_apply = True
            self.refresh_pending()
            self.say("press 'Confirm: restart now' to write lanes.conf and restart the USRP host + core", "warn")
            return
        self.confirm_apply = False
        try:
            old_txt = open(LANES_CONF).read()
            write_conf(self.pending)
        except OSError as e:
            self.say("could not write %s: %s" % (LANES_CONF, e), "err")
            return
        try:                                          # run_all's own check of the new file BEFORE anything is stopped
            ck = subprocess.run(["bash", RUN_ALL, "check-config"], cwd=ROOT, capture_output=True, text=True, timeout=30)
            bad = ck.returncode != 0
            why = (ck.stdout + ck.stderr).strip().splitlines()[-1:] or ["?"]
        except Exception as e:  # noqa: BLE001
            bad, why = True, [str(e)]
        if bad:
            with open(LANES_CONF, "w") as f:
                f.write(old_txt)
            self.conf = read_conf()
            self.say("NOT applied, lanes.conf unchanged: run_all.sh refuses it: %s" % why[0], "err")
            self.refresh_pending()
            return
        self.logline("lanes.conf: " + ", ".join("%s=%s" % kv_ for kv_ in sorted(self.pending.items())))
        self.pending.clear()
        self.conf = read_conf()
        self.refresh_pending()
        if not self.host_up() and not self.core_up():
            self.say("lanes.conf written; nothing running: the settings apply at the next run_all.sh start")
            return
        logf = open(os.path.join(ROOT, "run_logs", "fpga_ui_restart.log"), "w")
        self.restart_proc = subprocess.Popen(["bash", RUN_ALL, "restart-core"], cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT,
                                             start_new_session=True)
        self.say("lanes.conf written; run_all.sh restart-core running (log run_logs/fpga_ui_restart.log) ...", "warn")

    def test_burst(self):
        l = self.burst_lane.currentIndex()
        s = self.S[l]
        if not s:
            self.say("no status for lane %d (host not running)" % l, "err")
            return
        if self.burst_proc and self.burst_proc.poll() is None:
            self.say("a test burst is still running", "warn")
            return
        if not os.path.exists(HACKRF_TX):
            self.say("%s not found" % HACKRF_TX, "err")
            return
        lo, bw = float(s.get("lo", 0)), float(s.get("bw", 0))
        f = lo if self.lane_raw(l) else lo + bw / 4
        self.burst_proc = subprocess.Popen(["/usr/bin/python3", HACKRF_TX, "--freq", "%.0f" % f, "--on", "0.5", "--off", "0.5",
                                            "--secs", "5", "--vga", "0", "--amp", "0"], stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, start_new_session=True)
        self.say("HackRF test burst 5 s at %.4f MHz (lane %d %s)" % (f / 1e6, l, "centre" if self.lane_raw(l) else "ch1"))

    def view_changed(self):
        l, c = self.v_lane.currentIndex(), self.v_ch.currentIndex()
        raw = self.lane_raw(l)
        self.v_ch.setEnabled(not raw)
        if raw:
            c = 0
        self.viewer.port = IQ_BASE + 4 * l + c
        self.viewer.active = self.v_on.isChecked()
        if not self.v_on.isChecked():
            self.v_stats.setText("View off (no subscription, no load on the host)")
            self.p_fft.set(None, "View off")
            self.p_iq.set(None, "View off")

    # ---------------------------------------------------------------- inputs
    def poll(self, text, tmo=2000):
        """background read (info / regs refresh): sent without a log line; its reply is logged only when it fails"""
        self.quiet.append(text)
        self.host.send(text, tmo)

    def on_reply(self, cmd, r, ms):
        ok = r.startswith("OK")
        quiet = cmd in self.quiet
        if quiet:
            self.quiet.remove(cmd)
        if not quiet or (not ok and r != self.quiet_err):
            self.logline("<- host (%.0f ms): %s" % (ms, r))
        if quiet:
            self.quiet_err = "" if ok else r
        if cmd == "info" and ok:
            self.info = kv(r)
            self.info_t = time.time()
            self.refresh_badge()
            return
        if cmd.startswith("regs") and ok:
            self.regs_txt = "regs %s (%s):\n%s" % (cmd.split()[1], time.strftime("%H:%M:%S"), "\n".join(r[3:].split()))
            self.refresh_proof()
            return
        if quiet:
            return
        if cmd.startswith("ant"):
            self.say("antenna switch: " + r, "ok" if ok else "err")
            return
        self.say("%s -> %s (%.0f ms)" % (cmd, r, ms), "ok" if ok else "err")

    def on_meta(self, line):
        if line.startswith("S "):
            f = kv(line)
            try:
                l = int(line.split()[1])
            except (IndexError, ValueError):
                return
            if 0 <= l < 4:
                self.S[l], self.S_t[l] = f, time.time()
            return
        if line.startswith("T "):
            try:
                self.T[int(line.split()[1])] = line
            except (IndexError, ValueError):
                pass
            self.refresh_proof()
        elif line.startswith("G "):
            self.G = line
            m = re.search(r"lanes=([0-9a-f]+)", line)
            if m and "raw=1" in line:
                for l in range(4):
                    if int(m.group(1), 16) >> l & 1:
                        self.T[l] = line
            self.refresh_proof()
            if "proof=FAIL" in line:
                self.say("start proof FAIL: " + line, "err")
        # T / G proof lines go to the proof panel (with the scheduler running they come several times a second); only a
        # failed proof and the other lines (E events, N notes) go to the log
        if line.startswith(("T ", "G ")) and "bad=-" in line or "proof=PASS" in line:
            return
        self.logline("<- status: " + line)

    def on_frame(self, spec, iq, pw, n):
        l, c = self.v_lane.currentIndex(), self.v_ch.currentIndex()
        s = self.S[l]
        raw = self.lane_raw(l)
        rate = float(s.get("bw", 0)) if raw else float(s.get("bw", 0)) / 2
        port = IQ_BASE + 4 * l + (0 if raw else c)
        if spec is None:
            self.v_stats.setText("ZMQ tcp://127.0.0.1:%d  - nothing received (lane closed by the FPGA gate, or host not running)" % port)
            return
        self.v_stats.setText("ZMQ tcp://127.0.0.1:%d  power %.1f dBFS  %.3f MS/s  (%d samples / message)" % (port, pw, rate / 1e6, n))
        lo = float(s.get("lo", 0))
        cf = lo if (raw or c == 0) else lo + {1: 0.25, 2: 0.5, 3: -0.25}[c] * float(s.get("bw", 0))
        self.p_fft.set(spec, "CF %.4f MHz  span %.3f MS/s" % (cf / 1e6, rate / 1e6))
        self.p_iq.set(iq, "")

    def on_core(self):
        self.core_buf += bytes(self.core.readAll())
        while b"\n" in self.core_buf:
            ln, self.core_buf = self.core_buf.split(b"\n", 1)
            try:
                j = json.loads(ln)
            except ValueError:
                continue
            self.core_t = time.time()
            if j.get("type") == "status":
                self.core_status = j
                if isinstance(j.get("thr_db"), (int, float)):
                    self.seed_thr(float(j["thr_db"]))
            elif j.get("type") == "ctl":
                self.logline("<- core: %s" % j)

    # ---------------------------------------------------------------- refresh
    def tick(self):
        if self.core.state() == QAbstractSocket.SocketState.UnconnectedState:
            self.core.connectToHost("127.0.0.1", CORE_PORT)
        if self.host_up() and time.time() - self.info_t > 30:
            self.info_t = time.time()
            self.poll("info")
        if self.r_auto.isChecked() and self.host_up():
            self.poll("regs %d" % self.r_lane.currentIndex())
        if self.restart_proc and self.restart_proc.poll() is not None:
            rc = self.restart_proc.returncode
            tail = ""
            if rc != 0:
                try:
                    tail = " | " + open(os.path.join(ROOT, "run_logs", "fpga_ui_restart.log")).read().strip().splitlines()[-1][:160]
                except (OSError, IndexError):
                    pass
            self.say("run_all.sh restart-core finished: %s (log run_logs/fpga_ui_restart.log)%s" % ("OK" if rc == 0 else "FAILED rc %d" % rc, tail),
                     "ok" if rc == 0 else "err")
            self.restart_proc = None
        self.refresh_badge()
        self.refresh_lanes()
        if self.view_needs_reset():
            self.view_changed()

    def view_needs_reset(self):
        l = self.v_lane.currentIndex()
        return self.v_ch.isEnabled() == self.lane_raw(l)

    def refresh_badge(self):
        up = self.host_up()
        if up and self.info:
            i = self.info
            ok = i.get("fpga", "?").startswith("36")
            self.badge.setText(pill("&#9679;", OK_C if ok else WARN_C) + " FPGA %s &middot; 4&times;DDC + 4&times;pfbquad (%s) &middot; radio %.0f MS/s"
                               % (i.get("fpga", "?"), i.get("noc_id", "?"), float(i.get("radio_rate", 0)) / 1e6))
        elif up:
            self.badge.setText(pill("&#9679;", WARN_C) + " host running, image info pending")
        else:
            self.badge.setText(pill("&#9679;", ERR_C) + " USRP host not running (no status on 5591)")
        m = self.mode()
        raws = [str(l) for l in range(4) if self.lane_raw(l)]
        run = up and any(s.get("running") == "1" for s in self.S)
        self.run_badge.setText(pill("RUNNING" if run else ("STOPPED" if up else "NO HOST"), OK_C if run else ERR_C)
                               + " &middot; %s%s" % (m.upper(), " &middot; RAW=" + ",".join(raws) if raws else ""))
        self.btn_mon.setChecked(m == "mon")
        if m == "mon" and self.df_manual and self.core_up():
            self.df_manual = False
        self.btn_df.setChecked(m == "df" or self.df_manual)
        self.dfbar.setVisible(m == "df" or self.df_manual)   # 2026-12-15: hides again after a DF episode (it blocked Bypass)
        if self.core_up():
            hold = [str(l) for l in range(4) if self.held(l)]
            self.banner.setText(pill("Frequency scheduler (core) running", WARN_C) + ": it owns LO / BW / mode. Tick <b>Hold</b> on a "
                                "lane to drive it by hand here%s. Threshold, antennas and gain go through the scheduler."
                                % ("; held now: lane " + ",".join(hold) if hold else ""))
        else:
            self.banner.setText(pill("Scheduler (core) not running", MUTED_C) + ": every control here acts on the USRP host directly. "
                                "(Manual debug / verification: the frequency scheduler stays the primary controller.)")
        self.btn_stop.setEnabled(up)
        for b in (self.btn_start, self.btn_restart, self.btn_mon, self.btn_df):
            b.setEnabled(up)

    def refresh_path(self, l):
        w = self.L[l]
        raw = self.pending.get("lane%d_raw" % l, "1" if self.lane_raw(l) else "0") == "1"
        df = self.mode() == "df" or self.df_manual
        w["chan"].setChecked(not raw)
        w["byp"].setChecked(raw)
        w["byp"].setEnabled(not df)
        w["byp"].setToolTip("disabled in DF (shared LO): every lane through the channelizer" if df else
                            ("v6.1 LIVE bypass: the lane's whole band, no restart (DF switches it to the channelizer and back)"
                             if self.live_path(l) else "Radio -> DDC -> host, no channelizer (start-time setting, host restart)"))
        w["chan"].setStyleSheet("QPushButton:checked{background:#2563eb;color:white}")
        w["byp"].setStyleSheet("QPushButton:checked{background:%s;color:black}" % WARN_C)

    def refresh_lanes(self):
        tot = [0.0, 0.0]
        by_link = [[], []]
        for l in range(4):
            w, s = self.L[l], self.S[l]
            fresh = time.time() - self.S_t[l] < 3.5
            raw = self.lane_raw(l)
            self.refresh_path(l)
            hl = self.held(l)
            w["hold"].blockSignals(True)
            w["hold"].setChecked(hl)
            w["hold"].blockSignals(False)
            w["hold"].setEnabled(self.core_up())
            df_locked = self.mode() == "df" and not raw
            for k in ("lo", "bw"):
                w[k].setEnabled(fresh and not df_locked)
                w[k + "_set"].setEnabled(fresh and not df_locked)
            w["gain"].setEnabled(fresh)
            w["gain_set"].setEnabled(fresh)
            if not fresh:
                def_lk = 0 if l < 2 else 1
                by_link[def_lk].append(str(l))
                w["name"].setText("<b>Lane %d</b> (%s)<br><span style='color:%s'>%s, link %s</span>" % (l, PORTS[l], MUTED_C, ROLE[l], "AB"[def_lk]))
                w["ddc"].setText("-")
                w["wire"].setText("-")
                w["health"].setText(pill("no status", MUTED_C))
                self.act[l][0].setText(pill("no status", MUTED_C))
                for lab, bar in self.act[l][1]:
                    bar.setValue(0)
                continue
            lo, bw = float(s.get("lo", 0)), float(s.get("bw", 0))
            # seed the fields once (and whenever they do not have the keyboard focus and the value moved)
            for k, v in (("lo", lo / 1e6), ("bw", bw / 1e6)):
                if not w[k].hasFocus() and time.time() - w.get("edit_t", 0) > 20 and abs(w[k].value() - v) > 1e-6:
                    w[k].blockSignals(True)
                    w[k].setValue(v)
                    w[k].blockSignals(False)
            gv = s.get("gain")
            if gv is None:
                cg = self.core_status.get("gain")
                gv = cg[l] if cg and l < len(cg) else None
            if gv is not None and not w["gain"].hasFocus() and time.time() - w.get("edit_t", 0) > 20 and abs(w["gain"].value() - float(gv)) > 0.05:
                w["gain"].blockSignals(True)
                w["gain"].setValue(float(gv))
                w["gain"].blockSignals(False)
            n = int(s.get("n", 0) or 0)
            step = int(s.get("step", "0"), 16) if s.get("step") else 0
            if raw and self.live_path(l):
                r = 1.0 / (1.0 + step / 2 ** 32)
                w["ddc"].setText("N=%d &middot; r=%.3f &middot; BYPASS<br>%s" % (n, r, pill("whole band &rarr; module %.3f MS/s" % (bw / 1e6), MUTED_C)))
            elif raw:
                w["ddc"].setText("N=%d &middot; raw=1<br>%s" % (n, pill("odd N: CIC only (edge droop)", WARN_C) if n % 2 else
                                                                 pill("no pfbquad", MUTED_C)))
            else:
                r = 1.0 / (1.0 + step / 2 ** 32)
                w["ddc"].setText("N=%d &middot; r=%.3f<br>%s" % (n, r, pill("r &lt; 0.65: weaker alias rejection", WARN_C) if r < 0.65
                                                                 else pill("ch0 &rarr; core %.3f MS/s" % (bw / 2e6), MUTED_C)))
            pk = [k_[5:] + "=" + v_ for k_, v_ in self.pending.items() if k_.startswith("lane%d_" % l)]
            if pk:
                w["ddc"].setText(w["ddc"].text() + "<br>" + pill("pending: " + " ".join(pk), WARN_C))
            gb = float(s.get("gbps", 0) or 0)
            link = int(s.get("link", 0 if l < 2 else 1) or 0) & 1
            tot[link] += gb
            by_link[link].append(str(l))
            w["name"].setText("<b>Lane %d</b> (%s)<br><span style='color:%s'>%s, link %s</span>" % (l, PORTS[l], MUTED_C, ROLE[l], "AB"[link]))
            w["wire"].setText("%.2f Gb/s<br>%.1fk pkt/s" % (gb, float(s.get("pkts_s", 0) or 0) / 1e3))
            ovf, gaps, flt = int(s.get("uhd_ovf", 0)), int(s.get("seq_gaps", 0)), s.get("fault", "0")
            rs, pf = int(s.get("restarts", 0)), int(s.get("proof_fail", 0))
            drop = int(s.get("host_drop", 0)) + int(s.get("zdrop", 0) or 0)
            bad = ovf + gaps + pf + drop > 0 or flt not in ("0",)
            w["health"].setText(pill("ovf=%d gaps=%d drop=%d<br>fault=%s restarts=%d%s" % (ovf, gaps, drop, flt, rs,
                                                                                         " proof_fail=%d" % pf if pf else ""),
                                     ERR_C if bad else OK_C))
            head, bars = self.act[l]
            op = [float(x) for x in s.get("open", "0,0,0,0").split(",")[:4]]
            if raw:
                head.setText(pill("BYPASSED", WARN_C) + " &middot; whole %s on port %d (%.3f MS/s)" % (
                    "lane band" if self.live_path(l) else "DDC output", IQ_BASE + 4 * l, bw / 1e6))
                for c, (lab, bar) in enumerate(bars):
                    bar.setValue(100 if c == 0 else 0)
                    bar.setEnabled(c == 0)
                    lab.setText("raw" if c == 0 else "-")
            else:
                head.setText(pill("4&times;PFB", OK_C) + " &middot; LO %.4f MHz, lane BW %.3f MS/s" % (lo / 1e6, bw / 1e6))
                for c, (lab, bar) in enumerate(bars):
                    bar.setValue(int(round(op[c])))
                    bar.setEnabled(True)
                    lab.setText("ch%d" % c)
        cap = LINK_GBPS * (1.0 if self.info.get("oversub") == "1" else 0.9)
        for i in range(2):
            self.link_bar[i].setValue(int(min(1000, tot[i] / LINK_GBPS * 1000)))
            lanes_txt = ", ".join(by_link[i]) if by_link[i] else "-"
            name = ("Link A (enp101s0, .40.2: lanes %s)" if i == 0 else "Link B (enp180s0, .30.2: lanes %s)") % lanes_txt
            self.link_lbl[i].setText("%s: %.2f Gb/s (%.1f %%)%s" % (name, tot[i], tot[i] / LINK_GBPS * 100,
                                                                   "  over the %.1f Gb/s cap" % cap if tot[i] > cap else ""))

    def refresh_proof(self):
        txt = []
        for l in range(4):
            line = self.T[l]
            txt.append("lane %d: %s" % (l, line if line else "(no start seen since this window opened)"))
            if line and "vita_first=" in line:
                f = kv(line)
                try:
                    tt, vf = int(f.get("T", 0)), int(f.get("vita_first", 0))
                    txt.append("         vita_first - T = %d  (%s)" % (vf - tt, "expected 0 at a 100 MHz tick / +1 at 200 MHz"))
                except ValueError:
                    pass
        txt.append("group: %s" % (self.G or "-"))
        if self.regs_txt:
            txt += ["", self.regs_txt]
        self.proof.setPlainText("\n".join(txt))

    def closeEvent(self, ev):
        self.host.stop = self.meta.stop = self.viewer.stop = True
        ev.accept()


class WheelGuard(QObject):
    """the mouse wheel changes a spin box / combo box / slider only while it has the keyboard focus (clicked first): scrolling
    the page over a field never changes a value by accident"""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Wheel and isinstance(obj, (QAbstractSpinBox, QComboBox, QSlider)) and not obj.hasFocus():
            if obj.parentWidget() is not None:       # the page scrolls instead (Qt passes it up to the scroll area)
                QApplication.sendEvent(obj.parentWidget(), ev.clone())
            return True
        return False


def main():
    app = QApplication(sys.argv)
    guard = WheelGuard(app)
    app.installEventFilter(guard)
    app.setApplicationName("fpga_ui")
    app.setDesktopFileName("fpga_ui")
    w = FpgaWindow()
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
