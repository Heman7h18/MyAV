#!/usr/bin/env python3
"""Live radar detector test bench (PyQt6 + pyqtgraph). Change waveforms, emitters and detector settings while it runs;
every window goes through the same verified code as run_bench.py: real v6 1:4 channelizer taps -> integer detector ->
stitcher -> features / class -> PRI.

    python3 live_bench.py            (system Python 3: PyQt6, pyqtgraph, numpy, scipy)

Left: 4 emitters (waveform, frequency, bandwidth, PW, PRI pattern, SNR), the detector registers, presets.
Right, tabs:
  Overview   spectrogram of the 80 MHz lane with the detected pulses boxed + labelled, per-channel PDW bars, scores
  Channel    one channel: power S / L, noise floor N, T_hi, T_lo and the gate (in_pulse), sample by sample
  Pulse      click a pulse in the table: envelope, frequency track, phase steps of its gated IQ
  PRI        pulses of the last windows bucketed by (class, frequency, PW): PRI, pattern, difference histogram
  Theory     live numbers for the current thresholds: Pfa, false starts per second, gate close probability, SNR for Pd
"""
import collections
import math
import sys
import threading
import time

import numpy as np
import pyqtgraph as pg
from PyQt6 import QtCore, QtGui, QtWidgets

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from rbt import chain as K, detector as D, pdw as PD, theory as T  # noqa: E402

KINDS = ['cw', 'lfm', 'nlfm', 'barker13', 'p4']
COLORS = [(31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40)]
CH_NAMES = ['ch0  0 MHz', 'ch1 +20 MHz', 'ch2 +-40 MHz', 'ch3 -20 MHz']
DEFAULT_EMITTERS = [
    dict(name='E1', kind='cw', f0=3, bw=0, pw=1, pri=50, pattern='const', snr=16, start=20),
    dict(name='E2', kind='lfm', f0=-5, bw=60, pw=20, pri=180, pattern='stagger', stagger='180, 230', snr=16, start=35),
    dict(name='E3', kind='barker13', f0=-20, bw=0, pw=6.5, pri=125, pattern='jitter', jitter=5, snr=16, start=11),
    dict(name='E4', kind='cw', f0=10.5, bw=0, pw=2, pri=80, pattern='const', snr=18, start=51),
]
PRESETS = {
    'Proposed (bench)': dict(L=4, a_hi=12.125, a_lo=4.875, C=2, H=40, K=10, min_pw=4, gap=20, neigh='proposed'),
    'Design notes': dict(L=1, a_hi=6.0, a_lo=3.0, C=3, H=80, K=10, min_pw=2, gap=80, neigh='notes'),
}


def dspin(lo, hi, val, step, dec=2, suffix=''):
    w = QtWidgets.QDoubleSpinBox()
    w.setRange(lo, hi)
    w.setDecimals(dec)
    w.setSingleStep(step)
    w.setValue(val)
    w.setKeyboardTracking(False)
    if suffix:
        w.setSuffix(' ' + suffix)
    return w


def ispin(lo, hi, val, suffix=''):
    w = QtWidgets.QSpinBox()
    w.setRange(lo, hi)
    w.setValue(val)
    w.setKeyboardTracking(False)
    if suffix:
        w.setSuffix(' ' + suffix)
    return w


class EmitterBox(QtWidgets.QGroupBox):
    changed = QtCore.pyqtSignal()

    def __init__(self, d, color):
        super().__init__('%s' % d['name'])
        self.name = d['name']
        self.setCheckable(True)
        self.setChecked(True)
        self.setStyleSheet('QGroupBox { font-weight: bold; color: rgb(%d,%d,%d); }' % color)
        g = QtWidgets.QFormLayout(self)
        g.setContentsMargins(6, 4, 6, 4)
        g.setVerticalSpacing(2)
        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(KINDS)
        self.kind.setCurrentText(d['kind'])
        self.f0 = dspin(-40, 40, d['f0'], 0.5, 2, 'MHz')
        self.bw = dspin(0, 80, d['bw'], 1, 1, 'MHz')
        self.pw = dspin(0.05, 200, d['pw'], 0.5, 2, 'us')
        self.pattern = QtWidgets.QComboBox()
        self.pattern.addItems(['const', 'stagger', 'jitter'])
        self.pattern.setCurrentText(d['pattern'])
        self.pri = dspin(1, 5000, d['pri'], 5, 2, 'us')
        self.stagger = QtWidgets.QLineEdit(d.get('stagger', '180, 230'))
        self.jitter = dspin(0, 30, d.get('jitter', 5), 1, 1, '%')
        self.snr = dspin(-10, 50, d['snr'], 1, 1, 'dB')
        self.miss = dspin(0, 90, 0, 5, 0, '%')
        self.start = dspin(0, 1000, d['start'], 1, 1, 'us')
        g.addRow('waveform', self.kind)
        g.addRow('centre f', self.f0)
        g.addRow('sweep / BW', self.bw)
        g.addRow('pulse width', self.pw)
        g.addRow('PRI pattern', self.pattern)
        g.addRow('PRI', self.pri)
        g.addRow('stagger (us)', self.stagger)
        g.addRow('jitter', self.jitter)
        g.addRow('SNR / channel', self.snr)
        g.addRow('missed pulses', self.miss)
        for w in (self.kind, self.pattern):
            w.currentIndexChanged.connect(self.changed)
        for w in (self.f0, self.bw, self.pw, self.pri, self.jitter, self.snr, self.miss, self.start):
            w.valueChanged.connect(self.changed)
        self.stagger.editingFinished.connect(self.changed)
        self.toggled.connect(self.changed)

    def emitter(self):
        try:
            st = [float(v) * 1e-6 for v in self.stagger.text().replace(';', ',').split(',') if v.strip()]
        except ValueError:
            st = [180e-6, 230e-6]
        return K.Emitter(self.name, on=self.isChecked(), kind=self.kind.currentText(), f0=self.f0.value() * 1e6,
                         bw=self.bw.value() * 1e6, pw=self.pw.value() * 1e-6, pri=self.pri.value() * 1e-6,
                         pattern=self.pattern.currentText(), stagger=st or [180e-6, 230e-6],
                         jitter=self.jitter.value() / 100, snr_ch_db=self.snr.value(), p_miss=self.miss.value() / 100,
                         start=self.start.value() * 1e-6)


