#!/usr/bin/env python3
"""test_quad_v6_gui.py -- offline gate for the 4-lane v6 operator window (no USRP, no real host). 2026-11-25.
Runs the REAL generated flowgraph (quad_v6_operator.py, Qt offscreen) against a fake rx_channelize_v6 with 4 lanes on
2 links, on its own ports (control 6690, metadata 6691, channels 6700..6715 -- never the real host's 5590 / 5591 /
5600..5615 and never test_v6_gui.py's 6590 / 6591 / 6600..), then checks:
  A a constructed (not started) link block sends nothing; starting the GUI sends nothing and subscribes nothing
  B a status row per lane (link, run, LO, BW, Gb/s, open %), per-link totals = sum of the lanes' gbps by link= (checked
    against the fake host's own table), the link-load and open % vectors, the DF start proof for 4 lanes
  C the one viewer: View off = no subscription; lane / channel switch moves the ONE subscription; axes follow the host
  D controls -> exactly the v6 host commands, only on a change: thr, gain 0 / 93 accepted, 93.5 refused here, LO / BW
    all lanes (DF), per-lane refused in DF, BW out of range refused, host ERR -> alert + retry, START / STOP
  E a lane whose S lines stop is flagged (row, alerts, link totals) while the other lanes keep updating
  F every toolbar widget visible at 1366 and 1920 px, worst-case label texts, no horizontal scroll
  G MON (second window): per-lane start values from a list, per-lane commands, "all lanes" refused, per-lane start
    proofs (a FAIL first), viewer axis follows the selected lane's LO
  H bare link block: lane not in GUI --lanes, no host -> NOT SENT at once, fast stop()
  NEG negative controls -- a deliberately wrong fake value the checks must catch: a wrong gbps for one lane, a wrong
    link= for one lane, a wrong LO for one lane, an over-long label
Run with the SYSTEM python (GR 3.10.12):  /usr/bin/python3 v6/grc/test_quad_v6_gui.py
"""
import os, sys, threading, time
import numpy as np
import zmq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
CTL, META, ZB = 6690, 6691, 6700
LANES = (0, 1, 2, 3)                                   # host --lanes 0,1,2,3 --addr .. --addr2 ..: lane k -> link k % 2
GBPS = {0: 4.5, 1: 4.2, 2: 3.0, 3: 2.8}               # the test's OWN table of what the fake host reports
TONE = {(0, 1), (1, 2), (2, 3), (3, 0)}                # (lane, ch) with a -12 dBFS tone
RESULTS = []


def check(ok, what):
    RESULTS.append((bool(ok), what)); print("  %s  %s" % ("PASS" if ok else "FAIL", what), flush=True)


