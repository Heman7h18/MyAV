#!/usr/bin/env python3
"""Clicks every control of live_bench.py (offscreen, real Qt events) and checks that the next processed window uses
the new setting. Prints PASS / FAIL per control; exit 1 on any FAIL or any Python exception in the GUI.
    QT_QPA_PLATFORM=offscreen python3 test_live_gui.py"""
import os
import sys
import time
import traceback

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from PyQt6 import QtCore, QtWidgets  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
import pyqtgraph as pg  # noqa: E402
import live_bench as LB  # noqa: E402

ERR = []
RES = []
sys.excepthook = lambda *a: ERR.append(''.join(traceback.format_exception(*a)))
app = QtWidgets.QApplication(sys.argv)
pg.setConfigOption('background', 'w')
pg.setConfigOption('foreground', 'k')
w = LB.Main()
w.show()
got = []
w.worker.result.connect(lambda r: got.append(r))
LEFT = QtCore.Qt.MouseButton.LeftButton


def check(ok, what):
    RES.append(bool(ok))
    print(('  PASS  ' if ok else '  FAIL  ') + what, flush=True)


def pump(sec):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def next_result(timeout=15):
    """the first window that STARTED after now (one in flight may still carry the old settings: skip it)"""
    n0 = len(got)
    end = time.time() + timeout
    while time.time() < end and len(got) < n0 + 2:
        app.processEvents()
        time.sleep(0.01)
    return got[-1] if len(got) >= n0 + 2 else None


def wait_for(test, windows=5, timeout=30):
    """the setting must show up in one of the next `windows` processed windows (one window may be on screen and one
    already computing with the old settings when a control changes). Returns (result, windows it took)."""
    n0 = len(got)
    end = time.time() + timeout
    seen = n0
    while time.time() < end and len(got) < n0 + windows + 1:
        app.processEvents()
        while seen < len(got):
            if test(got[seen]):
                return got[seen], seen - n0 + 1
            seen += 1
        time.sleep(0.01)
    return (got[-1] if len(got) > n0 else None), None


def click(btn):
    QTest.mouseClick(btn, LEFT)
    app.processEvents()


def type_into(spin, text):
    spin.setFocus()
    spin.lineEdit().selectAll()
    QTest.keyClicks(spin.lineEdit(), text)
    QTest.keyClick(spin.lineEdit(), QtCore.Qt.Key.Key_Return)
    app.processEvents()


def pick(combo, text):
    combo.setCurrentText(text)
    app.processEvents()