class Worker(QtCore.QThread):
    """Runs windows back to back; picks up the latest settings at the start of every window."""
    result = QtCore.pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.lock = threading.Lock()
        self.cfg = None
        self.running = False
        self.step_once = False
        self.reset = True
        self.t0 = 0.0
        self.emitters = {}
        self.rng = np.random.default_rng(1)
        self.drawn = threading.Event()             # set by the GUI when it has drawn the last window: no queue builds up,
        self.drawn.set()                           # so a changed setting shows in the very next window

    def set_cfg(self, cfg):
        with self.lock:
            self.cfg = cfg

    def run(self):
        while not self.isInterruptionRequested():
            if not (self.running or self.step_once) or self.cfg is None:
                self.msleep(30)
                continue
            if not self.drawn.wait(0.05):
                continue
            self.drawn.clear()
            self.step_once = False
            with self.lock:
                cfg = dict(self.cfg)
            if self.reset:
                self.t0, self.emitters, self.reset = 0.0, {}, False
            ems = []
            for e in cfg['emitters']:                      # keep each emitter's schedule unless its shape changed
                old = self.emitters.get(e.name)
                if old is not None and old.key() == e.key() and old.pattern == e.pattern and old.pri == e.pri \
                        and old.stagger == e.stagger and old.start == e.start:
                    e._next, e._k = old._next, old._k
                self.emitters[e.name] = e
                ems.append(e)
            rng = np.random.default_rng(12345) if cfg['freeze'] else self.rng
            if cfg['freeze']:
                for e in ems:
                    e._next, e._k = None, 0
                t0 = 0.0
            else:
                t0 = self.t0
            tic = time.time()
            x, truth = K.gen_window(ems, t0, cfg['win'], cfg['pre'], rng)
            res = K.process(x, t0, cfg['pre'], cfg['det'], cfg['gap'],
                            K.NEIGH_NOTES if cfg['neigh'] == 'notes' else K.NEIGH_PROPOSED)
            res.update(x=x, truth=truth, t0=t0, win=cfg['win'], pre=cfg['pre'], ms=(time.time() - tic) * 1e3, cfg=cfg)
            if not cfg['freeze']:
                self.t0 += cfg['win']
            self.result.emit(res)
            if cfg['freeze']:
                self.msleep(150)


