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
  5 the GUI receives >= 90 % of the stream (both chains), and the A-vs-B phase path runs
Run with the sdr_env python:  /home/avgarde/miniconda3/envs/sdr_env/bin/python v5/grc/test_v5_gui.py
"""
import os, sys, threading, time
import numpy as np
import zmq

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
P = {"data_a": 6555, "data_b": 6556, "meta": 6561, "ctl": 6560}
RESULTS = []


def check(ok, what):
    RESULTS.append((bool(ok), what)); print("  %s  %s" % ("PASS" if ok else "FAIL", what), flush=True)


class FakeHost:
    """Publishes a 16-channel stream per chain (a CW at the centre of channel 4, chain B 30 deg ahead),
    S/G/R lines once a second, and answers control commands like rx_channelize_v5."""
    def __init__(self):
        self.ctx = zmq.Context(); self.run = True; self.cmds = []
        self.state = {"thr": 9.0, "gain": 30.0, "bw": 200e3, "lo": 446.10625e6, "sw": None, "running": 1}
        self.lock = threading.Lock()
        self.th = [threading.Thread(target=f, daemon=True) for f in (self._data, self._meta, self._ctl)]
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
            a.send(x.astype(np.complex64).tobytes(), zmq.NOBLOCK); b.send(y.astype(np.complex64).tobytes(), zmq.NOBLOCK)
            sent += nfr
        a.close(); b.close()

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
            m.send_string("G t=%d running=%d sw=%s sw_byte=%s restarts=2 failures=0 autos=0 margin_ms=5.0 cmd_to_T=[n=2] off=[n=2]"
                          % (t, s["running"], "unknown" if sw is None else (",".join(str(a) for a in range(1, 9) if sw >> (a - 1) & 1) or "none"),
                             "--" if sw is None else "%02x" % sw))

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
                               meta="tcp://127.0.0.1:%d" % P["meta"], ctl="tcp://127.0.0.1:%d" % P["ctl"], rx_a=0, rx_b=2)
    tb.start(); tb.show()

    def pump(t):
        t0 = time.time()
        while time.time() - t0 < t: app.processEvents(); time.sleep(0.02)

    def sent_since(n0):
        with host.lock: return list(host.cmds[n0:])

    pump(4.0)
    check(host.cmds[:1] == ["ping"], "the link pings the host at start (%s)" % host.cmds[:1])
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
    check(al.startswith("OK") and "ch4" in al, "alerts: no disagreement, loudest ch4 on both chains: " + al)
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
