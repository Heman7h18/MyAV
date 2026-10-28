#!/usr/bin/python3
"""test_mondf_gui.py -- offline gate for the MON / DF window chan16_v5_mondf.py (no USRP). Local only, 2026-10-28.
Runs the REAL generated flowgraph (Qt offscreen, system GNU Radio 3.10.12) against a fake host on its own ports
(metadata 6561, control 6560, pairs 6559, data 6555/6556) and checks:
  1 a constructed host-link block sends nothing; the started window sends nothing until a control changes
    (a hidden second copy of the window must never change the host)
  2 MODE: host COH vs GUI DF is shown as an alert; MON / DF / APPLY MODE send the exact host commands
  3 MON: chain B's LO / chain A's BW go to that chain only; Scan A sends the look list converted MHz:kHz:s ->
    Hz:Hz:ms; a new list while scanning is re-sent; Scan off sends "look 0 off"
  4 DF: chain A's LO / BW go to every chain ("all"); chain B's controls send NOTHING
  5 start telemetry from a "T" line: every tick printed, margin after the last read-back, VERDICT; a late read-back
    and a late-command error each turn the verdict to NOT PROVEN (negative controls)
  6 the look line follows the host's "L" lines
  7 option D on the pair stream: B delayed by +20 ns -> the timing label reads +20 ns within its error; a CW carrier
    -> UNDETERMINED (never a number)
  8 every label of every tab stays visible with its worst-case (capped, all-M) text at 1366 px, an over-long text IS
    reported hidden (negative control), and there is no horizontal scroll
Run:  /usr/bin/python3 v5/grc/test_mondf_gui.py
"""
import os, re, sys, threading, time
import numpy as np
import zmq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
P = {"data_a": 6555, "data_b": 6556, "meta": 6561, "ctl": 6560, "pairs": 6559}
FS = 25000.0                                         # pair (channel) rate at 200 kS/s
RESULTS = []


def check(ok, what):
    RESULTS.append((bool(ok), what)); print("  %s  %s" % ("PASS" if ok else "FAIL", what), flush=True)


class FakeHost:
    def __init__(self):
        self.ctx = zmq.Context(); self.run = True; self.cmds = []; self.lock = threading.Lock()
        self.state = {"mode": "COH", "pair_kind": "delay", "tau": 20e-9, "T": None, "L": None,
                      "S_T": "2929.847194145", "S_T2": None, "running": 1}   # S_T = the GOOD_T start (585969438829 ticks)
        rng = np.random.default_rng(3); n = 1 << 18
        s = np.convolve(rng.standard_normal(n) + 1j * rng.standard_normal(n), np.ones(4) / 4, "same")
        f = np.fft.fftfreq(n, 1.0 / FS)
        self.A = (0.1 * s).astype(np.complex64)
        self.B = (0.1 * np.fft.ifft(np.fft.fft(s) * np.exp(-2j * np.pi * f * self.state["tau"])) * np.exp(0.7j)).astype(np.complex64)
        self.th = [threading.Thread(target=f, daemon=True) for f in (self._meta, self._ctl, self._pairs)]
        for t in self.th: t.start()

    def _pairs(self):
        x = self.ctx.socket(zmq.PUB); x.bind("tcp://127.0.0.1:%d" % P["pairs"])
        t0 = time.time(); sent = 0; n = 1024; N = len(self.A)
        while self.run:
            due = int((time.time() - t0) * FS)
            if due - sent < n: time.sleep(0.002); continue
            k = sent % (N - n)
            if self.state["pair_kind"] == "cw":
                t = (sent + np.arange(n)) / FS
                a = (0.1 * np.exp(2j * np.pi * 1300.0 * t)).astype(np.complex64); b = a * np.complex64(np.exp(0.3j))
            else:
                a, b = self.A[k:k + n], self.B[k:k + n]
            out = np.empty(2 * n, np.complex64); out[0::2] = a; out[1::2] = b
            x.send(out.tobytes(), zmq.NOBLOCK); sent += n
        x.close()

    def _meta(self):
        m = self.ctx.socket(zmq.PUB); m.bind("tcp://127.0.0.1:%d" % P["meta"]); t = 0
        while self.run:
            time.sleep(0.5); t += 1
            with self.lock: s = dict(self.state)
            for rx in (0, 2):
                m.send_string("S %d t=%d running=%d fault=0 rd_err=0 rec_s=400000 fc_s=25000 pkts_s=1100 mask=0010 status=0 rb_ovf=0 "
                              "late=0 resync=0 hard_err=0 uhd_ovf=0 uhd_late=0 uhd_err=0 ambiguous=0 rejected=0 stale=0 zsend_err=0 "
                              "port=%d rate=200000 lo=446105006 gain=30.0 thr_db=9.00 epoch=3 T=%s look=%s" %
                              (rx, t, s["running"], P["data_a"] if rx == 0 else P["data_b"],
                               s["S_T2"] if (rx == 2 and s["S_T2"]) else s["S_T"], "1/5" if (rx == 2 and s["L"]) else "-1/0"))
            m.send_string("G t=%d mode=%s running=1 want=1 sw=none sw_byte=00 restarts=2 failures=0 autos=0 margin_ms=5.0 "
                          "cmd_to_T=[n=2] off=[n=2] xch=0" % (t, s["mode"]))
            if s["T"]: m.send_string(s["T"])
            if s["L"]: m.send_string(s["L"])

    def _ctl(self):
        c = self.ctx.socket(zmq.REP); c.bind("tcp://127.0.0.1:%d" % P["ctl"])
        while self.run:
            if not c.poll(100): continue
            cmd = c.recv_string().split(" until=")[0]
            with self.lock:
                self.cmds.append(cmd); f = cmd.split()
                if f[:1] == ["mode"]: self.state["mode"] = f[1].upper()
            c.send_string("OK %s" % cmd)
        c.close()

    def close(self):
        self.run = False
        for t in self.th: t.join(2)
        self.ctx.term()


