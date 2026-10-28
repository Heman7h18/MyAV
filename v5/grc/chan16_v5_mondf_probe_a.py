"""Per-chain probe -- embedded block of chan16_v5_operator.grc (source of truth: this file). Local only, 2026-10-15.

One instance per chain, each fed ONLY by its own chain's per-channel power vector (16 floats, dBFS, 10 per second),
so one chain's display can never hold up the other's (a block with an input from each chain would: GNU Radio runs
a block only when every input has data, and a waiting block fills its upstream buffers until they stop).
Probe line(): every channel being received (power > -120 dBFS, compact ranges like 4,5,9-11), the loudest one,
and whether the GUI receives every power vector it should (it counts vectors
against bw/8/keep_n per second; < 90 % means the GUI computer is too slow and drops data at the ZMQ subscription).
"""
import time
import numpy as np

from gnuradio import gr

MAXLEN, MAXPX = 60, 500   # the label sits in half the window width (about 580 px free at 1366 px)

def _px(c):                              # conservative glyph widths (same table as the host link's labels)
    if c in "WM": return 17
    if c.isupper() or c in "mw%@": return 13
    if c.isalnum(): return 9
    return 5


def cap(t, n=MAXLEN, px=MAXPX):
    """cut a label text to n characters and an estimated px width: a Qt toolbar hides a wider label, for good"""
    w, out = 0, []
    for i, c in enumerate(t):
        w += _px(c)
        if i >= n or w > px:
            return "".join(out[:-3]) + "..."
        out.append(c)
    return t


class blk(gr.sync_block):
    """Per-chain probe: received channels, loudest channel, GUI receive rate"""

    def __init__(self, name="rx0", bw=200e3, keep_n=2500):
        gr.sync_block.__init__(self, name="chain probe", in_sig=[(np.float32, 16)], out_sig=None)
        self._name, self.bw, self.keep_n = str(name), float(bw), int(keep_n)
        self._loud, self._t, self._win, self._rx = None, 0.0, [], []

    def work(self, input_items, output_items):
        x = input_items[0]; n = len(x)
        if n:
            v = x[-1]; c = int(np.argmax(v)); now = time.time()
            self._loud = (c, float(v[c])) if v[c] > -120.0 else None
            self._rx = [k for k in range(len(v)) if v[k] > -120.0]
            self._t = now
            self._win.append((now, n))
            while self._win and now - self._win[0][0] > 4.0:
                self._win.pop(0)
        return n

    def fraction(self):
        exp = (float(self.bw) / 8.0) / max(1, int(self.keep_n))
        w = list(self._win)
        if len(w) < 2 or w[-1][0] - w[0][0] < 3.0 or exp <= 0:
            return None
        return sum(k for _, k in w[1:]) / (w[-1][0] - w[0][0]) / exp

    @staticmethod
    def chlist(ks):
        """[4,5,9,10,11] -> '4,5,9-11' (runs of 3 or more as a range)"""
        out, i = [], 0
        while i < len(ks):
            j = i
            while j + 1 < len(ks) and ks[j + 1] == ks[j] + 1:
                j += 1
            out += ["%d-%d" % (ks[i], ks[j])] if j - i >= 2 else [str(k) for k in ks[i:j + 1]]
            i = j + 1
        return ",".join(out)

    def line(self):
        """at most MAXLEN characters, problem first"""
        now = time.time()
        if self._t == 0.0 or now - self._t > 2.0:
            t = "%s: NO DATA from the host" % self._name
        else:
            f = self.fraction()
            loud = "quiet" if self._loud is None else "ch %s | loudest ch%d %.0f dB" % ((self.chlist(self._rx),) + self._loud)
            if f is not None and f < 0.9:
                t = "%s: GUI TOO SLOW, gets %.0f%% | %s" % (self._name, 100 * f, loud)
            else:
                t = "%s: %s | GUI %s" % (self._name, loud, "--" if f is None else "%.0f%%" % (100 * min(f, 9.99)))
        return cap(t)
