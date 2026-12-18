"""v5 host link -- the GRC embedded block of chan16_v5_operator.grc. Source of truth: this file;
build_chan16_v5_operator.py embeds it. Local only (HemP / Avgarde Systems), 2026-10-14.

One block for the whole coherent group (rx_channelize_v5): every control of the operator window goes
through it to the host's control socket (ZMQ REQ :5560), and every status line comes from the host's
metadata socket (ZMQ SUB :5561: "S" per chain per second, "G" group per second, "R" per restart,
"C" per chain per restart, "E" events; per-packet "P" lines are not subscribed). The host is the
authority; the GUI shows what the HOST reports and flags every disagreement with the GUI controls.
Controls: threshold, gain, bandwidth, LO frequency, the 8 antenna-switch check boxes (one byte), and
Start / Stop / Resync. A setting dragged quickly is coalesced (only the newest value goes); a repeat
press of a button within 1 s is ignored; ZMQ_IMMEDIATE + a deadline (until=) mean nothing is queued
to a host that is not there and nothing runs late. Threads end by themselves (short polls) and close
their own sockets before the context is terminated. Input (2026-10-15): chain A's half of the host's A-B pair
stream only (ONE input: a block with an input from each chain stalls both chains' displays whenever one chain's
stream pauses -- that was the 10-14 GUI's display lag). The input counts pairs for the pair-stream rate check.
The channel slider also sets the pair stream's channel (command xch). Probes (each
line capped: a Qt toolbar hides a label wider than itself): status(), restart(), switch(), alerts(),
last_msg().
"""
import os, queue, threading, time
import numpy as np
from gnuradio import gr

try:
    import zmq
except ImportError:                      # GRC must still be able to inspect the block
    zmq = None

MAXLEN, MAXPX = 140, 1100


def _px(c):
    if c in "WM": return 17
    if c.isupper() or c in "mw%@": return 13
    if c.isalnum(): return 9
    return 5


def cap(t, n=MAXLEN, px=MAXPX):
    w, out = 0, []
    for i, c in enumerate(t):
        w += _px(c)
        if i >= n or w > px:
            return "".join(out[:-3]) + "..."
        out.append(c)
    return t


def mask_text(m):
    return "".join("%X" % c if (m >> c) & 1 else "." for c in range(16))


def ant_list(m):
    m = int(m) & 0xFF
    return "none" if m == 0 else ",".join(str(a) for a in range(1, 9) if m & (1 << (a - 1)))