GOOD_T = ("T rid=7 ok=1 mode=DF why=resync tries=1 T_ticks=585969438829 sent_after_tick=585969437903 "
          "in_radio_by=Radio_0:585969438012,Radio_1:585969438020 late_err=0 lo=rx0:446105006,rx2:446105006 "
          "rate=rx0:200000,rx2:200000 fc0=41 fc2=41 fc_offset_frames=0.0")


def main():
    from PyQt5 import Qt
    import chan16_v5_mondf as op
    import chan16_v5_mondf_v5link as epy
    import chan16_v5_mondf_tdelay as tdm
    host = FakeHost()
    b = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % P["ctl"], meta_addr="tcp://127.0.0.1:%d" % P["meta"])
    b.thr = 15.0; b.op_mode = 1; b.scan_a = 1
    time.sleep(0.5)
    check(host.cmds == [], "1 a constructed (not started) host-link block sends nothing")

    app = Qt.QApplication(sys.argv[:1])
    tb = op.chan16_v5_mondf(data_a="tcp://127.0.0.1:%d" % P["data_a"], data_b="tcp://127.0.0.1:%d" % P["data_b"],
                            meta="tcp://127.0.0.1:%d" % P["meta"], ctl="tcp://127.0.0.1:%d" % P["ctl"],
                            pairs="tcp://127.0.0.1:%d" % P["pairs"], rx_a=0, rx_b=2)
    if hasattr(op, "snippets_main_after_init"): op.snippets_main_after_init(tb)
    tb.start()
    if hasattr(tb, "flowgraph_started"): tb.flowgraph_started.set()
    tb.show(); tb.resize(1366, 768)

    def pump(t):
        t0 = time.time()
        while time.time() - t0 < t: app.processEvents(); time.sleep(0.02)

    def do(fn, *a, wait=1.0):
        with host.lock: n0 = len(host.cmds)
        fn(*a); pump(wait)
        with host.lock: return host.cmds[n0:]

    pump(3.0)
    check(host.cmds == [], "1 the started window sends nothing while no control changes (got %s)" % host.cmds)
    al = tb.v5link.alerts()
    check("MODE host COH != GUI DF" in al, "2 host mode differs from the GUI -> alert (%s)" % al[:60])
    got = do(tb.set_op_mode, 1)
    check(got == ["mode mon"], "2 Mode MON -> 'mode mon' (%s)" % got)
    got = do(tb.set_freq_mhz_b, 433.92)
    check(got == ["freq 2 433920000"], "3 MON: LO B -> chain 2 only (%s)" % got)
    got = do(tb.set_bw_khz_a, 1000)
    check(got == ["bw 0 1000000"], "3 MON: BW A -> chain 0 only (%s)" % got)
    got = do(tb.set_scan_a, 1)
    want = "look 0 420000000:200000:2000,446006000:200000:2000,450000000:200000:2000,451000000:200000:2000,1090000000:2000000:2000"
    check(got == [want], "3 Scan A -> the default look list in Hz:Hz:ms (%s)" % got)
    got = do(tb.set_look_a, "446.10625:200:1")
    check(got == ["look 0 446106250:200000:1000"], "3 a new list while scanning is re-sent (%s)" % got)
    got = do(tb.set_look_b, "881.5:5000:2")
    check(got == [], "3 a list whose scan box is off is NOT sent (%s)" % got)
    got = do(tb.set_scan_a, 0)
    check(got == ["look 0 off"], "3 Scan A off -> 'look 0 off' (%s)" % got)
    got = do(tb.set_op_mode, 2)
    check(got == ["mode df 446106250 1000000"], "2 Mode DF -> 'mode df <LO A> <BW A>' (%s)" % got)
    got = do(tb.set_freq_mhz_a, 446.5)
    check(got == ["freq all 446500000"], "4 DF: LO A -> every chain (%s)" % got)
    got = do(tb.set_bw_khz_a, 200)
    check(got == ["bw all 200000"], "4 DF: BW A -> every chain (%s)" % got)
    got = do(tb.set_freq_mhz_b, 450.0) + do(tb.set_bw_khz_b, 500)
    check(got == [], "4 DF: chain B's LO / BW send nothing (%s)" % got)
    got = do(tb.set_btn_mode, 1, wait=0.3) + do(tb.set_btn_mode, 0)
    check(got == ["mode df 446500000 200000"], "2 APPLY MODE re-sends the mode (%s)" % got)
    pump(1.5)
    check("MODE host" not in tb.v5link.alerts(), "2 host and GUI in the same mode -> no mode alert")

    # 5 start telemetry
    host.state["T"] = GOOD_T; pump(2.5)
    L = tb.v5link
    t = [getattr(L, "tel%d" % i)() for i in range(1, 7)]
    check(not any(x.endswith("...") for x in t), "5 no telemetry line is cut by the label cap (%s)" % [x[-25:] for x in t if x.endswith("...")])
    check("restart #7" in t[0] and "DF" in t[0], "5 telemetry line 1: restart number and mode (%s)" % t[0][:50])
    check("585,969,437,903" in t[1], "5 telemetry: tick read before the start commands (%s)" % t[1][:60])
    check("Radio_0 tick 585,969,438,012" in t[2] and "Radio_1 tick 585,969,438,020" in t[2], "5 telemetry: each radio's read-back tick")
    check("585,969,438,829" in t[3] and "809 ticks" in t[3] and "4.045 us" in t[3] and "late errors: 0" in t[3],
          "5 telemetry: T, margin 809 ticks = 4.045 us after the last read-back, 0 late errors (%s)" % t[3][:90])
    check("rx0 41" in t[4] and "rx2 41" in t[4] and "offset 0.0" in t[4], "5 telemetry: frame counters + offset")
    check(t[5].startswith("VERDICT: same T to all, all in time") and "option C" in t[5], "5 verdict for a good start (%s)" % t[5][:60])
    check(tb._lbl_tel6_label.text().startswith("VERDICT"), "5 the verdict reaches its label on screen")
    host.state["T"] = GOOD_T.replace("Radio_1:585969438020", "Radio_1:585969438900"); pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: NOT PROVEN") and "late" in v, "5 negative: a radio read back after T -> NOT PROVEN (%s)" % v[:70])
    host.state["T"] = GOOD_T.replace("late_err=0", "late_err=1"); pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: NOT PROVEN") and "late-command" in v, "5 negative: a late-command error -> NOT PROVEN")
    host.state["T"] = GOOD_T.replace("fc_offset_frames=0.0", "fc_offset_frames=3.0"); pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: NOT PROVEN") and "offset" in v, "5 negative: frame counters 3 frames apart -> NOT PROVEN")
    host.state["T"] = ("T rid=8 ok=0 mode=DF why=resync tries=1 T_ticks=585969438829 sent_after_tick=585969437903 "
                       "in_radio_by=Radio_0:585969438012,Radio_1:585969438020 late_err=0 lo=rx0:1,rx2:1 rate=rx0:1,rx2:1 "
                       "fc0=25 fc2=0 START_NOT_SEEN_rx2"); pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: NOT PROVEN") and "NOT seen" in v and "did not start" in v and "no frame offset" in v,
                        "5 negative (review B1): chain B never started (ok=0, fc2=0, no offset) -> NOT PROVEN (%s)" % v[:90])
    host.state["T"] = GOOD_T.replace("tries=1", "tries=2").replace("late_err=0", "late_err=1"); pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: same T"), "5 a late error from an ABORTED try (tries 2) does not fail the start (%s)" % v[:50])
    check("incl. 1 aborted tries" in L.tel4(), "5 ... and the T line says the late error came from the aborted try")
    host.state["T"] = GOOD_T

    # 6 look line
    host.state["L"] = "L 2 idx=1 n=5 lo=446006000 rate=200000 dwell_ms=2000 T=15.2 ok=1"; pump(1.5)
    lk = L.looks()
    check("rx2 look 2/5 446.006 MHz 200 kHz dwell 2 s" in lk and "rx0: no look list" in lk, "6 look line from the host's L lines (%s)" % lk)
    v = L.tel6(); check(v.startswith("VERDICT: n/a") and "rx2 hopped" in v, "6 (review S6) a MON hop after the start -> verdict n/a, not PASS (%s)" % v[:70])
    host.state["L"] = None; host.state["T"] = GOOD_T.replace("rid=7", "rid=9"); pump(1.5)
    check(L.tel6().startswith("VERDICT: same T"), "6 the next coherent start gives a verdict again")
    # review 2, S-C / S-D: the verdict follows the live S lines even when an R / L line was lost
    host.state["S_T2"] = "2931.000000000"; pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: n/a") and "rx2 now runs from another start" in v,
                        "6 (review 2) rx2 restarted alone, its R / L line LOST -> n/a from the S line's T (%s)" % v[:70])
    host.state["S_T2"] = None; host.state["running"] = 0; pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: n/a") and "stopped" in v, "6 (review 2) STOP after the start -> n/a, not PASS (%s)" % v[:60])
    host.state["running"] = 1; host.state["T"] = GOOD_T.replace("lo=rx0:446105006,rx2:446105006", "lo=rx0:446105006,rx2:433920000"); pump(1.5)
    v = L.tel6(); check(v.startswith("VERDICT: NOT PROVEN") and "different LOs" in v, "6 (review 2) DF start with two different LOs -> NOT PROVEN")
    host.state["T"] = GOOD_T; pump(1.5)

    # 7 option D
    pump(5.0)
    td = tb.tdelay.summary(); m = re.search(r"delay ([+-][0-9.]+) \+- ([0-9.]+) ns", td)
    ok = m is not None and abs(float(m.group(1)) - 20.0) <= max(4 * float(m.group(2)), 3.0)
    check(ok, "7 option D: B delayed +20 ns -> %s" % td)
    host.state["pair_kind"] = "cw"; pump(6.0)
    td = tb.tdelay.summary()
    check("UNDETERMINED" in td, "7 option D: a CW carrier -> UNDETERMINED, never a number (%s)" % td[:70])
    host.state["pair_kind"] = "delay"

    # 8 visibility, worst-case texts (the probe's SOURCE is forced so the probe thread cannot replace the text)
    SRC = {"tel%d" % i: (L, "tel%d" % i) for i in range(1, 7)}
    SRC.update({"td": (tb.tdelay, "summary"), "lks": (L, "looks"), "st": (L, "status"), "rs": (L, "restart"),
                "sw": (L, "switch"), "al": (L, "alerts"), "ev": (L, "last_msg")})
    held = []
    def label_hidden(var, text, tab):
        obj, name = SRC[var]; lab = getattr(tb, "_lbl_%s_label" % var)
        saved = vars(obj).get(name)
        setattr(obj, name, lambda *a, **k: text)
        try:
            tb.tabs.setCurrentIndex(tab); getattr(tb, "set_" + var)(text); pump(1.2)
            if lab.text() != text: held.append(var)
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
    bad = [v for v, tab in [("tel%d" % i, 3) for i in range(1, 7)] + [("td", 3), ("lks", 3), ("st", 0), ("rs", 0),
           ("sw", 0), ("al", 0), ("ev", 0)] if label_hidden(v, (tdm if v == "td" else epy).cap("M" * 400), tab)]
    check(not bad and not held, "8 every label visible with its worst-case text at 1366 px (hidden %s, replaced %s)" % (bad, held))
    hidden = []
    for ti in range(tb.tabs.count()):
        tb.tabs.setCurrentIndex(ti); pump(0.6)
        for t in tb.findChildren(Qt.QToolBar):
            if not t.isVisible(): continue
            for act in t.actions():
                w = t.widgetForAction(act)
                if w is not None and not w.isVisible(): hidden.append("tab%d" % ti)
    check(not hidden, "8 every control widget visible on every tab at 1366 px (%s)" % hidden)
    tb.tabs.setCurrentIndex(0); pump(0.8)
    check(tb.top_scroll.horizontalScrollBar().maximum() == 0, "8 no horizontal scroll at 1366 px")
    del held[:]; neg = label_hidden("tel6", "M" * 200, 3)
    check(bool(neg) and not held, "8 negative control: an over-long telemetry text IS reported hidden")
    # (review) DF -> MON: chain B's own LO / BW are re-sent (the host still has A's on B)
    got = do(tb.set_freq_mhz_b, 433.92) + do(tb.set_op_mode, 1, wait=1.5)
    check(got == ["mode mon", "freq 2 433920000", "bw 2 500000"], "2 DF -> MON re-sends B's own LO and BW (%s)" % got)
    tb.stop(); tb.wait(); host.close()
    nbad = sum(1 for ok, _ in RESULTS if not ok)
    print("test_mondf_gui: %d checks, %d failed -> %s" % (len(RESULTS), nbad, "FAIL" if nbad else "PASS"), flush=True)
    sys.stdout.flush(); os._exit(1 if nbad else 0)


if __name__ == "__main__":
    main()
