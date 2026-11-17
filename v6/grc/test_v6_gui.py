#!/usr/bin/env python3
"""test_v6_gui.py -- offline gate for the v6 operator window (no USRP, no real host). 2026-11-17.
Runs the REAL generated flowgraph (chan4_v6_operator.py, Qt offscreen) against a fake rx_channelize_v6 on its own
ports (control 6590, metadata 6591, channels 6600..6615 -- never the real host's 5590 / 5591 / 5600..5615), then checks:
  1 a constructed (not started) link block sends nothing
  2 the GUI subscribes ONLY the selected channel of each lane; a channel change moves the subscription
  3 status / start-proof / alert lines filled from S / T / G / E lines; host silence is reported
  4 controls -> exactly the v6 host commands (DF: no lane number; LO B refused here; BW out of range refused here;
    2nd button press within 1 s ignored); MON: lane numbers sent
  5 displays follow the host's LO / BW (S line), channel centre = LO + k x BW/4
  6 the channel stream arrives in full below the rate cap and is cut to the cap above it
  7 open % vectors flow to the activity tab (4 per second)
  8 every control and label visible at 1366 and 1920 px, worst-case label text too, no horizontal scroll;
    negative control: an over-long label IS reported hidden
  9 (review 2026-11-17) View off by default = no subscription; host ERR -> Alerts + the value can be sent again;
    RB_FAULT only on new bits; MON start proof per lane; single-lane host; no host -> refused at once, stop() fast;
    sc16 decoding; fc32 / sc16 mismatch reported
Run with the SYSTEM python (GR 3.10.12):  /usr/bin/python3 v6/grc/test_v6_gui.py
"""
import os, sys, threading, time
import numpy as np
import zmq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
CTL, META, ZB = 6590, 6591, 6600
LANES = (0, 2)
RESULTS = []


def check(ok, what):
    RESULTS.append((bool(ok), what)); print("  %s  %s" % ("PASS" if ok else "FAIL", what), flush=True)


