#!/usr/bin/python3
"""capture_gui_tabs.py -- screenshots of the _indiv operator GUI's tabs from a second, hidden instance.

Builds chan16_v5_operator_indiv (the same generated flowgraph HemP runs) on Qt's offscreen platform, subscribed to
the same live host streams, and saves every --every seconds a PNG of each requested tab (QWidget.grab()). The
_indiv host link sends a command only when a GUI control changes; nothing here changes a control, so this instance
sends the host nothing (offline GUI test 2026-10-27: 0 commands in 4 s after start).
Run with system python3 (GNU Radio 3.10.12), no conda:
    /usr/bin/python3 v5/tools/capture_gui_tabs.py --out DIR --secs 300 --every 5 --tabs 0,2
"""
import argparse, os, sys, time
os.environ["QT_QPA_PLATFORM"] = "offscreen"
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True); ap.add_argument("--secs", type=float, default=300)
ap.add_argument("--every", type=float, default=5.0); ap.add_argument("--tabs", default="0,2")
ap.add_argument("--size", default="1600x1750")
o = ap.parse_args(); os.makedirs(o.out, exist_ok=True)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "grc"))
from PyQt5 import Qt, QtCore
import chan16_v5_operator_indiv as op

app = Qt.QApplication(sys.argv[:1])
tb = op.chan16_v5_operator_indiv()
if hasattr(op, "snippets_main_after_init"): op.snippets_main_after_init(tb)
tb.start()
if hasattr(tb, "flowgraph_started"): tb.flowgraph_started.set()   # GR 3.10.12: the label probes wait for it (main() sets it)
tb.show()
w, h = (int(v) for v in o.size.split("x")); tb.resize(w, h)
tabs = [int(t) for t in o.tabs.split(",")]; names = {i: tb.tabs.tabText(i) for i in tabs}
t0 = time.time(); log = open(os.path.join(o.out, "captures.tsv"), "a")

def pump(sec):
    t = time.time()
    while time.time() - t < sec: app.processEvents(); time.sleep(0.02)

pump(4.0)
n = 0
while time.time() - t0 < o.secs:
    stamp = time.strftime("%H%M%S")
    for i in tabs:
        tb.tabs.setCurrentIndex(i); pump(0.6)
        f = os.path.join(o.out, "%s_tab%d.png" % (stamp, i + 1))
        tb.grab().save(f); log.write("%.3f\t%s\ttab%d\t%s\n" % (time.time(), os.path.basename(f), i + 1, names[i])); log.flush(); n += 1
    nxt = time.time() + o.every - 0.6 * len(tabs)
    while time.time() < nxt: app.processEvents(); time.sleep(0.02)
print("captured %d PNGs in %s" % (n, o.out), flush=True)
tb.stop(); tb.wait(); os._exit(0)   # GR 3.10 + Qt can crash at interpreter teardown: exit at once
