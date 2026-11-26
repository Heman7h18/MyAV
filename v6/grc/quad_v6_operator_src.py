"""v6 channel source -- embedded block of chan4_v6_operator.grc (source of truth: this file). 2026-11-17.

rx_channelize_v6 publishes every (lane, channel) on its own XPUB port zbase + 4 x lane + ch (default 5600..5615) and
converts a channel to fc32 ONLY while it has a subscriber (v6/host/DESIGN.md section 6). This block holds at most ONE
SUB socket, and only while its View box is ticked (on = 1); unticked = no subscription = no cost to the host.
On a channel change it closes the old socket (the host stops converting that channel) and connects the new port.
Ticked, the host converts and sends that channel at full rate (BW/2 complex samples/s, 8 bytes each in fc32): at
80 MS/s that is 320 MB/s through the host's ZMQ threads -- untick View during throughput tests.
Output: that channel's samples (complex, full scale 1.0), rate = lane BW / 2.

Rate cap: above max_rate samples/s, or when the displays fall behind (queue > QMAX), whole host messages (~2 ms of
contiguous samples each) are dropped here (before decoding) so the GUI never lags; spectra / waterfall stay correct
(each kept message is contiguous). The cap does NOT lower the host's cost. The label compares what arrives with the
host's channel rate (expect), so drops at the host / ZMQ queues show too. Closed channels arrive as zeros; gaps when
every channel of the lane is closed, and lost packets, are invisible (no frame counter in the v6 packet).
lane < 0: lane not used (single-lane host), never subscribes.
"""
import threading, time
import numpy as np
from gnuradio import gr

try:
    import zmq
except ImportError:
    zmq = None

MAXLEN, MAXPX = 75, 560                       # the label sits in half the window width
QMAX = 2 * 65536 + 2 * 1024                   # samples queued here at most: 2 of the host's largest messages
CH_NAME = ("ch0 centre", "ch1 +BW/4", "ch2 band edge", "ch3 -BW/4")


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