class FakeHost:
    """XPUB per (lane, channel) like rx_channelize_v6: sends ONLY while subscribed; lane 0 ch1 and lane 2 ch3 carry
    a tone (amplitude 0.25 = -12 dBFS), every channel low noise. S lines 1/s, T + G lines per start, control REP."""
    def __init__(self, mode="df"):
        self.ctx = zmq.Context(); self.run = True; self.cmds = []; self.subev = []; self.mode = mode
        self.lock = threading.Lock(); self.meta_on = True
        self.st = {l: {"lo": 446.10625e6, "bw": 1e6, "running": 1, "seq_gaps": 0, "fault": 2 if l == 0 else 0} for l in LANES}
        self.T = 1000; self.pending = []
        self.th = [threading.Thread(target=f, daemon=True) for f in (self._data, self._meta, self._ctl)]
        for t in self.th: t.start()

    def _data(self):
        socks = {}
        for l in LANES:
            for c in range(4):
                s = self.ctx.socket(zmq.XPUB); s.setsockopt(zmq.LINGER, 0); s.bind("tcp://127.0.0.1:%d" % (ZB + 4 * l + c))
                socks[(l, c)] = s
        subs = {k: 0 for k in socks}; t0 = time.time(); sent = 0; n = 1000; rng = np.random.default_rng(3)
        while self.run:
            for k, s in socks.items():
                while True:
                    try: m = s.recv(zmq.NOBLOCK)
                    except zmq.Again: break
                    if m and m[0] in (0, 1):
                        subs[k] += 1 if m[0] == 1 else -1
                        with self.lock: self.subev.append((ZB + 4 * k[0] + k[1], m[0]))
            rate = self.st[0]["bw"] / 2.0
            if rate != getattr(self, "_r", rate): t0 = time.time(); sent = 0
            self._r = rate
            due = int((time.time() - t0) * rate)
            if due - sent < n: time.sleep(0.001); continue
            t = (sent + np.arange(n)) / rate
            for (l, c), s in socks.items():
                if subs[(l, c)] <= 0: continue
                x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 1e-3
                if (l, c) in ((0, 1), (2, 3)): x = x + 0.25 * np.exp(2j * np.pi * 0.1 * rate * t)
                s.send(x.astype(np.complex64).tobytes(), zmq.NOBLOCK)
            sent += n
        for s in socks.values(): s.close()

    def start_lines(self, why):
        self.T += 1000; T = self.T; out = []
        if self.mode == "mon":                         # MON: each lane its own group; lane 2 fails its proof
            for i, l in enumerate(LANES):
                T += 7
                bad = "-" if l == 0 else " late t_used!=T"
                out.append("T %d why=%s T=%d vita_first=%d t_first=%d t_rel=%d sync=0x6 sync2=0x0 fault=0 n=200 step=7ff00000 lo_half=1 gmask=%x bad=%s"
                           % (l, why, T, T + 1, 9000 + 50 * i, 500 + 50 * i, 1 << l, bad))
                out.append("G start why=%s lanes=%x T=%d cmd_slack_ms=30.100 proof=%s" % (why, 1 << l, T, "PASS" if l == 0 else "FAIL lane2: late t_used!=T"))
            return out
        for i, l in enumerate(LANES):
            out.append("T %d why=%s T=%d vita_first=%d t_first=%d t_rel=500 sync=0x6 sync2=0x0 fault=0 n=200 step=7ff00000 lo_half=1 gmask=5 bad=-"
                       % (l, why, T, T + 1, 9000 + 21 * i))
        out.append("G start why=%s lanes=5 T=%d cmd_slack_ms=30.100 proof=PASS" % (why, T))
        return out

    def _meta(self):
        p = self.ctx.socket(zmq.PUB); p.setsockopt(zmq.LINGER, 0); p.bind("tcp://127.0.0.1:%d" % META)
        time.sleep(1.0); tick = 0
        with self.lock: self.pending += self.start_lines("start")
        while self.run:
            with self.lock:
                q, self.pending = self.pending, []
            for ln in q: p.send_string(ln)
            if self.meta_on:
                for l in LANES:
                    s = self.st[l]
                    p.send_string("S %d t=%d running=%d pkts_s=12000 words_s=4000000 gbps=0.140 mask=%s open=100.0,%.1f,0.0,%.1f rejected=0 "
                                  "seq_gaps=%d uhd_ovf=0 uhd_late=0 uhd_other=0 frag=0 host_drop=0 lo_mismatch=0 partial=0 fault=%x "
                                  "frame_count=1 rx_pkts=1 subs=1,0,0,0 rec_fail=0 lo=%.0f bw=%.0f n=200 step=7ff00000 restarts=0 proof_fail=0"
                                  % (l, tick, s["running"], "3" if l == 0 else "9", 50.0 if l == 0 else 0.0, 0.0 if l == 0 else 75.0,
                                     s["seq_gaps"], s["fault"], s["lo"], s["bw"]))
            tick += 1; time.sleep(0.5)
        p.close()

    def _ctl(self):
        c = self.ctx.socket(zmq.REP); c.setsockopt(zmq.LINGER, 0); c.bind("tcp://127.0.0.1:%d" % CTL)
        while self.run:
            if not c.poll(100): continue
            cmd = c.recv_string(); f = cmd.split()
            with self.lock: self.cmds.append(cmd)
            rep = "OK"
            if f[0] == "bw" and float(f[1]) == 3e6:
                rep = "ERR test: plan refused"
            elif f[0] in ("freq", "bw"):
                if self.mode == "df" and len(f) > 2: rep = "ERR DF mode: one LO / bandwidth for every lane (mode mon first)"
                else:
                    for l in LANES:
                        if len(f) == 2 or int(f[2]) == l: self.st[l]["lo" if f[0] == "freq" else "bw"] = float(f[1])
                    with self.lock: self.pending += self.start_lines(f[0])
            elif f[0] == "start":
                for l in LANES: self.st[l]["running"] = 1
                with self.lock: self.pending += self.start_lines("cmd_start")
                rep = "OK started"
            elif f[0] == "stop":
                for l in LANES: self.st[l]["running"] = 0
                rep = "OK stopped"
            c.send_string(rep)
        c.close()

    def close(self):
        self.run = False
        for t in self.th: t.join(2)
        self.ctx.term()


