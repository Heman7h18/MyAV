#!/usr/bin/env python3
"""test_v45_link.py -- offline tests of the validation GRC's host link and of the flowgraph itself.
Local only (HemP / Avgarde Systems), 2026-10-01. Run with the sdr_env python (GNU Radio 3.10):
    sdr_env/bin/python host_v4/test_v45_link.py                       # unit tests of v45_link_epy.blk
    sdr_env/bin/python host_v4/test_v45_link.py --smoke GENERATED.py  # run the flowgraph headless
A fake host on TEST ports (15555/15556 data, 15560 control, 15561 metadata) stands in for
rx_channelize_multi_v4 --v4 and answers like it does: no hardware, no real host ports.
Exit 0 = all checks pass."""
import os, re, subprocess, sys, threading, time
import numpy as np
import zmq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
CTL, META, DA, DB = "tcp://127.0.0.1:15560", "tcp://127.0.0.1:15561", "tcp://127.0.0.1:15555", "tcp://127.0.0.1:15556"
res = []
def chk(name, ok, det=""):
    res.append((name, bool(ok), det)); print("  %s  %s  %s" % ("PASS" if ok else "FAIL", name, det)); sys.stdout.flush()

S_LINE = ("S {a} t={t} running=1 fault={fault} rd_err=0 rec_s=400000 fc_s={fcs} pkts_s=1136 mask={m} status=0 rb_ovf=0 "
          "rb_ovf_at_start=0 late=0 resync=0 hard_err=0 uhd_ovf=0 uhd_err=0 ambiguous=0 rejected=0 stale=0 zsend_err=0 "
          "port={port} rate={rate} lo={lo} thr_db={thr:.2f}")
PORT = {0: 15555, 2: 15556}

class FakeHost:
    """REP control answering like v4_exec (ping -> OK pong, reset -> ERR while streaming, a command read
    after its until= deadline -> ERR expired and NOT executed), PUB metadata in the host's exact S/E/P
    formats, optional data streams. cmds = commands executed (until= stripped); expired = refused ones."""
    def __init__(self, data=(), delay=0.0, start_s=0.0, warn_start=False):
        self.ctx = zmq.Context(); self.cmds = []; self.expired = []; self.run = True; self.delay = delay
        self.start_s = start_s; self.warn_start = warn_start; self.pause_until = 0.0
        self.thr = {0: 9.0, 2: 9.0}; self.untils = []
        self.rate = {0: 200000, 2: 200000}; self.lo = {0: 446105006, 2: 446105006}
        self.S = {0: True, 2: True}; self.fault = {0: 0, 2: 0}; self.fcs = {0: 25000, 2: 25000}; self.events = []
        self.th = [threading.Thread(target=self._rep, daemon=True), threading.Thread(target=self._pub, daemon=True)]
        for ep, ch in data: self.th.append(threading.Thread(target=self._data, args=(ep, ch), daemon=True))
        for t in self.th: t.start()
        time.sleep(0.3)
    def _rep(self):
        s = self.ctx.socket(zmq.REP); s.setsockopt(zmq.LINGER, 0); s.bind(CTL)
        p = zmq.Poller(); p.register(s, zmq.POLLIN)
        while self.run:
            if not p.poll(100): continue
            while self.run and time.time() < self.pause_until: time.sleep(0.05)   # host stalled (Ctrl-Z): not reading
            raw = s.recv_string(); f = raw.split(); u = 0
            if f and f[-1].startswith("until="): u = int(f[-1][6:]); f = f[:-1]
            c = " ".join(f); self.untils.append(u); time.sleep(self.delay)
            try:
                if u and time.time() * 1000 > u:
                    self.expired.append(c); s.send_string("ERR expired: read late; ignored"); continue
                self.cmds.append(c)
                if c == "ping": s.send_string("OK pong"); continue
                if c.startswith("start"):                                 # the real host: stop, drain, reset, start
                    t_end = time.time() + self.start_s
                    while self.run and time.time() < t_end: time.sleep(0.05)
                    if not self.run: break
                    if self.warn_start:
                        s.send_string("OK ant%s: OK started (WARN reset: epoch 3 -> 3, FRAME_COUNT 0 (UNEXPECTED: want epoch+1 and 0));" % c.split()[1]); continue
                if c.startswith("thr"):
                    a, db = c.split()[1:3]; self.thr[int(a)] = float(db)
                if c.startswith("reset"): s.send_string("ERR ant%s: ERR streaming: stop first;" % c.split()[1]); continue
                if c.startswith("bw"):
                    a, hz = c.split()[1:3]; self.rate[int(a)] = int(float(hz))
                s.send_string("OK " + c)
            except zmq.ZMQError:
                break
        s.close()
    def _pub(self):
        s = self.ctx.socket(zmq.PUB); s.setsockopt(zmq.LINGER, 0); s.bind(META)
        t = 0
        while self.run:
            time.sleep(0.25); t += 1
            for a, m in ((0, "0004"), (2, "2020")):
                s.send_string("P %d 1 1 00 100 22 %s ok" % (a, m))
                if self.S[a]:
                    s.send_string(S_LINE.format(a=a, t=t, fault=self.fault[a], fcs=self.fcs[a], m=m, port=PORT[a],
                                                rate=self.rate[a], lo=self.lo[a], thr=self.thr[a]))
            while self.events: s.send_string(self.events.pop(0))
        s.close()
    def _data(self, ep, ch):                     # 16-ch frames at about real time, one tone
        s = self.ctx.socket(zmq.PUB); s.setsockopt(zmq.LINGER, 0); s.setsockopt(zmq.SNDHWM, 32); s.bind(ep)
        nfr = 182; f = np.arange(nfr); ph = 0
        while self.run:
            x = np.zeros((nfr, 16), np.complex64); x[:, ch] = 0.5 * np.exp(1j * 2 * np.pi * 0.1 * (f + ph))
            try: s.send(x.tobytes(), zmq.NOBLOCK)
            except zmq.Again: pass
            ph += nfr; time.sleep(nfr / 25000.0)
        s.close()
    def close(self):
        self.run = False
        for t in self.th: t.join(timeout=2)
        self.ctx.term()