class blk(gr.sync_block):
    """v6 channel source: one (lane, channel) of rx_channelize_v6, only while View is on, rate-capped"""

    def __init__(self, host="127.0.0.1", zbase=5600, lane=0, ch=0, on=0, zfmt="fc32", max_rate=4e6, expect=0.5e6, armed=1):
        gr.sync_block.__init__(self, name="v6 channel source", in_sig=None, out_sig=[np.complex64])
        self._host, self._zbase, self._zfmt = str(host), int(zbase), str(zfmt)
        self._bps = 4 if self._zfmt == "sc16" else 8
        self._lane, self._ch, self._on, self._max, self._exp = int(lane), int(ch), int(on), float(max_rate), float(expect)
        self._armed = bool(int(armed))
        self._ctx = self._sock = None
        self._cur = None                      # (lane, ch) the socket is connected to, None = no socket
        self._buf = np.zeros(0, np.complex64)
        self._tok, self._t_tok = 0.0, 0.0
        self._lock = threading.Lock()
        self._win, self._t_win = [], 0.0      # (time, samples received, samples given to the displays), every 0.1 s
        self._n_got = self._n_out = 0
        self._pw, self._t_data, self._badfmt = None, 0.0, 0
        self.connects = []                    # every port connected (the offline test reads it)

    # GRC callbacks: the socket is changed by the work thread (ZMQ sockets are not thread safe)
    @property
    def ch(self): return self._ch
    @ch.setter
    def ch(self, v): self._ch = int(v)
    @property
    def lane(self): return self._lane
    @lane.setter
    def lane(self, v): self._lane = int(v)
    @property
    def on(self): return self._on
    @on.setter
    def on(self, v): self._on = int(v)
    @property
    def max_rate(self): return self._max
    @max_rate.setter
    def max_rate(self, v): self._max = float(v)
    @property
    def expect(self): return self._exp
    @expect.setter
    def expect(self, v): self._exp = float(v)

    def start(self):
        if zmq is not None and self._armed:
            self._ctx = zmq.Context()
        return True

    def stop(self):
        if self._sock is not None:
            self._sock.close(); self._sock = None
        if self._ctx is not None:
            self._ctx.term(); self._ctx = None
        return True

    def _reset_stats(self):
        self._buf = np.zeros(0, np.complex64)
        with self._lock:
            self._win, self._pw, self._t_data, self._badfmt = [], None, 0.0, 0

    def _follow(self):
        want = (self._lane, self._ch) if (self._on and self._lane >= 0) else None
        if want == self._cur or self._ctx is None:
            return
        if self._sock is not None:
            self._sock.close(); self._sock = None   # closing unsubscribes: the host stops converting that channel
        self._cur = want
        self._reset_stats()
        if want is None:
            return
        s = self._ctx.socket(zmq.SUB); s.setsockopt(zmq.LINGER, 0); s.setsockopt(zmq.RCVHWM, 16)
        s.setsockopt(zmq.SUBSCRIBE, b"")
        p = self._zbase + 4 * want[0] + want[1]
        s.connect("tcp://%s:%d" % (self._host, p))
        self._sock = s
        self.connects.append(p)

    def _decode(self, m):
        if self._bps == 4:
            a = np.frombuffer(m, dtype="<i2").astype(np.float32) * (1.0 / 32768.0)
            return (a[0::2] + 1j * a[1::2]).astype(np.complex64)
        return np.frombuffer(m, dtype=np.complex64).copy()

    def work(self, input_items, output_items):
        out = output_items[0]
        if self._ctx is None:
            time.sleep(0.1); return 0
        self._follow()
        if self._sock is None:
            time.sleep(0.1); return 0
        # receive until there is something to give the displays, or 100 ms passed: returning 0 makes GNU Radio call a
        # source only ~10 times a second, and the cap would then keep far fewer messages than it allows
        t_end = time.time() + 0.1
        while True:
            if not self._sock.poll(0 if len(self._buf) else max(1, int(1000 * (t_end - time.time())))):
                if len(self._buf) or time.time() >= t_end:
                    break
                continue
            now = time.time()
            self._tok = min(self._tok + (now - self._t_tok) * self._max, self._max * 0.05) if self._t_tok else self._max * 0.01
            self._t_tok = now
            got, parts = 0, []
            room = QMAX - len(self._buf)                           # a short queue: the displays lag at most ~QMAX samples
            for _ in range(256):
                try:
                    m = self._sock.recv(zmq.NOBLOCK, copy=False)
                except zmq.Again:
                    break
                nb = len(m.buffer)
                if nb % self._bps:                                 # not whole samples of this format: --zfmt differs
                    self._badfmt += 1; continue
                ns = nb // self._bps; got += ns
                if ns <= room and (self._tok >= ns or (self._tok > 0 and ns > self._max * 0.05)):
                    x = self._decode(m.buffer)                     # decode only what is kept
                    if self._bps == 8 and ns and not (np.abs(x.view(np.float32)).max() <= 1.001):
                        self._badfmt += 1; continue                # host fc32 is sc16 / 32768: never beyond +-1, never NaN
                    parts.append(x); self._tok -= ns; room -= ns
            if parts:
                self._buf = np.concatenate([self._buf] + parts)
                self._pw = float(np.mean(np.abs(parts[-1][-4096:]) ** 2))
            if got:
                self._t_data = now; self._n_got += got
            if len(self._buf) or time.time() >= t_end:
                break
        now = time.time()
        n = min(len(out), len(self._buf))
        out[:n] = self._buf[:n]; self._buf = self._buf[n:]
        self._n_out += n
        if now - self._t_win >= 0.1:                               # (time, samples received, samples given to the displays)
            with self._lock:
                self._win.append((now, self._n_got, self._n_out)); self._t_win = now
                while self._win and now - self._win[0][0] > 3.0:
                    self._win.pop(0)
        return n

    def rates(self):
        """(received S/s, shown S/s = given to the displays) over the last ~3 s, or None"""
        with self._lock:
            w = list(self._win)
        if len(w) < 2 or w[-1][0] - w[0][0] < 1.0:
            return None
        dt = w[-1][0] - w[0][0]
        return (w[-1][1] - w[0][1]) / dt, (w[-1][2] - w[0][2]) / dt

    def line(self):
        """at most MAXLEN characters, problem first"""
        if self._lane < 0:
            return "lane not used"
        name = "lane%d %s" % (self._lane, CH_NAME[self._ch & 3])
        if zmq is None:
            return cap(name + ": python3-zmq missing")
        if not self._on:
            return cap(name + ": View off (no load on the host)")
        with self._lock:
            t, pw, bad = self._t_data, self._pw, self._badfmt
        if self._ctx is None:
            return cap(name + ": not started")
        if bad:
            return cap(name + ": FORMAT MISMATCH -- host --zfmt differs from GUI --zfmt %s" % self._zfmt)
        if not t or time.time() - t > 1.5:
            return cap(name + ": NO DATA (lane stopped, every channel closed, or no host)")
        db = "?" if pw is None else ("zeros (closed)" if pw < 1e-14 else "%.1f dBFS" % (10 * np.log10(pw)))
        r = self.rates()
        if r is None:
            return cap("%s: %s" % (name, db))
        arr = "" if self._exp <= 0 else " = %.0f%% of host" % min(999.0, 100.0 * r[0] / self._exp)
        shown = "all shown" if r[1] >= 0.98 * r[0] else "%.0f%% shown" % (100.0 * r[1] / max(r[0], 1.0))
        return cap("%s %s | %.3f MS/s%s | %s" % (name, db, r[0] / 1e6, arr, shown))