class blk(gr.sync_block):
    """v5 host link: operator controls -> host control; host metadata -> status lines."""

    def __init__(self, meta_addr="tcp://127.0.0.1:5561", ctl_addr="tcp://127.0.0.1:5560", rx_a=0, rx_b=2,
                 thr=9.0, gain=30.0, bw=200e3, freq_mhz=446.10625, sw_mask=0, xch=0,
                 btn_start=0, btn_stop=0, btn_resync=0, timeout_s=20.0, armed=1):
        gr.sync_block.__init__(self, name="v5 host link", in_sig=[np.complex64], out_sig=None)
        self._meta, self._ctl, self._tmo = str(meta_addr), str(ctl_addr), float(timeout_s)
        self._rx = (int(rx_a), int(rx_b))
        # armed=0: values are stored but nothing is sent (GRC builds an instance to inspect it)
        self._armed = bool(int(armed))
        self._val = {"thr": float(thr), "gain": float(gain), "bw": float(bw), "freq_mhz": float(freq_mhz),
                     "sw_mask": int(sw_mask) & 0xFF, "xch": int(xch), "btn_start": btn_start, "btn_stop": btn_stop,
                     "btn_resync": btn_resync}
        self._lock = threading.Lock()
        self._S, self._G, self._R, self._C = {}, {}, "", {}
        self._t_G = 0.0
        self._last, self._last_err, self._busy = "no command sent yet", "", ""
        self._event, self._err_event, self._t_err = "", "", 0.0
        self._ver, self._press = {}, {}
        self._link_epoch = 0
        self._t_work = 0.0
        self._rate_win = []                        # (time, pairs) of recent work() calls: pair-stream rate
        self._run = False
        self._threads, self._ctx = [], None
        self._q = queue.Queue()
        self._sent_sw = None                       # last switch byte the host confirmed
        self._t_xch = 0.0                          # last automatic xch resend

    # ------------------------------------------------------------------ GRC callbacks (Qt thread)
    def _setter(key):
        def get(self):
            return self._val[key]

        def put(self, v):
            old = self._val[key]
            if key == "sw_mask":
                v = int(v) & 0xFF
            self._val[key] = v
            if key == "thr" and v != old: self._post("thr", "thr all %.2f" % float(v))
            elif key == "gain" and v != old: self._post("gain", "gain all %.1f" % float(v))
            elif key == "bw" and v != old: self._post("bw", "bw %.0f" % float(v))
            elif key == "freq_mhz" and v != old: self._post("freq", "freq %.0f" % (float(v) * 1e6))
            elif key == "sw_mask" and v != old: self._post("ant", "ant " + ant_list(v))
            elif key == "xch" and int(v) != int(old):
                self._t_xch = time.time(); self._post("xch", "xch %d" % int(v))   # no automatic resend for 2 s
            elif key.startswith("btn_") and v and not old:     # buttons act on the press
                now = time.time()
                if now - self._press.get(key, 0.0) < 1.0:
                    return
                self._press[key] = now
                self._post(None, key[4:])                       # start | stop | resync
        return property(get, put)

    thr = _setter("thr"); gain = _setter("gain"); bw = _setter("bw"); freq_mhz = _setter("freq_mhz")
    sw_mask = _setter("sw_mask"); xch = _setter("xch")
    btn_start = _setter("btn_start"); btn_stop = _setter("btn_stop"); btn_resync = _setter("btn_resync")
    del _setter

    def _post(self, key, cmd):
        if not self._armed:
            return
        with self._lock:
            v = None
            if key is not None:
                v = self._ver.get(key, 0) + 1; self._ver[key] = v
            ep = self._link_epoch
        self._q.put((key, v, ep, cmd))

    # ------------------------------------------------------------------ probes
    def _fresh(self, d, age=3.0):
        return d and time.time() - d.get("_t", 0) <= age

    def status(self):
        with self._lock:
            S = {a: dict(v) for a, v in self._S.items()}; G = dict(self._G)
        if not self._fresh(G):
            return cap("no host status (start ./rx_channelize_v5 first; it needs the v5 image)" if not G else
                       "host silent for %.0f s (stopped or exited)" % (time.time() - G.get("_t", 0)))
        parts = ["RUN" if G.get("running") == "1" else "STOPPED"]
        any_s = None
        for rx in self._rx:
            s = S.get(rx)
            if not self._fresh(s):
                parts.append("rx%d: no status" % rx); continue
            any_s = s
            try: m = int(s.get("mask", "0"), 16)
            except ValueError: m = 0
            st = "FAULT" if s.get("fault") == "1" else ("run" if s.get("running") == "1" else "stop")
            try: rk = "%.0fk" % (float(s.get("rec_s", "0")) / 1e3)
            except ValueError: rk = "?"
            parts.append("rx%d %s %s/s %s" % (rx, st, rk, mask_text(m)))
        if any_s:
            try:
                parts.append("LO %.4f MHz bw %.0fk gain %s thr %s" % (float(any_s.get("lo", 0)) / 1e6,
                             float(any_s.get("rate", 0)) / 1e3, any_s.get("gain", "?"), any_s.get("thr_db", "?")))
            except ValueError:
                pass
        return cap(" | ".join(parts))

    def restart(self):
        with self._lock:
            R, G = self._R, dict(self._G)
        if not R:
            return "no restart reported yet"
        d = dict(kv.split("=", 1) for kv in R.split()[1:] if "=" in kv)
        if d.get("ok") != "1":
            return cap("LAST RESTART FAILED (%s): %s" % (d.get("why", "?"), R.split(" err=", 1)[-1]))
        txt = "last restart %s: command->T %s ms, slack %s ms" % (d.get("why"), d.get("cmd_to_T_ms"), d.get("slack_ms"))
        if d.get("lock") == "1": txt += ", LO lock %s ms" % d.get("lock_ms")
        if float(d.get("T0", "-1")) >= 0: txt += ", switch %s ms" % d.get("sw_ms")
        if "fc_offset_frames" in d: txt += ", chain offset %s frames" % d["fc_offset_frames"]
        if d.get("tries", "1") != "1": txt += ", tries %s" % d["tries"]
        if G.get("restarts"): txt += "  (restarts %s, auto %s)" % (G.get("restarts"), G.get("autos"))
        return cap(txt)

    def switch(self):
        with self._lock:
            G = dict(self._G)
        want = self._val["sw_mask"]
        host = G.get("sw_byte") if self._fresh(G) else None
        boxes = "boxes %s (byte %02x)" % (ant_list(want), want)
        if host is None:
            return cap("antenna switch: host state unknown; " + boxes)
        if host == "--":
            return cap("antenna switch: nothing sent yet since the host started; " + boxes)
        try: hb = int(host, 16)
        except ValueError: hb = -1
        if hb != want:
            return cap("MISMATCH: host has antennas %s (byte %s), %s -- wait, or toggle a box" % (G.get("sw"), host, boxes))
        return cap("antenna switch: antennas %s -> %s high (byte %s), DB-15 pin 3"
                   % (G.get("sw"), ",".join("Y%d" % (a - 1) for a in range(1, 9) if hb & (1 << (a - 1))) or "none", host))

    def alerts(self):
        with self._lock:
            S = {a: dict(v) for a, v in self._S.items()}; G = dict(self._G)
            err, terr = self._err_event, self._t_err
        now = time.time(); out = []
        if err and now - terr < 30: out.append("EVENT: " + err)
        for rx in self._rx:
            s = S.get(rx)
            if not self._fresh(s): continue
            for k, lab in (("fault", "THREAD FAULT"), ("rd_err", "REGISTER READ FAILED"), ("hard_err", "HARD ERRORS"), ("rb_ovf", "RB141 OVERFLOW")):
                if s.get(k) == "1": out.append("rx%d %s" % (rx, lab))
            for k in ("late", "resync", "uhd_ovf", "uhd_late", "uhd_err", "ambiguous", "zsend_err"):
                if s.get(k, "0") not in ("0", "", "?"): out.append("rx%d %s %s" % (rx, k, s[k]))
            def num(k):
                try: return float(s[k])
                except (KeyError, ValueError): return None
            hb, hl, ht, hg = num("rate"), num("lo"), num("thr_db"), num("gain")
            if hb is not None and abs(hb - float(self._val["bw"])) >= 1.0: out.append("rx%d bw host %.0f != GUI %.0f" % (rx, hb, float(self._val["bw"])))
            if hl is not None and abs(hl - float(self._val["freq_mhz"]) * 1e6) > 5e3:
                out.append("rx%d LO host %.6f MHz != GUI %.6f" % (rx, hl / 1e6, float(self._val["freq_mhz"])))
            if ht is not None and abs(ht - float(self._val["thr"])) >= 0.005: out.append("rx%d thr host %.2f != GUI %.2f" % (rx, ht, float(self._val["thr"])))
            if hg is not None and abs(hg - float(self._val["gain"])) >= 0.6: out.append("rx%d gain host %.1f != GUI %.1f" % (rx, hg, float(self._val["gain"])))
        if self._fresh(G) and "xch" in G and G.get("xch") != str(int(self._val["xch"])):
            out.append("A-B pair channel host ch%s != GUI ch%d (move the channel slider once)" % (G.get("xch"), int(self._val["xch"])))
        frac = self._rx_fraction()
        if frac is not None and frac < 0.9 and G.get("running") == "1":
            out.append("GUI GETS %.0f%% OF THE A-B PAIR STREAM (display drops data: CPU?)" % (100 * frac))
        if self._fresh(G) and G.get("running") == "1" and (self._t_work == 0.0 or now - self._t_work > 3.0):
            out.append("NO A-B PAIR STREAM (host older than 2026-10-15, or only one chain)")
        if not out:
            return cap("OK -- no errors, GUI controls match the host")
        return cap("; ".join(out))

    def last_msg(self):
        with self._lock:
            busy, last, lerr, ev = self._busy, self._last, self._last_err, self._event
            qn = self._q.qsize()
        if busy:
            return cap("sending: %s ...%s" % (busy, ("  (%d queued)" % qn) if qn else ""))
        if lerr and lerr != last:
            return cap("last failure: " + lerr)
        return cap("last: " + last + (("   | event: " + ev) if ev else ""))

    def _rx_fraction(self):
        exp = float(self._val["bw"]) / 8.0         # pairs per second = frames per second of one chain
        with self._lock:
            w = list(self._rate_win)
        if len(w) < 2 or w[-1][0] - w[0][0] < 3.0 or exp <= 0:
            return None
        return sum(n for _, n in w[1:]) / (w[-1][0] - w[0][0]) / exp

    # ------------------------------------------------------------------ stream input
    def work(self, input_items, output_items):
        n = len(input_items[0])
        if n:
            now = time.time()
            with self._lock:
                self._t_work = now
                self._rate_win.append((now, n))
                while self._rate_win and now - self._rate_win[0][0] > 4.0:
                    self._rate_win.pop(0)
        return n

    # ------------------------------------------------------------------ life cycle
    def start(self):
        if zmq is None:
            self._last = "pyzmq missing: no host link"
            return True
        self._q = queue.Queue()
        self._run = True
        self._ctx = zmq.Context()
        self._threads = [threading.Thread(target=self._reader, daemon=True),
                         threading.Thread(target=self._worker, daemon=True)]
        for t in self._threads:
            t.start()
        self._post(None, "ping")
        self._t_xch = time.time()
        self._post("xch", "xch %d" % int(self._val["xch"]))   # the host starts at ch0; say which channel this GUI shows
        return True

    def stop(self):
        self._run = False
        for t in self._threads:
            t.join(timeout=2.0)
        if self._ctx is not None and not any(t.is_alive() for t in self._threads):
            self._ctx.term()
        self._ctx = None
        return True

    def _reader(self):
        s = self._ctx.socket(zmq.SUB)
        s.setsockopt(zmq.LINGER, 0)
        for p in ("S ", "G ", "R ", "C ", "E "):
            s.setsockopt(zmq.SUBSCRIBE, p.encode())
        s.connect(self._meta)
        poll = zmq.Poller(); poll.register(s, zmq.POLLIN)
        dbg, t_dbg = os.environ.get("V5_DEBUG") == "1", time.time()
        while self._run:
            if dbg and time.time() - t_dbg >= 1.0:
                t_dbg = time.time()
                print("V5DBG status=%s | restart=%s | switch=%s | alerts=%s" % (self.status(), self.restart(), self.switch(), self.alerts()), flush=True)
            if not poll.poll(200):
                continue
            line = s.recv(zmq.NOBLOCK).decode("ascii", "replace").strip()
            f = line.split()
            if len(f) < 2:
                continue
            kv = lambda fs: dict(x.split("=", 1) for x in fs if "=" in x)
            resend = False
            with self._lock:
                if f[0] == "S":
                    try: a = int(f[1])
                    except ValueError: continue
                    d = kv(f[2:]); d["_t"] = time.time(); self._S[a] = d
                elif f[0] == "G":
                    d = kv(f[1:]); d["_t"] = time.time(); self._G = d
                    # the host restarted (it starts at ch0) or missed a command: say again which channel this GUI shows
                    if d.get("xch") not in (None, str(int(self._val["xch"]))) and time.time() - self._t_xch > 2.0:
                        self._t_xch = time.time(); resend = True
                elif f[0] == "R":
                    self._R = line
                    if " ok=0" in line:
                        self._err_event, self._t_err = "restart failed: " + line.split(" err=", 1)[-1], time.time()
                elif f[0] == "C":
                    try: self._C[int(f[1])] = kv(f[2:])
                    except ValueError: pass
                elif f[0] == "E":
                    ev = line.split(None, 2)[2] if len(f) > 2 else ""
                    self._event = ev
                    if "FAULT" in ev or "ERR" in ev or "WARN" in ev or "pairs stopped" in ev:
                        self._err_event, self._t_err = ev, time.time()
            if resend:
                self._post("xch", "xch %d" % int(self._val["xch"]))
        s.close()

    def _worker(self):
        def make():
            r = self._ctx.socket(zmq.REQ)
            r.setsockopt(zmq.LINGER, 0)
            r.setsockopt(zmq.IMMEDIATE, 1)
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
                    continue
                if ep < self._link_epoch:
                    self._last = "dropped '%s' (queued while the host was not answering)" % cmd
                    continue
                self._busy = cmd
            try:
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
                self._busy = ""
                self._last = "%s -> %s" % (cmd, rep)
                if rep.startswith("OK"):
                    self._last_err = ""
                    if cmd.startswith("start") or cmd.startswith("resync"):
                        self._err_event = ""
                else:
                    self._last_err = "%s -> %s" % (cmd, rep)
        r.close()