class FakeHost:
    """XPUB per (lane, channel) like rx_channelize_v6 (sends ONLY while subscribed, at BW/2 of its lane), S lines every
    0.5 s per lane (with link= and dt=), T + G lines per start (DF: one group; MON: one per lane, lane 3 FAILs),
    control REP with the host's refusals (DF lane number, gain > 93, a test ERR at bw 3e6)."""
    def __init__(self, mode="df", los=None):
        self.ctx = zmq.Context(); self.run = True; self.cmds = []; self.subev = []; self.mode = mode; self.report_mode = True
        self.lock = threading.Lock()
        los = los or [446.10625e6] * 4
        self.st = {l: {"lo": los[i], "bw": 1e6, "running": 1, "seq_gaps": 0, "fault": 2 if l == 0 else 0, "gbps": GBPS[l],
                       "link": i % 2, "silent": False, "open": (100.0, 50.0 + 10 * l, 0.0, 25.0 * l)} for i, l in enumerate(LANES)}
        self.T = 1000; self.pending = []; self.meta_on = True
        self.th = [threading.Thread(target=f, daemon=True) for f in (self._data, self._meta, self._ctl)]
        for t in self.th: t.start()

    def _data(self):
        socks = {}
        for l in LANES:
            for c in range(4):
                s = self.ctx.socket(zmq.XPUB); s.setsockopt(zmq.LINGER, 0); s.bind("tcp://127.0.0.1:%d" % (ZB + 4 * l + c))
                socks[(l, c)] = s
        subs = {k: 0 for k in socks}; clk = {}; n = 1000; rng = np.random.default_rng(3)
        while self.run:
            for k, s in socks.items():
                while True:
                    try: m = s.recv(zmq.NOBLOCK)
                    except zmq.Again: break
                    if m and m[0] in (0, 1):
                        subs[k] += 1 if m[0] == 1 else -1
                        with self.lock: self.subev.append((ZB + 4 * k[0] + k[1], m[0]))
            busy = False
            for k, s in socks.items():
                if subs[k] <= 0: clk.pop(k, None); continue
                rate = self.st[k[0]]["bw"] / 2.0
                t0, sent, r0 = clk.get(k, (time.time(), 0, rate))
                if r0 != rate: t0, sent = time.time(), 0
                if int((time.time() - t0) * rate) - sent >= n:
                    t = (sent + np.arange(n)) / rate
                    x = (rng.standard_normal(n) + 1j * rng.standard_normal(n)) * 1e-3
                    if k in TONE: x = x + 0.25 * np.exp(2j * np.pi * 0.1 * rate * t)
                    s.send(x.astype(np.complex64).tobytes(), zmq.NOBLOCK); sent += n; busy = True
                clk[k] = (t0, sent, rate)
            if not busy: time.sleep(0.001)
        for s in socks.values(): s.close()

    def start_lines(self, why, lanes=LANES):
        self.T += 1000; T = self.T; out = []
        if self.mode == "mon":                         # MON: each lane its own group; lane 3 fails its proof
            for i, l in enumerate(lanes):
                T += 7
                bad = "-" if l != 3 else " late t_used!=T"
                out.append("T %d why=%s T=%d vita_first=%d t_first=%d t_rel=%d sync=0x6 sync2=0x0 fault=0 n=200 step=7ff00000 lo_half=1 gmask=%x bad=%s"
                           % (l, why, T, T + 1, 9000 + 50 * i, 500 + 50 * i, 1 << l, bad))
                out.append("G start why=%s lanes=%x T=%d cmd_slack_ms=30.100 proof=%s" % (why, 1 << l, T, "PASS" if l != 3 else "FAIL lane3: late t_used!=T"))
            return out
        gm = sum(1 << l for l in LANES)
        for i, l in enumerate(LANES):
            out.append("T %d why=%s T=%d vita_first=%d t_first=%d t_rel=500 sync=0x6 sync2=0x0 fault=0 n=200 step=7ff00000 lo_half=1 gmask=%x bad=-"
                       % (l, why, T, T + 1, 9000 + 7 * i, gm))
        out.append("G start why=%s lanes=%x T=%d cmd_slack_ms=30.100 proof=PASS" % (why, gm, T))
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
                    if s["silent"]: continue
                    p.send_string("S %d t=%d running=%d pkts_s=12000 words_s=4000000 gbps=%.3f mask=%x open=%.1f,%.1f,%.1f,%.1f rejected=0 "
                                  "seq_gaps=%d uhd_ovf=0 uhd_late=0 uhd_other=0 frag=0 host_drop=0 lo_mismatch=0 partial=0 fault=%x "
                                  "frame_count=1 rx_pkts=1 subs=0,0,0,0 rec_fail=0 lo=%.0f bw=%.0f n=200 step=7ff00000 restarts=0 proof_fail=0 "
                                  "link=%d dt=1.000%s"
                                  % ((l, tick, s["running"], s["gbps"], 0xF) + tuple(s["open"]) + (s["seq_gaps"], s["fault"], s["lo"], s["bw"], s["link"],
                                     (" mode=" + self.mode) if self.report_mode else "")))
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
            elif f[0] == "gain" and not 0 <= float(f[1]) <= 93.0:
                rep = "ERR gain 0..93 (UBX: up to 31.5)"
            elif f[0] in ("freq", "bw"):
                if self.mode == "df" and len(f) > 2: rep = "ERR DF mode: one LO / bandwidth for every lane (mode mon first)"
                else:
                    hit = [l for l in LANES if len(f) == 2 or int(f[2]) == l]
                    for l in hit: self.st[l]["lo" if f[0] == "freq" else "bw"] = float(f[1])
                    with self.lock: self.pending += self.start_lines(f[0], hit if self.mode == "mon" else LANES)
            elif f[0] == "mode":
                if len(f) < 2 or f[1] not in ("df", "mon") or (f[1] == "df" and len(f) not in (2, 4)):
                    rep = "ERR mode df [<LO Hz> <BW S/s>] | mode mon"
                else:
                    self.mode = f[1]
                    if f[1] == "df" and len(f) == 4:
                        for l in LANES: self.st[l]["lo"] = float(f[2]); self.st[l]["bw"] = float(f[3])
                    with self.lock: self.pending += self.start_lines("mode")
                    rep = "OK mode " + f[1]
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


