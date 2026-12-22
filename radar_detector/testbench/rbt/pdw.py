"""Brain side (radar detector module): stitch per-channel PDWs into pulses, measure waveform features from the gated
IQ, classify, deinterleave emitters and extract the PRI.

Channel neighbours in FREQUENCY (v6 plan: ch2 = -40/+40, ch3 = -20, ch0 = 0, ch1 = +20 MHz):
  3-0, 0-1, 1-2, 2-3   (ch2 is the band edge: it touches ch1 at +30 MHz and ch3 at -30 MHz)
  NOTE: |ch_a - ch_b| == 1 is NOT the neighbour rule for this channelizer (it misses 3-0, the pair around 0 MHz).

Two ways one emitter lights two channels, told apart by the measured frequency track:
  - narrowband pulse near a crossover (|f - centre| ~ 8..12 MHz): both channels open at the SAME time, same
    frequency in both -> ONE narrowband pulse (keep it NB, report the frequency, not 'wideband');
  - chirp sweeping across channels: channels open one AFTER another, the frequency track is a line through them.

Features from the gated IQ x[n] of the member channels (fs_ch = 40 MS/s):
  instantaneous frequency   f[n] = centre_k + fs_ch / (2 pi) * arg( x[n] conj(x[n-1]) )
  frequency track            at each sample the channel with the largest |x| supplies f[n]
  occupied BW                f(95 %) - f(5 %) of the track
  chirp slope / linearity    least-squares line f = f0 + k t, R^2 of the fit
  phase jumps                samples where |arg(x[n] conj(x[n-1])) - median| > pi/2  (Barker / phase codes)
PRI: within one bucket (class, frequency +-2 MHz, PW +-15 %): histogram of TOA differences of order 1..4
(the classic cumulative difference histogram: a missed pulse puts its difference at 2 PRI, a stagger at the frame
sum); the PRI is the smallest difference whose bin holds a large share of the pulses.
"""
import numpy as np

NEIGH = {(3, 0), (0, 3), (0, 1), (1, 0), (1, 2), (2, 1), (2, 3), (3, 2)}


def stitch(pdws, gap=20):
    """Group PDWs (in channel samples) that overlap in time (or are <= gap apart) AND are frequency neighbours,
    transitively. Returns a list of groups (lists of PDWs)."""
    pd = sorted(pdws, key=lambda d: d.toa)
    groups = []
    open_g = []
    for d in pd:
        merged = None
        for g in open_g:
            if any(d.toa <= m.end + gap and (d.ch, m.ch) in NEIGH or (d.ch == m.ch and d.toa <= m.end + gap) for m in g):
                if merged is None:
                    g.append(d)
                    merged = g
                else:                                  # d joins two groups -> merge them
                    merged.extend(g)
                    g.clear()
        open_g = [g for g in open_g if g]
        if merged is None:
            g = [d]
            open_g.append(g)
            groups.append(g)
        open_g = [g for g in open_g if max(m.end for m in g) + gap >= d.toa]
    return [g for g in groups if g]


PRE = 16        # pre-trigger samples the FPGA ships before each TOA with the gated IQ (400 ns at 40 MS/s)
SM = 8          # smoothing window of the frequency estimator (samples)


def _movsum(z, w):
    c = np.cumsum(np.concatenate(([0], z)))
    return c[w:] - c[:-w]


