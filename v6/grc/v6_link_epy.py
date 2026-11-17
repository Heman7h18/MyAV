"""v6 host link -- embedded block of chan4_v6_operator.grc (source of truth: this file). 2026-11-17.

Talks to rx_channelize_v6 (v6/host/DESIGN.md section 6):
  metadata PUB  (--meta-port, 5591): S (per lane per second), T (start proof per lane), G (group start), E (errors)
  control  REP  (--ctl-port,  5590): status | stop | start | thr <dB> | gain <dB> [lane] | freq <Hz> [lane] | bw <S/s> [lane]
In DF mode (host default) one LO / one bandwidth for every lane: LO A / BW A go to all lanes (no lane number, the host
refuses a lane number in DF), LO B / BW B are refused here with a message. In MON mode each lane gets its own.
lane_b = -1: the host runs one lane only (--lanes 0); nothing about lane B is shown or alerted.
Outputs: two vectors of 4 floats, the per-channel open % of lane A and lane B (from the host's S lines = what the
FPGA detector opened), for the activity bars and rasters. Subscribes to NO sample stream.
Nothing is sent to the host until a control CHANGES (GRC builds one instance only to inspect it).
"""
import queue, threading, time
import numpy as np
from gnuradio import gr

try:
    import zmq
except ImportError:
    zmq = None

MAXLEN, MAXPX = 150, 1150            # a Qt toolbar hides a wider label for good (v5 lesson, 2026-10-15)
CH_NAME = ("ch0 centre", "ch1 +BW/4", "ch2 band edge", "ch3 -BW/4")
OUT_RATE = 4000                      # open % vectors per second on each output (see work())


def _px(c):
    if c in "WM": return 17
    if c.isupper() or c in "mw%@": return 13
    if c.isalnum(): return 9
    return 5


def cap(t, n=MAXLEN, px=MAXPX):
    """cut a label text to n characters and an estimated px width"""
    w, out = 0, []
    for i, c in enumerate(t):
        w += _px(c)
        if i >= n or w > px:
            return "".join(out[:-3]) + "..."
        out.append(c)
    return t


def kv(line):
    """'S 0 t=3 running=1 open=1.0,2.0,..' -> {'_0': 'S', '_1': '0', 't': '3', ...}; a T line's bad= keeps the whole
    rest of the line (the host writes its reasons space-separated after it, rx_channelize_v6.cpp:413)"""
    d = {}
    rest = None
    if " bad=" in line:
        line, rest = line.split(" bad=", 1)
    for i, f in enumerate(line.split()):
        if "=" in f:
            k, v = f.split("=", 1); d[k] = v
        else:
            d["_%d" % i] = f
    if rest is not None:
        d["bad"] = rest.strip() or "-"
    return d


def num(d, k, default=None):
    try:
        return float(d[k])
    except (KeyError, ValueError, TypeError):
        return default


