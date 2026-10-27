#!/usr/bin/env python3
"""test_v5_gui.py -- offline gate for the v5 operator window (no USRP). Local only, 2026-10-14.
Runs the REAL generated flowgraph (chan16_v5_operator.py, Qt offscreen) against a fake v5 host on its
own ports (data 6555/6556, metadata 6561, control 6560), then checks:
  1 construction alone (GRC inspecting the block) sends nothing
  2 the controls send exactly the expected v5 commands: thr / gain / bw / freq / ant (any combination,
    incl. a fast burst that must end on the last state) / start / stop / resync; a 2nd press within 1 s
    is ignored
  3 the five status lines are filled from the host metadata (RUN, open channels, LO, restart timing,
    switch byte), and a host byte that differs from the check boxes shows MISMATCH first
  4 every status line fits the label cap (visible at 1366 px)
  5 the GUI receives >= 90 % of the stream (both chains, each checked on its own)
  6 (2026-10-15) every control widget is VISIBLE (not pushed into a Qt toolbar's ">>" overflow) at 1366 and
    1920 px; the gain slider spans 0..31.5 dB
  7 (2026-10-15) the A vs B tab uses the host's pair stream: the lag scan finds lag 0 and the set phase when the
    fake host sends B = A (rotated), finds the exact lag when the fake host delays B, says UNDETERMINED (never
    "lag 0") for a plain carrier, and the channel slider sends "xch <ch>" (also once at start)
  9 (2026-10-15 review) every status label stays visible with its WORST-CASE text (negative control: an over-long
    text must be reported hidden), and the window has no horizontal scroll at 1366 px
  8 (2026-10-15) the two chains' displays are independent: chain B's stream stopped -> chain A keeps updating
Run with the sdr_env python:  /home/avgarde/miniconda3/envs/sdr_env/bin/python v5/grc/test_v5_gui.py
"""
import os, sys, threading, time
import numpy as np
import zmq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
P = {"data_a": 6555, "data_b": 6556, "meta": 6561, "ctl": 6560, "pairs": 6559}
RESULTS = []


def check(ok, what):
    RESULTS.append((bool(ok), what)); print("  %s  %s" % ("PASS" if ok else "FAIL", what), flush=True)