def features(group, Y, centres, fs_ch):
    """Features of one stitched pulse from the gated IQ of its channels (+ PRE samples before the TOA)."""
    t0 = min(d.toa for d in group)
    t1 = max(d.end for d in group)
    chans = sorted({d.ch for d in group})
    seg = Y[t0:t1 + 1, :][:, chans].astype(complex)
    mag2 = np.abs(seg) ** 2
    out = dict(toa=t0, end=t1, pw=t1 - t0 + 1, chans=chans, mask=sum(1 << c for c in chans),
               peak=max(d.peak for d in group), floor=min(d.floor for d in group))
    # TOA refined at 50 % of the peak power (sub-sample, linear interpolation; radarbench coffeecan.py:505 idea):
    # independent of the SNR, unlike the threshold crossing.
    pre = Y[max(0, t0 - PRE):t0 + 2 * PRE, :][:, chans]
    e = np.max(np.abs(pre) ** 2, axis=1)
    half = 0.5 * np.median(np.max(mag2, axis=1)[: max(1, min(len(mag2), 64))])
    i = int(np.argmax(e >= half)) if np.any(e >= half) else PRE
    frac = 0.0 if i == 0 else (half - e[i - 1]) / max(e[i] - e[i - 1], 1e-30)
    out['toa50'] = max(0, t0 - PRE) + i - 1 + frac
    # END refined the same way on the trailing edge: last sample >= 50 % of the peak, searched over the whole pulse
    # (+ PRE after the FPGA END, which a late noise sample over T_lo may have stretched)
    post = Y[t0:t1 + PRE + 1, :][:, chans]
    e2 = np.max(np.abs(post) ** 2, axis=1)
    ok = np.nonzero(e2 >= half)[0]
    if len(ok):
        k_ = int(ok[-1])
        frac2 = 0.0 if k_ + 1 >= len(e2) else (e2[k_] - half) / max(e2[k_] - e2[k_ + 1], 1e-30)
        out['end50'] = t0 + k_ + frac2
    else:
        out['end50'] = float(t1)
    out['pw50'] = out['end50'] - out['toa50']
    # smoothed instantaneous frequency (Kay / pulse-pair): f = centre + fs/(2 pi) arg( sum_w x[n] conj(x[n-1]) )
    r = seg[1:] * np.conj(seg[:-1])                       # (n-1) x channels
    if len(r) < SM + 4:
        out.update(f_mhz=float(centres[chans[int(np.argmax(mag2.sum(0)))]] / 1e6), bw_mhz=0.0, slope=0.0, r2=0.0,
                   jumps=0, order=0.0)
        return out
    rs = np.stack([_movsum(r[:, j], SM) for j in range(len(chans))], axis=1)
    ms = np.stack([_movsum(mag2[1:, j], SM) for j in range(len(chans))], axis=1)
    best = np.argmax(ms, axis=1)
    f = np.array([centres[chans[b]] for b in best]) + fs_ch / (2 * np.pi) * np.angle(rs[np.arange(len(best)), best])
    tt = (np.arange(len(f)) + SM / 2) / fs_ch
    w = slice(len(f) // 10, len(f) - len(f) // 10) if len(f) >= 40 else slice(0, len(f))
    ft, tw = f[w], tt[w]
    A = np.vstack([tw, np.ones_like(tw)]).T
    k, c = np.linalg.lstsq(A, ft, rcond=None)[0]
    res = ft - (k * tw + c)
    r2 = 1 - np.sum(res ** 2) / max(np.sum((ft - ft.mean()) ** 2), 1e-30)
    # phase jumps (phase codes): sample-to-sample phase step minus its running median (a chirp's steady phase
    # acceleration is removed, a Barker pi step is not); one jump = one run of |step - median| > pi/2
    j0 = int(np.argmax(mag2.sum(0)))
    d0 = np.angle(r[:, j0])
    from scipy.ndimage import median_filter
    dev = np.abs(np.angle(np.exp(1j * (d0 - median_filter(d0, 9, mode='nearest')))))
    big = dev > np.pi / 2
    jumps = int(np.count_nonzero(big[1:] & ~big[:-1]) + (1 if len(big) and big[0] else 0))
    toas = {d.ch: d.toa for d in group}
    order = 0.0
    if len(chans) > 1:                                    # sweep: channels open one after another in frequency order
        cs = sorted(chans, key=lambda c_: centres[c_])
        dt = [toas[cs[i + 1]] - toas[cs[i]] for i in range(len(cs) - 1)]
        order = float(np.mean([np.sign(x) * (abs(x) > 8) for x in dt]))
    out.update(f_mhz=float(np.median(f) / 1e6), bw_mhz=float((np.percentile(f, 97.5) - np.percentile(f, 2.5)) / 1e6),
               slope=float(k / 1e12), r2=float(r2), jumps=jumps, order=order)
    return out


def classify(ft):
    """Rule-based stand-in for the AI classifier (the same features the model will be trained on).
    order != 0 = channels opened one after another = a sweep."""
    swept = ft['bw_mhz'] > 4 and (ft['r2'] > 0.6 or abs(ft['order']) > 0.5)
    if ft['jumps'] >= 3 and not swept:
        return 'barker13' if 4 <= ft['jumps'] <= 8 else 'phase-coded'
    if not swept:
        return 'cw'
    return 'lfm' if ft['r2'] > 0.95 else 'nlfm'


def bucket_key(ft, cls):
    return cls, round(ft['f_mhz'] / 2.0), round(np.log(max(ft['pw'], 1)) / np.log(1.15))


def deinterleave(pulses, fs_ch, max_order=4, bin_s=100e-9):
    """pulses: dicts with 'toa50' (channel samples), 'cls', 'f_mhz', 'pw'. Buckets: (class, frequency / 2 MHz), then
    PW within +-15 %. In each bucket: difference histogram of orders 1..max_order; PRI = smallest difference whose
    2-bin window holds >= 30 % of the pulses. Pattern from the first-order differences d1:
      'const'   all d1 within 2 % of the PRI (or of an integer multiple: missed pulses)
      'stagger' d1 take a few distinct values that repeat (their sum = the frame period)
      'jitter'  d1 spread > 2 % around one PRI"""
    buckets = {}
    for p in pulses:
        buckets.setdefault((p['cls'], round(p['f_mhz'] / 2.0)), []).append(p)
    res = {}
    for key, ps in buckets.items():
        sub = []
        for p in sorted(ps, key=lambda q: q['pw']):
            if sub and abs(p['pw'] - np.median([q['pw'] for q in sub[-1]])) <= 0.15 * p['pw']:
                sub[-1].append(p)
            else:
                sub.append([p])
        for qs in sub:
            pwk = int(np.median([q['pw'] for q in qs]))
            t = np.sort(np.array([q.get('toa50', q['toa']) for q in qs], float)) / fs_ch
            if len(t) < 4:
                res[(key, pwk)] = dict(n=len(t), pri=None, pattern='too few')
                continue
            d1 = np.diff(t)
            diffs = np.concatenate([t[o:] - t[:-o] for o in range(1, min(max_order, len(t) - 1) + 1)])
            hist = np.bincount((diffs / bin_s).astype(int))
            hist2 = hist[:-1] + hist[1:]
            cand = np.nonzero(hist2 >= 0.3 * len(t))[0]
            pri = None
            if len(cand):
                b = cand[0]
                pri = float(np.median(diffs[(diffs >= b * bin_s) & (diffs < (b + 2) * bin_s)]))
            if pri is None:                               # jittered train: no sharp bin -> centre of the d1 cloud,
                p25 = np.percentile(d1, 25)                   # without the 2 x PRI gaps of missed pulses
                pri = float(np.median(d1[d1 < 1.5 * p25]))
            pattern, levels = 'unknown', []
            if pri:
                m = np.round(d1 / pri)
                ok = (m >= 1) & (np.abs(d1 - m * pri) <= 0.02 * pri)
                if np.mean(ok) > 0.9:
                    pattern = 'const'
                else:
                    lv = np.sort(d1)
                    groups = np.split(lv, np.nonzero(np.diff(lv) > 0.01 * pri)[0] + 1)
                    levels = [float(np.median(g)) for g in groups if len(g) >= 0.15 * len(d1)]
                    # a missed pulse adds a difference = sum of two consecutive stagger values: not a level
                    levels = [v for v in levels if not any(abs(v - a - b) < 0.01 * v for a in levels for b in levels
                                                           if a < v and b < v)]
                    import itertools                          # missed pulses: a gap = sum of up to 5 stagger values
                    sums = sorted({sum(c) for r_ in range(1, 6) for c in itertools.combinations_with_replacement(levels, r_)})
                    cover = np.mean([any(abs(x - v) < 0.01 * v for v in sums) for x in d1])
                    pattern = 'stagger' if 2 <= len(levels) <= 8 and cover >= 0.9 else 'jitter'
                    if pattern == 'stagger':
                        pri = min(levels)
            res[(key, pwk)] = dict(n=len(t), pri=pri, d1=d1, pattern=pattern, levels=levels,
                                   spread=float(np.std(d1[np.abs(d1 - pri) < 0.2 * pri]) / pri)
                                   if pri and np.any(np.abs(d1 - pri) < 0.2 * pri) else None)
    return res
