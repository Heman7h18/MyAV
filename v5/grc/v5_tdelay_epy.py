"""B vs A timing check (option D) -- embedded block of chan16_v5_mondf.grc (source of truth: this file,
v5/grc/v5_tdelay_epy.py; built by build_chan16_v5_mondf.py).

Input: the host's A-B pair stream (chain A and chain B samples of the SAME output frames, channel xch). Every --every
seconds it estimates the delay tau of B against A from the cross-spectrum S_AB(f) = A(f) conj B(f) (Welch, Hann,
coherence-weighted fit of the phase slope: phase(f) = phi0 + 2 pi f tau, so B(t) = A(t - tau)) over the last --secs
seconds -- the estimator of v5/tools/coherence_hw_test.py (hardware run 2026-10-27: +8.8 +- 15.9 ns).
What it measures: the RF-to-sample delay of B against A, analog paths included (cables, divider, SBX, ADC). It needs a
modulated signal in the channel on BOTH chains (a CW carrier has no bandwidth: no slope, UNDETERMINED).
What it cannot do: resolve a single 5 ns tick with certainty -- its error is shown; at 200 kS/s (25 kHz channels) it is
typically +-10..20 ns. The FPGA start tick itself is not latched in this image (option C).
"""
import threading, time
import numpy as np
from gnuradio import gr


GAP_S = 0.08                                   # a restart gaps the pair stream by ~20-250 ms; pairs flow every ~5 ms
MAXLEN, MAXPX = 140, 1100                      # the label cap of the operator windows (v5_link_*_epy.py)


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


def cross_delay(A, B, fs, nfft=512):
    """tau [s], its standard error [s], phi0 [deg], bins, blocks -- or None (too little common signal)"""
    m = (A != 0) & (B != 0); w = np.hanning(nfft); Sab = np.zeros(nfft, complex); Saa = np.zeros(nfft); Sbb = np.zeros(nfft); k = 0
    i = 0
    while i + nfft <= len(A):
        if m[i:i + nfft].all():
            a = np.fft.fft(A[i:i + nfft] * w); b = np.fft.fft(B[i:i + nfft] * w)
            Sab += a * np.conj(b); Saa += abs(a) ** 2; Sbb += abs(b) ** 2; k += 1; i += nfft // 2
        else:
            i += nfft // 8
    if k < 4: return None
    f = np.fft.fftfreq(nfft, 1.0 / fs); coh = abs(Sab) ** 2 / (Saa * Sbb + 1e-30)
    pw = Saa / (Saa.max() + 1e-30); sel = (coh > 0.9) & (pw > 1e-3)
    if sel.sum() < 8: return None
    o = np.argsort(f[sel]); fsl = f[sel][o]; ph = np.unwrap(np.angle(Sab[sel][o])); wt = coh[sel][o] * pw[sel][o]
    W = np.diag(wt); X = np.vstack([np.ones_like(fsl), fsl]).T
    beta, *_ = np.linalg.lstsq(np.sqrt(W) @ X, np.sqrt(W) @ ph, rcond=None)
    res = ph - X @ beta; dof = max(1, len(fsl) - 2)
    cov = np.linalg.inv(X.T @ W @ X) * (res @ W @ res) / dof / (wt.sum() / len(wt))
    return (float(beta[1] / (2 * np.pi)), float(np.sqrt(max(cov[1, 1], 0)) / (2 * np.pi)), float(np.degrees(beta[0])),
            int(sel.sum()), k)


def verdict(r, fs):
    if r is None:
        return "B vs A delay: UNDETERMINED (no common modulated signal on both chains; CW or silence)"
    tau, se = r[0], r[1]
    ns, sens = tau * 1e9, se * 1e9
    return cap("[RF] B vs A delay %+.1f +- %.1f ns = %+.2f +- %.2f ticks; 95%% in %+.0f..%+.0f ns; phase %+.1f deg; %d blk" %
               (ns, sens, ns / 5.0, sens / 5.0, ns - 2 * sens, ns + 2 * sens, r[2], r[4]))