class blk(gr.sync_block):
    """v6 host link: status / start proof / alerts lines, controls -> host commands, open % vectors"""

    def __init__(self, meta_addr="tcp://127.0.0.1:5591", ctl_addr="tcp://127.0.0.1:5590", lane_a=0, lane_b=2,
                 mode="df", thr=9.0, gain=30.0, lo_mhz_a=446.10625, lo_mhz_b=446.10625, bw_msps_a=1.0, bw_msps_b=1.0,
                 btn_start=0, btn_stop=0, timeout_s=20.0, armed=1):
        gr.sync_block.__init__(self, name="v6 host link", in_sig=None, out_sig=[(np.float32, 4), (np.float32, 4)])
        self._meta, self._ctl, self._tmo = str(meta_addr), str(ctl_addr), float(timeout_s)
        self._lanes = (int(lane_a), int(lane_b))
        self._ab = [(k, l) for k, l in enumerate(self._lanes) if l >= 0]        # (0 = A / 1 = B, lane) actually used
        self._mode = "mon" if str(mode).lower() == "mon" else "df"
        self._armed = bool(int(armed))
        self._val = {"thr": float(thr), "gain": float(gain), "lo_mhz_a": float(lo_mhz_a), "lo_mhz_b": float(lo_mhz_b),
                     "bw_msps_a": float(bw_msps_a), "bw_msps_b": float(bw_msps_b), "btn_start": btn_start, "btn_stop": btn_stop}
        self._lock = threading.Lock()
        self._S, self._T, self._G = {}, {}, {}          # per lane: last S, last T, last G holding that lane (line, t, d, n)
        self._E = []                                     # last 3 E lines (line, time)
        self._fault0 = {}                                # per lane: RB_FAULT at the first S line (the host's baseline, H10)
        self._nstarts = 0
        self._last, self._local, self._err = "no command sent yet", None, None   # last reply; local refusal; host ERR (text, t)
        self._ver, self._press = {}, {}
        self._q = queue.Queue()
        self._run, self._threads = False, []
        self._ctx = None
        self._t_out = 0.0
        self.sent = []                                                   # every command sent (the offline test reads it)
        self.n_out = 0                                                   # open % vectors produced per output (the offline test reads it)

    # ------------------------------------------------------------------ GRC callbacks (Qt thread)
    def _setter(key):
        def get(self):
            return self._val[key]

        def put(self, v):
            old = self._val[key]
            if key.startswith("btn_"):
                self._val[key] = v
                if v and not old:
                    now = time.time()
                    if now - self._press.get(key, 0.0) >= 1.0:
                        self._press[key] = now; self._post(key, key[4:], None)
                    else:
                        self._refuse("%s pressed twice within 1 s: the 2nd press was ignored" % key[4:].upper())
                return
            if v == old:                     # (a value the host refused is stored as NaN, so retyping it sends again)
                return
            if key in ("thr", "gain"):
                self._val[key] = v
                self._post(key, "thr %.2f" % float(v) if key == "thr" else "gain %.1f" % float(v), key)
                return
            ab = key[-1]; k = 0 if ab == "a" else 1; lane = self._lanes[k]
            hz = float(v) * 1e6
            what = "freq" if key.startswith("lo") else "bw"
            if lane < 0:
                self._refuse("lane %s is not used (--lane-b -1)" % ab.upper()); return
            if what == "bw" and not (0.1e6 <= hz <= 100e6):          # refused values are not kept: the host keeps its own
                self._refuse("BW %s %.3f MS/s refused here: 0.1 .. 100 MS/s" % (ab.upper(), float(v))); return
            if self._mode == "df" and ab == "b":
                self._refuse("DF mode: one LO / BW for every lane -- use LO A / BW A (start the host with --mode mon "
                             "and this GUI with --mode mon for separate values)"); return
            self._val[key] = v
            if self._mode == "df":
                self._post(what, "%s %.0f" % (what, hz), key)
            else:
                self._post(what + ab, "%s %.0f %d" % (what, hz, lane), key)
        return property(get, put)

    thr = _setter("thr"); gain = _setter("gain")
    lo_mhz_a = _setter("lo_mhz_a"); lo_mhz_b = _setter("lo_mhz_b")
    bw_msps_a = _setter("bw_msps_a"); bw_msps_b = _setter("bw_msps_b")
    btn_start = _setter("btn_start"); btn_stop = _setter("btn_stop")
    del _setter

    def _refuse(self, text):
        with self._lock:
            self._local = (text, time.time())

    def _post(self, key, cmd, vkey):
        if not self._armed:
            return
        with self._lock:
            v = self._ver.get(key, 0) + 1; self._ver[key] = v
        self._q.put((key, v, cmd, vkey))

    # ------------------------------------------------------------------ threads
    def start(self):
        if zmq is None or not self._armed:
            return True
        while not self._q.empty():                       # nothing from before the start goes out
            try: self._q.get_nowait()
            except queue.Empty: break
        self._run = True; self._ctx = zmq.Context()
        self._threads = [threading.Thread(target=f, daemon=True) for f in (self._meta_loop, self._ctl_loop)]
        for t in self._threads:
            t.start()
        return True

    def stop(self):
        self._run = False
        for t in self._threads:
            t.join(5.0)                                # both loops poll in 100 ms steps and close their own socket
        self._threads = []
        if self._ctx is not None:
            self._ctx.term(); self._ctx = None
        return True

    def _meta_loop(self):
        s = self._ctx.socket(zmq.SUB); s.setsockopt(zmq.LINGER, 0); s.setsockopt(zmq.SUBSCRIBE, b"")
        s.connect(self._meta)
        while self._run:
            if not s.poll(100):
                continue
            try:
                line = s.recv(zmq.NOBLOCK).decode("ascii", "replace").strip()
            except zmq.Again:
                continue
            self._take(line)
        s.close()

    def _take(self, line):
        now = time.time(); d = kv(line); kind = d.get("_0", "")
        with self._lock:
            if kind in ("S", "T"):
                try: l = int(d.get("_1", "-1"))
                except ValueError: return
                (self._S if kind == "S" else self._T)[l] = dict(d, _t=now)
                if kind == "S" and l not in self._fault0:
                    try: self._fault0[l] = int(d.get("fault", "0"), 16)
                    except ValueError: pass
            elif kind == "G":
                self._nstarts += 1
                try: gm = int(d.get("lanes", "0"), 16)
                except ValueError: gm = 0
                for l in range(4):
                    if (gm >> l) & 1: self._G[l] = (line, now, d, self._nstarts)
            elif kind == "E":
                self._E = (self._E + [(line, now)])[-3:]

    def _ctl_loop(self):
        def mk():
            c = self._ctx.socket(zmq.REQ); c.setsockopt(zmq.LINGER, 0)
            c.setsockopt(zmq.IMMEDIATE, 1)               # no connection to the host -> the send fails now, never queues
            c.connect(self._ctl); return c
        c = mk()
        while self._run:
            try:
                key, v, cmd, vkey = self._q.get(timeout=0.1)
            except queue.Empty:
                continue
            with self._lock:
                if self._ver.get(key, 0) != v:          # a newer value of the same control is queued: skip this one
                    continue
                self._last = "sending: " + cmd
            self.sent.append(cmd)
            rep, t0, ok = None, time.time(), False
            try:
                c.send_string(cmd, zmq.NOBLOCK)
                while self._run and rep is None and time.time() - t0 < self._tmo:
                    if c.poll(100):
                        rep = c.recv_string()
                ok = rep is not None and rep.startswith("OK")
            except zmq.Again:
                rep = "NOT SENT: the host's control port is not connected (host not running?)"
            except zmq.ZMQError as e:
                rep = "ZMQ error %s" % e
                c.close(); c = mk()
            if rep is None:
                if not self._run:
                    break
                rep = "NO REPLY within %.0f s (host stopped or busy) -- the host may or may not have applied it" % self._tmo
                c.close(); c = mk()                        # a REQ socket without a reply is stuck: make a new one
            with self._lock:
                self._last = "%s -> %s" % (cmd, rep)
                if not ok:
                    self._err = ("%s -> %s" % (cmd, rep), time.time())
                    if vkey is not None and self._ver.get(key, 0) == v:
                        self._val[vkey] = float("nan")    # not in force: retyping the same value sends it again
        c.close()

    # ------------------------------------------------------------------ open % vectors
    # The latest S-line values, repeated OUT_RATE times a second: GNU Radio's Qt number / vector sinks do not draw at
    # all when items arrive only a few times a second (measured offscreen 2026-11-17: nothing drawn at 4..100 items/s,
    # drawn at 4000/s). 4000 x 16 bytes a second costs nothing; the raster keeps 1 in 1000 (4 rows a second).
    def work(self, input_items, output_items):
        if not self._run:
            time.sleep(0.1)
        else:
            dt = self._t_out + 0.1 - time.time()
            if dt > 0:
                time.sleep(min(dt, 0.1))
        self._t_out = time.time()
        n = min(len(output_items[0]), len(output_items[1]), OUT_RATE // 10)
        for k in range(2):
            s = self._fresh_S(self._lanes[k]) if self._lanes[k] >= 0 else None
            v = np.zeros(4, np.float32)
            if s is not None and s.get("running") == "1":
                try: v[:] = [float(x) for x in s.get("open", "0,0,0,0").split(",")][:4]
                except ValueError: pass
            output_items[k][:n] = np.clip(v, 0.0, 100.0)
        self.n_out += n
        return n

    # ------------------------------------------------------------------ probes (GUI thread, a few per second)
    def _fresh_S(self, lane, age=3.0):
        with self._lock:
            s = self._S.get(lane)
        return dict(s) if s and time.time() - s["_t"] <= age else None

    def lo_a(self): return self._host_val(0, "lo", self._val["lo_mhz_a"] * 1e6)
    def lo_b(self): return self._host_val(1, "lo", self._val["lo_mhz_b"] * 1e6)
    def bw_a(self): return self._host_val(0, "bw", self._val["bw_msps_a"] * 1e6)
    def bw_b(self): return self._host_val(1, "bw", self._val["bw_msps_b"] * 1e6)

    def _host_val(self, k, key, gui):
        """what the host really uses (S line), else the GUI's value: the displays' frequency axes follow the host"""
        with self._lock:
            s = self._S.get(self._lanes[k])
        x = num(s, key) if s else None
        if x and x > 0:
            return float(x)
        return float(gui) if gui == gui else (446.10625e6 if key == "lo" else 1e6)     # NaN (refused) -> a harmless value

    def status(self):
        if zmq is None:
            return "python3-zmq (pyzmq) is not installed for this python: no host link"
        parts = []
        for k, l in self._ab:
            ab = "AB"[k]; s = self._fresh_S(l)
            if s is None:
                with self._lock: old = self._S.get(l)
                parts.append("%s lane%d: %s" % (ab, l, "no status (host not running, or lane not in --lanes?)" if not old else
                             "host silent %.0f s" % (time.time() - old["_t"])))
                continue
            st = "run" if s.get("running") == "1" else "STOPPED"
            parts.append("%s lane%d %s LO %.4f MHz BW %.3f MS/s %.2f Gb/s mask %s" % (
                ab, l, st, num(s, "lo", 0) / 1e6, num(s, "bw", 0) / 1e6, num(s, "gbps", 0), s.get("mask", "?")))
        return cap(" | ".join(parts))

    def _proof(self, G, T, short=False):
        """one start's proof: G line + the T lines of its lanes"""
        line, t, d, n = G
        tv = d.get("T", "?")
        out = ["start #%d (%s, %.0f s ago) proof %s" % (n, d.get("why", "?"), time.time() - t,
                                                          "PASS" if d.get("proof", "").startswith("PASS") else "FAIL")]
        tf, tr = [], []
        try: gm = int(d.get("lanes", "0"), 16)
        except ValueError: gm = 0
        for l in range(4):
            x = T.get(l)
            if not (gm >> l) & 1 or not x or x.get("T") != tv:
                continue
            try: dv = "T%+d" % (int(x.get("vita_first", "0")) - int(tv))
            except ValueError: dv = "?"
            out.append("lane%d first %s%s" % (l, dv, "" if x.get("bad", "-") == "-" else " BAD:" + x["bad"]))
            tf.append(x.get("t_first", "?")); tr.append(x.get("t_rel", "?"))
        if len(tf) == 2:
            try:
                same = tr[0] == tr[1]
                out.append(("same release edge" if same else "release edges DIFFER") +
                           ", first samples %d clk apart" % abs(int(tf[1]) - int(tf[0])))
            except ValueError:
                pass
        if "proof=FAIL" in line and "BAD:" not in " ".join(out):
            out.append(line.split("proof=FAIL", 1)[1].strip())
        sl = d.get("cmd_slack_ms")
        if sl and not short: out.append("slack %s ms" % sl)
        return " | ".join(out)

    def start_line(self):
        with self._lock:
            G = {l: g for l, g in self._G.items()}; T = {l: dict(t) for l, t in self._T.items()}
        gs = []                                          # the latest start of each lane shown, each start once
        for _, l in self._ab:
            g = G.get(l)
            if g is not None and all(g[3] != x[3] for x in gs):
                gs.append(g)
        if not gs:
            return "no start seen yet (the GUI sees starts that happen while it runs; press START to restart)"
        gs.sort(key=lambda g: (g[2].get("proof", "").startswith("PASS"), g[3]))          # a failed start first
        return cap(" || ".join(self._proof(g, T, len(gs) > 1) for g in gs))

    def alerts(self):
        now = time.time(); out = []
        with self._lock:
            E = list(self._E); loc = self._local; err = self._err; G = dict(self._G); f0 = dict(self._fault0)
        for k, l in self._ab:
            ab = "AB"[k]; s = self._fresh_S(l)
            if s is None:
                continue
            for key, lab in (("seq_gaps", "seq gaps"), ("uhd_ovf", "overflows"), ("host_drop", "host drops"), ("rejected", "rejected"),
                             ("restarts", "restarts"), ("proof_fail", "proof fails"), ("lo_mismatch", "LO mismatch"), ("uhd_late", "late")):
                x = num(s, key, 0)
                if x: out.append("lane%d %s %d" % (l, lab, x))
            try:
                fnew = int(s.get("fault", "0"), 16) & ~f0.get(l, 0) & 0x1E      # new bits only, as the host counts them
                if fnew: out.append("lane%d RB_FAULT new bits %x" % (l, fnew))
            except ValueError:
                pass
            hl, hb = num(s, "lo"), num(s, "bw")
            src = ab.lower() if self._mode == "mon" else "a"
            g_lo = self._val["lo_mhz_" + src] * 1e6; g_bw = self._val["bw_msps_" + src] * 1e6
            if hl and abs(hl - g_lo) > 5e3:
                out.append("lane%d LO host %.4f != GUI %.4f MHz" % (l, hl / 1e6, g_lo / 1e6))
            if hb and abs(hb - g_bw) > 0.002 * g_bw:
                out.append("lane%d BW host %.3f != GUI %.3f MS/s" % (l, hb / 1e6, g_bw / 1e6))
        if err and now - err[1] < 60: out.append("REFUSED / FAILED: " + err[0])
        for e in E:
            if now - e[1] < 60: out.append("HOST: " + e[0][2:])
        if loc and now - loc[1] < 20: out.append(loc[0])
        if self._mode == "df" and len(self._ab) == 2:
            g = G.get(self._ab[0][1])
            if g and now - g[1] < 60:
                try: gm = int(g[2].get("lanes", "0"), 16)
                except ValueError: gm = 0
                if gm and not all((gm >> l) & 1 for _, l in self._ab):
                    out.append("GUI --mode df but the last start held one lane only (host in MON mode?)")
        return cap("OK -- no errors (totals since the host started)" if not out else " | ".join(out))

    def last_msg(self):
        with self._lock:
            return cap(self._last)
