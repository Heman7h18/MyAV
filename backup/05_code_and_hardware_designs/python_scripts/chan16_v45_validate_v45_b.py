"""v4.5 host link for ONE antenna -- the GRC embedded block of chan16_v45_validate.grc (two instances,
one per antenna). Source of truth: this file; build_chan16_v45_validate.py embeds it.
Local only (HemP / Avgarde Systems), 2026-10-01.

Status: subscribes to host v4 metadata (ZMQ SUB): every antenna's "S ..." line (once a second; the
others are needed for the port check) and THIS antenna's "E <ant> ..." events; per-packet "P" lines
are not subscribed. The host is the authority. Three probes, each capped at MAXLEN characters (a
GRC label lives in a Qt toolbar, and a label wider than its toolbar is hidden in the overflow menu):
status() what the host reports; alerts() errors and every disagreement between GUI and host (rate,
LO, threshold, the data port carrying another antenna, the GUI receiving less than the full stream);
last_msg() the command in flight / last reply / problem event.
Control: slider / chooser / button values go to the host control socket (ZMQ REQ) on a worker
thread, so the Qt GUI never waits. Slider drags are coalesced; a repeat press of a button within 1 s
is ignored; ZMQ_IMMEDIATE means nothing is ever queued to a host that is not there, and commands
queued while the link was failing are dropped and shown, never replayed later. "Resend" pushes the
threshold, and the bandwidth only if the host's rate differs (a live DDC change glitches the stream).
Threads end by themselves (every wait is a short poll that checks the run flag), each closes its
own socket, and the context is terminated only after both are gone: zmq contexts must not be
destroyed under a socket another thread is blocked on.
Input: this antenna's per-channel power vector (16 floats, dB): "loudest channel", and the block is
in the flowgraph so it gets start()/stop(). One input per block: if the other antenna stops, this one
keeps running. No socket or thread exists before start(): GRC builds one instance to inspect it.
"""
import os, queue, threading, time
import numpy as np
from gnuradio import gr

try:
    import zmq
except ImportError:                      # GRC must still be able to inspect the block
    zmq = None

BENIGN = ("mapping", "start", "stop", "rate", "thr", "reset: epoch")
MAXLEN = 100                             # characters per label text
MAXPX = 1100                             # and estimated pixels: visible at 1366 px with the label prefix


def _px(c):                              # conservative glyph widths (offscreen Qt font: avg 9 px, W 17 px)
    if c in "WM": return 17
    if c.isupper() or c in "mw%@": return 13
    if c.isalnum(): return 9
    return 5


def cap(t, n=MAXLEN, px=MAXPX):
    """Cut a label text to n characters and an estimated px width: a GRC label lives in a Qt toolbar,
    and a label wider than its toolbar is moved to the hidden overflow menu (and stays hidden)."""
    w, out = 0, []
    for i, c in enumerate(t):
        w += _px(c)
        if i >= n or w > px:
            return "".join(out[:-3]) + "..."
        out.append(c)
    return t


def fits(t):
    return len(t) <= MAXLEN and sum(_px(c) for c in t) <= MAXPX


def mask_text(m):
    return "".join("%X" % c if (m >> c) & 1 else "." for c in range(16))