class Main(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Radar Detector Live Bench (v6 1:4 channelizer, 80 MHz lane)')
        self.resize(1680, 1000)
        pg.setConfigOptions(antialias=False, imageAxisOrder='row-major')
        self.hist = collections.deque(maxlen=30)          # pulses of the last windows (PRI)
        self.score = collections.deque(maxlen=30)
        self.last = None
        self.sel_pulse = None
        # ---------------------------------------------------------------- left panel
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        run = QtWidgets.QHBoxLayout()
        self.b_run = QtWidgets.QPushButton('Pause')
        self.b_run.setCheckable(True)
        self.b_step = QtWidgets.QPushButton('Step')
        self.b_reset = QtWidgets.QPushButton('Restart time')
        run.addWidget(self.b_run)
        run.addWidget(self.b_step)
        run.addWidget(self.b_reset)
        lv.addLayout(run)
        lane = QtWidgets.QGroupBox('Lane / window')
        lf = QtWidgets.QFormLayout(lane)
        self.win = dspin(0.1, 4, 0.5, 0.1, 2, 'ms')
        self.freeze = QtWidgets.QCheckBox('same noise + pulses every window (compare settings)')
        lf.addRow('window', self.win)
        lf.addRow(self.freeze)
        lv.addWidget(lane)
        det = QtWidgets.QGroupBox('Detector (FPGA registers)')
        df = QtWidgets.QFormLayout(det)
        df.setVerticalSpacing(2)
        self.preset = QtWidgets.QComboBox()
        self.preset.addItems(list(PRESETS))
        self.L = QtWidgets.QComboBox()
        self.L.addItems(['1', '2', '4', '8'])
        self.L.setCurrentText('4')                       # = the 'Proposed (bench)' preset
        self.a_hi = dspin(1, 40, 12.125, 0.125, 3, 'x N')
        self.a_lo = dspin(1, 40, 4.875, 0.125, 3, 'x N')
        self.C = ispin(1, 16, 2, 'samples')
        self.H = ispin(1, 4000, 40, 'samples')
        self.Kf = ispin(4, 16, 10)
        self.minpw = ispin(1, 1000, 4, 'samples')
        self.gap = ispin(0, 400, 20, 'samples')
        self.neigh = QtWidgets.QComboBox()
        self.neigh.addItems(['proposed: 3-0, 0-1, 1-2, 2-3', 'notes: |ch_a - ch_b| = 1'])
        df.addRow('preset', self.preset)
        df.addRow('moving sum L', self.L)
        df.addRow('T_hi = a_hi x N', self.a_hi)
        df.addRow('T_lo = a_lo x N', self.a_lo)
        df.addRow('confirm C', self.C)
        df.addRow('hangover H', self.H)
        df.addRow('floor shift K', self.Kf)
        df.addRow('min PW', self.minpw)
        df.addRow('stitch gap', self.gap)
        df.addRow('neighbours', self.neigh)
        dz = QtWidgets.QHBoxLayout()
        self.tgt_fa = dspin(1e-6, 1e6, 1e-3, 0.001, 6, '/s')
        self.tgt_close = dspin(0.5, 0.99999, 0.99, 0.005, 5)
        self.b_design = QtWidgets.QPushButton('Design a_hi / a_lo')
        dz.addWidget(QtWidgets.QLabel('false starts'))
        dz.addWidget(self.tgt_fa)
        dz.addWidget(QtWidgets.QLabel('close'))
        dz.addWidget(self.tgt_close)
        df.addRow(dz)
        df.addRow(self.b_design)
        lv.addWidget(det)
        self.boxes = []
        for d, c in zip(DEFAULT_EMITTERS, COLORS):
            b = EmitterBox(d, c)
            b.changed.connect(self.push_cfg)
            self.boxes.append(b)
            lv.addWidget(b)
        lv.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(left)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(340)
        # ---------------------------------------------------------------- tabs
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self.build_overview(), 'Overview')
        self.tabs.addTab(self.build_channel(), 'Channel detector')
        self.tabs.addTab(self.build_pulse(), 'Pulse inspector')
        self.tabs.addTab(self.build_pri(), 'PRI / deinterleave')
        self.tabs.addTab(self.build_theory(), 'Theory (live)')
        self.tidy(self.p_spec, self.p_pdw, self.p_ch.getPlotItem(), self.pp_env, self.pp_f, self.pp_ph,
                  self.p_pri.getPlotItem(), self.pt_pfa, self.pt_pd)
        for p_ in (self.p_spec, self.p_pdw):
            p_.getAxis('left').setWidth(105)
        self.pp_f.setLabel('left', 'MHz')
        self.pp_env.setLabel('left', '|x|')
        self.pp_ph.setLabel('left', 'rad')
        split = QtWidgets.QSplitter()
        split.addWidget(scroll)
        split.addWidget(self.tabs)
        split.setStretchFactor(1, 1)
        self.setCentralWidget(split)
        self.status = self.statusBar()
        # ---------------------------------------------------------------- wiring
        for w in (self.win, self.a_hi, self.a_lo, self.C, self.H, self.Kf, self.minpw, self.gap):
            w.valueChanged.connect(self.push_cfg)
        for w in (self.L, self.neigh):
            w.currentIndexChanged.connect(self.push_cfg)
        self.freeze.toggled.connect(self.push_cfg)
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.b_design.clicked.connect(self.do_design)
        self.b_run.toggled.connect(self.toggle_run)
        self.b_step.clicked.connect(self.step)
        self.b_reset.clicked.connect(self.restart)
        self.worker = Worker()
        self.worker.result.connect(self.show_result)
        self.push_cfg()
        self.worker.running = True
        self.worker.start()

    # ------------------------------------------------------------------------------------------------ build tabs
    def build_overview(self):
        w = pg.GraphicsLayoutWidget()
        self.p_spec = w.addPlot(row=0, col=0)
        self.p_spec.setLabel('left', 'frequency', 'MHz')
        self.p_spec.setLabel('bottom', 'time', 'us')
        self.p_spec.setTitle('80 MHz lane spectrogram, detected pulses boxed (white) + class')
        self.img = pg.ImageItem()
        self.img.setColorMap(pg.colormap.get('viridis'))
        self.p_spec.addItem(self.img)
        self.boxes_item = pg.PlotDataItem(pen=pg.mkPen('w', width=1.5), connect='finite')
        self.truth_item = pg.PlotDataItem(pen=pg.mkPen((255, 80, 80), width=1, style=QtCore.Qt.PenStyle.DashLine),
                                          connect='finite')
        self.p_spec.addItem(self.truth_item)
        self.p_spec.addItem(self.boxes_item)
        for f in (-30, -10, 10, 30):
            self.p_spec.addItem(pg.InfiniteLine(f, angle=0, pen=pg.mkPen((255, 255, 255, 60), style=QtCore.Qt.PenStyle.DotLine)))
        self.labels = []
        self.p_pdw = w.addPlot(row=1, col=0)
        self.p_pdw.setXLink(self.p_spec)
        self.p_pdw.setMaximumHeight(170)
        self.p_pdw.setTitle('per-channel PDWs from the FPGA detector (one bar = one PDW)')
        self.p_pdw.getAxis('left').setTicks([[(i, CH_NAMES[i]) for i in range(4)]])
        self.p_pdw.setYRange(-0.6, 3.6)
        self.pdw_items = [pg.PlotDataItem(pen=pg.mkPen(COLORS[i % 4], width=6), connect='pairs') for i in range(4)]
        for it in self.pdw_items:
            self.p_pdw.addItem(it)
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(w, 3)
        h = QtWidgets.QHBoxLayout()
        self.t_pulses = QtWidgets.QTableWidget(0, 11)
        self.t_pulses.setHorizontalHeaderLabels(['TOA us', 'PW us', 'channels', 'f MHz', 'BW MHz', 'slope MHz/us',
                                                 'R2', 'jumps', 'class', 'truth', 'true class'])
        self.t_pulses.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.t_pulses.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.t_pulses.verticalHeader().setVisible(False)
        self.t_pulses.cellClicked.connect(self.pick_pulse)
        self.t_score = QtWidgets.QTableWidget(0, 7)
        self.t_score.setHorizontalHeaderLabels(['emitter', 'sent', 'found', 'class right', 'PW us', 'f MHz', 'TOA err ns'])
        self.t_score.verticalHeader().setVisible(False)
        self.t_score.setMaximumWidth(560)
        h.addWidget(self.t_pulses, 3)
        sv = QtWidgets.QVBoxLayout()
        sv.addWidget(QtWidgets.QLabel('Score, last 30 windows (pulses cut by the window edge or within 0.5 us of another '
                                      'radar not counted)'))
        sv.addWidget(self.t_score)
        h.addLayout(sv, 2)
        v.addLayout(h, 2)
        return box

    def build_channel(self):
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        top = QtWidgets.QHBoxLayout()
        self.ch_sel = QtWidgets.QComboBox()
        self.ch_sel.addItems(CH_NAMES)
        self.ch_sel.currentIndexChanged.connect(lambda _: self.draw_channel())
        top.addWidget(QtWidgets.QLabel('channel'))
        top.addWidget(self.ch_sel)
        top.addWidget(QtWidgets.QLabel('  power S / L (blue), floor N (grey), T_hi (red), T_lo (magenta), gate open '
                                       '(green). Zoom with the mouse wheel / drag.'))
        top.addStretch(1)
        v.addLayout(top)
        self.p_ch = pg.PlotWidget()
        self.p_ch.setLogMode(y=True)
        self.p_ch.setLabel('bottom', 'time', 'us')
        self.p_ch.setLabel('left', 'power (int16 units squared)')
        self.c_gate = pg.PlotDataItem(pen=None, fillLevel=0, brush=(60, 200, 90, 60), stepMode='center')
        self.c_S = pg.PlotDataItem(pen=pg.mkPen((70, 140, 230), width=1))
        self.c_N = pg.PlotDataItem(pen=pg.mkPen((160, 160, 160), width=2))
        self.c_hi = pg.PlotDataItem(pen=pg.mkPen((230, 60, 60), width=1.5, style=QtCore.Qt.PenStyle.DashLine))
        self.c_lo = pg.PlotDataItem(pen=pg.mkPen((220, 60, 220), width=1.5, style=QtCore.Qt.PenStyle.DotLine))
        for it in (self.c_gate, self.c_S, self.c_N, self.c_hi, self.c_lo):
            self.p_ch.addItem(it)
        self.c_S.setDownsampling(auto=True, method='peak')
        self.c_S.setClipToView(True)
        v.addWidget(self.p_ch)
        return box

    def build_pulse(self):
        w = pg.GraphicsLayoutWidget()
        self.pp_env = w.addPlot(row=0, col=0, title='envelope |x| of the member channels (gated IQ + pre-trigger)')
        self.pp_f = w.addPlot(row=1, col=0, title='frequency track (pulse-pair, 8-sample smoothing): absolute MHz')
        self.pp_ph = w.addPlot(row=2, col=0, title='phase step arg(x[n] x*[n-1]) minus running median (jumps = |.| > pi/2)')
        for p in (self.pp_f, self.pp_ph):
            p.setXLink(self.pp_env)
        self.pp_env.setLabel('bottom', 'us from TOA')
        self.pp_info = QtWidgets.QLabel('click a pulse in the Overview table')
        self.pp_info.setWordWrap(True)
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.addWidget(self.pp_info)
        v.addWidget(w)
        return box

    def build_pri(self):
        box = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(box)
        v.addWidget(QtWidgets.QLabel('Pulses of the last 30 windows, bucketed by (class, frequency / 2 MHz, PW +-15 %). '
                                     'Click a bucket for its TOA-difference histogram (orders 1..4).'))
        self.t_pri = QtWidgets.QTableWidget(0, 7)
        self.t_pri.setHorizontalHeaderLabels(['class', 'f MHz', 'PW us', 'pulses', 'PRI us', 'pattern', 'levels / spread'])
        self.t_pri.verticalHeader().setVisible(False)
        self.t_pri.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.t_pri.cellClicked.connect(self.draw_pri_hist)
        v.addWidget(self.t_pri, 1)
        self.p_pri = pg.PlotWidget(title='TOA differences, orders 1..4')
        self.p_pri.setLabel('bottom', 'difference', 'us')
        self.pri_bars = pg.BarGraphItem(x=[0], height=[0], width=0.5, brush=(31, 119, 180))
        self.p_pri.addItem(self.pri_bars)
        v.addWidget(self.p_pri, 1)
        self.pri_data = []
        return box

    def build_theory(self):
        box = QtWidgets.QWidget()
        v = QtWidgets.QHBoxLayout(box)
        self.th_text = QtWidgets.QTextEdit()
        self.th_text.setReadOnly(True)
        self.th_text.setFont(QtGui.QFont('Monospace', 10))
        self.th_text.setLineWrapMode(QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        v.addWidget(self.th_text, 2)
        w = pg.GraphicsLayoutWidget()
        self.pt_pfa = w.addPlot(row=0, col=0, title='noise only: Pr{S > a x mean} per sample (Gamma, L_eff)')
        self.pt_pfa.setLogMode(y=True)
        self.pt_pfa.setLabel('bottom', 'a')
        self.pt_pd = w.addPlot(row=1, col=0, title='per-sample Pd at T_hi vs per-channel SNR (dB)')
        self.pt_pd.setLabel('bottom', 'SNR per channel', 'dB')
        self.tc_pfa = self.pt_pfa.plot(pen=pg.mkPen('k' if False else (90, 90, 90), width=2))
        self.tl_hi = pg.InfiniteLine(angle=90, pen=pg.mkPen((230, 60, 60), width=2))
        self.tl_lo = pg.InfiniteLine(angle=90, pen=pg.mkPen((220, 60, 220), width=2))
        self.pt_pfa.addItem(self.tl_hi)
        self.pt_pfa.addItem(self.tl_lo)
        self.tc_pd = self.pt_pd.plot(pen=pg.mkPen((31, 119, 180), width=2))
        v.addWidget(w, 3)
        return box

    @staticmethod
    def tidy(*plots):
        for p in plots:
            for ax in ('bottom', 'left'):
                p.getAxis(ax).enableAutoSIPrefix(False)
            p.getAxis('left').setWidth(70)

    # ------------------------------------------------------------------------------------------------ config
    def det_params(self):
        L = int(self.L.currentText())
        return D.DetParams(L=L, K=self.Kf.value(), F=self.Kf.value(), a_hi8=int(round(self.a_hi.value() * 8)),
                           a_lo8=int(round(self.a_lo.value() * 8)), C=self.C.value(), H=self.H.value(),
                           min_pw=self.minpw.value(), max_pw=40000, warmup=0)

    def push_cfg(self, *_):
        cfg = dict(emitters=[b.emitter() for b in self.boxes], win=self.win.value() * 1e-3, pre=60e-6,
                   det=self.det_params(), gap=self.gap.value(), neigh='notes' if self.neigh.currentIndex() else 'proposed',
                   freeze=self.freeze.isChecked())
        self.worker_cfg = cfg
        if hasattr(self, 'worker'):
            self.worker.set_cfg(cfg)
            if self.freeze.isChecked() and not self.worker.running:
                self.worker.step_once = True
        self.draw_theory()

    def apply_preset(self, name):
        p = PRESETS[name]
        for w, v in ((self.a_hi, p['a_hi']), (self.a_lo, p['a_lo']), (self.C, p['C']), (self.H, p['H']),
                     (self.Kf, p['K']), (self.minpw, p['min_pw']), (self.gap, p['gap'])):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        for w, v in ((self.L, str(p['L'])), (self.neigh, self.neigh.itemText(0 if p['neigh'] == 'proposed' else 1))):
            w.blockSignals(True)
            w.setCurrentText(v)
            w.blockSignals(False)
        self.hist.clear()
        self.score.clear()
        self.push_cfg()

    def do_design(self):
        a_hi, a_lo = K.design(self.tgt_fa.value(), self.tgt_close.value(), self.H.value(), int(self.L.currentText()))
        self.a_hi.setValue(math.ceil(a_hi * 8) / 8)
        self.a_lo.setValue(math.ceil(a_lo * 8) / 8)
        self.status.showMessage('designed for %.3g false starts/s/channel and gate close prob %.4g within H = %d: '
                                'a_hi %.3f, a_lo %.3f (L = %s, L_eff %.2f)' % (
                                    self.tgt_fa.value(), self.tgt_close.value(), self.H.value(), a_hi, a_lo,
                                    self.L.currentText(), K.L_EFF[int(self.L.currentText())]), 10000)

    def toggle_run(self, paused):
        self.worker.running = not paused
        self.b_run.setText('Run' if paused else 'Pause')

    def step(self):
        self.worker.step_once = True

    def restart(self):
        self.worker.reset = True
        self.hist.clear()
        self.score.clear()

    # ------------------------------------------------------------------------------------------------ results
    def show_result(self, r):
        try:
            self._show_result(r)
        finally:
            self.worker.drawn.set()

    def _show_result(self, r):
        self.last = r
        t0, win, pre = r['t0'], r['win'], r['pre']
        x = r['x'][int(round(pre * K.FS)):]
        # spectrogram (256-point, hop 128, Hann)
        nf, hop = 256, 128
        nfr = max(1, (len(x) - nf) // hop)
        idx = np.arange(nf)[None, :] + hop * np.arange(nfr)[:, None]
        S = np.fft.fftshift(np.fft.fft(x[idx] * np.hanning(nf), axis=1), axes=1)
        S = 20 * np.log10(np.abs(S) + 1e-9)
        self.img.setImage(S.T, autoLevels=False, levels=(np.percentile(S, 50) - 3, np.percentile(S, 50) + 45))
        self.img.setRect(QtCore.QRectF(t0 * 1e6, -40, win * 1e6, 80))
        # truth (dashed red) and detected (white) boxes
        bx, by, tx, ty = [], [], [], []
        for lab in self.labels:
            self.p_spec.removeItem(lab)
        self.labels = []
        for d in r['truth']:
            lo = d['f0'] - max(d['bw'], 1e6) / 2
            hi = d['f0'] + max(d['bw'], 1e6) / 2
            a, b = d['toa'] * 1e6, d['end'] * 1e6
            tx += [a, b, b, a, a, np.nan]
            ty += [lo / 1e6, lo / 1e6, hi / 1e6, hi / 1e6, lo / 1e6, np.nan]
        for p in r['pulses']:
            bw = max(p['bw_mhz'], 1.0)
            lo, hi = p['f_mhz'] - bw / 2, p['f_mhz'] + bw / 2
            a, b = p['t_toa'] * 1e6, p['t_end'] * 1e6
            bx += [a, b, b, a, a, np.nan]
            by += [lo, lo, hi, hi, lo, np.nan]
            if len(self.labels) < 80:
                t = pg.TextItem(p['cls'], color='w', anchor=(0, 1))
                t.setPos(a, hi)
                self.p_spec.addItem(t)
                self.labels.append(t)
        self.boxes_item.setData(bx, by)
        self.truth_item.setData(tx, ty)
        self.p_spec.setXRange(t0 * 1e6, (t0 + win) * 1e6, padding=0)
        self.p_spec.setYRange(-40, 40, padding=0)
        base = r['base']
        for k in range(4):
            xs = []
            for d in r['pdws']:
                if d.ch == k:
                    xs += [(base + K.tch(d.toa)) * 1e6, (base + K.tch(d.end)) * 1e6]
            self.pdw_items[k].setData(xs, [k] * len(xs))
        # score: truth matched to pulses
        m = K.match(r['truth'], r['pulses'])
        coll = set()
        tr = r['truth']
        for i, a in enumerate(tr):
            for j in range(i + 1, len(tr)):
                b = tr[j]
                if b['toa'] > a['end'] + r['cfg']['gap'] / K.FS_CH:
                    break
                if b['emitter'] != a['emitter']:
                    coll |= {i, j}
        win_score = []
        names = {}
        for i, d in enumerate(tr):
            names.setdefault(d['emitter'], d['kind'])
            if i in coll or d['cut']:
                continue
            p = r['pulses'][m[i]] if i in m else None
            want = 'cw' if d['kind'] == 'cw' else d['kind']
            win_score.append((d['emitter'], p is not None, p is not None and p['cls'] == want,
                              p['pw_us'] if p else None, p['f_mhz'] if p else None,
                              (p['t_toa'] - d['toa']) * 1e9 if p else None))
        self.score.append(win_score)
        self.hist.append([dict(t=p['t_toa'], cls=p['cls'], f_mhz=p['f_mhz'], pw=p['pw_us']) for p in r['pulses']])
        self.fill_tables(r, m)
        self.draw_channel()
        self.draw_pri()
        self.status.showMessage('t = %.2f ms   window %.2f ms   %d truth pulses, %d PDWs, %d stitched pulses   '
                                'processing %.0f ms%s' % ((t0 + win) * 1e3, win * 1e3, len(tr), len(r['pdws']),
                                                          len(r['pulses']), r['ms'],
                                                          '   (frozen: same noise and pulses)' if r['cfg']['freeze'] else ''))
        if self.sel_pulse is not None:
            self.draw_pulse(self.sel_pulse)

    def fill_tables(self, r, m):
        inv = {j: i for i, j in m.items()}
        P = r['pulses']
        self.t_pulses.setRowCount(len(P))
        for row, p in enumerate(P):
            t = r['truth'][inv[row]] if row in inv else None
            chans = ','.join(str(c) for c in p['chans'])
            vals = ['%.2f' % (p['t_toa'] * 1e6), '%.2f' % p['pw_us'], chans, '%.2f' % p['f_mhz'], '%.1f' % p['bw_mhz'],
                    '%.2f' % p['slope'], '%.2f' % p['r2'], str(p['jumps']), p['cls'], t['emitter'] if t else '-',
                    t['kind'] if t else '-']
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                if c == 8 and t is not None:
                    want = 'cw' if t['kind'] == 'cw' else t['kind']
                    it.setForeground(QtGui.QColor(0, 140, 0) if v == want else QtGui.QColor(200, 0, 0))
                self.t_pulses.setItem(row, c, it)
        self.t_pulses.resizeColumnsToContents()
        agg = collections.OrderedDict()
        for w in self.score:
            for e, found, ok, pw, f, te in w:
                a = agg.setdefault(e, dict(n=0, f=0, ok=0, pw=[], fm=[], te=[]))
                a['n'] += 1
                a['f'] += found
                a['ok'] += ok
                if found:
                    a['pw'].append(pw)
                    a['fm'].append(f)
                    a['te'].append(te)
        self.t_score.setRowCount(len(agg))
        for row, (e, a) in enumerate(sorted(agg.items())):
            vals = [e, str(a['n']), '%d (%.0f %%)' % (a['f'], 100 * a['f'] / max(a['n'], 1)),
                    '%d (%.0f %%)' % (a['ok'], 100 * a['ok'] / max(a['f'], 1)),
                    '%.2f' % np.median(a['pw']) if a['pw'] else '-', '%.2f' % np.median(a['fm']) if a['fm'] else '-',
                    '%.0f +- %.0f' % (np.mean(a['te']), np.std(a['te'])) if a['te'] else '-']
            for c, v in enumerate(vals):
                self.t_score.setItem(row, c, QtWidgets.QTableWidgetItem(v))
        self.t_score.resizeColumnsToContents()

    def draw_channel(self):
        r = self.last
        if r is None:
            return
        k = self.ch_sel.currentIndex()
        tr = r['traces'][k]
        det = r['cfg']['det']
        t = r['tY'] * 1e6
        s = slice(r['pre_ch'], None)
        Sn = np.maximum(tr['S'][s] / det.L, 1.0)
        N = np.maximum(tr['N'][s], 1.0)
        self.c_S.setData(t[s], Sn)
        self.c_N.setData(t[s], N)
        self.c_hi.setData(t[s], N * det.a_hi8 / 8)
        self.c_lo.setData(t[s], N * det.a_lo8 / 8)
        g = tr['gate'][s].astype(float) * Sn.max() * 2 + 1.0
        tt = t[s]
        edges = np.concatenate([tt, [tt[-1] + 0.025]]) if len(tt) else tt
        self.c_gate.setData(edges, g)
        self.p_ch.setTitle('%s: %d PDWs in this window' % (CH_NAMES[k], sum(1 for d in r['pdws'] if d.ch == k)))

    def pick_pulse(self, row, _col):
        if self.last is None or row >= len(self.last['pulses']):
            return
        self.sel_pulse = row
        self.draw_pulse(row)
        self.tabs.setCurrentIndex(2)

    def draw_pulse(self, row):
        r = self.last
        if r is None or row >= len(r['pulses']):
            return
        p = r['pulses'][row]
        Y = r['Y']
        a = max(0, p['toa'] - PD.PRE)
        b = min(len(Y), p['end'] + PD.PRE)
        tt = (np.arange(a, b) - p['toa']) / K.FS_CH * 1e6
        for it in (self.pp_env, self.pp_f, self.pp_ph):
            it.clear()
        best = None
        for c in p['chans']:
            seg = Y[a:b, c]
            self.pp_env.plot(tt, np.abs(seg), pen=pg.mkPen(COLORS[c], width=1.5), name=CH_NAMES[c])
            rr = seg[1:] * np.conj(seg[:-1])
            if len(rr) > PD.SM:
                rs = np.convolve(rr, np.ones(PD.SM), mode='same')
                f = K.CENTRES[c] / 1e6 + 40 / (2 * np.pi) * np.angle(rs)
                w = np.abs(seg[1:]) > 0.3 * np.abs(seg).max()
                self.pp_f.plot(tt[1:][w], f[w], pen=None, symbol='o', symbolSize=3, symbolBrush=COLORS[c])
                if best is None or np.abs(seg).sum() > best[0]:
                    best = (np.abs(seg).sum(), rr, tt[1:])
        if best is not None:
            from scipy.ndimage import median_filter
            d0 = np.angle(best[1])
            dev = np.angle(np.exp(1j * (d0 - median_filter(d0, 9, mode='nearest'))))
            self.pp_ph.plot(best[2], dev, pen=pg.mkPen((90, 90, 90)))
            self.pp_ph.addItem(pg.InfiniteLine(np.pi / 2, angle=0, pen=pg.mkPen((230, 60, 60), style=QtCore.Qt.PenStyle.DashLine)))
            self.pp_ph.addItem(pg.InfiniteLine(-np.pi / 2, angle=0, pen=pg.mkPen((230, 60, 60), style=QtCore.Qt.PenStyle.DashLine)))
        self.pp_info.setText('pulse at %.3f us: PW %.3f us, channels %s, f %.2f MHz, BW %.1f MHz, slope %.2f MHz/us, '
                             'R2 %.3f, phase jumps %d, channel order %.2f -> class %s' % (
                                 p['t_toa'] * 1e6, p['pw_us'], p['chans'], p['f_mhz'], p['bw_mhz'], p['slope'], p['r2'],
                                 p['jumps'], p['order'], p['cls']))

    def draw_pri(self):
        pulses = [dict(toa50=q['t'] * K.FS_CH, toa=q['t'] * K.FS_CH, cls=q['cls'], f_mhz=q['f_mhz'], pw=q['pw'] * 40) for w in self.hist for q in w]
        if not pulses:
            return
        res = PD.deinterleave(pulses, K.FS_CH)
        rows = sorted(res.items(), key=lambda kv: -kv[1]['n'])
        self.pri_data = []
        self.t_pri.setRowCount(len(rows))
        for row, ((key, pwk), v) in enumerate(rows):
            if v.get('pri'):
                extra = (' / '.join('%.2f' % (x * 1e6) for x in sorted(v['levels'])) if v['pattern'] == 'stagger'
                         else 'spread %.1f %%' % (100 * (v.get('spread') or 0)))
            else:
                extra = ''
            vals = [key[0], '%.0f' % (key[1] * 2.0), '%.2f' % (pwk / 40), str(v['n']),
                    '%.3f' % (v['pri'] * 1e6) if v.get('pri') else '-', v.get('pattern', ''), extra]
            for c, s in enumerate(vals):
                self.t_pri.setItem(row, c, QtWidgets.QTableWidgetItem(s))
            ts = np.sort([q['toa50'] for q in pulses if q['cls'] == key[0] and round(q['f_mhz'] / 2.0) == key[1]
                          and abs(q['pw'] - pwk) <= 0.15 * max(pwk, 1)]) / K.FS_CH
            self.pri_data.append(ts)
        self.t_pri.resizeColumnsToContents()
        sel = self.t_pri.currentRow()
        self.draw_pri_hist(sel if 0 <= sel < len(self.pri_data) else 0, 0)

    def draw_pri_hist(self, row, _col):
        if row >= len(self.pri_data):
            return
        t = self.pri_data[row]
        if len(t) < 3:
            self.pri_bars.setOpts(x=[0], height=[0])
            return
        d = np.concatenate([t[o:] - t[:-o] for o in range(1, min(4, len(t) - 1) + 1)]) * 1e6
        d = d[d < 2000]
        if not len(d):
            return
        h, e = np.histogram(d, bins=np.arange(0, d.max() + 2, 1.0))
        self.pri_bars.setOpts(x=e[:-1] + 0.5, height=h, width=0.9)

    def draw_theory(self):
        det = self.det_params()
        th = K.theory_numbers(det)
        a = np.linspace(1, 25, 200)
        from scipy import special, stats
        le = th['L_eff']
        self.tc_pfa.setData(a, np.maximum(special.gammaincc(le, a * le), 1e-30))
        self.tl_hi.setValue(det.a_hi8 / 8)
        self.tl_lo.setValue(det.a_lo8 / 8)
        snr = np.linspace(-5, 30, 141)
        self.tc_pd.setData(snr, stats.ncx2.sf(2 * (det.a_hi8 / 8) * le, 2 * le, 2 * le * 10 ** (snr / 10)))
        notes = 'L = 1, T_lo = 3 N, H = 80 gives close prob %.3f (mean %.1f us of noise counted as pulse)' % (
            (1 - math.exp(-3)) ** 80, T.mean_samples_to_close(math.exp(-3), 80) / 40)
        txt = f"""CURRENT DETECTOR (per channel, 40 MS/s, 25 ns per sample)

moving sum L = {det.L} (L_eff measured = {le:.2f})
T_hi = {det.a_hi8 / 8:.3f} x N  = +{th['a_hi_db']:.2f} dB      FPGA register a_hi8 = {det.a_hi8}
T_lo = {det.a_lo8 / 8:.3f} x N  = +{th['a_lo_db']:.2f} dB      FPGA register a_lo8 = {det.a_lo8}

NOISE ONLY
  Pr(sample over T_hi) p_hi = Q(L_eff, a_hi L_eff)   = {th['p_hi']:.3e}
  crossings / s / channel   = 40e6 x p_hi           = {th['false_starts_per_s']:.3e}
     (upper bound before the C = {det.C} confirm; x 4 channels = {4 * th['false_starts_per_s']:.3e} /s)
  Pr(sample over T_lo) p_lo                          = {th['p_lo']:.3e}
  gate closes within H = {det.H} samples: (1 - p_lo)^H = {th['close_prob']:.4f}
  mean time to close after a pulse                  = {th['mean_close_us']:.2f} us

SIGNAL
  per-sample Pd = 0.9 at T_hi needs per-channel SNR  = {th['snr_pd90_db']:.1f} dB
  (per-channel SNR = lane SNR + 6.18 dB for a pulse inside one channel)

FLOOR
  N += (P - N) >>> K, K = {det.K}: time constant 2^K = {2 ** det.K} samples = {2 ** det.K / 40:.1f} us
  equivalent averaged samples M_eff = 2^(K+1) - 1 = {2 ** (det.K + 1) - 1}

FOR COMPARISON
  design notes: {notes}
"""
        self.th_text.setPlainText(txt)

    def closeEvent(self, ev):
        self.worker.requestInterruption()
        self.worker.wait(3000)
        super().closeEvent(ev)


def main():
    app = QtWidgets.QApplication(sys.argv)
    pg.setConfigOption('background', 'w')
    pg.setConfigOption('foreground', 'k')
    w = Main()
    w.show()
    if '--shot' in sys.argv:                           # offscreen self-test: run a few windows, save screenshots
        out = sys.argv[sys.argv.index('--shot') + 1]

        def snap():
            for i in range(5):
                w.tabs.setCurrentIndex(i)
                app.processEvents()
                w.grab().save('%s_tab%d.png' % (out, i))
            app.quit()
        cnt = [0]

        def on_res(_):
            cnt[0] += 1
            if cnt[0] == 4:
                w.pick_pulse(0, 0)
                QtCore.QTimer.singleShot(300, snap)
        w.worker.result.connect(on_res)
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
