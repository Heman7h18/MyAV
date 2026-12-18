"""v6 host link for up to 4 lanes -- embedded block of quad_v6_operator.grc (source of truth: this file). 2026-11-25.

The 2-lane v6_link_epy.py generalised to lanes 0..3 (NI 2945 with two TwinRX: lanes 0,1 on Radio_0, lanes 2,3 on
Radio_1) and to two 10 GbE links (host --addr + --addr2: the S line's link= field says which link a lane's data uses).
Talks to rx_channelize_v6 (v6/host/DESIGN.md section 6):
  metadata PUB  (--meta-port, 5591): S (per lane per second), T (start proof per lane), G (group start), E (errors)
  control  REP  (--ctl-port,  5590): status | stop | start | thr <dB> | gain <dB> [lane] | freq <Hz> [lane] | bw <S/s> [lane]
DF mode (host default): one LO / one BW for every lane -> only "LO / BW (all lanes)" is sent (no lane number: the host
refuses a lane number in DF); the per-lane entries are refused here with a message.
MON mode: each lane its own LO / BW -> only the per-lane entries are sent (with the lane number); "all lanes" is refused
here (a focus change in a stale "all" field must never retune every lane).
lanes: the lanes the host runs ("0,1,2,3" = host --lanes, any order); other lanes show "not in --lanes".
Outputs: 4 vectors of 4 floats = per-channel open % of lane 0, 1, 2, 3 (by LANE NUMBER, from the S lines = what the
FPGA detector opened), and 1 vector of 2 floats = load of link A / link B in % of 10 Gb/s. Each output is filled
from the newest S line of its own lane only: a lane whose S lines stop drops to 0 and is flagged; the others go on.
Subscribes to NO sample stream. Nothing is sent to the host until a control CHANGES.
"""
import queue, threading, time
import numpy as np
from gnuradio import gr

try:
    import zmq
except ImportError:
    zmq = None