class blk(gr.sync_block):
    """B vs A timing check: delay of chain B against chain A from the frame-aligned pair stream"""

    def __init__(self, fs=25000.0, secs=4.0, every=1.0, xch=0):
        gr.sync_block.__init__(self, name="B vs A timing check", in_sig=[np.complex64, np.complex64], out_sig=None)
        self._fs, self.secs, self.every, self._xch = float(fs), float(secs), float(every), int(xch)
        self._n = self._size()
        self._a = np.zeros(self._n, np.complex64); self._b = np.zeros(self._n, np.complex64)
        self._fill, self._w, self._t_last, self._t_in = 0, 0, 0.0, 0.0
        self._lock = threading.Lock(); self._text = "B vs A delay: waiting for the A-B pair stream (DF / COH; MON has no pairs)"

    NMAX = 1 << 18                             # ring cap: at 8.33 MS/s channels 31 ms is plenty for the slope fit

    def _size(self):
        return min(self.NMAX, max(4096, int(self._fs * self.secs)))

    @property
    def xch(self):
        return self._xch

    @xch.setter
    def xch(self, v):                          # another channel: its phase and spectrum differ -> start over
        with self._lock:
            if int(v) != self._xch: self._fill = 0; self._w = 0
            self._xch = int(v)

    @property
    def fs(self):
        return self._fs

    @fs.setter
    def fs(self, fs):                          # GRC sets it when the bandwidth changes: the buffer holds the old rate
        with self._lock:
            self._fs = float(fs); self._n = self._size()
            self._a = np.zeros(self._n, np.complex64); self._b = np.zeros(self._n, np.complex64); self._fill = 0; self._w = 0

    def summary(self):
        with self._lock:
            t, tin = self._text, self._t_in
        if tin and time.time() - tin > 3.0:
            return cap("B vs A delay: no pairs for %.0f s (MON, stopped, or chain silent)" % (time.time() - tin))
        return t

    def work(self, input_items, output_items):
        a, b = input_items[0], input_items[1]
        n = min(len(a), len(b))
        with self._lock:
            now = time.time()
            if self._t_in and now - self._t_in > GAP_S:   # a gap in the pair stream (a restart): never fit across it
                self._fill = 0; self._w = 0
            k = min(n, self._n); w = self._w; N = self._n
            first = min(k, N - w)                        # ring buffer: no per-call copy of the whole history
            self._a[w:w + first] = a[n - k:n - k + first]; self._b[w:w + first] = b[n - k:n - k + first]
            if k > first:
                self._a[:k - first] = a[n - k + first:n]; self._b[:k - first] = b[n - k + first:n]
            self._w = (w + k) % N
            self._fill = min(N, self._fill + k); self._t_in = now
            due = now - self._t_last >= self.every and self._fill >= N // 2
        if due:
            with self._lock:
                idx = (np.arange(self._fill) + self._w - self._fill) % self._n   # oldest -> newest
                A, B, fs = self._a[idx].copy(), self._b[idx].copy(), self._fs
            r = cross_delay(A.astype(complex), B.astype(complex), fs)
            with self._lock:
                self._text = verdict(r, fs); self._t_last = time.time()
        return n


def selftest():
    """known fractional delays -> recovered; CW and silence -> UNDETERMINED (run: /usr/bin/python3 v5_tdelay_epy.py)"""
    rng = np.random.default_rng(1); fs = 25000.0; n = 100000; ok = True
    s = (rng.standard_normal(n) + 1j * rng.standard_normal(n))
    s = np.convolve(s, np.ones(4) / 4, "same")               # band-limited "speech-like" signal
    for tau in (0.0, 20e-9, -40e-9, 5e-6):
        f = np.fft.fftfreq(n, 1.0 / fs)
        B = np.fft.ifft(np.fft.fft(s) * np.exp(-1j * 2 * np.pi * f * tau)) * np.exp(1j * 0.7)
        B = B + 0.01 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
        r = cross_delay(s, B, fs)
        good = r is not None and abs(r[0] - tau) < max(4 * r[1], 2e-9)
        print("  %s  delay %+.1f ns -> %s" % ("PASS" if good else "FAIL", tau * 1e9, verdict(r, fs))); ok &= good
    cw = np.exp(1j * 2 * np.pi * 1000 * np.arange(n) / fs)
    r = cross_delay(cw, cw * np.exp(1j * 0.3), fs)
    print("  %s  CW carrier -> %s" % ("PASS" if r is None else "FAIL", verdict(r, fs))); ok &= r is None
    r = cross_delay(np.zeros(n, complex), np.zeros(n, complex), fs)
    print("  %s  silence -> %s" % ("PASS" if r is None else "FAIL", verdict(r, fs))); ok &= r is None
    r = cross_delay(s, rng.standard_normal(n) + 1j * rng.standard_normal(n), fs)
    print("  %s  unrelated signals -> %s" % ("PASS" if r is None else "FAIL", verdict(r, fs))); ok &= r is None
    print("v5_tdelay selftest:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if selftest() else 1)