def links_ok(line, table, links):
    """independent check of the Links row: for each link the sum of the test's OWN gbps table over the lanes the
    test expects on that link, and its % of 10 Gb/s, must appear in the line"""
    for k in (0, 1):
        ls = [l for l in LANES if links[l] == k]
        g = sum(table[l] for l in ls)
        want = "%s %.2f Gb/s = %.0f %% of 10 Gb/s (lanes %s)" % ("AB"[k], g, 10.0 * g, ",".join(map(str, ls)))
        if want not in line:
            return False
    return "total %.2f Gb/s" % sum(table.values()) in line


def net(ev):
    """subscription events (port, 1 = subscribe / 0 = unsubscribe) -> net change per port, zero entries dropped (the
    fake host polls its sockets in turn, so the ORDER of events from different ports is not the order they happened)"""
    d = {}
    for p, on in ev:
        d[p] = d.get(p, 0) + (1 if on else -1)
    return {p: v for p, v in d.items() if v}


def main():
    from PyQt5 import Qt
    import quad_v6_operator as op
    import quad_v6_operator_v6link as epy
    import quad_v6_operator_src as smod
    host = FakeHost()
    LINKS = {l: i % 2 for i, l in enumerate(LANES)}           # the test's expectation: --lanes order alternates A / B

    print("A  nothing sent unless a control changes", flush=True)
    b = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % CTL, meta_addr="tcp://127.0.0.1:%d" % META)
    b.thr = 15.0; b.lo_mhz_all = 400.0; b.gain = 80.0; b.btn_start = 1
    time.sleep(0.6)
    check(host.cmds == [], "a constructed (not started) host-link block sends nothing (%s)" % host.cmds)

    app = Qt.QApplication(sys.argv[:1])

    def make(**kw):
        tb = op.quad_v6_operator(meta="tcp://127.0.0.1:%d" % META, ctl="tcp://127.0.0.1:%d" % CTL, zbase=ZB, max_rate="4e6", **kw)
        op.snippets_main_after_init(tb)
        tb.start(); tb.flowgraph_started.set(); tb.show()       # as the generated main() does
        return tb

    def pump(t):
        t0 = time.time()
        while time.time() - t0 < t: app.processEvents(); time.sleep(0.02)

    def sent_since(n0):
        with host.lock: return list(host.cmds[n0:])

    tb = make(lanes="0,1,2,3", mode="df", lo_mhz="446.10625", bw_msps="1.0", gain_db="30", thr_db="9")
    L = tb.v6link
    pump(4.0)
    check(host.cmds == [], "starting the GUI sends no command (%s)" % host.cmds)
    with host.lock: ev = list(host.subev)
    check(ev == [] and "View off" in tb.src.line(), "View off at start: NO channel subscribed (%s) | %s" % (ev, tb.src.line()))

    print("B  status rows, link totals, vectors, start proof", flush=True)
    rows = [L.status_lane(l) for l in range(4)]
    ok = all(("link %s run t=" % "AB"[LINKS[l]]) in rows[l] and "LO 446.1062 MHz BW 1.000 MS/s %.2f Gb/s" % GBPS[l] in rows[l]
             and "open 100,%d,0,%d" % (50 + 10 * l, 25 * l) in rows[l] for l in range(4))
    check(ok, "a status row per lane (link, run, LO, BW, Gb/s, open %%):\n      " + "\n      ".join(rows))
    check(all(getattr(tb, "_lbl_st%d_label" % l).text().startswith("link ") for l in range(4)),
          "the 4 status labels in the window show the rows: %s" % [getattr(tb, "_lbl_st%d_label" % l).text()[:12] for l in range(4)])
    lk = L.links_line()
    check(links_ok(lk, GBPS, LINKS), "per-link totals = sum by link (A 7.50 = 75 %%, B 7.00 = 70 %%): " + lk)
    pump(0.5)
    lo = L.last_out
    check(abs(lo[4][0] - 75.0) < 0.01 and abs(lo[4][1] - 70.0) < 0.01, "link-load vector to the Activity tab: %s" % lo[4])
    check(all(np.allclose(lo[l], host.st[l]["open"]) for l in range(4)), "open %% vectors per lane: %s" % [list(x) for x in lo[:4]])
    n7 = L.n_out; pump(2.0)
    check(6000 <= L.n_out - n7 <= 10000, "vectors to the Activity tab: %d in 2 s (4000/s)" % (L.n_out - n7))
    sp = L.start_line()
    check("proof PASS" in sp and "first sample T+1: lane 0,1,2,3" in sp and "same release edge, first samples 21 clk apart" in sp,
          "DF start proof for 4 lanes: " + sp)
    check(L.alerts().startswith("OK"), "alerts with a clean host: " + L.alerts())
    # 2945 (TwinRX, 100 MHz tick): the first sample is T, the host's bad=- is the verdict (rx_channelize_v6 FIRST_OFS)
    gd = {"T": "1000", "proof": "PASS", "lanes": "f", "why": "start", "cmd_slack_ms": "100"}
    tl = {l: {"T": "1000", "vita_first": "1000", "t_first": str(500 + (230 if l % 2 else 0)), "t_rel": "900", "bad": "-"} for l in range(4)}
    p0 = L._proof(("G start proof=PASS port_skew=230", time.time(), gd, 9), tl)
    check("proof PASS" in p0 and "first sample T+0: lane 0,1,2,3" in p0 and "lane0 T" not in p0,
          "2945 start (first sample T, host verdict clean) reads as PASS: " + p0)
    tl[2]["bad"] = " time_err vita_first!=T"
    p1 = L._proof(("G start proof=FAIL lane2: time_err", time.time(), dict(gd, proof="FAIL"), 10), tl)
    check("lane2 T+0 BAD: time_err" in p1 and "first sample T+0: lane 0,1,3" in p1, "negative control, a host-flagged lane stays bad: " + p1)

    print("C  the one viewer", flush=True)
    tb.set_view(1); pump(2.5)
    with host.lock: ev = list(host.subev); host.subev.clear()
    pa = tb.src.line()
    check(ev == [(ZB + 0, 1)] and "lane0 ch0 centre" in pa and "all shown" in pa, "View ticked: only lane 0 ch0 subscribed (%s) | %s" % (ev, pa))
    tb.set_vlane(2); pump(1.0); tb.set_vsel(3); pump(2.5)
    with host.lock: ev = list(host.subev); host.subev.clear()
    pa = tb.src.line()
    check(net(ev) == {ZB + 0: -1, ZB + 11: 1} and tb.src.connects[-3:] == [ZB + 0, ZB + 8, ZB + 11],
          "lane 2 then ch 3: ONE subscription moves 6700 -> 6708 -> 6711 (connects %s, events %s)" % (tb.src.connects, ev))
    check("lane2 ch3 -BW/4" in pa and "-12." in pa and "= 100% of host" in pa, "viewer shows lane 2 ch3 (-12 dBFS tone): " + pa)
    check(abs(tb.get_fc_v() - (446.10625e6 - 250e3)) < 1 and tb.get_rate_v() == 0.5e6,
          "viewer centre = LO - BW/4, rate BW/2: %.0f Hz, %.0f S/s" % (tb.get_fc_v(), tb.get_rate_v()))
    tb.set_vlane(1); tb.set_vsel(1); pump(2.5)
    with host.lock: ev = list(host.subev); host.subev.clear()
    pa = tb.src.line()
    check(net(ev) == {ZB + 11: -1, ZB + 5: 1} and tb.src.connects[-1] == ZB + 5 and "lane1 ch1 +BW/4" in pa,
          "switch to lane 1 ch1: 6711 released, 6705 subscribed (%s) | %s" % (ev, pa))

    print("D  controls (DF)", flush=True)
    n0 = len(host.cmds)
    tb.set_thr(12.0); pump(0.6); tb.set_gain(20.0); pump(0.6); tb.set_gain(93.0); pump(0.6); tb.set_gain(0.0); pump(0.6)
    tb.set_lo_mhz_all(446.2); pump(1.0); tb.set_bw_msps_all(2.0); pump(1.0)
    want = ["thr 12.00", "gain 20.0", "gain 93.0", "gain 0.0", "freq 446200000", "bw 2000000"]
    check(sent_since(n0) == want, "controls -> v6 commands (DF, no lane; gain 93 and 0 accepted): %s" % sent_since(n0))
    check(tb._gain_range.min == 0 and tb._gain_range.max == 93 and tb._thr_range.max == 24, "gain range 0..93 dB, threshold 0..24 dB")
    n0 = len(host.cmds)
    tb.set_gain(93.5); pump(0.6)
    check(sent_since(n0) == [] and "0 .. 93 dB" in L.alerts(), "gain 93.5 refused here, not sent: " + L.alerts()[-80:])
    tb.set_lo_mhz_l1(447.0); pump(0.6)
    check(sent_since(n0) == [] and "DF mode" in L.alerts(), "DF: per-lane LO refused here, not sent: " + L.alerts()[-90:])
    tb.set_bw_msps_all(150.0); pump(0.6)
    check(sent_since(n0) == [] and "0.1 .. 100 MS/s" in L.alerts(), "BW 150 MS/s refused here: " + L.alerts()[-60:])
    tb.set_bw_msps_all(2.0); tb.set_thr(12.0); pump(0.6)
    check(sent_since(n0) == [], "retyping values the host already has sends nothing (%s)" % sent_since(n0))
    pump(2.0)
    check(abs(tb.get_hbw_v() - 2e6) < 1 and tb.get_rate_v() == 1e6 and abs(tb.get_fc_v() - (446.2e6 + 500e3)) < 1,
          "viewer follows the host: BW %.0f, rate %.0f, centre %.0f" % (tb.get_hbw_v(), tb.get_rate_v(), tb.get_fc_v()))
    r = tb.src.rates()
    check(r is not None and 0.9e6 < r[0] < 1.1e6 and r[1] >= 0.98 * r[0], "viewer stream complete at 1 MS/s: %s" % (r,))
    n0 = len(host.cmds)
    tb.set_bw_msps_all(3.0); pump(1.0)
    check(sent_since(n0) == ["bw 3000000"] and "REFUSED / FAILED: bw 3000000 -> ERR test: plan refused" in L.alerts(),
          "host ERR reply -> Alerts: " + L.alerts()[-80:])
    tb.set_bw_msps_all(3.0); pump(0.8)
    check(sent_since(n0) == ["bw 3000000", "bw 3000000"], "a refused value can be sent again: %s" % sent_since(n0))
    tb.set_bw_msps_all(2.0); pump(1.5)
    n0 = len(host.cmds)
    tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(0.2); tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(1.2)
    tb.set_btn_stop(1); pump(0.1); tb.set_btn_stop(0); pump(1.5)
    check(sent_since(n0) == ["start", "stop"] and "pressed twice" in L.alerts(), "buttons: start (2nd press within 1 s ignored, said so), stop: %s" % sent_since(n0))
    check(all("STOPPED" in L.status_lane(l) for l in range(4)) and "stop -> OK stopped" in L.last_msg(), "stopped: every row STOPPED | " + L.last_msg())
    n0 = len(host.cmds); tb.set_btn_start(1); pump(0.1); tb.set_btn_start(0); pump(2.0)
    check(sent_since(n0) == ["start"] and "(cmd_start" in L.start_line(), "restart: " + L.start_line()[:80])

    print("D2 mode switch (APPLY MODE)", flush=True)
    pump(1.5)
    check(L.mode_now().startswith("Mode in force: DF (host)") and "sends: mode df 446200000 2000000" in L.mode_now(),
          "mode line: host DF, APPLY would send DF with the all-lanes LO / BW: " + L.mode_now())
    n0 = len(host.cmds)
    tb.set_mode_sel("mon"); pump(0.5)
    check(sent_since(n0) == [], "choosing MON alone sends nothing (%s)" % sent_since(n0))
    tb.set_btn_mode(1); pump(0.1); tb.set_btn_mode(0); pump(0.2); tb.set_btn_mode(1); pump(0.1); tb.set_btn_mode(0); pump(2.0)
    check(sent_since(n0) == ["mode mon"] and "pressed twice" in L.alerts(), "APPLY MODE -> 'mode mon' (2nd press within 1 s ignored): %s" % sent_since(n0))
    check(L._mode == "mon" and L.mode_now().startswith("Mode in force: MON (host)"), "GUI follows: " + L.mode_now())
    pump(1.5)
    check(all(abs(getattr(tb, "get_lo_mhz_l%d" % l)() - host.st[l]["lo"] / 1e6) < 1e-6 for l in LANES) and "LO host" not in L.alerts(),
          "after MON: the per-lane entries show the host's LO, no mismatch alert: %s | %s"
          % ([getattr(tb, "get_lo_mhz_l%d" % l)() for l in LANES], L.alerts()[-80:]))
    n0 = len(host.cmds); tb.set_lo_mhz_l2(447.5); pump(1.0)
    check(sent_since(n0) == ["freq 447500000 2"], "MON now: a per-lane LO is sent with its lane number: %s" % sent_since(n0))
    n0 = len(host.cmds); tb.set_lo_mhz_all(446.3); pump(0.6)
    check(sent_since(n0) == [] and "kept for APPLY MODE DF" in L.alerts(), "MON now: 'all lanes' LO kept, not sent: " + L.alerts()[-90:])
    tb.set_mode_sel("df"); pump(0.3)
    check("sends: mode df 446300000 2000000" in L.mode_now(), "DF would use the all-lanes entries as typed: " + L.mode_now())
    n0 = len(host.cmds); pump(1.0); tb.set_btn_mode(1); pump(0.1); tb.set_btn_mode(0); pump(2.0)
    check(sent_since(n0) == ["mode df 446300000 2000000"] and L._mode == "df" and all(abs(host.st[l]["lo"] - 446.3e6) < 1 for l in LANES),
          "APPLY MODE DF: every lane on the all-lanes LO / BW, GUI back in DF: %s | %s" % (sent_since(n0), L.mode_now()))
    n0 = len(host.cmds); tb.set_lo_mhz_l1(448.0); pump(0.6)
    check(sent_since(n0) == [] and "DF mode" in L.alerts(), "DF again: per-lane LO refused here")
    host.report_mode = False; host.mode = "mon"; pump(1.5)                     # a host that does not report its mode
    check(L._mode == "df", "a host without mode= in its S lines leaves the GUI's mode as it was (no guessing)")
    host.report_mode = True; host.mode = "df"; pump(1.5)

    print("E  one lane's S lines stop", flush=True)
    check(not any("SILENT" in L.status_lane(l) for l in range(4)) and "SILENT" not in L.alerts(),
          "before: no lane flagged silent (the check below is not vacuous)")
    t_before = [int(L._fresh_S(l)["t"]) for l in range(3)]; n_before = L.n_out; nsrc = tb.src.rates()
    host.st[3]["silent"] = True; pump(5.0)
    rows = [L.status_lane(l) for l in range(4)]
    t_after = [int(L._fresh_S(l)["t"]) if L._fresh_S(l) else -1 for l in range(3)]
    check(rows[3].startswith("SILENT") and L.alerts().startswith("lane3 SILENT"), "lane 3 flagged: %s | %s" % (rows[3], L.alerts()[:40]))
    check(all(a > bb for a, bb in zip(t_after, t_before)) and all(rows[l].startswith("link ") for l in range(3)),
          "lanes 0..2 keep updating (t %s -> %s)" % (t_before, t_after))
    pump(0.3)
    check(not L.last_out[3].any() and L.last_out[0].any() and L.n_out - n_before > 15000 and abs(L.last_out[4][1] - 42.0) < 0.01,
          "lane 3 bars drop to 0, lane 0 bars stay, vectors keep flowing (%d), link B = lane 1 only %.1f %%" % (L.n_out - n_before, L.last_out[4][1]))
    lk = L.links_line()
    check("B 4.20 Gb/s = 42 % of 10 Gb/s (lanes 1)" in lk and "silent, not counted: lane 3" in lk, "link totals without the silent lane: " + lk)
    r = tb.src.rates()
    check(r is not None and r[0] > 0.9e6, "the viewer (lane 1) keeps streaming: %s" % (r,))
    host.st[3]["silent"] = False; pump(1.5)
    check(L.status_lane(3).startswith("link B run") and "SILENT" not in L.alerts(), "lane 3 back: " + L.status_lane(3)[:40])

    print("NEG negative controls (a deliberately wrong fake value must be caught)", flush=True)
    host.st[2]["gbps"] = 3.5; pump(1.5)                       # the fake host lies about lane 2; the test's table says 3.0
    lk = L.links_line()
    check(not links_ok(lk, GBPS, LINKS) and links_ok(lk, {**GBPS, 2: 3.5}, LINKS),
          "negative control: a wrong fake gbps (lane 2 3.5 instead of 3.0) is caught by the link-total check: " + lk)
    host.st[2]["gbps"] = GBPS[2]; host.st[2]["link"] = 1; pump(1.5)   # lane 2 now claims link B
    lk = L.links_line()
    check(not links_ok(lk, GBPS, LINKS) and links_ok(lk, GBPS, {**LINKS, 2: 1}) and L.status_lane(2).startswith("link B"),
          "negative control: a wrong fake link= (lane 2 on B) is caught: " + lk)
    host.st[2]["link"] = 0; pump(1.5)
    check(links_ok(L.links_line(), GBPS, LINKS), "fake host corrected -> the link-total check passes again")
    host.st[1]["lo"] = 450e6; pump(1.5)
    check("lane1 LO host 450.0000 != GUI 446.2000 MHz" in L.alerts(), "negative control: a wrong fake LO on lane 1 -> alert: " + L.alerts()[:70])
    host.st[1]["lo"] = 446.2e6
    check("RB_FAULT" not in L.alerts(), "RB_FAULT already set at host start (lane 0 baseline 2) -> no alert")
    host.st[0]["fault"] = 6; pump(1.5)
    check("lane0 RB_FAULT new bits 4" in L.alerts(), "a NEW RB_FAULT bit -> alert: " + L.alerts()[:60])
    host.st[0]["fault"] = 2
    tb.set_view(0); pump(1.5)
    with host.lock: ev = list(host.subev)
    check(ev[-1] == (ZB + 5, 0) and "View off" in tb.src.line(), "View unticked -> unsubscribed (%s)" % ev[-1:])

    print("F  visibility", flush=True)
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
    tb.resize(1366, 768)
    SRC = {"set_st%d" % l: (L, "status_lane") for l in range(4)}
    SRC.update({"set_lk": (L, "links_line"), "set_sp": (L, "start_line"), "set_al": (L, "alerts"), "set_ev": (L, "last_msg"),
                "set_pl": (tb.src, "line")})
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
    bad = [s for s in sorted(SRC) if s != "set_pl" and label_hidden(s, epy.cap("M" * 400))]
    bad += [s for s in ("set_pl",) if label_hidden(s, smod.cap("M" * 400))]
    check(not bad and not held, "every status label visible with its worst-case text at 1366 px (hidden %s, replaced %s)" % (bad, held))
    pump(0.8)
    hs = tb.top_scroll.horizontalScrollBar()
    check(hs.maximum() == 0, "no horizontal scroll at 1366 px (range %d px)" % hs.maximum())
    del held[:]; neg = label_hidden("set_pl", "M" * 200)
    check(bool(neg) and not held, "negative control: an over-long label IS reported hidden")

    host.meta_on = False; pump(4.0)
    check(all(L.status_lane(l).startswith("SILENT") for l in range(4)), "host metadata stops -> every row SILENT: " + L.status_lane(0)[:50])
    host.meta_on = True
    tb.stop(); tb.wait(); host.close()

    print("G  MON window (second instance)", flush=True)
    los = [446.1e6, 447.1e6, 448.1e6, 449.1e6]
    host = FakeHost(mode="mon", los=los)
    tb = make(lanes="0,1,2,3", mode="mon", lo_mhz="446.1,447.1,448.1,449.1", bw_msps="1", gain_db="30", thr_db="9")
    L = tb.v6link
    pump(4.0)
    check(host.cmds == [] and "LO host" not in L.alerts() and "BW host" not in L.alerts(),
          "MON: per-lane start values from the --lo-mhz list match the host, nothing sent: " + L.alerts()[:70])
    sp = L.start_line()
    check(all("lane%d #" % l in sp for l in range(4)) and sp.startswith("lane3 #") and "FAIL T+1 BAD:late t_used!=T" in sp
          and sp.count("PASS T+1") == 3,
          "MON: each lane's own start proof, lane 3 FAIL first: " + sp)
    tb.set_vlane(3); tb.set_view(1); pump(2.0)
    check(abs(tb.get_fc_v() - 449.1e6) < 1 and "lane3 ch0 centre" in tb.src.line() and "-12." in tb.src.line(),
          "viewer on lane 3: centre = lane 3 LO %.0f | %s" % (tb.get_fc_v(), tb.src.line()))
    tb.set_vlane(1); pump(2.0)
    check(abs(tb.get_fc_v() - 447.1e6) < 1, "viewer switched to lane 1: centre follows lane 1 LO %.0f" % tb.get_fc_v())
    n0 = len(host.cmds)
    tb.set_lo_mhz_l2(450.0); pump(1.0); tb.set_bw_msps_l1(2.0); pump(1.0)
    check(sent_since(n0) == ["freq 450000000 2", "bw 2000000 1"], "MON: per-lane commands with the lane number: %s" % sent_since(n0))
    n0 = len(host.cmds)
    tb.set_lo_mhz_all(451.0); pump(0.6)
    check(sent_since(n0) == [] and "MON mode" in L.alerts(), "MON: 'all lanes' LO refused here, not sent: " + L.alerts()[-80:])
    pump(1.5)
    check(abs(L.lo_of(2) - 450e6) < 1 and "LO host" not in L.alerts() and "BW host" not in L.alerts(),
          "MON: host follows the per-lane commands, no LO / BW mismatch alert")
    tb.set_view(0); pump(0.5)
    tb.stop(); tb.wait(); host.close()

    print("H  bare link block", flush=True)
    host = FakeHost()
    three = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % CTL, meta_addr="tcp://127.0.0.1:%d" % META, lanes="0,1,2")
    three.start(); time.sleep(2.0)
    check(three.status_lane(3).startswith("(not in GUI --lanes) link B run") and "(lanes 1,3)" in three.links_line(),
          "host lane not in GUI --lanes: shown, marked: " + three.status_lane(3)[:50])
    three.lo_mhz_l3 = 447.0; time.sleep(0.4)
    check(host.cmds == [] and "DF mode" in three.alerts(), "per-lane LO in DF refused before any lane check")
    three.stop(); host.close()
    nh = epy.blk(ctl_addr="tcp://127.0.0.1:%d" % (CTL + 50), meta_addr="tcp://127.0.0.1:%d" % (META + 50))
    nh.start(); time.sleep(0.3)
    check(all(nh.status_lane(l).startswith("no status yet") for l in range(4)), "no host: " + nh.status_lane(0))
    nh.thr = 11.0; time.sleep(0.6)
    check("NOT SENT" in nh.last_msg() and "REFUSED / FAILED" in nh.alerts(), "no host: " + nh.last_msg())
    t0 = time.time(); nh.stop()
    check(time.time() - t0 < 2.0, "stop() returns at once (%.2f s)" % (time.time() - t0))

    nbad = sum(1 for ok, _ in RESULTS if not ok)
    print("test_quad_v6_gui: %d checks, %d failed -> %s" % (len(RESULTS), nbad, "FAIL" if nbad else "PASS"), flush=True)
    sys.stdout.flush(); os._exit(1 if nbad else 0)


if __name__ == "__main__":
    main()