def wait(pred, t=5.0):
    t0 = time.time()
    while time.time() - t0 < t:
        if pred(): return True
        time.sleep(0.05)
    return pred()

def press(b, name):
    setattr(b, name, 1); setattr(b, name, 0)

TEXTS = []                                       # every probe text seen: all must fit MAXLEN
def T(b):
    t = (b.status(), b.alerts(), b.last_msg()); TEXTS.extend(t); return t

def unit():
    import v45_link_epy as L
    n0 = threading.active_count()
    a = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DA, ant=0)
    chk("constructing the block opens nothing (GRC builds one just to inspect it)", threading.active_count() == n0)
    chk("button properties do not shadow start()/stop()", callable(L.blk.start) and callable(L.blk.stop)
        and isinstance(L.blk.__dict__["btn_start"], property))
    chk("mask text", L.mask_text(0x2004) == "..2..........D.." and L.mask_text(0) == "." * 16)
    chk("status before start: no host yet", "no host status yet" in T(a)[0], a.status())
    press(a, "btn_resend")
    chk("Resend with no host rate known: the note is shown, not overwritten", "bandwidth not sent" in T(a)[2], a.last_msg())
    h = FakeHost()
    b = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DB, ant=2)
    a.start(); b.start()
    chk("start() pings the host (real reply 'OK pong'), with a deadline", wait(lambda: "ping -> OK pong" in a.last_msg())
        and all(u > time.time() * 1000 for u in h.untils[:1]), a.last_msg())
    chk("status: ant0 from ITS S line", wait(lambda: T(a)[0] == "ant0 RUN 400000 rec/s 25000 fr/s 1136 pkt/s open ..2............. thr 9.00 bw 200000"), a.status())
    chk("alerts: OK when GUI and host agree", wait(lambda: T(a)[1].startswith("OK --")), a.alerts())
    chk("status: ant2 separate (mask 2020 = ch5, ch13)", wait(lambda: "open .....5.......D.." in T(b)[0]), b.status())
    h.thr[0] = 7.5
    chk("alert: threshold differs from the host", wait(lambda: "THR: host 7.50, GUI 9.00" in T(a)[1]), a.alerts())
    a.thr = 10.5
    chk("threshold slider -> 'thr 0 10.50', then no alert", wait(lambda: "thr 0 10.50" in h.cmds)
        and wait(lambda: T(a)[1].startswith("OK --")), a.alerts())
    h.delay = 0.15
    before = len(h.cmds)
    for v in np.arange(9.5, 14.01, 0.5): b.thr = float(v)
    wait(lambda: "thr 2 14.00" in h.cmds); time.sleep(0.5); h.delay = 0.0
    sent = [c for c in h.cmds[before:] if c.startswith("thr 2")]
    chk("slider drag coalesced: fewer sends than values, newest last", sent and sent[-1] == "thr 2 14.00" and len(sent) < 10, str(sent))
    n = len(h.cmds); b.thr = 14.0; time.sleep(0.3)
    chk("an unchanged value sends nothing", len(h.cmds) == n)
    a.bw = 400e3
    chk("bandwidth chooser -> 'bw 0 400000', status shows the HOST rate", wait(lambda: "bw 0 400000" in h.cmds)
        and wait(lambda: T(a)[0].endswith("bw 400000") and T(a)[1].startswith("OK --")), a.status())
    h.rate[0] = 200000
    chk("alert: host rate != GUI (axis wrong)", wait(lambda: "AXIS WRONG: host bw 200000, GUI 400000" in T(a)[1]), a.alerts())
    n = len(h.cmds); press(a, "btn_resend")
    chk("Resend pushes threshold, and bandwidth because the host differs", wait(lambda: "bw 0 400000" in h.cmds[n:] and "thr 0 10.50" in h.cmds[n:]), str(h.cmds[n:]))
    wait(lambda: T(a)[0].endswith("bw 400000")); time.sleep(1.2)
    n = len(h.cmds); press(a, "btn_resend"); time.sleep(0.8)
    chk("Resend with the host rate already right: no live DDC change", "thr 0 10.50" in h.cmds[n:]
        and not any(c.startswith("bw") for c in h.cmds[n:]), str(h.cmds[n:]))
    h.lo[0] = 446200000
    chk("alert: LO differs (axis wrong)", wait(lambda: "AXIS WRONG: host LO 446200000 != --lo 446105006" in T(a)[1]), a.alerts())
    h.lo[0] = 446105006
    n = len(h.cmds); press(b, "btn_start"); press(b, "btn_start")
    time.sleep(0.6)
    chk("Start button: one 'start 2' even for a double press within 1 s", h.cmds[n:].count("start 2") == 1, str(h.cmds[n:]))
    press(a, "btn_reset")
    chk("Reset while streaming: the host's refusal is shown", wait(lambda: "reset 0 -> ERR" in T(a)[2]), a.last_msg())
    press(a, "btn_stop")
    chk("Stop button -> 'stop 0'", wait(lambda: "stop 0" in h.cmds), str(h.cmds[-3:]))
    h.events.append("E 0 FAULT control timeout"); h.events.append("E 0 thr 0 9.00 raw 2033")
    chk("a FAULT event stays first on the line after a later benign event", wait(lambda: T(a)[2].startswith("PROBLEM") and "FAULT control timeout" in a.last_msg()), a.last_msg())
    h.events.append("E 2 rate 2 200000 200000"); time.sleep(0.6)
    chk("events of the other antenna do not appear here", "rate 2" not in a.last_msg(), a.last_msg())
    h.fault[0] = 1
    chk("fault field -> FAULT state + alert", wait(lambda: T(a)[0].startswith("ant0 FAULT") and "THREAD FAULT" in a.alerts()), a.alerts())
    h.fault[0] = 0; h.fcs[0] = -1
    chk("frames/s after a reset reads n/a, not -1", wait(lambda: " n/a fr/s" in T(a)[0]), a.status())
    h.fcs[0] = 25000
    x = np.full((3, 16), -130.0, np.float32); a.work([x], [])
    chk("all channels silent -> loudest none", wait(lambda: T(a)[1].endswith("loudest none")), a.alerts())
    x[:, 7] = -20.0; a.work([x], [])
    chk("loudest channel from the power vector", T(a)[1].endswith("loudest ch7 -20.0 dB"), a.alerts())
    with a._lock:                                # 4 s of 3 vectors/s where 10/s are due (200 kS/s)
        t = time.time(); a._rate_win = [(t - 4.0 + 0.25 * i, 1 if i % 3 == 0 else 0) for i in range(16)]
    chk("alert: the GUI receives less than the full stream", "GUI GETS" in T(a)[1] and "OF THE STREAM" in a.alerts(), a.alerts())
    with a._lock: a._rate_win = []
    wrong = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DB, ant=0); wrong.start()
    chk("alert: this panel's port carries the other antenna", wait(lambda: "PORT 15556 CARRIES ANT 2, THIS PANEL IS ANT 0" in T(wrong)[1]), wrong.alerts())
    wrong.stop()
    off = L.blk(meta_addr=META, ctl_addr=CTL, data_addr="ipc:///tmp/x", ant=0); off.start()
    chk("alert: port check off for a non-tcp address", wait(lambda: T(off)[1].startswith("PORT CHECK OFF")), off.alerts())
    off.stop()
    press(a, "btn_start")
    chk("a clean Start clears the old PROBLEM", wait(lambda: "start 0 -> OK" in a.last_msg() and not T(a)[2].startswith("PROBLEM")), a.last_msg())
    h.S[0] = False
    chk("status says the host went silent", wait(lambda: "host silent" in T(a)[0], 6.0), a.status())
    t0 = time.time(); a.stop(); b.stop(); dt = time.time() - t0
    chk("stop() with a live host returns promptly", dt < 2.5, "%.2f s" % dt)
    h.close()
    # ---- a Start whose reset was not as expected: reported as a PROBLEM, not a clean OK
    hw = FakeHost(warn_start=True)
    w = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DA, ant=0); w.start(); time.sleep(0.4); press(w, "btn_start")
    chk("'OK started (WARN ... UNEXPECTED ...)' becomes a PROBLEM", wait(lambda: T(w)[2].startswith("PROBLEM") and "UNEXPECTED" in w.last_msg()), w.last_msg())
    w.stop(); hw.close()
    # ---- host stalled (Ctrl-Z) past the deadline: the command is refused, never run late
    hs = FakeHost()
    st = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DA, ant=0, timeout_s=2.0); st.start()
    wait(lambda: "ping" in hs.cmds); hs.pause_until = time.time() + 4.0; press(st, "btn_start")
    chk("stalled host: the GUI times out (and says the host may still act)", wait(lambda: "no reply" in T(st)[2], 6.0), st.last_msg())
    time.sleep(3.0)
    chk("after 'fg' the abandoned 'start 0' is refused as expired, NOT executed",
        "start 0" not in hs.cmds and "start 0" in hs.expired, "executed %s, expired %s" % (hs.cmds, hs.expired))
    st.stop(); hs.close()
    # ---- no host: nothing replays later, stop() is prompt, restart in-process works
    c = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DA, ant=0); c.start()
    time.sleep(0.2); press(c, "btn_start"); time.sleep(1.1); press(c, "btn_stop")
    chk("no host: commands fail fast as not reachable, the GUI never waits", wait(lambda: "not reachable" in c.last_msg(), 4.0), c.last_msg())
    time.sleep(2.5)
    h2 = FakeHost(); time.sleep(3.0)
    chk("presses made during the outage never reach the host when it appears (ZMQ_IMMEDIATE)",
        not any(x.startswith(("start", "stop")) for x in h2.cmds + h2.expired), str(h2.cmds))
    chk("the failure stays visible", "failure" in T(c)[2] or "ERR" in c.last_msg(), c.last_msg())
    c.thr = 12.0
    chk("after the outage the next command works", wait(lambda: "thr 0 12.00 -> OK" in T(c)[2], 6.0), c.last_msg())
    t0 = time.time(); c.stop(); dt = time.time() - t0
    chk("stop() returns promptly", dt < 2.5, "%.2f s" % dt)
    c.start()
    chk("restart in the same process: the control link works again", wait(lambda: "ping -> OK pong" in c.last_msg(), 4.0), c.last_msg())
    c.stop(); h2.close()
    h3 = FakeHost(start_s=5.0)
    p = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DA, ant=0); q = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DB, ant=2)
    p.start(); q.start(); time.sleep(0.5)
    press(p, "btn_start"); press(q, "btn_start"); q.thr = 12.0
    ok = wait(lambda: "thr 2 12.00 -> OK" in T(q)[2] and "start 0 -> OK" in T(p)[2], 20.0)
    chk("two Starts on a host serving one command at a time: both done, the queued slider not dropped", ok,
        "%s || %s" % (p.last_msg(), q.last_msg()))
    p.stop(); q.stop(); h3.close()
    h4 = FakeHost(start_s=60.0)
    base = threading.active_count(); t0 = time.time(); worst = 0.0
    for i in range(40):
        e = L.blk(meta_addr=META, ctl_addr=CTL, data_addr=DA, ant=0); e.start(); time.sleep(0.05)
        if i % 2: press(e, "btn_start"); time.sleep(0.1)
        t1 = time.time(); e.stop(); worst = max(worst, time.time() - t1)
    time.sleep(0.5)
    chk("40 start/stop cycles with commands in flight: no hang, no abort, no thread left",
        worst < 2.5 and threading.active_count() <= base, "worst stop %.2f s, threads %d -> %d, total %.1f s"
        % (worst, base, threading.active_count(), time.time() - t0))
    h4.run = False; h4.close()
    longest = max(TEXTS, key=len)
    bad = [t for t in TEXTS if not L.fits(t)]
    chk("every status / alerts / last line seen fits %d chars and %d px (est.)" % (L.MAXLEN, L.MAXPX), not bad,
        "%d texts, longest %d chars: %s" % (len(TEXTS), len(longest), (bad or [longest])[0]))
    chk("cap() of a glyph-heavy text respects the pixel budget", L.fits(L.cap("W" * 300)) and L.fits(L.cap("M" * 50 + "x" * 200)))