MAXLEN, MAXPX = 150, 1150            # a Qt toolbar hides a wider label for good (v5 lesson, 2026-10-15)
NL = 4                               # lanes 0..3
OUT_RATE = 4000                      # vectors per second on each output (Qt number / raster sinks need it, see work())
LINK_GBPS = 10.0                     # one 10 GbE link
FRESH_S = 3.0                        # an S line older than this = the lane is silent
GAIN_MAX = 93.0                      # TwinRX 0..93 dB (UBX 0..31.5); the host refuses above 93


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
    rest of the line (the host writes its reasons space-separated after it)"""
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


def parse_lanes(s):
    """'0,1,2,3' -> [0, 1, 2, 3] (host --lanes order kept); anything outside 0..3 or repeated is dropped"""
    out = []
    for x in str(s).replace(" ", "").split(","):
        try:
            v = int(x)
        except ValueError:
            continue
        if 0 <= v < NL and v not in out:
            out.append(v)
    return out


def lanes_txt(ls):
    return ",".join(str(l) for l in ls) if ls else "-"


class blk(gr.sync_block):
    """v6 host link, 4 lanes / 2 links: status rows, link totals, start proof, alerts, controls -> host commands"""

    def __init__(self, meta_addr="tcp://127.0.0.1:5591", ctl_addr="tcp://127.0.0.1:5590", lanes="0,1,2,3", mode="df",
                 thr=9.0, gain=30.0, lo_mhz_all=446.10625, bw_msps_all=1.0,
                 lo_mhz_l0=446.10625, lo_mhz_l1=446.10625, lo_mhz_l2=446.10625, lo_mhz_l3=446.10625,
                 bw_msps_l0=1.0, bw_msps_l1=1.0, bw_msps_l2=1.0, bw_msps_l3=1.0,
                 btn_start=0, btn_stop=0, timeout_s=20.0, armed=1, mode_sel="df", btn_mode=0):
        gr.sync_block.__init__(self, name="v6 host link 4", in_sig=None,
                               out_sig=[(np.float32, 4)] * NL + [(np.float32, 2)])
        self._meta, self._ctl, self._tmo = str(meta_addr), str(ctl_addr), float(timeout_s)
        self._lanes = parse_lanes(lanes)
        self._mode = "mon" if str(mode).lower() == "mon" else "df"
        self._armed = bool(int(armed))
        self._val = {"thr": float(thr), "gain": float(gain), "lo_mhz_all": float(lo_mhz_all), "bw_msps_all": float(bw_msps_all),
                     "btn_start": btn_start, "btn_stop": btn_stop, "btn_mode": btn_mode,
                     "mode_sel": "mon" if str(mode_sel).lower() == "mon" else "df"}
        for l, (lo, bw) in enumerate(zip((lo_mhz_l0, lo_mhz_l1, lo_mhz_l2, lo_mhz_l3), (bw_msps_l0, bw_msps_l1, bw_msps_l2, bw_msps_l3))):
            self._val["lo_mhz_l%d" % l] = float(lo); self._val["bw_msps_l%d" % l] = float(bw)
        self._lock = threading.Lock()
        self._S, self._T, self._G = {}, {}, {}          # per lane: last S, last T, last G holding that lane (line, t, d, n)
        self._E = []                                     # last 3 E lines (line, time)
        self._N = {}                                     # per lane: last host NOTE line "N <lane> ..." (text, time), 2026-11-26
        self._fault0 = {}                                # per lane: RB_FAULT at the first S line (the host's baseline)
        self._nstarts = 0
        self._last, self._local, self._err = "no command sent yet", None, None   # last reply; local refusal; host ERR (text, t)
        self._ver, self._press = {}, {}
        self._adopt = {}                                 # GUI variable -> value to show after a mode change (Qt thread applies)
        self._q = queue.Queue()
        self._run, self._threads = False, []
        self._ctx = None
        self._t_out = 0.0
        self.sent = []                                   # every command sent (the offline test reads it)
        self.n_out = 0                                   # vectors produced per output (the offline test reads it)
        self.last_out = [np.zeros(4, np.float32) for _ in range(NL)] + [np.zeros(2, np.float32)]   # (offline test)

    # ------------------------------------------------------------------ GRC callbacks (Qt thread)
    def _setter(key):
        def get(self):
            return self._val[key]

        def put(self, v):
            self._put(key, v)
        return property(get, put)

    thr = _setter("thr"); gain = _setter("gain")
    lo_mhz_all = _setter("lo_mhz_all"); bw_msps_all = _setter("bw_msps_all")
    lo_mhz_l0 = _setter("lo_mhz_l0"); lo_mhz_l1 = _setter("lo_mhz_l1"); lo_mhz_l2 = _setter("lo_mhz_l2"); lo_mhz_l3 = _setter("lo_mhz_l3")
    bw_msps_l0 = _setter("bw_msps_l0"); bw_msps_l1 = _setter("bw_msps_l1"); bw_msps_l2 = _setter("bw_msps_l2"); bw_msps_l3 = _setter("bw_msps_l3")
    btn_start = _setter("btn_start"); btn_stop = _setter("btn_stop")
    mode_sel = _setter("mode_sel"); btn_mode = _setter("btn_mode")
    del _setter

    def mode_cmd(self):
        """the command APPLY MODE sends: DF takes the 'all lanes' LO / BW entries (every lane on one LO / BW)"""
        if self._val["mode_sel"] == "mon":
            return "mode mon"
        return "mode df %.0f %.0f" % (float(self._val["lo_mhz_all"]) * 1e6, float(self._val["bw_msps_all"]) * 1e6)

    def take_adopt(self):
        """values the GUI entries should now show (after a mode change); the Qt thread sets them (no command is sent:
        the block already holds the same value)"""
        with self._lock:
            a, self._adopt = self._adopt, {}
        return a

    def mode_now(self):
        """one line for the GUI: the mode in force (the host's, from its S lines) and what APPLY MODE would send"""
        with self._lock:
            src = "host" if any("mode" in d for d in self._S.values()) else "start value"
            return "Mode in force: %s (%s) | APPLY MODE sends: %s" % (self._mode.upper(), src, self.mode_cmd())

    def _put(self, key, v):
        old = self._val[key]
        if key == "mode_sel":                    # the chooser only selects; APPLY MODE sends it
            self._val[key] = "mon" if str(v).lower() == "mon" else "df"; return
        if key == "btn_mode":
            self._val[key] = v
            if v and not old:
                now = time.time()
                if now - self._press.get(key, 0.0) < 1.0:
                    self._refuse("APPLY MODE pressed twice within 1 s: the 2nd press was ignored"); return
                self._press[key] = now
                if self._val["mode_sel"] == "df":
                    lo, bw = float(self._val["lo_mhz_all"]), float(self._val["bw_msps_all"])
                    if not (lo == lo and bw == bw and lo > 0 and 0.1 <= bw <= 100):
                        self._refuse("APPLY MODE DF: set a valid 'LO / BW all lanes' first (they become every lane's LO / BW)"); return
                self._post(key, self.mode_cmd(), None)
            return
        if key.startswith("btn_"):
            self._val[key] = v
            if v and not old:
                now = time.time()
                if now - self._press.get(key, 0.0) >= 1.0:
                    self._press[key] = now; self._post(key, key[4:], None)
                else:
                    self._refuse("%s pressed twice within 1 s: the 2nd press was ignored" % key[4:].upper())
            return
        if v == old:                     # also a focus change without an edit (a refused value is stored as NaN)
            return
        try:
            fv = float(v)
        except (TypeError, ValueError):
            self._refuse("%s: not a number" % key); return
        if key == "thr":
            if not 0.0 <= fv <= 24.0:
                self._refuse("threshold %.2f dB refused here: 0 .. 24 dB" % fv); return
            self._val[key] = v; self._post(key, "thr %.2f" % fv, key); return
        if key == "gain":
            if not 0.0 <= fv <= GAIN_MAX:
                self._refuse("gain %.1f dB refused here: 0 .. %.0f dB (TwinRX; UBX stops at 31.5)" % (fv, GAIN_MAX)); return
            self._val[key] = v; self._post(key, "gain %.1f" % fv, key); return
        what = "freq" if key.startswith("lo") else "bw"
        hz = fv * 1e6
        tag = "LO" if what == "freq" else "BW"
        if what == "bw" and not (0.1e6 <= hz <= 100e6):        # refused values are not kept: the host keeps its own
            self._refuse("BW %.3f MS/s refused here: 0.1 .. 100 MS/s" % fv); return
        if what == "freq" and not hz > 0:
            self._refuse("LO %.4f MHz refused here: must be > 0" % fv); return
        if key.endswith("_all"):
            if self._mode == "mon":
                self._val[key] = v               # kept, not sent: APPLY MODE DF puts every lane on it
                self._refuse("MON mode: %s (all lanes) NOT sent -- kept for APPLY MODE DF; use the per-lane %s entries "
                             "(each lane is retuned on its own)" % (tag, tag)); return
            self._val[key] = v
            self._post(what, "%s %.0f" % (what, hz), key)
            return
        lane = int(key[-1])
        if self._mode == "df":
            self._refuse("DF mode: one LO / BW for every lane -- use %s (all lanes); host and GUI --mode mon for "
                         "per-lane values" % tag); return
        if lane not in self._lanes:
            self._refuse("lane %d is not in --lanes %s" % (lane, lanes_txt(self._lanes))); return
        self._val[key] = v
        self._post(key, "%s %.0f %d" % (what, hz, lane), key)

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
            while True:                                  # drain: 4 lanes x S + T / G / E bursts
                try:
                    line = s.recv(zmq.NOBLOCK).decode("ascii", "replace").strip()
                except zmq.Again:
                    break
                self._take(line)
        s.close()

    def _take(self, line):
        now = time.time(); d = kv(line); kind = d.get("_0", "")
        with self._lock:
            if kind in ("S", "T"):
                try: l = int(d.get("_1", "-1"))
                except ValueError: return
                if not 0 <= l < NL:
                    return
                (self._S if kind == "S" else self._T)[l] = dict(d, _t=now)
                if kind == "S" and d.get("mode") in ("df", "mon"):
                    self._mode = d["mode"]                 # the host's mode in force (hosts from 2026-11-26 report it)
                if kind == "S" and l not in self._fault0:
                    try: self._fault0[l] = int(d.get("fault", "0"), 16)
                    except ValueError: pass
            elif kind == "G":
                self._nstarts += 1
                try: gm = int(d.get("lanes", "0"), 16)
                except ValueError: gm = 0
                for l in range(NL):
                    if (gm >> l) & 1: self._G[l] = (line, now, d, self._nstarts)
            elif kind == "E":
                self._E = (self._E + [(line, now)])[-3:]
            elif kind == "N":                            # host NOTE (e.g. the resampler's weaker filter below r 0.65)
                try: self._N[int(d.get("_1", "-1"))] = (line.split(" ", 2)[2] if line.count(" ") >= 2 else "", now)
                except ValueError: pass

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
                if ok and cmd.startswith("mode "):
                    f = cmd.split(); self._mode = f[1]
                    if f[1] == "mon":                    # each lane keeps its LO / BW: the per-lane entries take the host's
                        for l in self._lanes:
                            s = self._S.get(l, {})
                            for key, var in (("lo", "lo_mhz_l%d" % l), ("bw", "bw_msps_l%d" % l)):
                                try: self._val[var] = self._adopt[var] = float(s[key]) / 1e6
                                except (KeyError, ValueError): pass
                    elif len(f) == 4:                    # DF on the given LO / BW (the all-lanes entries)
                        self._val["lo_mhz_all"] = self._adopt["lo_mhz_all"] = float(f[2]) / 1e6
                        self._val["bw_msps_all"] = self._adopt["bw_msps_all"] = float(f[3]) / 1e6
                if not ok:
                    self._err = ("%s -> %s" % (cmd, rep), time.time())
                    if vkey is not None and self._ver.get(key, 0) == v:
                        self._val[vkey] = float("nan")    # not in force: retyping the same value sends it again
        c.close()

    # ------------------------------------------------------------------ output vectors
    # The latest S-line values, repeated OUT_RATE times a second: GNU Radio's Qt number / vector sinks draw nothing
    # when items arrive only a few times a second (measured offscreen 2026-11-17 for the 2-lane GUI).
    def work(self, input_items, output_items):
        if not self._run:
            time.sleep(0.1)
        else:
            dt = self._t_out + 0.1 - time.time()
            if dt > 0:
                time.sleep(min(dt, 0.1))
        self._t_out = time.time()
        n = min(min(len(o) for o in output_items), OUT_RATE // 10)
        for l in range(NL):
            s = self._fresh_S(l)
            v = np.zeros(4, np.float32)
            if s is not None and s.get("running") == "1":
                try: v[:] = ([float(x) for x in s.get("open", "0,0,0,0").split(",")] + [0.0] * 4)[:4]
                except ValueError: pass
            v = np.clip(v, 0.0, 100.0)
            output_items[l][:n] = v; self.last_out[l] = v
        tot = self.link_totals()
        lk = np.array([tot.get(0, (0.0, []))[0], tot.get(1, (0.0, []))[0]], np.float32) * (100.0 / LINK_GBPS)
        output_items[NL][:n] = lk; self.last_out[NL] = lk
        self.n_out += n
        return n

    # ------------------------------------------------------------------ probes (GUI thread, a few per second)
    def _fresh_S(self, lane, age=FRESH_S):
        with self._lock:
            s = self._S.get(lane)
        return dict(s) if s and time.time() - s["_t"] <= age else None

    def _gui_hz(self, lane, key):
        """the value the GUI asked for this lane: DF the 'all lanes' entry, MON the lane's own entry"""
        name = ("lo_mhz_" if key == "lo" else "bw_msps_") + ("all" if self._mode == "df" else "l%d" % lane)
        return float(self._val[name]) * 1e6

    def lo_of(self, lane): return self._host_val(lane, "lo")
    def bw_of(self, lane): return self._host_val(lane, "bw")

    def _host_val(self, lane, key):
        """what the host really uses (S line), else the GUI's value: the viewer's frequency axis follows the host"""
        try: lane = int(lane)
        except (TypeError, ValueError): lane = -1
        with self._lock:
            s = self._S.get(lane)
        x = num(s, key) if s else None
        if x and x > 0:
            return float(x)
        g = self._gui_hz(lane, key) if 0 <= lane < NL else float("nan")
        return g if g == g else (446.10625e6 if key == "lo" else 1e6)     # NaN (refused) -> a harmless value

    def link_totals(self):
        """{link: (Gb/s, [lanes])} over the lanes with a FRESH S line; link -1 = an S line without link= (older host)"""
        out = {}
        for l in range(NL):
            s = self._fresh_S(l)
            if s is None:
                continue
            try: k = int(s.get("link", "-1"))
            except ValueError: k = -1
            g, ls = out.get(k, (0.0, []))
            out[k] = (g + num(s, "gbps", 0.0), ls + [l])
        return out

    def status_lane(self, lane):
        """one status row per lane"""
        if zmq is None:
            return "python3-zmq (pyzmq) is not installed for this python: no host link"
        lane = int(lane)
        s = self._fresh_S(lane)
        note = "" if lane in self._lanes else "(not in GUI --lanes) "
        if s is None:
            with self._lock: old = self._S.get(lane)
            if old is None:
                if lane not in self._lanes:
                    return "not in --lanes %s" % lanes_txt(self._lanes)
                return "no status yet (host not running, or lane %d not in the host's --lanes?)" % lane
            return cap("%sSILENT %.0f s: no S line from the host for this lane (last: %s, LO %.4f MHz)" % (
                note, time.time() - old["_t"], "run" if old.get("running") == "1" else "stopped", num(old, "lo", 0) / 1e6))
        try: lk = "AB"[int(s.get("link", "x"))]
        except (ValueError, IndexError): lk = "?"
        try: op = ",".join("%.0f" % float(x) for x in s.get("open", "").split(","))
        except ValueError: op = "?"
        return cap("%slink %s %s t=%s LO %.4f MHz BW %.3f MS/s %.2f Gb/s open %s restarts %d gaps %d drop %d ovf %d" % (
            note, lk, "run" if s.get("running") == "1" else "STOPPED", s.get("t", "?"), num(s, "lo", 0) / 1e6, num(s, "bw", 0) / 1e6,
            num(s, "gbps", 0), op, num(s, "restarts", 0), num(s, "seq_gaps", 0), num(s, "host_drop", 0), num(s, "uhd_ovf", 0)))

    def links_line(self):
        tot = self.link_totals()
        parts = []
        for k in (0, 1):
            if k in tot:
                g, ls = tot[k]
                parts.append("%s %.2f Gb/s = %.0f %% of 10 Gb/s (lanes %s)" % ("AB"[k], g, 100.0 * g / LINK_GBPS, lanes_txt(ls)))
            else:
                parts.append("%s -" % "AB"[k])
        if -1 in tot:
            parts.append("? %.2f Gb/s (lanes %s: S line without link=)" % (tot[-1][0], lanes_txt(tot[-1][1])))
        silent = [l for l in self._lanes if self._fresh_S(l) is None]
        allg = sum(g for g, _ in tot.values())
        parts.append("total %.2f Gb/s" % allg + (" (silent, not counted: lane %s)" % lanes_txt(silent) if silent else ""))
        return cap(" | ".join(parts))

    def _proof(self, G, T, short=False):
        """one start's proof: G line + the T lines of its lanes"""
        line, t, d, n = G
        tv = d.get("T", "?")
        ok = d.get("proof", "").startswith("PASS")
        try: gm = int(d.get("lanes", "0"), 16)
        except ValueError: gm = 0
        gl = [l for l in range(NL) if (gm >> l) & 1]
        good, bad, tf, tr = [], [], [], []
        for l in gl:
            x = T.get(l)
            if not x or x.get("T") != tv:
                bad.append("lane%d no T line" % l); continue
            try: dv = "T%+d" % (int(x.get("vita_first", "0")) - int(tv))
            except ValueError: dv = "?"
            # the host judges the first sample (T + 1 at a 200 MHz radio, T on the 2945's 100 MHz TwinRX): its bad=- is the verdict
            if x.get("bad", "-") == "-":
                good.append((l, dv))
            else:
                bad.append("lane%d %s%s" % (l, dv, "" if x.get("bad", "-") == "-" else " BAD:" + x["bad"]))
            tf.append(x.get("t_first", "?")); tr.append(x.get("t_rel", "?"))
        if short and len(gl) == 1:                       # MON: one lane per start, compact (4 starts share one row)
            x = T.get(gl[0])
            if x and x.get("T") == tv:
                try: dv = "T%+d" % (int(x.get("vita_first", "0")) - int(tv))
                except ValueError: dv = "?"
                why = dv + ("" if x.get("bad", "-") == "-" else " BAD:" + x["bad"])
            else:
                why = "no T line"
            if not ok and x and x.get("bad", "-") == "-":
                why += " " + line.split("proof=FAIL", 1)[-1].strip()
            return "lane%d #%d %s %s %.0fs ago" % (gl[0], n, "PASS" if ok else "FAIL", why, time.time() - t)
        else:
            out = ["start #%d (%s, %.0f s ago) proof %s" % (n, d.get("why", "?"), time.time() - t, "PASS" if ok else "FAIL")]
        out += bad
        for dv in sorted(set(g[1] for g in good)):
            out.append("first sample %s: lane %s" % (dv, lanes_txt([g[0] for g in good if g[1] == dv])))
        if len(tf) >= 2:
            try:
                f = [int(x) for x in tf]
                out.append(("same release edge" if len(set(tr)) == 1 else "release edges DIFFER") +
                           ", first samples %d clk apart" % (max(f) - min(f)))
            except ValueError:
                pass
        if "proof=FAIL" in line and not bad:
            out.append(line.split("proof=FAIL", 1)[1].strip())
        sl = d.get("cmd_slack_ms")
        if sl and not short: out.append("slack %s ms" % sl)
        return " | ".join(out)

    def start_line(self):
        with self._lock:
            G = dict(self._G); T = {l: dict(t) for l, t in self._T.items()}
        gs = []                                          # the latest start of each lane, each start once
        for l in self._lanes:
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
            E = list(self._E); loc = self._local; err = self._err; G = dict(self._G); f0 = dict(self._fault0); Nn = dict(self._N)
            S_all = {l: dict(s) for l, s in self._S.items()}
        any_fresh = any(now - s["_t"] <= FRESH_S for s in S_all.values())
        for l in self._lanes:                            # silent lanes first: the operator must see them
            s = S_all.get(l)
            if s is not None and now - s["_t"] > FRESH_S:
                out.append("lane%d SILENT %.0f s (no S line)" % (l, now - s["_t"]))
            elif s is None and any_fresh:
                out.append("lane%d no status (not in the host's --lanes?)" % l)
        for l in range(NL):
            s = self._fresh_S(l)
            if s is None:
                continue
            for key, lab in (("seq_gaps", "seq gaps"), ("uhd_ovf", "overflows"), ("host_drop", "host drops"), ("rejected", "rejected"),
                             ("restarts", "restarts"), ("proof_fail", "proof fails"), ("lo_mismatch", "LO mismatch"), ("uhd_late", "late"),
                             ("frag", "fragments"), ("rec_fail", "record fails")):
                x = num(s, key, 0)
                if x: out.append("lane%d %s %d" % (l, lab, x))
            try:
                fnew = int(s.get("fault", "0"), 16) & ~f0.get(l, 0) & 0x1E      # new bits only, as the host counts them
                if fnew: out.append("lane%d RB_FAULT new bits %x" % (l, fnew))
            except ValueError:
                pass
            hl, hb = num(s, "lo"), num(s, "bw")
            g_lo, g_bw = self._gui_hz(l, "lo"), self._gui_hz(l, "bw")
            if hl and abs(hl - g_lo) > 5e3:
                out.append("lane%d LO host %.4f != GUI %.4f MHz" % (l, hl / 1e6, g_lo / 1e6))
            if hb and abs(hb - g_bw) > 0.002 * g_bw:
                out.append("lane%d BW host %.3f != GUI %.3f MS/s" % (l, hb / 1e6, g_bw / 1e6))
        if err and now - err[1] < 60: out.append("REFUSED / FAILED: " + err[0])
        for e in E:
            if now - e[1] < 60: out.append("HOST: " + e[0][2:])
        for l, (txt, t) in sorted(Nn.items()):
            if now - t < 120 and l in self._lanes: out.append("NOTE lane%d: %s" % (l, txt))
        if loc and now - loc[1] < 20: out.append(loc[0])
        fresh = [l for l in self._lanes if self._fresh_S(l) is not None]
        last = max((g for l, g in G.items() if l in self._lanes), key=lambda g: g[3], default=None)
        if last is not None and now - last[1] < 60 and len(fresh) >= 2:
            try: gm = int(last[2].get("lanes", "0"), 16)
            except ValueError: gm = 0
            held = [l for l in range(NL) if (gm >> l) & 1]
            if self._mode == "df" and gm and not all(l in held for l in fresh):
                out.append("GUI --mode df but the last start held lane %s only (host in MON mode?)" % lanes_txt(held))
            if self._mode == "mon" and len(held) >= 2:
                out.append("GUI --mode mon but the host started lanes %s together (host in DF mode?)" % lanes_txt(held))
        return cap("OK -- no errors (totals since the host started)" if not out else " | ".join(out))

    def last_msg(self):
        with self._lock:
            return cap(self._last)
