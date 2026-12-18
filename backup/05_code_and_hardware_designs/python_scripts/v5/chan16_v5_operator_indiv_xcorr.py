"""A-B lag scan -- embedded block of chan16_v5_operator.grc (source of truth: this file). Local only, 2026-10-15.

Input: the host's A-B pair stream, split into A (input 0) and B (input 1). Every pair is the SAME gate frame of
chain A and chain B within one coherent restart (paired inside rx_channelize_v5), so a correct coherent start
shows its best match at lag 0.
Every N pairs (one window) it outputs one vector of 2*L+1 values: the normalised cross-correlation magnitude in dB
for lags -L..+L frames, each normalised over ITS OWN overlap (review 2026-10-15: dividing every lag by the whole
window favoured lag 0 by 20log((N-|l|)/N) and declared a carrier "lag 0" whatever the real offset):
    r(l) = | sum a[n] * conj(b[n-l]) | / sqrt( sum|a[n]|^2 * sum|b[n-l]|^2 )   over the n where both exist
A peak at lag +k means chain B's frame m carries what chain A carries at frame m+k (B is k frames early).
One frame = 8 DDC samples, so lag 0 means "the same frame" (within +-1/2 frame = 4 samples), not the same sample.
Verdict (thresholds measured by simulation, 200 trials each: CW, FM carrier, FM voice, DMR-like 4FSK, noise; SNR 0..20 dB):
    peak < -10 dB            NO MATCH      the two chains do not carry the same signal (noise only, gate closed)
    peak < -3 dB             WEAK          too little signal-to-noise for a verdict (carriers fake 0.12 dB margins there)
    peak - next < 0.12 dB    UNDETERMINED  the signal is too narrowband (an unmodulated carrier looks the same at
                                           every lag): speak into the walkie, or use DMR
    |peak lag| = L           AT EDGE       the offset may be larger than L frames
    otherwise                SAME FRAME (lag 0) or OFFSET k frames
Frames where a chain sent nothing (gate closed: exact zeros) carry no information; the line reports how many pairs
had both chains open. Probe summary(): one text line for a label (kept short: labels live in Qt toolbars).
"""
import numpy as np
from gnuradio import gr

PEAK_MIN_DB, PEAK_WEAK_DB, MARGIN_DB = -10.0, -3.0, 0.12
MAXLEN, MAXPX = 120, 1100  # the summary label spans the tab width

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


def scan(a, b, L):
    """r(l) in dB for l = -L..L, each over its own overlap; (vector, complex r at lag 0)"""
    N = len(a)
    out = np.full(2 * L + 1, -60.0, dtype=np.float32)
    c0 = None
    for i, l in enumerate(range(-L, L + 1)):
        if l >= 0:
            x, y = a[l:], b[:N - l]
        else:
            x, y = a[:N + l], b[-l:]
        ex, ey = float(np.vdot(x, x).real), float(np.vdot(y, y).real)
        if ex <= 0 or ey <= 0:
            continue
        c = complex(np.sum(x * np.conj(y))) / np.sqrt(ex * ey)
        out[i] = 20.0 * np.log10(abs(c) + 1e-6)
        if l == 0:
            c0 = c
    return out, c0


def verdict(v, L):
    """(text, peak lag or None)"""
    i = int(np.argmax(v)); peak = i - L; pk = float(v[i])
    nxt = float(np.max(np.delete(v, i)))
    if pk < PEAK_MIN_DB:
        return "NO MATCH (noise only or different signals)", None
    if pk < PEAK_WEAK_DB:
        return "WEAK (peak %.1f dB): too little signal for a verdict" % pk, None
    if pk - nxt < MARGIN_DB:
        return "UNDETERMINED: plain carrier, speak or use DMR", None
    if abs(peak) == L:
        return "AT EDGE lag %+d: offset may be larger" % peak, peak
    return ("SAME FRAME (lag 0)" if peak == 0 else "OFFSET %+d frames" % peak), peak


class blk(gr.decim_block):
    """A-B lag scan: verdict, coherence and phase at lag 0"""

    def __init__(self, window=2048, max_lag=16):
        self._n, self._l = int(window), int(max_lag)
        gr.decim_block.__init__(self, name="A-B lag scan", in_sig=[np.complex64, np.complex64],
                                out_sig=[(np.float32, 2 * self._l + 1)], decim=self._n)
        self._summary = "no A-B pairs yet (host with the pair stream, both chains running)"
        self._last = None

    def work(self, input_items, output_items):
        n = len(output_items[0])
        for k in range(n):
            a = input_items[0][k * self._n:(k + 1) * self._n]
            b = input_items[1][k * self._n:(k + 1) * self._n]
            v, c0 = scan(a, b, self._l)
            output_items[0][k][:] = v
            valid = float(np.count_nonzero((a != 0) & (b != 0))) / max(1, len(a))
            if c0 is None:
                self._summary = "no signal on both chains in this channel (gate closed or silent)"
                self._last = None
                continue
            text, peak = verdict(v, self._l)
            i = int(np.argmax(v)); nxt = float(np.max(np.delete(v, i)))
            self._summary = cap("%s | lag 0: %.1f dB, phase %+.0f deg | margin %.2f dB | both open %.0f%%"
                                % (text, 20 * np.log10(abs(c0) + 1e-6), np.degrees(np.angle(c0)), float(v[i]) - nxt, 100 * valid))
            self._last = (text, peak, float(v[self._l]), float(np.degrees(np.angle(c0))), valid)
        return n

    def summary(self):
        return self._summary

    def last(self):
        """(verdict text, peak lag or None, coherence at lag 0 dB, phase at lag 0 deg, fraction of pairs both open) or None"""
        return self._last