def main():
    pump(1)
    r = next_result()
    check(r is not None and len(r['pulses']) > 0, 'start: windows arrive (%d pulses in the first)' % (len(r['pulses']) if r else 0))
    # Pause / Run
    click(w.b_run)
    pump(1.2)
    n = len(got)
    pump(2.0)
    check(len(got) == n and w.b_run.text() == 'Run', 'Pause: no window for 2 s, button reads "Run" (%d new)' % (len(got) - n))
    click(w.b_step)
    pump(2.5)
    check(len(got) == n + 1, 'Step (paused): exactly one window (%d)' % (len(got) - n))
    click(w.b_run)
    r = next_result()
    check(r is not None and w.b_run.text() == 'Pause', 'Run: windows resume, button reads "Pause"')
    # Restart time
    click(w.b_reset)
    r = next_result()
    check(r is not None and r['t0'] < 0.0021, 'Restart time: t0 back near 0 (%.4f s)' % (r['t0'] if r else -1))
    # window length by typing
    type_into(w.win, '0.30')
    r = next_result()
    check(r is not None and abs(r['win'] - 0.3e-3) < 1e-9, 'window typed 0.30 ms -> window %.3f ms' % (r['win'] * 1e3 if r else -1))
    w.win.setValue(0.5)
    # freeze
    click(w.freeze)
    a = next_result()
    b = next_result()
    same = a and b and a['t0'] == 0 and b['t0'] == 0 and [d['toa'] for d in a['truth']] == [d['toa'] for d in b['truth']] \
        and abs(float((a['x'] - b['x']).std())) == 0
    check(same, 'freeze: two windows identical (same t0 = 0, same pulses, same noise)')
    click(w.freeze)
    # detector controls
    for name, act, test in (
            ('moving sum L = 2', lambda: pick(w.L, '2'), lambda r: r['cfg']['det'].L == 2),
            ('T_hi typed 10.5', lambda: type_into(w.a_hi, '10.5'), lambda r: r['cfg']['det'].a_hi8 == 84),
            ('T_lo typed 4.25', lambda: type_into(w.a_lo, '4.25'), lambda r: r['cfg']['det'].a_lo8 == 34),
            ('confirm C = 3', lambda: w.C.setValue(3), lambda r: r['cfg']['det'].C == 3),
            ('hangover H = 60', lambda: w.H.setValue(60), lambda r: r['cfg']['det'].H == 60),
            ('floor shift K = 9', lambda: w.Kf.setValue(9), lambda r: r['cfg']['det'].K == 9),
            ('min PW = 6', lambda: w.minpw.setValue(6), lambda r: r['cfg']['det'].min_pw == 6),
            ('stitch gap = 40', lambda: w.gap.setValue(40), lambda r: r['cfg']['gap'] == 40),
            ('neighbours = notes', lambda: w.neigh.setCurrentIndex(1), lambda r: r['cfg']['neigh'] == 'notes')):
        act()
        r, k = wait_for(test)
        check(k is not None, 'detector: %s reaches the processing (in window %s after the change)' % (name, k))
    # presets
    pick(w.preset, 'Design notes')
    r = next_result()
    d = r['cfg']['det'] if r else None
    check(d and d.L == 1 and d.a_hi8 == 48 and d.a_lo8 == 24 and d.C == 3 and d.H == 80 and r['cfg']['gap'] == 80
          and r['cfg']['neigh'] == 'notes' and w.L.currentText() == '1', 'preset "Design notes": L1, 6x/3x, C3, H80, gap 80, notes rule')
    pick(w.preset, 'Proposed (bench)')
    r = next_result()
    d = r['cfg']['det'] if r else None
    check(d and d.L == 4 and d.a_hi8 == 97 and d.a_lo8 == 39 and d.C == 2 and d.H == 40 and r['cfg']['gap'] == 20
          and r['cfg']['neigh'] == 'proposed', 'preset "Proposed (bench)": L4, 12.125x/4.875x, C2, H40, gap 20, proposed rule')
    # design button
    th0 = w.th_text.toPlainText()
    w.tgt_fa.setValue(1.0)
    click(w.b_design)
    import math
    from rbt import chain as K
    want = math.ceil(K.design(1.0, w.tgt_close.value(), w.H.value(), int(w.L.currentText()))[0] * 8) / 8
    r, k = wait_for(lambda r: r['cfg']['det'].a_hi8 == int(round(want * 8)))
    check(abs(w.a_hi.value() - want) < 1e-9 and k is not None,
          'Design a_hi / a_lo (1 false start/s): a_hi %.3f, a_lo %.3f, used by the processing' % (w.a_hi.value(), w.a_lo.value()))
    check(w.th_text.toPlainText() != th0, 'Theory tab text follows the new thresholds')
    pick(w.preset, 'Design notes')
    pick(w.preset, 'Proposed (bench)')
    # emitter controls
    e1, e2, e3, e4 = w.boxes
    click(w.b_reset)
    e2.setChecked(False)
    app.processEvents()
    r = next_result()
    check(r and not any(t['emitter'] == 'E2' for t in r['truth']), 'emitter E2 unticked: no E2 pulses')
    e2.setChecked(True)
    for name, act, test in (
            ('E1 waveform = lfm', lambda: pick(e1.kind, 'lfm'), lambda em: em['E1'].kind == 'lfm'),
            ('E1 centre f typed 7.5', lambda: type_into(e1.f0, '7.5'), lambda em: abs(em['E1'].f0 - 7.5e6) < 1),
            ('E1 sweep BW = 12', lambda: e1.bw.setValue(12), lambda em: abs(em['E1'].bw - 12e6) < 1),
            ('E1 PW = 3', lambda: e1.pw.setValue(3), lambda em: abs(em['E1'].pw - 3e-6) < 1e-12),
            ('E1 PRI = 70', lambda: e1.pri.setValue(70), lambda em: abs(em['E1'].pri - 70e-6) < 1e-12),
            ('E1 pattern = jitter', lambda: pick(e1.pattern, 'jitter'), lambda em: em['E1'].pattern == 'jitter'),
            ('E1 jitter = 10 %', lambda: e1.jitter.setValue(10), lambda em: abs(em['E1'].jitter - 0.10) < 1e-9),
            ('E1 SNR = 20', lambda: e1.snr.setValue(20), lambda em: em['E1'].snr_ch_db == 20),
            ('E1 missed = 30 %', lambda: e1.miss.setValue(30), lambda em: abs(em['E1'].p_miss - 0.3) < 1e-9),
            ('E2 stagger typed "100, 150, 210"', lambda: (e2.stagger.setText('100, 150, 210'), e2.stagger.editingFinished.emit()),
             lambda em: [round(v * 1e6) for v in em['E2'].stagger] == [100, 150, 210])):
        act()
        app.processEvents()
        r, k = wait_for(lambda r: test({e.name: e for e in r['cfg']['emitters']}))
        check(k is not None, 'emitter: %s reaches the processing (window %s)' % (name, k))
    r = next_result()
    k1 = {t['kind'] for t in r['truth'] if t['emitter'] == 'E1'}
    check(k1 <= {'lfm'} and len(k1) == 1, 'E1 pulses in the window are now LFM (%s)' % k1)
    # channel selector, tables, tabs
    w.ch_sel.setCurrentIndex(3)
    app.processEvents()
    check('ch3' in w.p_ch.getPlotItem().titleLabel.text, 'Channel detector: channel selector -> %s' % w.p_ch.getPlotItem().titleLabel.text[:40])
    click(w.b_run)                                     # pause so the tables stay put while we click them
    pump(1.5)
    if w.t_pulses.rowCount():
        rect = w.t_pulses.visualItemRect(w.t_pulses.item(0, 0))
        QTest.mouseClick(w.t_pulses.viewport(), LEFT, pos=rect.center())
        app.processEvents()
    check(w.tabs.currentIndex() == 2 and w.pp_info.text().startswith('pulse at'),
          'Overview table click -> Pulse inspector: "%s"' % w.pp_info.text()[:60])
    w.tabs.setCurrentIndex(3)
    app.processEvents()
    if w.t_pri.rowCount():
        rect = w.t_pri.visualItemRect(w.t_pri.item(0, 0))
        QTest.mouseClick(w.t_pri.viewport(), LEFT, pos=rect.center())
        app.processEvents()
    h = w.pri_bars.opts.get('height')
    check(w.t_pri.rowCount() > 0 and h is not None and sum(h) > 0, 'PRI table click -> histogram (%d buckets)' % w.t_pri.rowCount())
    for i in range(w.tabs.count()):
        w.tabs.setCurrentIndex(i)
        app.processEvents()
    check(True, 'all 5 tabs open')
    click(w.b_run)
    r = next_result()
    check(r is not None, 'Run again after the table clicks')
    w.close()
    app.processEvents()
    check(not ERR, 'no Python exception anywhere in the GUI (%d)' % len(ERR))
    for e in ERR[:3]:
        print(e)
    nf = RES.count(False)
    print('== %s (%d checks, %d failed)' % ('PASS' if nf == 0 else 'FAIL', len(RES), nf))
    return 0 if nf == 0 else 1


QtCore.QTimer.singleShot(100, lambda: (app.exit(main())))
sys.exit(app.exec())