def smoke(gen):
    src = open(gen).read()
    chk("generated: spectrum autoscale off (a silent channel would drag it to -380 dB)",
        src.count("enable_autoscale(False)") >= 4 and "spec_a.enable_autoscale(False)" in src)
    chk("generated: ZMQ SUB queue 64 messages (drop, do not lag)", src.count("zeromq.sub_source(gr.sizeof_gr_complex, 1, data_") == 2
        and ", 64, '')" in src)
    chk("generated: one host link per antenna", "self.v45_a = " in src and "self.v45_b = " in src)
    for title, data in (("both antennas", ((DA, 2), (DB, 5))), ("only the FIRST antenna streams (second stopped)", ((DA, 2),))):
        h = FakeHost(data=data)
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", V45_DEBUG="1")
        p = subprocess.Popen([sys.executable, "-u", gen, "--data-a", DA, "--data-b", DB, "--meta", META, "--ctl", CTL],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, text=True)
        time.sleep(12.0)
        alive = p.poll() is None
        p.terminate()
        try: out, _ = p.communicate(timeout=10)
        except subprocess.TimeoutExpired: p.kill(); out, _ = p.communicate()
        h.close()
        bad = [l for l in out.splitlines() if not l.startswith("V45DBG") and ("Traceback" in l or "Error" in l or "error" in l)]
        items = {}
        for m in re.finditer(r"V45DBG ant=(\d) items=(\d+)", out): items.setdefault(int(m.group(1)), []).append(int(m.group(2)))
        a = items.get(0, [])
        st = re.findall(r"V45DBG ant=0 items=\d+ status=(.*)", out)
        chk("[%s] ran 12 s headless without exiting" % title, alive, "" if alive else out[-600:])
        chk("[%s] no exception / error lines" % title, not bad, "; ".join(bad[:3]))
        chk("[%s] host link pinged the control socket" % title, h.cmds.count("ping") >= 2, str(h.cmds))
        late = a[len(a) // 2:]
        chk("[%s] first antenna's display keeps updating to the end" % title,
            len(late) >= 3 and late[-1] > late[0], "ant0 items per second: %s" % a[-6:])
        good = [x for x in st if x.startswith("ant0 RUN")]
        chk("[%s] panel A status: RUN, ch2 open, NO warnings with the default --lo / ports" % title,
            good and "open ..2" in good[-1] and "[" not in good[-1] and "no errors" in good[-1], good[-1] if good else str(st[-2:]))

def qtvis(gen):
    """The 6 status labels must stay VISIBLE: a GRC label lives in a Qt toolbar, and a label wider than
    its toolbar is moved to the hidden overflow menu (and stays hidden). Offscreen, real generated GUI."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, os.path.dirname(os.path.abspath(gen)))
    import importlib; G = importlib.import_module(os.path.basename(gen)[:-3])
    import v45_link_epy as L
    from PyQt5 import Qt
    app = Qt.QApplication(sys.argv[:1])
    names = ["lbl_a", "lbl_al_a", "lbl_ev_a", "lbl_b", "lbl_al_b", "lbl_ev_b"]
    def pump(t=1.2):
        t0 = time.time()
        while time.time() - t0 < t: app.processEvents(); time.sleep(0.02)
    def build(W, text):
        tb = G.chan16_v45_validate(data_a=DA, data_b=DB, meta=META, ctl=CTL, ant_a=0, ant_b=2, lo=446105006)
        for blk in (tb.v45_a, tb.v45_b):                  # the probes poll these at 4 Hz
            blk.status = blk.alerts = blk.last_msg = (lambda t=text: t)
        tb.resize(W, 1000); tb.show(); pump()
        return tb
    worst = {"capped 300 x W (widest glyph)": L.cap("W" * 300),
             "capped all-caps alert text": L.cap(("PORT 15556 CARRIES ANT 2, THIS PANEL IS ANT 0: RESTART GUI WITH --ANT-A/--ANT-B; "
                                                 "ANT 0 IS ON PORT 15555, PANEL READS 15556; AXIS WRONG")),
             "100-char realistic alert": L.cap("AXIS WRONG: host bw 400000, GUI 200000 (Resend); THR: host 9.00, GUI 12.00 (Resend); GUI GETS 63%")}
    for W in (1366, 1920):
        for what, text in worst.items():
            tb = build(W, text)
            vis = {n: getattr(tb, "_%s_label" % n).isVisible() for n in names}
            chk("Qt %d px, %s: all 6 status labels visible" % (W, what), all(vis.values()), str(vis))
            tb.close(); pump(0.3)
    tb = build(1366, "X" * 260)                           # negative control: the check must see hiding
    vis = {n: getattr(tb, "_%s_label" % n).isVisible() for n in names}
    chk("negative control: a 260-char label IS detected as hidden at 1366 px", not any(vis.values()), str(vis))
    tb.close(); pump(0.3)

if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--smoke": smoke(sys.argv[2])
    elif len(sys.argv) > 2 and sys.argv[1] == "--qt": qtvis(sys.argv[2])
    else: unit()
    v = all(ok for _, ok, _ in res)
    print("V45 LINK TESTS: %d checks, %d failed -> %s" % (len(res), sum(not ok for _, ok, _ in res), "PASS" if v else "FAIL"))
    sys.exit(0 if v else 1)