class FakeHost:
    """Publishes a 16-channel stream per chain (a CW at the centre of channel 4, chain B 30 deg ahead),
    S/G/R lines once a second, and answers control commands like rx_channelize_v5."""
    def __init__(self):
        self.ctx = zmq.Context(); self.run = True; self.cmds = []
        self.state = {"thr": 9.0, "gain": 30.0, "bw": 200e3, "lo": 446.10625e6, "sw": None, "running": 1, "xch": 0,
                      "delay": 0, "b_on": True, "pair_kind": "noise"}
        self.lock = threading.Lock()
        self.th = [threading.Thread(target=f, daemon=True) for f in (self._data, self._meta, self._ctl, self._pairs)]
        for t in self.th: t.start()

    def _data(self):
        a = self.ctx.socket(zmq.PUB); a.bind("tcp://127.0.0.1:%d" % P["data_a"])
        b = self.ctx.socket(zmq.PUB); b.bind("tcp://127.0.0.1:%d" % P["data_b"])
        nfr = 182; t0 = time.time(); sent = 0
        while self.run:
            rate = 2.0 * self.state["bw"]              # complex records per second (16 x bw/8)
            due = int((time.time() - t0) * rate / 16)
            if due - sent < nfr: time.sleep(0.002); continue
            x = np.zeros((nfr, 16), np.complex64)
            x[:, 4] = 0.3                                 # CW at the channel centre: phase independent of frame lag
            y = x * np.complex64(np.exp(1j * np.deg2rad(-30.0)))
            x = x + (np.random.randn(nfr, 16) + 1j * np.random.randn(nfr, 16)).astype(np.complex64) * 1e-4
            y = y + (np.random.randn(nfr, 16) + 1j * np.random.randn(nfr, 16)).astype(np.complex64) * 1e-4
            a.send(x.astype(np.complex64).tobytes(), zmq.NOBLOCK)
            if self.state["b_on"]: b.send(y.astype(np.complex64).tobytes(), zmq.NOBLOCK)
            sent += nfr
        a.close(); b.close()

    def _pairs(self):
        """A-B pairs [A,B,...]: A = noise-like signal, B = A delayed by state['delay'] frames, rotated -30 deg"""
        x = self.ctx.socket(zmq.PUB); x.bind("tcp://127.0.0.1:%d" % P["pairs"])
        rng = np.random.default_rng(1); hist = np.zeros(64, np.complex64)
        t0 = time.time(); sent = 0; n = 512
        while self.run:
            due = int((time.time() - t0) * self.state["bw"] / 8.0)
            if due - sent < n: time.sleep(0.002); continue
            if self.state["pair_kind"] == "cw":            # a plain carrier: looks the same at every lag
                t = (sent + np.arange(n)) / (self.state["bw"] / 8.0)
                a = (0.1 * np.exp(2j * np.pi * 1300.0 * t) + 0.001 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))).astype(np.complex64)
            else:
                a = (rng.standard_normal(n) + 1j * rng.standard_normal(n)).astype(np.complex64) * 0.1
            full = np.concatenate([hist, a]); d = int(self.state["delay"])
            b = full[64 - d:64 - d + n] * np.complex64(np.exp(-1j * np.deg2rad(30.0)))
            hist = full[-64:]
            out = np.empty(2 * n, np.complex64); out[0::2] = a; out[1::2] = b
            x.send(out.tobytes(), zmq.NOBLOCK); sent += n
        x.close()

    def _meta(self):
        m = self.ctx.socket(zmq.PUB); m.bind("tcp://127.0.0.1:%d" % P["meta"]); t = 0
        while self.run:
            time.sleep(0.5); t += 1
            with self.lock: s = dict(self.state)
            for rx in (0, 2):
                m.send_string("S %d t=%d running=%d fault=0 rd_err=0 rec_s=%d fc_s=25000 pkts_s=1100 mask=0010 status=0 rb_ovf=0 late=0 "
                              "resync=0 hard_err=0 uhd_ovf=0 uhd_late=0 uhd_err=0 ambiguous=0 rejected=0 stale=0 zsend_err=0 port=%d "
                              "rate=%.0f lo=%.0f gain=%.1f thr_db=%.2f epoch=3 T=12.5" % (rx, t, s["running"], int(2 * s["bw"]),
                              P["data_a"] if rx == 0 else P["data_b"], s["bw"], s["lo"] - 1244, s["gain"], s["thr"]))
            sw = s["sw"]
            m.send_string("R why=ant ok=1 tries=1 start=1 halt_ms=4.10 rate_ms=0.00 tune_ms=0.00 lock_ms=-1.00 lock=-1 reset_ms=1.20 "
                          "sw_ms=2.90 sched_ms=1.10 cmd_to_T_ms=12.40 slack_ms=1.900 margin_ms=5.0 T=12.500000000 T0=12.491000000 "
                          "fc0=40 fc2=40 fc_offset_frames=0.5")
            m.send_string("G t=%d running=%d sw=%s sw_byte=%s restarts=2 failures=0 autos=0 margin_ms=5.0 cmd_to_T=[n=2] off=[n=2] xch=%d"
                          % (t, s["running"], "unknown" if sw is None else (",".join(str(a) for a in range(1, 9) if sw >> (a - 1) & 1) or "none"),
                             "--" if sw is None else "%02x" % sw, s["xch"]))

    def _ctl(self):
        c = self.ctx.socket(zmq.REP); c.bind("tcp://127.0.0.1:%d" % P["ctl"])
        m2 = None
        while self.run:
            if not c.poll(100): continue
            line = c.recv_string(); cmd = line.split(" until=")[0]
            with self.lock:
                self.cmds.append(cmd); f = cmd.split()
                if f[0] == "thr": self.state["thr"] = float(f[2])
                elif f[0] == "gain": self.state["gain"] = float(f[2])
                elif f[0] == "bw": self.state["bw"] = float(f[1])
                elif f[0] == "freq": self.state["lo"] = float(f[1])
                elif f[0] == "ant":
                    self.state["sw"] = 0 if f[1] == "none" else sum(1 << (int(a) - 1) for a in f[1].split(","))
                elif f[0] == "xch": self.state["xch"] = int(f[1])
                elif f[0] == "stop": self.state["running"] = 0
                elif f[0] in ("start", "resync"): self.state["running"] = 1
            time.sleep(0.02)
            c.send_string("OK %s: coherent start at T=12.5 s, command->T 7.10 ms, slack 1.20 ms fc0=25 fc2=25 fc_offset_frames=0.5" % f[0]
                          if f[0] in ("start", "resync", "bw", "freq", "ant") else "OK %s" % cmd)
        c.close()

    def close(self):
        self.run = False
        for t in self.th: t.join(2)
        self.ctx.term()