class blk(gr.sync_block):
    """v4.5 host link (one antenna): status from host metadata, settings to host control."""

    def __init__(self, meta_addr="tcp://127.0.0.1:5561", ctl_addr="tcp://127.0.0.1:5560",
                 data_addr="tcp://127.0.0.1:5555", ant=0, lo=446105006, thr=9.0, bw=200e3,
                 btn_start=0, btn_stop=0, btn_reset=0, btn_resend=0, timeout_s=20.0):
        gr.sync_block.__init__(self, name="v4.5 host link", in_sig=[(np.float32, 16)], out_sig=None)
        self._meta, self._ctl, self._tmo = str(meta_addr), str(ctl_addr), float(timeout_s)
        try:
            self._port = int(str(data_addr).rsplit(":", 1)[1])
        except (IndexError, ValueError):
            self._port = 0               # alerts() says the port check is off
        self._ant, self._lo = int(ant), float(lo)
        self._val = {"thr": float(thr), "bw": float(bw), "btn_start": btn_start, "btn_stop": btn_stop,
                     "btn_reset": btn_reset, "btn_resend": btn_resend}
        self._lock = threading.Lock()
        self._S = {}                     # ant -> latest "S" fields, "_t" = arrival time (all antennas)
        self._note, self._t_note = "", 0.0
        self._rate_win = []              # (time, items) of recent work() calls: does the GUI get the full stream?
        self._loud, self._t_work = None, 0.0
        self._items = 0                  # frames seen by work() (debug / tests)
        self._last = "no command sent yet"
        self._last_err = ""              # latest failed command (kept until a command succeeds)
        self._event = ""
        self._err_event, self._t_err = "", 0.0
        self._busy = ""
        self._ver, self._press = {}, {}
        self._link_epoch = 0             # +1 each time the control link fails
        self._run = False
        self._threads, self._ctx = [], None
        self._q = queue.Queue()

    # ------------------------------------------------------------------ GRC callbacks (Qt thread)
    def _setter(key):
        def get(self):
            return self._val[key]

        def put(self, v):
            old = self._val[key]; self._val[key] = v
            if key == "thr":
                if v != old: self._post("thr", "thr %d %.2f" % (self._ant, float(v)))
            elif key == "bw":
                if v != old: self._post("bw", "bw %d %.0f" % (self._ant, float(v)))
            elif v and not old:          # buttons act on the press; a repeat within 1 s is ignored
                now = time.time()
                if now - self._press.get(key, 0.0) < 1.0:
                    return
                self._press[key] = now
                if key == "btn_resend":
                    self._post("thr", "thr %d %.2f" % (self._ant, float(self._val["thr"])))
                    hb = self._host_float("rate")
                    if hb is None:
                        with self._lock: self._note, self._t_note = "Resend: bandwidth not sent (host rate unknown)", time.time()
                    elif abs(hb - float(self._val["bw"])) >= 1.0:
                        self._post("bw", "bw %d %.0f" % (self._ant, float(self._val["bw"])))
                else:
                    self._post(None, "%s %d" % (key[4:], self._ant))   # btn_start -> "start <ant>"
        return property(get, put)

    thr = _setter("thr"); bw = _setter("bw")
    # (named btn_*: start()/stop() are the block's own life-cycle methods)
    btn_start = _setter("btn_start"); btn_stop = _setter("btn_stop")
    btn_reset = _setter("btn_reset"); btn_resend = _setter("btn_resend")
    del _setter

    def _post(self, key, cmd):
        with self._lock:
            v = None
            if key is not None:
                v = self._ver.get(key, 0) + 1; self._ver[key] = v
            ep = self._link_epoch
        self._q.put((key, v, ep, cmd))

    def _host_float(self, k):
        with self._lock:
            s = self._S.get(self._ant, {})
            v = s.get(k)
            fresh = s and time.time() - s.get("_t", 0) <= 3.0
        try:
            return float(v) if (v is not None and fresh) else None
        except ValueError:
            return None

    # ------------------------------------------------------------------ probes (function-probe thread)
    def _mine(self):
        with self._lock:
            return dict(self._S.get(self._ant, {})), {a: dict(v) for a, v in self._S.items()}

    def last_msg(self):
        with self._lock:
            busy, last, lerr, ev, err, terr = self._busy, self._last, self._last_err, self._event, self._err_event, self._t_err
            note = self._note if time.time() - self._t_note < 10.0 else ""
            qn = self._q.qsize()
        if err:                          # a problem outranks everything else on this line
            return cap("PROBLEM (%.0f s ago): %s" % (time.time() - terr, err))
        if busy:
            return cap("sending: %s ...%s" % (busy, ("  (%d queued)" % qn) if qn else ""))
        if note:
            return cap(note)
        if lerr and lerr != last:
            return cap("last failure: " + lerr)
        return cap("last: " + last + (("   | event: " + ev) if ev else ""))

    def status(self):
        ant = self._ant
        s, _ = self._mine()
        if not s:
            return cap("ant%d: no host status yet (is rx_channelize_multi_v4 --v4 running?)" % ant)
        age = time.time() - s.get("_t", 0)
        if age > 3.0:
            return cap("ant%d: host silent for %.0f s (stopped, exited, or not in its --ant list)" % (ant, age))
        g = lambda k: s.get(k, "?")
        try:
            m = int(s.get("mask", "0"), 16)
        except ValueError:
            m = 0
        fcs = g("fc_s")
        state = "FAULT" if g("fault") == "1" else ("RUN" if g("running") == "1" else "STOP")
        return cap("ant%d %s %s rec/s %s fr/s %s pkt/s open %s thr %s bw %s"
                   % (ant, state, g("rec_s"), "n/a" if fcs.startswith("-") else fcs, g("pkts_s"), mask_text(m),
                      g("thr_db"), g("rate")))

    def alerts(self):
        """Errors and every GUI-vs-host disagreement, most important first; 'OK ...' when none."""
        ant = self._ant
        s, allS = self._mine()
        now = time.time()
        out = []
        if not self._port:
            out.append("PORT CHECK OFF (data address is not tcp://host:port)")
        for a, d in allS.items():        # another antenna's stream on THIS panel's port
            try:
                if a != ant and now - d.get("_t", 0) <= 3.0 and int(d.get("port", "0")) == self._port:
                    out.append("PORT %d CARRIES ANT %d, THIS PANEL IS ANT %d: restart GUI with --ant-a/--ant-b" % (self._port, a, ant))
            except ValueError:
                pass
        if s and now - s.get("_t", 0) <= 3.0:
            g = lambda k: s.get(k, "?")
            def num(k):
                try: return float(s[k])
                except (KeyError, ValueError): return None
            if g("fault") == "1": out.append("THREAD FAULT")
            if g("rd_err") == "1": out.append("REGISTER READ FAILED")
            if g("hard_err") == "1": out.append("HARD ERRORS (host SUMMARY)")
            if g("rb_ovf") == "1": out.append("RB141 OVERFLOW")
            for k in ("late", "resync", "uhd_ovf", "uhd_err", "ambiguous", "zsend_err"):
                if s.get(k, "0") not in ("0", "", "?"): out.append("%s %s" % (k, s[k]))
            hp, hb, hl, ht = num("port"), num("rate"), num("lo"), num("thr_db")
            if hp is not None and self._port and int(hp) != self._port:
                out.append("ANT %d IS ON PORT %d, PANEL READS %d" % (ant, int(hp), self._port))
            if hb is not None and abs(hb - float(self._val["bw"])) >= 1.0:
                out.append("AXIS WRONG: host bw %.0f, GUI %.0f (Resend)" % (hb, float(self._val["bw"])))
            if hl is not None and abs(hl - self._lo) >= 1.0:
                out.append("AXIS WRONG: host LO %.0f != --lo %.0f" % (hl, self._lo))
            if ht is not None and abs(ht - float(self._val["thr"])) >= 0.005:
                out.append("THR: host %.2f, GUI %.2f (Resend)" % (ht, float(self._val["thr"])))
            if g("rb_ovf_at_start") == "1": out.append("RB141 set before start")
            frac = self._rx_fraction()
            if frac is not None and frac < 0.9 and g("running") == "1":
                out.append("GUI GETS %.0f%% OF THE STREAM (display drops data: CPU?)" % (100 * frac))
        if not out:
            with self._lock:
                loud = self._loud if now - self._t_work <= 2.0 else None
                nodata = self._t_work == 0.0 or now - self._t_work > 2.0
            return cap("OK -- no errors, GUI matches host; loudest %s"
                       % (("ch%d %.1f dB" % loud) if loud else ("none (no data)" if nodata else "none")))
        return cap("; ".join(out))

    def _rx_fraction(self):
        """Power vectors received per second / expected (frames/s = bw/8, keep 1 in max(1, bw/80))."""
        bw = float(self._val["bw"])
        exp = (bw / 8.0) / max(1, int(bw / 8.0 / 10.0))
        with self._lock:
            w = list(self._rate_win)
        if len(w) < 2 or w[-1][0] - w[0][0] < 3.0 or exp <= 0:
            return None
        got = sum(n for _, n in w[1:]) / (w[-1][0] - w[0][0])
        return got / exp

    # ------------------------------------------------------------------ stream input
    def work(self, input_items, output_items):
        x = input_items[0]; n = len(x)
        if n:
            v = x[-1]; c = int(np.argmax(v)); now = time.time()
            with self._lock:
                self._loud = (c, float(v[c])) if v[c] > -120.0 else None
                self._t_work = now; self._items += n
                self._rate_win.append((now, n))
                while self._rate_win and now - self._rate_win[0][0] > 4.0:
                    self._rate_win.pop(0)
        return n

    # ------------------------------------------------------------------ life cycle
    def start(self):
        if zmq is None:
            self._last = "pyzmq missing: no host link"
            return True
        self._q = queue.Queue()          # nothing left over from an earlier run
        with self._lock:
            self._err_event = ""; self._last_err = ""
        self._run = True
        self._ctx = zmq.Context()
        self._threads = [threading.Thread(target=self._reader, daemon=True),
                         threading.Thread(target=self._worker, daemon=True)]
        for t in self._threads:
            t.start()
        self._post(None, "ping")         # proves the control path at start
        return True

    def stop(self):
        self._run = False
        for t in self._threads:
            t.join(timeout=2.0)          # every wait in them is <= 200 ms
        if self._ctx is not None and not any(t.is_alive() for t in self._threads):
            self._ctx.term()             # safe: both threads closed their sockets
        self._ctx = None
        return True

    def _reader(self):                   # owns the SUB socket
        s = self._ctx.socket(zmq.SUB)
        s.setsockopt(zmq.LINGER, 0)
        for p in ("S ", "E %d " % self._ant):
            s.setsockopt(zmq.SUBSCRIBE, p.encode())
        s.connect(self._meta)
        poll = zmq.Poller(); poll.register(s, zmq.POLLIN)
        dbg, t_dbg = os.environ.get("V45_DEBUG") == "1", time.time()
        while self._run:
            if dbg and time.time() - t_dbg >= 1.0:
                t_dbg = time.time()
                print("V45DBG ant=%d items=%d status=%s | alerts=%s" % (self._ant, self._items, self.status(), self.alerts()), flush=True)
            if not poll.poll(200):
                continue
            line = s.recv(zmq.NOBLOCK).decode("ascii", "replace").strip()
            f = line.split()
            if len(f) < 2:
                continue
            with self._lock:
                if f[0] == "S":
                    try:
                        a = int(f[1])
                    except ValueError:
                        continue
                    d = {"_t": time.time()}
                    for kv in f[2:]:
                        if "=" in kv:
                            k, v = kv.split("=", 1); d[k] = v
                    self._S[a] = d
                elif f[0] == "E":
                    ev = line.split(None, 2)[2] if len(f) > 2 else ""
                    self._event = ev
                    if not ev.startswith(BENIGN) or "UNEXPECTED" in ev:
                        self._err_event, self._t_err = ev, time.time()
        s.close()

    def _worker(self):                   # owns the REQ socket; the GUI thread never waits on it
        def make():
            r = self._ctx.socket(zmq.REQ)
            r.setsockopt(zmq.LINGER, 0)
            r.setsockopt(zmq.IMMEDIATE, 1)   # never queue a command to a host that is not connected
            r.setsockopt(zmq.SNDTIMEO, 1000)
            r.connect(self._ctl)
            return r
        def fail(cmd, why):
            with self._lock:
                self._link_epoch += 1
                self._busy = ""
                self._last = self._last_err = "%s -> ERR %s" % (cmd, why)
        r = make()
        poll = zmq.Poller(); poll.register(r, zmq.POLLIN)
        while self._run:
            try:
                key, ver, ep, cmd = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            with self._lock:
                if key is not None and self._ver.get(key) != ver:
                    continue             # a newer value of the same setting is queued
                if ep < self._link_epoch:
                    self._last = "dropped '%s' (queued while the host was not answering)" % cmd
                    continue
                self._busy = cmd
            try:                         # the host refuses it if read after this deadline (host stalled)
                r.send_string("%s until=%d" % (cmd, int((time.time() + self._tmo) * 1000)))
            except zmq.Again:
                fail(cmd, "host control %s not reachable" % self._ctl)
                poll.unregister(r); r.close(); r = make(); poll.register(r, zmq.POLLIN)
                continue
            t0, rep = time.time(), None
            while self._run and time.time() - t0 < self._tmo:
                if poll.poll(100):
                    rep = r.recv_string(); break
            if rep is None:
                if self._run:
                    fail(cmd, "no reply in %.0f s (the host may still carry it out)" % self._tmo)
                poll.unregister(r); r.close()
                if not self._run:
                    return
                r = make(); poll.register(r, zmq.POLLIN)
                continue
            with self._lock:
                self._busy = ""; self._note = ""
                self._last = "%s -> %s" % (cmd, rep)
                if "WARN" in rep or "UNEXPECTED" in rep:      # e.g. the reset inside a Start not as expected
                    k = rep.find("WARN")
                    self._err_event, self._t_err = "%s: %s" % (cmd, rep[k:] if k >= 0 else rep), time.time()
                elif rep.startswith("OK"):
                    self._last_err = ""
                    if cmd.startswith("start"):
                        self._err_event = ""     # a clean Start clears an old problem
                else:
                    self._last_err = "%s -> %s" % (cmd, rep)
        r.close()
