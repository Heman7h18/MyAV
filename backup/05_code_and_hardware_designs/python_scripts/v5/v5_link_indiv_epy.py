"""v5 host link (individual LO and BW) -- embedded block for chan16_v5_operator_indiv.grc.
Provides individual LO and typed Bandwidth controls for each SBX daughterboard.
"""
import os, queue, threading, time
import numpy as np
from gnuradio import gr

try:
    import zmq
except ImportError:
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
    """v5 host link with independent LO and BW per chain."""

    def __init__(self, meta_addr="tcp://127.0.0.1:5561", ctl_addr="tcp://127.0.0.1:5560", rx_a=0, rx_b=2,
                 thr=9.0, gain=30.0, bw_a=200e3, bw_b=200e3, freq_mhz_a=446.10625, freq_mhz_b=446.10625,
                 sw_mask=0, xch=0, btn_start=0, btn_stop=0, btn_resync=0, timeout_s=20.0, armed=1):
        gr.sync_block.__init__(self, name="v5 host link (indiv)", in_sig=[np.complex64], out_sig=None)
        self._meta, self._ctl, self._tmo = str(meta_addr), str(ctl_addr), float(timeout_s)
        self._rx = (int(rx_a), int(rx_b))
        self._armed = bool(int(armed))
        self._val = {
            "thr": float(thr), "gain": float(gain),
            "bw_a": float(bw_a), "bw_b": float(bw_b),
            "freq_mhz_a": float(freq_mhz_a), "freq_mhz_b": float(freq_mhz_b),
            "sw_mask": int(sw_mask) & 0xFF, "xch": int(xch),
            "btn_start": btn_start, "btn_stop": btn_stop, "btn_resync": btn_resync
        }
        self._lock = threading.Lock()
        self._S, self._G, self._R, self._C = {}, {}, "", {}
        self._t_G = 0.0
        self._last, self._last_err, self._busy = "no command sent yet", "", ""
        self._event, self._err_event, self._t_err = "", "", 0.0
        self._ver, self._press = {}, {}
        self._link_epoch = 0
        self._t_work = 0.0
        self._rate_win = []
        self._run = False
        self._threads, self._ctx = [], None
        self._q = queue.Queue()
        self._sent_sw = None
        self._t_xch = 0.0

    # ------------------------------------------------------------------ GRC callbacks (Qt thread)
    def _setter(key):
        def get(self):
            return self._val[key]

        def put(self, v):
            old = self._val[key]
            if key == "sw_mask":
                v = int(v) & 0xFF
            self._val[key] = v
            if key == "thr" and v != old:
                self._post("thr", "thr all %.2f" % float(v))
            elif key == "gain" and v != old:
                self._post("gain", "gain all %.1f" % float(v))
            elif key == "bw_a" and v != old:
                self._post("bw_a", "bw %d %.0f" % (self._rx[0], float(v)))
            elif key == "bw_b" and v != old:
                self._post("bw_b", "bw %d %.0f" % (self._rx[1], float(v)))
            elif key == "freq_mhz_a" and v != old:
                self._post("freq_a", "freq %d %.0f" % (self._rx[0], float(v) * 1e6))
            elif key == "freq_mhz_b" and v != old:
                self._post("freq_b", "freq %d %.0f" % (self._rx[1], float(v) * 1e6))
            elif key == "sw_mask" and v != old:
                self._post("ant", "ant " + ant_list(v))
            elif key == "xch" and int(v) != int(old):
                self._t_xch = time.time()
                self._post("xch", "xch %d" % int(v))
            elif key.startswith("btn_") and v and not old:
                now = time.time()
                if now - self._press.get(key, 0.0) < 1.0:
                    return
                self._press[key] = now
                self._post(None, key[4:])
        return property(get, put)

    thr = _setter("thr"); gain = _setter("gain")
    bw_a = _setter("bw_a"); bw_b = _setter("bw_b")
    freq_mhz_a = _setter("freq_mhz_a"); freq_mhz_b = _setter("freq_mhz_b")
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
        for rx in self._rx:
            s = S.get(rx)
            if not self._fresh(s):
                parts.append("rx%d: no status" % rx); continue
            try: m = int(s.get("mask", "0"), 16)
            except ValueError: m = 0
            st = "FAULT" if s.get("fault") == "1" else ("run" if s.get("running") == "1" else "stop")
            try: rk = "%.0fk" % (float(s.get("rec_s", "0")) / 1e3)
            except ValueError: rk = "?"
            try: rate_k = "%.0fk" % (float(s.get("rate", "0")) / 1e3)
            except ValueError: rate_k = "?"
            try: lo_m = "%.3fM" % (float(s.get("lo", "0")) / 1e6)
            except ValueError: lo_m = "?"
            parts.append("rx%d %s [%s @ %s] %s/s %s" % (rx, st, lo_m, rate_k, rk, mask_text(m)))
        return cap(" | ".join(parts))

    def restart(self):
        with self._lock:
            R = self._R; G = dict(self._G)
        if not R:
            return cap("no restart yet" if self._fresh(G) else "")
        return cap(R)

    def switch(self):
        with self._lock:
            G = dict(self._G)
            expected_byte = self._val["sw_mask"]
        if not self._fresh(G):
            return ""
        sw_hex = G.get("sw_byte", "??")
        try:
            hw_byte = int(sw_hex, 16)
        except ValueError:
            hw_byte = -1
        desc = G.get("sw", "")
        if hw_byte >= 0 and hw_byte != expected_byte:
            return cap("MISMATCH: GUI expects 0x%02X (%s), hardware reports 0x%02X (%s)" %
                       (expected_byte, ant_list(expected_byte), hw_byte, desc))
        return cap("antennas: " + (desc if desc else "none (0x00)"))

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
            bw_val = self._val["bw_a"] if rx == self._rx[0] else self._val["bw_b"]
            freq_val = self._val["freq_mhz_a"] if rx == self._rx[0] else self._val["freq_mhz_b"]
            if hb is not None and abs(hb - float(bw_val)) >= 1.0:
                out.append("rx%d bw host %.0f != GUI %.0f" % (rx, hb, float(bw_val)))
            if hl is not None and abs(hl - float(freq_val) * 1e6) > 5e3:
                out.append("rx%d LO host %.6f MHz != GUI %.6f" % (rx, hl / 1e6, float(freq_val)))
            if ht is not None and abs(ht - float(self._val["thr"])) >= 0.005:
                out.append("rx%d thr host %.2f != GUI %.2f" % (rx, ht, float(self._val["thr"])))
            if hg is not None and abs(hg - float(self._val["gain"])) >= 0.6:
                out.append("rx%d gain host %.1f != GUI %.1f" % (rx, hg, float(self._val["gain"])))
        if not out:
            return cap("OK -- no errors, individual GUI controls match the host")
        return cap("; ".join(out))

    def last_msg(self):
        with self._lock:
            busy, last, lerr, ev = self._busy, self._last, self._last_err, self._event
            qn = self._q.qsize()
        if busy:
            return cap("sending: %s ...%s" % (busy, ("  (%d queued)" % qn) if qn else ""))
        if lerr and lerr != last:
            return cap("LAST ERR: " + lerr + "  |  last reply: " + last)
        return cap("last: " + last + ("  |  event: " + ev if ev else ""))

    # ------------------------------------------------------------------ worker threads
    def start(self):
        if not self._armed or zmq is None or self._run:
            return True
        self._run = True
        self._ctx = zmq.Context()
        self._threads = [
            threading.Thread(target=self._meta_loop, name="v5link-meta", daemon=True),
            threading.Thread(target=self._cmd_loop, name="v5link-cmd", daemon=True),
        ]
        for t in self._threads:
            t.start()
        return True

    def stop(self):
        self._run = False
        if self._ctx is not None:
            try: self._ctx.term()
            except Exception: pass
        for t in self._threads:
            t.join(timeout=0.5)
        self._threads = []
        return True

    def _meta_loop(self):
        sub = self._ctx.socket(zmq.SUB)
        sub.setsockopt(zmq.RCVTIMEO, 250)
        sub.setsockopt_string(zmq.SUBSCRIBE, "")
        try:
            sub.connect(self._meta)
        except Exception as e:
            with self._lock: self._last_err = "sub connect: %s" % e
            return
        while self._run:
            try:
                line = sub.recv_string()
            except zmq.error.Again:
                continue
            except Exception:
                break
            now = time.time()
            tok = line.strip().split()
            if not tok: continue
            tag = tok[0]
            with self._lock:
                if tag == "S" and len(tok) >= 3:
                    try:
                        rx = int(tok[1])
                        d = {"_t": now}
                        for kv in tok[2:]:
                            if "=" in kv:
                                k, v = kv.split("=", 1); d[k] = v
                        self._S[rx] = d
                    except ValueError: pass
                elif tag == "G" and len(tok) >= 2:
                    d = {"_t": now}
                    for kv in tok[1:]:
                        if "=" in kv:
                            k, v = kv.split("=", 1); d[k] = v
                    self._G = d
                elif tag == "R" and len(tok) >= 2:
                    d = {}
                    for kv in tok[1:]:
                        if "=" in kv:
                            k, v = kv.split("=", 1); d[k] = v
                    parts = ["R: " + d.get("why", "?")]
                    if "ok" in d: parts.append("ok" if d["ok"] == "1" else "FAIL")
                    if "fc_offset_frames" in d: parts.append("fc_off=" + d["fc_offset_frames"])
                    if "cmd_to_T_ms" in d: parts.append("cmd->T=" + d["cmd_to_T_ms"] + "ms")
                    if "slack_ms" in d: parts.append("slack=" + d["slack_ms"] + "ms")
                    self._R = " | ".join(parts)
                elif tag == "E" and len(tok) >= 2:
                    msg = " ".join(tok[1:])
                    self._event = msg
                    if any(w in msg.upper() for w in ("ERR", "FAIL", "FAULT", "WARN")):
                        self._err_event = msg; self._t_err = now
        try: sub.close(linger=0)
        except Exception: pass

    def _cmd_loop(self):
        req = self._ctx.socket(zmq.REQ)
        req.setsockopt(zmq.RCVTIMEO, 4000)
        req.setsockopt(zmq.SNDTIMEO, 2000)
        req.setsockopt(zmq.IMMEDIATE, 1)
        try:
            req.connect(self._ctl)
        except Exception as e:
            with self._lock: self._last_err = "ctl connect: %s" % e
            return
        while self._run:
            try:
                item = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            key, ver, ep, cmd = item
            with self._lock:
                if key is not None and ver is not None and self._ver.get(key, 0) != ver:
                    continue
                self._busy = cmd
            reply = ""
            deadline_ms = int((time.time() + self._tmo) * 1000)
            full_cmd = cmd + " until=%d" % deadline_ms
            try:
                req.send_string(full_cmd)
                reply = req.recv_string()
            except zmq.error.Again:
                reply = "ERR timeout waiting for host reply"
                req.close(linger=0)
                req = self._ctx.socket(zmq.REQ)
                req.setsockopt(zmq.RCVTIMEO, 4000)
                req.setsockopt(zmq.SNDTIMEO, 2000)
                req.setsockopt(zmq.IMMEDIATE, 1)
                try: req.connect(self._ctl)
                except Exception: pass
            except Exception as e:
                reply = "ERR send/recv: %s" % e
            with self._lock:
                self._busy = ""
                self._last = cmd + " -> " + reply
                if reply.startswith("ERR"):
                    self._last_err = reply
        try: req.close(linger=0)
        except Exception: pass

    def work(self, input_items, output_items):
        n = len(input_items[0])
        now = time.time()
        with self._lock:
            self._t_work = now
        return n
