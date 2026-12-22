"""One processing window for the live bench: emitter schedule (continuous across windows) -> lane IQ -> channelizer ->
per-channel detector (with traces) -> stitch -> features -> class. Times are absolute (seconds since the start)."""
import math
from dataclasses import dataclass, field

import numpy as np

from . import channelizer as C, detector as D, pdw as PD, waveforms as W

FS = 80e6
FS_CH = FS / 2
SCALE = 32767
NOISE_DBFS = -40.0
_g = C.prototype() / C.prototype().sum()
NOISE_GAIN_DB = 10 * math.log10(np.sum(_g ** 2))      # channel noise / lane noise (-6.18 dB)
L_EFF = {1: 1.0, 2: 1.40, 4: 2.39, 8: 4.38}           # measured on the real channel output (run_bench.py E1)
NEIGH_PROPOSED = PD.NEIGH
NEIGH_NOTES = {(a, b) for a in range(4) for b in range(4) if abs(a - b) == 1}
CENTRES = C.centres(FS)


def tch(i):
    """input-relative time (s) of channel sample index i: (2 i - 1 - 64) / fs"""
    return (2 * np.asarray(i, float) - 1 - C.GROUP_DELAY) / FS


@dataclass
class Emitter:
    name: str
    on: bool = True
    kind: str = 'cw'
    f0: float = 0.0           # Hz
    bw: float = 0.0           # Hz
    pw: float = 1e-6          # s
    pri: float = 50e-6        # s
    pattern: str = 'const'
    stagger: list = field(default_factory=lambda: [180e-6, 230e-6])
    jitter: float = 0.05
    snr_ch_db: float = 16.0   # per-channel SNR (pulse power / noise power in one 20 MHz channel)
    p_miss: float = 0.0
    start: float = 20e-6
    # schedule state
    _next: float = field(default=None, repr=False)
    _k: int = field(default=0, repr=False)

    def key(self):
        return (self.kind, self.f0, self.bw, self.pw)


def _advance(e, rng):
    if e.pattern == 'stagger' and e.stagger:
        step = e.stagger[e._k % len(e.stagger)]
    elif e.pattern == 'jitter':
        step = e.pri * (1 + rng.uniform(-e.jitter, e.jitter))
    else:
        step = e.pri
    e._k += 1
    e._next += max(step, e.pw + 0.1e-6)


def gen_window(emitters, t0, win, pre, rng):
    """Lane IQ for [t0 - pre, t0 + win): noise everywhere, pulses only inside [t0, t0 + win) (a pulse that would run past
    the end is cut off at the window edge, as a real capture would). Returns (x, truth)."""
    n_pre = int(round(pre * FS))
    n = n_pre + int(round(win * FS))
    x = W.noise(n, NOISE_DBFS, rng)
    p_noise = 10 ** (NOISE_DBFS / 10)
    truth = []
    for e in emitters:
        if not e.on:
            continue
        if e._next is None or e._next < t0 - 1.0:
            e._next, e._k = t0 + e.start, 0
        amp = math.sqrt(p_noise * 10 ** ((e.snr_ch_db + NOISE_GAIN_DB) / 10))
        p = W.pulse(e.kind, FS, e.pw, e.f0, e.bw)
        while e._next < t0 + win:
            if e._next >= t0 and rng.random() >= e.p_miss:
                i0 = n_pre + int(round((e._next - t0) * FS))
                seg = (p * amp * np.exp(1j * rng.uniform(0, 2 * np.pi)))[:max(0, n - i0)]
                x[i0:i0 + len(seg)] += seg
                truth.append(dict(emitter=e.name, kind=e.kind, toa=e._next, end=e._next + (len(p) - 1) / FS,
                                  pw=len(p) / FS, f0=e.f0, bw=e.bw, cut=len(seg) < len(p)))
            _advance(e, rng)
    truth.sort(key=lambda d: d['toa'])
    return x, truth


def process(x, t0, pre, det: D.DetParams, gap=20, neigh=None):
    """Channelize + detect + stitch + features for one window. Returns a dict with everything the GUI shows."""
    neigh = NEIGH_PROPOSED if neigh is None else neigh
    Y, _ = C.channelize(x, FS, SCALE)
    base = t0 - pre                                     # absolute time of input sample 0
    pre_ch = int(round(pre * FS_CH))
    p = D.DetParams(**{**det.__dict__, 'warmup': max(det.warmup if det.warmup else 0, pre_ch)})
    traces, pdws = [], []
    for k in range(4):
        o, tr = D.detect(Y[:, k].real, Y[:, k].imag, k, p, trace=True)
        pdws += o
        traces.append(tr)
    pdws.sort(key=lambda d: (d.toa, d.ch))
    old = PD.NEIGH
    PD.NEIGH = neigh
    groups = PD.stitch(pdws, gap)
    PD.NEIGH = old
    pulses = []
    for g in groups:
        ft = PD.features(g, Y, CENTRES, FS_CH)
        ft['cls'] = PD.classify(ft)
        ft['t_toa'] = float(base + tch(ft['toa50']))
        ft['t_end'] = float(base + tch(ft.get('end50', ft['end'])))
        ft['pw_us'] = (ft['t_end'] - ft['t_toa']) * 1e6
        ft['group'] = g
        pulses.append(ft)
    tY = base + tch(np.arange(len(Y)))
    return dict(Y=Y, tY=tY, traces=traces, pdws=pdws, pulses=pulses, base=base, pre_ch=pre_ch)


def match(truth, pulses, tol=0.3e-6):
    """truth index -> pulse index (refined TOA within tol)."""
    tp = np.array([p['t_toa'] for p in pulses]) if pulses else np.zeros(0)
    m = {}
    for i, d in enumerate(truth):
        if len(tp):
            j = int(np.argmin(abs(tp - d['toa'])))
            if abs(tp[j] - d['toa']) < tol:
                m[i] = j
    return m


def design(false_per_s, close_prob, H, L):
    """a_hi, a_lo for target false pulse starts per second per channel and gate-close probability within H samples,
    with the measured effective dof of an L-sample sum."""
    from scipy import special
    le = L_EFF[L]
    p_hi = false_per_s / FS_CH
    p_lo = 1 - close_prob ** (1.0 / H)
    return special.gammainccinv(le, p_hi) / le, special.gammainccinv(le, p_lo) / le


def theory_numbers(det: D.DetParams):
    """Live numbers for the theory panel (independent-sample approximations with the measured L_eff)."""
    from scipy import special, stats
    le = L_EFF.get(det.L, det.L)
    a_hi, a_lo = det.a_hi8 / 8, det.a_lo8 / 8
    p_hi = float(special.gammaincc(le, a_hi * le))
    p_lo = float(special.gammaincc(le, a_lo * le))
    close = (1 - p_lo) ** det.H
    lo, hi = 1e-3, 1e5
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        if stats.ncx2.sf(2 * a_hi * le, 2 * le, 2 * le * mid) < 0.9:
            lo = mid
        else:
            hi = mid
    return dict(a_hi_db=10 * math.log10(a_hi), a_lo_db=10 * math.log10(a_lo), p_hi=p_hi, p_lo=p_lo,
                false_starts_per_s=FS_CH * p_hi, close_prob=close, snr_pd90_db=10 * math.log10(hi), L_eff=le,
                mean_close_us=((1 - close) / (p_lo * close) if p_lo > 0 else det.H) / FS_CH * 1e6)