def main():
    from PyQt5 import Qt
    import chan4_v6_operator as op
    import chan4_v6_operator_v6link as epy
    import chan4_v6_operator_src_a as smod
    host = FakeHost()
    # 1 construction alone sends nothing
    b = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % CTL, meta_addr="tcp://127.0.0.1:%d" % META)
    b.thr = 15.0; b.lo_mhz_a = 400.0; b.btn_start = 1
    time.sleep(0.6)
    check(host.cmds == [], "a constructed (not started) host-link block sends nothing (%s)" % host.cmds)

    app = Qt.QApplication(sys.argv[:1])
    tb = op.chan4_v6_operator(meta="tcp://127.0.0.1:%d" % META, ctl="tcp://127.0.0.1:%d" % CTL, zbase=ZB, lane_a=0, lane_b=2,
                              mode="df", lo_mhz=446.10625, bw_msps=1.0, gain_db=30.0, max_rate=4e6)
    op.snippets_main_after_init(tb)
    tb.start(); tb.flowgraph_started.set(); tb.show()       # as the generated main() does

    def pump(t):
        t0 = time.time()
        while time.time() - t0 < t: app.processEvents(); time.sleep(0.02)

    def sent_since(n0):
        with host.lock: return list(host.cmds[n0:])

    pump(4.0)
    check(host.cmds == [], "starting the GUI sends no command (%s)" % host.cmds)
    with host.lock: ev = list(host.subev)
    check(ev == [] and "View off" in tb.src_a.line(), "View off at start: NO channel subscribed (%s) | %s" % (ev, tb.src_a.line()))
    tb.set_view_a(1); tb.set_view_b(1); pump(3.0)
    with host.lock: ev = list(host.subev)
    check(sorted(ev) == [(ZB + 0, 1), (ZB + 8, 1)], "View A + B ticked: only lane 0 ch0 and lane 2 ch0 subscribed (%s)" % ev)
    L = tb.v6link
    st = L.status()
    check("A lane0 run LO 446.1062 MHz BW 1.000 MS/s" in st and "B lane2 run" in st, "status line: " + st)
    sp = L.start_line()
    check("proof PASS" in sp and "lane0 first T+1" in sp and "lane2 first T+1" in sp and "21 clk apart" in sp,
          "start line: " + sp)
    check(L.alerts().startswith("OK"), "alerts with a clean host: " + L.alerts())
    n7 = L.n_out; pump(2.0)
    check(6000 <= L.n_out - n7 <= 10000, "open %% vectors to the activity tab: %d in 2 s (4000/s)" % (L.n_out - n7))
    pa = tb.src_a.line()
    check("lane0 ch0 centre" in pa and "= 100% of host | all shown" in pa and "-5" in pa, "lane A ch0 (noise only): " + pa)
    r = tb.src_a.rates()
    check(r is not None and 0.45e6 < r[0] < 0.55e6 and r[1] >= 0.98 * r[0], "lane A stream complete at 0.5 MS/s: %s" % (r,))

    # 2 channel change moves the subscription
    with host.lock: host.subev.clear()
    tb.set_sel_a(1); pump(2.5)
    with host.lock: ev = list(host.subev)
    check(sorted(ev) == [(ZB + 0, 0), (ZB + 1, 1)], "lane A channel 1: unsubscribe 6600, subscribe 6601 (%s)" % ev)
    pa = tb.src_a.line()
    check("lane0 ch1 +BW/4" in pa and "-12." in pa and "all shown" in pa, "lane A ch1 carries the -12 dBFS tone: " + pa)
    check(abs(tb.get_fc_a() - (446.10625e6 + 250e3)) < 1 and tb.get_rate_a() == 0.5e6,
          "spectrum centre = LO + BW/4, rate = BW/2: %.0f Hz, %.0f S/s" % (tb.get_fc_a(), tb.get_rate_a()))
    tb.set_sel_b(3); pump(2.5)
    pb = tb.src_b.line()
    check("lane2 ch3 -BW/4" in pb and "-12." in pb and abs(tb.get_fc_b() - (446.10625e6 - 250e3)) < 1, "lane B ch3: " + pb)

    # 4 controls, DF mode
    n0 = len(host.cmds)
    tb.set_thr(12.0); pump(0.6); tb.set_gain(20.0); pump(0.6)
    tb.set_lo_mhz_a(446.2); pump(1.0); tb.set_bw_msps_a(2.0); pump(1.0)
    check(sent_since(n0) == ["thr 12.00", "gain 20.0", "freq 446200000", "bw 2000000"], "controls -> v6 commands (DF, no lane): %s" % sent_since(n0))
    n0 = len(host.cmds)
    tb.set_lo_mhz_b(447.0); pump(0.6)
    check(sent_since(n0) == [] and "DF mode" in L.alerts(), "DF: LO B refused here, not sent: " + L.alerts()[:90])
    tb.set_bw_msps_a(150.0); pump(0.6)
    check(sent_since(n0) == [] and "0.1 .. 100 MS/s" in L.alerts(), "BW 150 MS/s refused here: " + L.alerts()[:90])
    tb.set_bw_msps_a(2.0); pump(0.6)
    check(sent_since(n0) == [], "retyping the value the host already has after a refusal sends nothing (%s)" % sent_since(n0))
    pump(2.0)
    check(abs(tb.get_hbw_a() - 2e6) < 1 and tb.get_rate_a() == 1e6 and abs(tb.get_fc_a() - (446.2e6 + 500e3)) < 1,
          "displays follow the host: BW %.0f, rate %.0f, centre %.0f" % (tb.get_hbw_a(), tb.get_rate_a(), tb.get_fc_a()))
    r = tb.src_a.rates()
    check(r is not None and 0.9e6 < r[0] < 1.1e6 and r[1] >= 0.98 * r[0], "stream complete at 1 MS/s: %s" % (r,))
    n0 = len(host.cmds)
    tb.set_bw_msps_a(3.0); pump(1.0)
    check(sent_since(n0) == ["bw 3000000"] and "REFUSED / FAILED: bw 3000000 -> ERR test: plan refused" in L.alerts(),
          "host ERR reply -> Alerts: " + L.alerts()[:100])
    tb.set_bw_msps_a(3.0); pump(0.2); tb.set_bw_msps_a(3.0001); pump(0.2); tb.set_bw_msps_a(3.0); pump(1.0)
    check(sent_since(n0)[:2] == ["bw 3000000", "bw 3000000"], "a refused value can be sent again: %s" % sent_since(n0))
    tb.set_bw_msps_a(2.0); pump(1.5)
    tb.set_max_rate(2e5); pump(3.5)
    r = tb.src_a.rates(); pa = tb.src_a.line()
    check(r is not None and 0.1e6 < r[1] < 0.35e6 and "% shown" in pa, "rate cap 0.2 MS/s: shown %s | %s" % (r, pa))
    tb.set_max_rate(4e6)
    n0 = len(host.cmds)
    tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(0.2); tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(1.2)
    tb.set_btn_stop(1); pump(0.1); tb.set_btn_stop(0); pump(1.5)
    check(sent_since(n0) == ["start", "stop"] and "pressed twice" in L.alerts(), "buttons: start (2nd press within 1 s ignored, said so), stop: %s" % sent_since(n0))
    check("STOPPED" in L.status() and "stop -> OK stopped" in L.last_msg(), "stopped: " + L.status()[:60] + " | " + L.last_msg())
    n0 = len(host.cmds); tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(2.0)
    check(sent_since(n0) == ["start"] and "(cmd_start" in L.start_line(), "restart: " + L.start_line()[:80])

    # 3 alerts and silence
    host.st[2]["seq_gaps"] = 3; pump(1.5)
    check("lane2 seq gaps 3" in L.alerts(), "S line seq_gaps -> alert: " + L.alerts())
    host.st[2]["seq_gaps"] = 0
    host.st[0]["lo"] = 450e6; pump(1.5)
    check("lane0 LO host 450.0000 != GUI 446.2000 MHz" in L.alerts(), "host LO != GUI -> alert: " + L.alerts())
    host.st[0]["lo"] = 446.2e6
    check("RB_FAULT" not in L.alerts(), "RB_FAULT already set at host start (baseline 2) -> no alert")
    host.st[0]["fault"] = 6; pump(1.5)
    check("lane0 RB_FAULT new bits 4" in L.alerts(), "a NEW RB_FAULT bit -> alert: " + L.alerts()[-60:])
    host.st[0]["fault"] = 2
    tb.set_view_a(0); pump(1.5)
    with host.lock: ev = list(host.subev)
    check(ev[-1] == (ZB + 1, 0) and "View off" in tb.src_a.line(), "View A unticked -> lane 0 ch1 unsubscribed (%s)" % ev[-2:])

    # 8 visibility
    for W, H in ((1366, 768), (1920, 1080)):
        tb.resize(W, H); hidden = []
        for ti in range(tb.tabs.count()):
            tb.tabs.setCurrentIndex(ti); pump(0.6)
            for t in tb.findChildren(Qt.QToolBar):
                if not t.isVisible(): continue
                for act in t.actions():
                    w = t.widgetForAction(act)
                    if w is not None and not w.isVisible():
                        lab = [c.text() for c in t.findChildren(Qt.QLabel)]
                        hidden.append("tab%d:%s" % (ti, (lab[:1] or ["?"])[0][:30]))
        tb.tabs.setCurrentIndex(0)
        check(not hidden, "every toolbar widget visible at %d px (hidden: %s)" % (W, hidden))
    check(tb._gain_range.min == 0 and tb._gain_range.max == 31.5 and tb._thr_range.max == 24, "gain 0..31.5 dB, threshold 0..24 dB")
    tb.resize(1366, 768)
    SRC = {"set_st": (L, "status"), "set_sp": (L, "start_line"), "set_al": (L, "alerts"), "set_ev": (L, "last_msg"),
           "set_pl_a": (tb.src_a, "line"), "set_pl_b": (tb.src_b, "line")}
    held = []

    def label_hidden(setter, text):
        obj, name = SRC[setter]; lab = getattr(tb, "_lbl_%s_label" % setter[4:])
        saved = vars(obj).get(name)
        setattr(obj, name, lambda *a, **k: text)
        try:
            getattr(tb, setter)(text); pump(1.2)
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
    bad = [s for s in ("set_st", "set_sp", "set_al", "set_ev") if label_hidden(s, epy.cap("M" * 400))]
    bad += [s for s in ("set_pl_a", "set_pl_b") if label_hidden(s, smod.cap("M" * 400))]
    check(not bad and not held, "every status label visible with its worst-case text at 1366 px (hidden %s, replaced %s)" % (bad, held))
    pump(0.8)
    hs = tb.top_scroll.horizontalScrollBar()
    check(hs.maximum() == 0, "no horizontal scroll at 1366 px (range %d px)" % hs.maximum())
    del held[:]; neg = label_hidden("set_pl_a", "M" * 200)
    check(bool(neg) and not held, "negative control: an over-long label IS reported hidden")

    host.meta_on = False; pump(4.0)
    check("host silent" in L.status(), "host metadata stops -> " + L.status())
    host.meta_on = True
    tb.stop(); tb.wait(); host.close()

    # 4b MON mode: lane numbers (link block alone, on its own fake host)
    host = FakeHost(mode="mon")
    m = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % CTL, meta_addr="tcp://127.0.0.1:%d" % META, mode="mon")
    m.start(); time.sleep(0.3)
    m.lo_mhz_b = 447.0; time.sleep(0.5); m.bw_msps_a = 5.0; time.sleep(0.5); m.bw_msps_b = 0.5; time.sleep(0.8)
    check(host.cmds == ["freq 447000000 2", "bw 5000000 0", "bw 500000 2"], "MON: per-lane commands %s" % host.cmds)
    time.sleep(1.5)
    sp = m.start_line()
    check(sp.count("start #") == 2 and "proof PASS" in sp and "proof FAIL" in sp and "BAD:late t_used!=T" in sp and sp.index("proof FAIL") < sp.index("proof PASS"),
          "MON: each lane's own start proof (lane 2 FAIL kept): " + sp)
    m.stop(); host.close()

    # single-lane host (--lanes 0): GUI --lane-b -1
    host = FakeHost()
    one = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % CTL, meta_addr="tcp://127.0.0.1:%d" % META, lane_b=-1)
    one.start(); time.sleep(2.0)
    st, al = one.status(), one.alerts()
    check(st.startswith("A lane0 run") and "lane2" not in st and al.startswith("OK"), "lane B unused: %s | %s" % (st, al))
    one.lo_mhz_b = 447.0; time.sleep(0.4)
    check("lane B is not used" in one.alerts() and host.cmds == [], "LO B with lane B unused: refused, not sent")
    one.stop(); host.close()

    # no host at all: a command is refused at once, never queued for a host that appears later
    nh = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % (CTL + 50), meta_addr="tcp://127.0.0.1:%d" % (META + 50))
    nh.start(); time.sleep(0.3); nh.thr = 11.0; time.sleep(0.6)
    check("NOT SENT" in nh.last_msg() and "REFUSED / FAILED" in nh.alerts(), "no host: " + nh.last_msg())
    t0 = time.time(); nh.stop()
    check(time.time() - t0 < 2.0, "stop() returns at once (%.2f s)" % (time.time() - t0))

    # sc16 stream, and a format mismatch (GUI fc32, host sc16)
    ctx = zmq.Context(); pub = ctx.socket(zmq.XPUB); pub.setsockopt(zmq.LINGER, 0); pub.bind("tcp://127.0.0.1:%d" % (ZB + 40))
    srcs = [smod.blk(zbase=ZB + 40, lane=0, ch=0, on=1, zfmt=f, expect=2e5) for f in ("sc16", "fc32")]
    for x in srcs: x.start()
    out = np.zeros(8192, np.complex64); t0 = time.time(); k = 0
    tone = (0.25 * np.exp(2j * np.pi * 0.1 * np.arange(1000)) * 32767).astype(np.complex64)
    pkt = np.empty(2000, "<i2"); pkt[0::2] = np.round(tone.real); pkt[1::2] = np.round(tone.imag)
    while time.time() - t0 < 3.0:
        for x in srcs: x.work([], [out])
        try: pub.recv(zmq.NOBLOCK)
        except zmq.Again: pass
        if time.time() - t0 > k * 0.005: pub.send(pkt.tobytes(), zmq.NOBLOCK); k += 1
    l16, l32 = srcs[0].line(), srcs[1].line()
    check("-12.0 dBFS" in l16, "sc16 decoded: " + l16)
    check("FORMAT MISMATCH" in l32, "fc32 GUI on an sc16 stream -> " + l32)
    for x in srcs: x.stop()
    pub.close(); ctx.term()

    nbad = sum(1 for ok, _ in RESULTS if not ok)
    print("test_v6_gui: %d checks, %d failed -> %s" % (len(RESULTS), nbad, "FAIL" if nbad else "PASS"), flush=True)
    sys.stdout.flush(); os._exit(1 if nbad else 0)


if __name__ == "__main__":
    main()
