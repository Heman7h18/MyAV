"""v5 host link, MON / DF -- embedded block of chan16_v5_mondf.grc (source of truth: this file, v5/grc/v5_link_mondf_epy.py;
built by build_chan16_v5_mondf.py). Based on the _indiv link (HemP 2026-10-28: "base on _indiv").
MON: each chain its own LO and BW (a change restarts that chain only), look lists hopped by the host (scan A / B).
DF:  ONE LO and ONE BW for every chain (chain A's controls; chain B's are ignored), every start coherent.
A command is sent ONLY when a control changes (or APPLY MODE is pressed): a second, hidden copy of this window
never changes the host. Start telemetry: formatted from the host's "T" metadata lines -- [FPGA] = a value read from
the device, [CMD] = the commanded start tick. No register in this image latches the actual first-sample tick (option C).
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
                 sw_mask=0, xch=0, btn_start=0, btn_stop=0, btn_resync=0, timeout_s=20.0, armed=1,
                 op_mode=2, btn_mode=0, look_a="", look_b="", scan_a=0, scan_b=0):
        gr.sync_block.__init__(self, name="v5 host link (MON/DF)", in_sig=[np.complex64], out_sig=None)
        self._meta, self._ctl, self._tmo = str(meta_addr), str(ctl_addr), float(timeout_s)
        self._rx = (int(rx_a), int(rx_b))
        self._armed = bool(int(armed))
        self._val = {
            "thr": float(thr), "gain": float(gain),
            "bw_a": float(bw_a), "bw_b": float(bw_b),
            "freq_mhz_a": float(freq_mhz_a), "freq_mhz_b": float(freq_mhz_b),
            "sw_mask": int(sw_mask) & 0xFF, "xch": int(xch),
            "btn_start": btn_start, "btn_stop": btn_stop, "btn_resync": btn_resync,
            "op_mode": int(op_mode), "btn_mode": btn_mode, "look_a": str(look_a), "look_b": str(look_b),
            "scan_a": int(scan_a), "scan_b": int(scan_b)
        }
        self._T, self._L = {}, {}
        self._hop = None                                   # (time, text) of the last single-chain restart (MON)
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
            elif key in ("bw_a", "bw_b", "freq_mhz_a", "freq_mhz_b") and v != old:
                df = int(self._val["op_mode"]) == 2
                if df and key.endswith("_b"):
                    pass                                   # DF: chain B follows chain A (alerts() says so)
                elif key.startswith("bw"):
                    self._post("bw" if df else key, "bw %s %.0f" % ("all" if df else self._rx[key == "bw_b"], float(v)))
                else:
                    self._post("freq" if df else key, "freq %s %.0f" % ("all" if df else self._rx[key == "freq_mhz_b"], float(v) * 1e6))
            elif key == "op_mode" and int(v) != int(old):
                self._post("mode", self._mode_cmd())
                if int(v) == 1:                            # DF -> MON: the host still has A's LO/BW on B and no look lists
                    if float(self._val["freq_mhz_b"]) != float(self._val["freq_mhz_a"]):
                        self._post("freq_mhz_b", "freq %d %.0f" % (self._rx[1], float(self._val["freq_mhz_b"]) * 1e6))
                    if float(self._val["bw_b"]) != float(self._val["bw_a"]):
                        self._post("bw_b", "bw %d %.0f" % (self._rx[1], float(self._val["bw_b"])))
                    for ab in ("a", "b"):
                        if int(self._val["scan_" + ab]): self._post("look_" + ab, self._look_cmd(ab))
            elif key in ("look_a", "look_b", "scan_a", "scan_b") and v != old:
                ab = key[-1]
                if key.startswith("look") and not int(self._val["scan_" + ab]):
                    return                                 # a list is sent when its scan box is ticked
                self._post("look_" + ab, self._look_cmd(ab))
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
                self._post(None, self._mode_cmd() if key == "btn_mode" else key[4:])
        return property(get, put)

    thr = _setter("thr"); gain = _setter("gain")
    bw_a = _setter("bw_a"); bw_b = _setter("bw_b")
    freq_mhz_a = _setter("freq_mhz_a"); freq_mhz_b = _setter("freq_mhz_b")
    sw_mask = _setter("sw_mask"); xch = _setter("xch")
    btn_start = _setter("btn_start"); btn_stop = _setter("btn_stop"); btn_resync = _setter("btn_resync")
    op_mode = _setter("op_mode"); btn_mode = _setter("btn_mode")
    look_a = _setter("look_a"); look_b = _setter("look_b"); scan_a = _setter("scan_a"); scan_b = _setter("scan_b")
    del _setter

    # ------------------------------------------------------------------ command text
    def _mode_cmd(self):
        if int(self._val["op_mode"]) == 2:
            return "mode df %.0f %.0f" % (float(self._val["freq_mhz_a"]) * 1e6, float(self._val["bw_a"]))
        return "mode mon"

    def _look_cmd(self, ab):
        """GUI list 'MHz:kHz:s, ...' -> host 'look <rx> Hz:Hz:ms,...' (the host checks every range)"""
        rx = self._rx[ab == "b"]
        if not int(self._val["scan_" + ab]):
            return "look %d off" % rx
        out = []
        for item in str(self._val["look_" + ab]).replace(";", ",").split(","):
            item = item.strip()
            if not item:
                continue
            try:
                mhz, khz, sec = (float(x) for x in item.split(":"))
            except ValueError:
                return "look %d BAD:'%s'" % (rx, item)     # the host refuses it and the reply names the item
            out.append("%.0f:%.0f:%.0f" % (mhz * 1e6, khz * 1e3, sec * 1e3))
        return "look %d %s" % (rx, ",".join(out) if out else "off")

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
            a_side = rx == self._rx[0] or int(self._val["op_mode"]) == 2   # DF: every chain on chain A's LO and BW
            bw_val = self._val["bw_a"] if a_side else self._val["bw_b"]
            freq_val = self._val["freq_mhz_a"] if a_side else self._val["freq_mhz_b"]
            scanning = s.get("look", "0/0").split("/")[-1] not in ("0", "")   # LO / BW follow the look list
            if hb is not None and not scanning and abs(hb - float(bw_val)) >= 1.0:
                out.append("rx%d bw host %.0f != GUI %.0f" % (rx, hb, float(bw_val)))
            if hl is not None and not scanning and abs(hl - float(freq_val) * 1e6) > 5e3:
                out.append("rx%d LO host %.6f MHz != GUI %.6f" % (rx, hl / 1e6, float(freq_val)))
            if ht is not None and abs(ht - float(self._val["thr"])) >= 0.005:
                out.append("rx%d thr host %.2f != GUI %.2f" % (rx, ht, float(self._val["thr"])))
            if hg is not None and abs(hg - float(self._val["gain"])) >= 0.6:
                out.append("rx%d gain host %.1f != GUI %.1f" % (rx, hg, float(self._val["gain"])))
        if int(self._val["op_mode"]) == 2 and float(self._val["bw_b"]) != float(self._val["bw_a"]):
            out.append("DF: chain B's plots use BW B -- set BW B = BW A")
        hm = G.get("mode", "")
        gm = "DF" if int(self._val["op_mode"]) == 2 else "MON"
        if self._fresh(G) and hm and hm != gm:
            out.insert(0, "MODE host %s != GUI %s (press APPLY MODE)" % (hm, gm))
        if not out:
            return cap("OK -- no errors, GUI controls match the host (%s)" % gm)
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

    # ------------------------------------------------------------------ start telemetry (host "T" lines)
    def _tel(self):
        with self._lock:
            T = dict(self._T)
        if not T:
            return None
        def i(k):
            try: return int(T[k])
            except (KeyError, ValueError): return None
        reads = []
        for it in T.get("in_radio_by", "").split(","):
            if ":" in it:
                n, v = it.split(":", 1)
                try: reads.append((n, int(v)))
                except ValueError: pass
        fcs = [(k[2:], T[k]) for k in sorted(T) if k.startswith("fc") and k[2:].isdigit()]
        return T, i("T_ticks"), i("sent_after_tick"), reads, i("late_err"), fcs

    def tel1(self):
        t = self._tel()
        if t is None:
            return "no coherent start seen yet (START or RESYNC; DF: every start is coherent)"
        T = t[0]
        age = time.time() - T["_t"]
        return cap("restart #%s  %s  why=%s  tries %s  %.0f s ago  |  radio_clk 200 MHz, 1 tick = 5 ns" %
                   (T.get("rid", "?"), T.get("mode", "?"), T.get("why", "?"), T.get("tries", "?"), age))

    def tel2(self):
        t = self._tel()
        if t is None or t[2] is None: return ""
        return cap("[FPGA] start commands sent after tick %s (Radio_0, read just before)" % "{:,}".format(t[2]))

    def tel3(self):
        t = self._tel()
        if t is None or not t[3]: return ""
        return cap("[FPGA] command queued by: " + " | ".join("%s tick %s" % (n, "{:,}".format(v)) for n, v in t[3]))

    def tel4(self):
        t = self._tel()
        if t is None or t[1] is None: return ""
        T, Tt, _, reads, late, _ = t
        last = max((v for _, v in reads), default=None)
        m = "" if last is None else "; %s ticks (%.3f us) spare" % ("{:,}".format(Tt - last), (Tt - last) * 5e-3)
        tr = T.get("tries", "1")
        return cap("[CMD] T = tick %s for all%s | [FPGA] late errors: %s%s" % ("{:,}".format(Tt), m, "?" if late is None else late,
                   " (incl. %s aborted tries)" % (int(tr) - 1) if tr.isdigit() and int(tr) > 1 else ""))

    def tel5(self):
        t = self._tel()
        if t is None: return ""
        T, fcs = t[0], t[5]
        if not fcs: return cap("[FPGA] channelizer frame counters: not read (start not seen?)")
        return cap("[FPGA] frame counters (RB 134) after T: " + " ".join("rx%s %s" % (r, v) for r, v in fcs) +
                   " -> offset %s frames" % T.get("fc_offset_frames", "-"))

    def tel6(self):
        t = self._tel()
        if t is None: return ""
        T, Tt, _, reads, late, fcs = t
        with self._lock:
            hop, G = self._hop, dict(self._G)
            S = {a: dict(v) for a, v in self._S.items()}
        if not self._fresh(G):
            return "VERDICT: n/a -- host silent (the telemetry above is from an earlier run)"
        if hop and hop[0] > T["_t"]:
            return cap("VERDICT: n/a -- %s after this start (MON): the chains are no longer aligned" % hop[1])
        # the live status lines must still show THIS start on every chain (an R / L line can be dropped by the metadata
        # queue; the S lines repeat every second): same T, running, no fault (review 2, 2026-10-28)
        chains = [x.split(":")[0][2:] for x in T.get("lo", "").split(",") if x.startswith("rx")]
        for rx in chains:
            st = S.get(int(rx)) if rx.isdigit() else None
            if not self._fresh(st):
                return cap("VERDICT: n/a -- no live status from rx%s" % rx)
            if st.get("fault") == "1" or st.get("running") != "1":
                return cap("VERDICT: n/a -- rx%s is %s now (this start is no longer streaming)" % (rx, "in FAULT" if st.get("fault") == "1" else "stopped"))
            try: same = Tt is not None and round(float(st.get("T", "nan")) * 200e6) == Tt
            except ValueError: same = False
            if not same:
                return cap("VERDICT: n/a -- rx%s now runs from another start (T %s s): restarted since" % (rx, st.get("T", "?")))
        bad = []
        if T.get("ok") != "1": bad.append("start NOT seen on every chain")
        if Tt is None or not reads: bad.append("telemetry incomplete")
        elif any(v >= Tt for _, v in reads): bad.append("a radio read back AFTER T (late)")
        try: tries = int(T.get("tries", "1"))
        except ValueError: tries = 1
        if late and tries <= 1: bad.append("%d late-command error(s)" % late)   # tries > 1: from the aborted tries
        if any(v in ("0", "") for _, v in fcs): bad.append("a frame counter did not start")
        n_ch = len([x for x in T.get("lo", "").split(",") if x])
        if n_ch > 1 and "fc_offset_frames" not in T: bad.append("no frame offset measured")
        try:
            if any(abs(float(x)) >= 1.0 for x in T.get("fc_offset_frames", "0").split(",")): bad.append("frame counters offset")
        except ValueError:
            bad.append("frame offset unreadable")
        if not fcs: bad.append("start not seen")
        for k in ("lo", "rate"):                           # DF: one LO and one BW on every chain
            vals = {x.split(":", 1)[1] for x in T.get(k, "").split(",") if ":" in x}
            if T.get("mode") == "DF" and len(vals) > 1: bad.append("chains on different %s" % ("LOs" if k == "lo" else "rates"))
        if bad:
            return cap("VERDICT: NOT PROVEN -- " + "; ".join(bad))
        return cap("VERDICT: same T to all, all in time, counters equal; edge not latched (option C)")

    def looks(self):
        with self._lock:
            Ls = {k: dict(v) for k, v in self._L.items()}; S = {a: dict(v) for a, v in self._S.items()}
        out = []
        for rx in self._rx:
            s, L = S.get(rx, {}), Ls.get(rx)
            n = s.get("look", "-1/0")
            if n.endswith("/0") or not L:
                out.append("rx%d: no look list" % rx if n.endswith("/0") else "rx%d: look list %s, first hop pending" % (rx, n))
                continue
            try:
                out.append("rx%d look %d/%s %.3f MHz %.0f kHz dwell %.0f s%s" % (rx, int(L["idx"]) + 1, L["n"], float(L["lo"]) / 1e6,
                           float(L["rate"]) / 1e3, float(L["dwell_ms"]) / 1e3, "" if L.get("ok") == "1" else " HOP FAILED"))
            except (KeyError, ValueError):
                out.append("rx%d look ?" % rx)
        return cap("  |  ".join(out))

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
                    if "chain" in d and d.get("start") == "1":    # a MON single-chain restart: the last coherent start is history
                        self._hop = (now, "%s restarted alone (%s)" % (d["chain"], d.get("why", "?")))
                elif tag in ("T", "L") and len(tok) >= 2:
                    d = {"_t": now}
                    for kv in tok[1:]:
                        if "=" in kv:
                            k, v = kv.split("=", 1); d[k] = v
                    if tag == "T": self._T = d; self._hop = None
                    else:
                        try: self._L[int(tok[1])] = d; self._hop = (now, "rx%s hopped to look %s" % (tok[1], d.get("idx", "?")))
                        except ValueError: pass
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
