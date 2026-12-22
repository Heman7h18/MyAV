"""Radar pulse waveforms and interleaved emitter scenarios at the lane rate (complex baseband, 80 MS/s by default).

Phase formulas (t = time inside the pulse, 0 <= t < PW, f0 = centre offset from the lane LO, B = swept / occupied BW):
  CW pulse      phi(t) = 2 pi f0 t
  LFM chirp     f(t) = f0 - B/2 + (B/PW) t            phi(t) = 2 pi (f0 - B/2) t + pi (B/PW) t^2
  NLFM (tan)    f(t) = f0 + (B/2) tan(b (2t/PW - 1)) / tan(b)        (b = 1.2: slow in the middle, fast at the ends)
                phi(t) = 2 pi integral f  (done numerically, cumulative sum / fs)
  Barker-13     chips c = [+ + + + + - - + + - + - +], chip length PW/13, phi(t) = 2 pi f0 t + pi (c_k < 0)
  P4 polyphase  N chips, phi_k = pi k^2 / N - pi k  (k = 0..N-1), plus the carrier 2 pi f0 t
Edges: raised-cosine rise / fall of `edge` seconds (a real transmitter is not a brick wall; it also keeps the
spectrum inside the lane so the channelizer sees a realistic pulse).
PRI patterns: 'const' (one PRI), 'stagger' (a repeating list), 'jitter' (PRI * (1 + u), u uniform in +-jit).
Amplitudes are complex-baseband full scale 1.0 = int16 32767.
"""
import numpy as np

BARKER13 = np.array([1, 1, 1, 1, 1, -1, -1, 1, 1, -1, 1, -1, 1], float)


def _edges(n, n_edge):
    w = np.ones(n)
    if n_edge > 0 and 2 * n_edge < n:
        r = 0.5 - 0.5 * np.cos(np.pi * (np.arange(n_edge) + 0.5) / n_edge)
        w[:n_edge] = r
        w[-n_edge:] = r[::-1]
    return w


def pulse(kind, fs, pw, f0=0.0, bw=0.0, edge=20e-9, nchips=16, phase0=0.0):
    """One pulse, unit amplitude. Returns complex64 array of round(pw * fs) samples."""
    n = max(1, int(round(pw * fs)))
    t = np.arange(n) / fs
    if kind == 'cw':
        ph = 2 * np.pi * f0 * t
    elif kind == 'lfm':
        k = bw / pw
        ph = 2 * np.pi * (f0 - bw / 2) * t + np.pi * k * t * t
    elif kind == 'nlfm':
        b = 1.2
        f = f0 + (bw / 2) * np.tan(b * (2 * t / pw - 1)) / np.tan(b)
        ph = 2 * np.pi * np.cumsum(f) / fs
    elif kind == 'barker13':
        chip = np.minimum((t / (pw / 13)).astype(int), 12)
        ph = 2 * np.pi * f0 * t + np.pi * (BARKER13[chip] < 0)
    elif kind == 'p4':
        chip = np.minimum((t / (pw / nchips)).astype(int), nchips - 1)
        ph = 2 * np.pi * f0 * t + np.pi * chip ** 2 / nchips - np.pi * chip
    else:
        raise ValueError(kind)
    x = np.exp(1j * (ph + phase0)) * _edges(n, int(round(edge * fs)))
    return x.astype(np.complex64)


def toa_list(pri, start, t_end, pattern='const', stagger=None, jitter=0.0, p_miss=0.0, rng=None):
    rng = rng or np.random.default_rng(0)
    toas, t, k = [], start, 0
    while t < t_end:
        if rng.random() >= p_miss:
            toas.append(t)
        if pattern == 'const':
            step = pri
        elif pattern == 'stagger':
            step = stagger[k % len(stagger)]
        elif pattern == 'jitter':
            step = pri * (1 + rng.uniform(-jitter, jitter))
        else:
            raise ValueError(pattern)
        t += step
        k += 1
    return toas


def noise(n, noise_dbfs, rng):
    """Complex white Gaussian noise of total power noise_dbfs (dB relative to full scale 1.0) over the whole band."""
    p = 10 ** (noise_dbfs / 10)
    s = np.sqrt(p / 2)
    return (rng.normal(0, s, n) + 1j * rng.normal(0, s, n)).astype(np.complex64)


def scenario(emitters, duration, fs=80e6, noise_dbfs=-40.0, seed=1):
    """emitters: list of dicts {name, kind, f0, bw, pw, pri, pattern, stagger, jitter, p_miss, snr_db, start}.
    snr_db = pulse power / noise power in the WHOLE lane band (fs). Returns (x, truth) where truth is a list of
    dicts {emitter, kind, toa, end, pw, f0, bw}."""
    rng = np.random.default_rng(seed)
    n = int(round(duration * fs))
    x = noise(n, noise_dbfs, rng)
    p_noise = 10 ** (noise_dbfs / 10)
    truth = []
    for e in emitters:
        amp = np.sqrt(p_noise * 10 ** (e['snr_db'] / 10))
        p = pulse(e['kind'], fs, e['pw'], e.get('f0', 0.0), e.get('bw', 0.0))
        for toa in toa_list(e['pri'], e.get('start', 0.0), duration - e['pw'] - 1e-6, e.get('pattern', 'const'),
                            e.get('stagger'), e.get('jitter', 0.0), e.get('p_miss', 0.0), rng):
            i0 = int(round(toa * fs))
            seg = p * amp * np.exp(1j * rng.uniform(0, 2 * np.pi))
            x[i0:i0 + len(seg)] += seg[:max(0, n - i0)]
            truth.append(dict(emitter=e['name'], kind=e['kind'], toa=i0 / fs, end=(i0 + len(p) - 1) / fs,
                              pw=len(p) / fs, f0=e.get('f0', 0.0), bw=e.get('bw', 0.0)))
    truth.sort(key=lambda d: d['toa'])
    return x, truth