def main():
    from PyQt5 import Qt
    import chan16_v5_operator as op
    import chan16_v5_operator_v5link as epy
    # 1 construction alone sends nothing (GRC builds one instance to inspect it)
    host = FakeHost()
    b = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % P["ctl"], meta_addr="tcp://127.0.0.1:%d" % P["meta"])
    b.thr = 15.0; b.sw_mask = 3
    time.sleep(0.5)
    check(host.cmds == [], "a constructed (not started) host-link block sends nothing")

    app = Qt.QApplication(sys.argv[:1])
    tb = op.chan16_v5_operator(data_a="tcp://127.0.0.1:%d" % P["data_a"], data_b="tcp://127.0.0.1:%d" % P["data_b"],
                               meta="tcp://127.0.0.1:%d" % P["meta"], ctl="tcp://127.0.0.1:%d" % P["ctl"],
                               pairs="tcp://127.0.0.1:%d" % P["pairs"], rx_a=0, rx_b=2)
    if hasattr(op, "snippets_main_after_init"): op.snippets_main_after_init(tb)   # what main() does after building the window
    tb.start(); tb.show()

    def pump(t):
        t0 = time.time()
        while time.time() - t0 < t: app.processEvents(); time.sleep(0.02)

    def sent_since(n0):
        with host.lock: return list(host.cmds[n0:])

    pump(4.0)
    check(host.cmds[:2] == ["ping", "xch 0"], "the link pings the host and sets the pair channel at start (%s)" % host.cmds[:2])
    # 6 visibility: no control may sit in a toolbar's ">>" overflow
    for W, H in ((1366, 768), (1920, 1080)):
        tb.resize(W, H); hidden = []
        for ti in range(tb.tabs.count()):               # visit every tab: a widget in a hidden tab is not "visible"
            tb.tabs.setCurrentIndex(ti); pump(0.6)
            for t in tb.findChildren(Qt.QToolBar):
                if not t.isVisible():
                    continue                            # toolbar on another tab
                for act in t.actions():
                    w = t.widgetForAction(act)
                    if w is not None and not w.isVisible():   # pushed into the ">>" overflow
                        lab = [c.text() for c in t.findChildren(Qt.QLabel)]
                        hidden.append("tab%d:%s" % (ti, (lab[:1] or ["?"])[0][:30]))
        tb.tabs.setCurrentIndex(0)
        check(not hidden, "every toolbar widget visible at %d px (hidden: %s)" % (W, hidden))
    check(tb._gain_range.min == 0 and tb._gain_range.max == 31.5, "gain slider spans 0..31.5 dB (SBX range)")
    # 9 worst-case label texts: the widest text each line's cap allows (all "M") must stay visible at 1366 px
    import chan16_v5_operator_probe_a as pmod
    tb.resize(1366, 768)
    # each label's probe thread rewrites it 2-4 times a second from this source; forcing the SOURCE for the whole check
    # keeps the test text on screen (2026-10-27: setting the label alone lost it to the probe after ~0.5 s, so the
    # worst-case check measured the normal text and the negative control passed or failed on timing)
    SRC = {"set_st": (tb.v5link, "status"), "set_rs": (tb.v5link, "restart"), "set_sw": (tb.v5link, "switch"),
           "set_al": (tb.v5link, "alerts"), "set_ev": (tb.v5link, "last_msg"), "set_pl_a": (tb.probe_a, "line"),
           "set_pl_b": (tb.probe_b, "line"), "set_xs": (tb.xcorr, "summary")}
    held = []                                           # setters whose label did NOT show the test text at check time
    def label_hidden(setter, text, tab):
        obj, name = SRC[setter]; lab = getattr(tb, "_lbl_%s_label" % setter[4:])
        saved = vars(obj).get(name)
        setattr(obj, name, lambda *a, **k: text)
        try:
            tb.tabs.setCurrentIndex(tab); getattr(tb, setter)(text); pump(1.2)
            if lab.text() != text: held.append(setter)
            hid = []
            for t in tb.findChildren(Qt.QToolBar):
                if not t.isVisible(): continue
                for act in t.actions():
                    w = t.widgetForAction(act)
                    if w is not None and not w.isVisible(): hid.append(t)
        finally:
            if saved is None: delattr(obj, name)
            else: setattr(obj, name, saved)
        return hid
    import chan16_v5_operator_xcorr as xmod
    bad = []
    for setter, tab in (("set_st", 0), ("set_rs", 0), ("set_sw", 0), ("set_al", 0), ("set_ev", 0)):
        if label_hidden(setter, epy.cap("M" * 400), tab): bad.append(setter)
    for setter in ("set_pl_a", "set_pl_b"):
        if label_hidden(setter, pmod.cap("M" * 400), 0): bad.append(setter)
    if label_hidden("set_xs", xmod.cap("M" * 400), 2): bad.append("set_xs")
    check(not bad and not held, "every status label visible with its worst-case (capped, all-M) text at 1366 px "
          "(hidden: %s, text replaced before the check: %s)" % (bad, held))
    for setter in ("set_st", "set_rs", "set_sw", "set_al", "set_ev", "set_pl_a", "set_pl_b", "set_xs"): getattr(tb, setter)("")
    tb.tabs.setCurrentIndex(0); pump(0.8)
    hs = tb.top_scroll.horizontalScrollBar()
    check(hs.maximum() == 0, "no horizontal scroll at 1366 px (scroll range %d px)" % hs.maximum())
    pump(3.0)
    xs = tb.xcorr.summary(); lst = tb.xcorr.last()
    check(lst is not None and lst[1] == 0 and lst[0].startswith("SAME FRAME") and lst[2] > -1.0 and abs(lst[3] - 30.0) < 3.0,
          "pair stream aligned (fake B = A rotated): SAME FRAME, coherence > -1 dB, phase +30: " + xs)
    with host.lock: host.state["delay"] = 3
    pump(3.0); lst = tb.xcorr.last()
    check(lst is not None and lst[1] == -3, "fake B delayed 3 frames -> OFFSET -3: " + tb.xcorr.summary())
    with host.lock: host.state["pair_kind"] = "cw"     # negative control for the review's blocker: a carrier, B 3 frames late
    pump(3.0); lst = tb.xcorr.last()
    check(lst is not None and lst[1] is None and lst[0].startswith("UNDETERMINED"), "plain carrier, B 3 frames late -> UNDETERMINED, not lag 0: " + tb.xcorr.summary())
    with host.lock: host.state["delay"] = 0; host.state["pair_kind"] = "noise"
    L = tb.v5link
    st = L.status()
    check(st.startswith("RUN") and "rx0 run 400k/s" in st and "thr" in st and "...4" in st and "LO 446.105" in st, "status line from the host: " + st)
    check("nothing sent yet" in L.switch(), "switch line before any selection: " + L.switch())
    rs = L.restart()
    check(rs.startswith("last restart ant: command->T 12.40 ms, slack 1.900 ms, switch 2.90 ms, chain offset 0.5 frames"), "restart line: " + rs)

    n0 = len(host.cmds)
    tb.set_thr(12.0); tb.set_gain(20.0); pump(1.0)
    tb.set_bw(400e3); pump(1.0)
    tb.set_freq_mhz(446.2); pump(1.0)
    check(sent_since(n0) == ["thr all 12.00", "gain all 20.0", "bw 400000", "freq 446200000"],
          "controls -> exactly the v5 commands: %s" % sent_since(n0))

    n0 = len(host.cmds)
    tb.set_sel(5); pump(1.0)
    check(sent_since(n0) == ["xch 5"] and host.state["xch"] == 5, "channel slider 5 -> xch 5 (%s)" % sent_since(n0))
    n0 = len(host.cmds)
    tb.set_a2(1); pump(0.8); tb.set_a3(1); pump(0.8)
    got = sent_since(n0)
    check(got == ["ant 2", "ant 2,3"], "antenna boxes 2 then 3 -> ant 2, ant 2,3 (%s)" % got)
    pump(1.5)
    sw = L.switch()
    check(sw.startswith("antenna switch: antennas 2,3 -> Y1,Y2 high (byte 06)"), "switch line follows the host byte: " + sw)

    n0 = len(host.cmds)                                   # fast random burst: the last state must win
    import random
    rnd = random.Random(7); state = {a: 0 for a in range(1, 9)}; state[2] = state[3] = 1
    for _ in range(25):
        a = rnd.randint(1, 8); state[a] ^= 1; getattr(tb, "set_a%d" % a)(state[a])
    pump(3.0)
    want = sum(1 << (a - 1) for a in range(1, 9) if state[a])
    last = sent_since(n0)[-1] if sent_since(n0) else ""
    exp = "ant " + (",".join(str(a) for a in range(1, 9) if state[a]) or "none")
    check(last == exp, "random burst of 25 clicks ends on the boxes' state: %s (sent %d)" % (last, len(sent_since(n0))))
    pump(1.5)
    check(int(host.state["sw"]) == want and "byte %02x" % want in L.switch(), "host byte == boxes after the burst: " + L.switch())

    with host.lock: host.state["sw"] = want ^ 0x80          # the host reports another byte -> MISMATCH first
    pump(1.5)
    check(L.switch().startswith("MISMATCH"), "host byte != boxes -> MISMATCH first: " + L.switch())
    with host.lock: host.state["sw"] = want
    pump(1.2)

    n0 = len(host.cmds)
    tb.set_btn_resync(1); pump(0.1); tb.set_btn_resync(0); pump(0.2); tb.set_btn_resync(1); pump(0.1); tb.set_btn_resync(0)
    pump(1.5)
    tb.set_btn_stop(1); pump(0.1); tb.set_btn_stop(0); pump(1.2)
    tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(1.5)
    check(sent_since(n0) == ["resync", "stop", "start"], "buttons: resync (2nd press within 1 s ignored), stop, start: %s" % sent_since(n0))
    check("command->T" in L.last_msg() or "start" in L.last_msg(), "last-command line: " + L.last_msg())

    host.state["bw"] = 400e3
    pump(4.0)
    fr = L._rx_fraction()
    check(fr is not None and fr >= 0.9, "GUI receives >= 90 %% of the stream: %s" % (None if fr is None else "%.0f %%" % (100 * fr)))
    al = L.alerts()
    check(al.startswith("OK"), "alerts: no disagreement: " + al)
    pa, pb = tb.probe_a.line(), tb.probe_b.line()
    check("loudest ch4" in pa and "loudest ch4" in pb and "TOO SLOW" not in pa + pb and len(pa) <= 60, "chain probes: " + pa + " | " + pb)
    # 8 independence: stop chain B's stream; chain A's display path must keep running
    n_a0 = sum(k for _, k in tb.probe_a._win)
    with host.lock: host.state["b_on"] = False
    pump(4.0)
    fa = tb.probe_a.fraction(); lb = tb.probe_b.line()
    check(fa is not None and fa >= 0.9 and "NO DATA" in lb, "chain B stopped: chain A still at %.0f%%, B says: %s" % (100 * (fa or 0), lb))
    with host.lock: host.state["b_on"] = True
    # negative control LAST (an overflowed toolbar label stays hidden): an over-long label must be reported hidden
    del held[:]; neg = label_hidden("set_pl_a", "M" * 200, 0)
    check(bool(neg) and not held, "negative control: an over-long chain label IS reported hidden by the visibility check"
          " (text replaced before the check: %s)" % held)
    for fn in ("status", "restart", "switch", "alerts", "last_msg"):
        t = getattr(L, fn)()
        check(epy.fits(t) if hasattr(epy, "fits") else (len(t) <= epy.MAXLEN + 3 and sum(epy._px(c) for c in t) <= epy.MAXPX + 20),
              "%s line fits the label cap (%d chars)" % (fn, len(t)))
    tb.stop(); tb.wait(); host.close()
    bad = sum(1 for ok, _ in RESULTS if not ok)
    print("test_v5_gui: %d checks, %d failed -> %s" % (len(RESULTS), bad, "FAIL" if bad else "PASS"), flush=True)
    sys.stdout.flush(); os._exit(1 if bad else 0)   # GR probe threads must not abort Python at teardown


if __name__ == "__main__":
    main()
