#!/usr/bin/env python3
"""Passive radar pulse detector test bench: 80 MS/s lane -> real v6 1:4 channelizer taps -> per-channel integer
detector (FPGA golden model) -> stitcher -> features / class -> PRI. Every closed-form claim is checked against a
Monte Carlo run; each check prints PASS / FAIL and lands in out/results.json, figures in out/*.png.

  python3 run_bench.py            (about 1-2 min)
Experiments:
  E1 noise statistics on the real channel output: Pfa vs threshold, theory vs measured, sample correlation, confirm
  E2 detection probability vs SNR, theory vs measured
  E3 the hangover / hysteresis trap: the notes' T_lo = 3 N on noise vs the proposed design
  E4 channel plan + crossover (real taps)
  E5 TOA / PW accuracy vs SNR and the fixed delay to calibrate out
  E6 full scenario: 4 interleaved emitters -> PDWs -> stitch -> class -> PRI, notes' rules vs proposed
  E7 data rate: continuous channelized stream vs gated pulses
"""
import json
import math
import os
import sys
import time

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from rbt import channelizer as C, detector as D, pdw as PD, theory as T, waveforms as W  # noqa: E402

OUT = os.path.join(HERE, 'out')
os.makedirs(OUT, exist_ok=True)
FS = 80e6
FS_CH = FS / 2
SCALE = 32767
_g = C.prototype() / C.prototype().sum()
NOISE_GAIN_DB = 10 * math.log10(np.sum(_g ** 2))      # channel noise / lane noise = -6.18 dB (not -6.02: real filter)
NOISE_DBFS = -40.0          # whole-lane noise; per channel ~ -46 dBFS (rms ~160 LSB): well above int16 quantisation
RES = dict(checks=[], numbers={})
plt.rcParams.update({'figure.dpi': 110, 'axes.grid': True, 'grid.alpha': 0.3, 'font.size': 9})


def check(ok, what):
    RES['checks'].append(dict(ok=bool(ok), what=what))
    print(('  PASS  ' if ok else '  FAIL  ') + what)


def num(key, val):
    RES['numbers'][key] = val


def within_mc(meas, p, n, k=5):
    """radarbench's Monte Carlo tolerance (tests/test_detection_theory.py:25): |mc - exact| <= 5 sqrt(p (1-p) / n)."""
    return abs(meas - p) <= k * math.sqrt(p * (1 - p) / n)


def noise_channels(seconds, seed):
    x = W.noise(int(seconds * FS), NOISE_DBFS, np.random.default_rng(seed))
    Y, _ = C.channelize(x, FS, SCALE)
    return Y[400:]


def moving_sum(P, L):
    return np.convolve(P, np.ones(L))[L - 1:len(P)]


# ---------------------------------------------------------------------------------------------------------------- E1
def e1():
    print('E1 noise statistics on the channel output')
    Y = noise_channels(0.05, 11)                       # 50 ms -> 2 M samples per channel
    P = (np.abs(Y) ** 2).ravel(order='F').astype(float)
    Pc = np.abs(Y[:, 0]) ** 2
    N = P.mean()
    rho = [float(np.corrcoef(Pc[:-l], Pc[l:])[0, 1]) for l in (1, 2, 3, 4)]
    num('E1_power_corr_lag1_4', rho)
    a = np.linspace(1, 12, 23)
    meas = [T.empirical_tail(P, x * N) for x in a]
    for x in (3.0, 4.61, 6.0, 6.91, 9.21):
        m, p = T.empirical_tail(P, x * N), T.pfa_single(x)
        check(within_mc(m, p, P.size), 'E1 single-sample Pfa at a = %.2f: measured %.3e, exp(-a) = %.3e (n = %d)' % (x, m, p, P.size))
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].semilogy(a, [T.pfa_single(x) for x in a], 'k-', label='theory exp(-a)  (L = 1)')
    ax[0].semilogy(a, meas, 'ko', ms=4, label='measured, L = 1')
    leff = {}
    for L, c in ((2, 'C0'), (4, 'C1'), (8, 'C2')):
        S = np.concatenate([moving_sum(np.abs(Y[:, k]) ** 2, L) for k in range(4)])
        Sm = S.mean()
        le = Sm ** 2 / S.var()                         # effective number of independent powers in the sum
        leff[L] = float(le)
        ax[0].semilogy(a / 1, [T.pfa_smoothed(x, L) for x in a], c + '--', lw=1, label='Gamma(L=%d) if independent' % L)
        ax[0].semilogy(a, [float(__import__('scipy').special.gammaincc(le, x * le)) for x in a], c + '-', lw=1.5,
                       label='Gamma(L_eff=%.2f)' % le)
        ax[0].semilogy(a, [T.empirical_tail(S, x * Sm) for x in a], c + 'o', ms=3)
        for x in (2.0, 2.5, 3.0):
            m = T.empirical_tail(S, x * Sm)
            p = float(__import__('scipy').special.gammaincc(le, x * le))
            if p * S.size > 200:
                check(abs(m / p - 1) < 0.25, 'E1 L = %d moving sum: measured tail %.3e vs Gamma(L_eff = %.2f) %.3e at a = %.1f'
                      % (L, m, le, p, x))
    num('E1_L_eff', leff)
    ax[0].set_ylim(1e-7, 1)
    ax[0].set_xlabel('threshold a  (multiple of the mean noise power of S)')
    ax[0].set_ylabel('Pr{ S > a * mean }  per sample')
    ax[0].set_title('Noise only: how often noise crosses the threshold')
    ax[0].legend(fontsize=7)
    # confirm: C consecutive samples above a*N
    Cs = [1, 2, 3, 4]
    above = Pc > 4.61 * N
    for Cc in Cs:
        run = np.convolve(above.astype(int), np.ones(Cc, int))[Cc - 1:len(above)] == Cc
        starts = np.count_nonzero(run[1:] & ~run[:-1])
        num('E1_confirm_C%d_rate' % Cc, starts / len(above))
    ind = [T.pfa_confirm(T.pfa_single(4.61), c) for c in Cs]
    mc = [RES['numbers']['E1_confirm_C%d_rate' % c] for c in Cs]
    ax[1].semilogy(Cs, ind, 'k--o', label='notes: Pfa^C (independent samples)')
    ax[1].semilogy(Cs, mc, 'r-o', label='measured on the channel output')
    ax[1].set_xticks(Cs)
    ax[1].set_xlabel('confirm length C (samples, 25 ns each)')
    ax[1].set_ylabel('false starts per sample')
    ax[1].set_title('C-sample confirm at a = 4.61 (Pfa 1e-2 per sample)')
    ax[1].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e1_noise_pfa.png'))
    plt.close(fig)
    num('E1_confirm_ratio_C3', mc[2] / ind[2])
    check(mc[2] > 2 * ind[2], 'E1 3-sample confirm on 2x-oversampled channels is WORSE than Pfa^3: %.2e measured vs %.2e '
          '(x %.0f): adjacent samples are correlated (power corr lag 1 = %.2f)' % (mc[2], ind[2], mc[2] / ind[2], rho[0]))
    return leff


# ---------------------------------------------------------------------------------------------------------------- E2
def e2(leff):
    print('E2 detection probability vs SNR')
    rng = np.random.default_rng(21)
    snr_db = np.arange(-2, 17, 1.0)
    n = 40000
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for L, a, c in ((1, 9.21, 'k'), (4, None, 'C1')):
        if a is None:
            a = T.alpha_for_pfa(1e-4, 1)  # placeholder, replaced below
            a = float(__import__('scipy').special.gammainccinv(leff[4], 1e-4) / leff[4])
        meas = []
        for s in snr_db:
            # channel-centre CW of per-channel SNR s through the real channelizer
            amp = math.sqrt(10 ** ((NOISE_DBFS + NOISE_GAIN_DB + s) / 10))
            x = W.noise(2 * n + 800, NOISE_DBFS, rng) + amp * np.exp(2j * np.pi * rng.uniform())
            Y, _ = C.channelize(x, FS, SCALE)
            Y = Y[400:400 + n, 0]
            Yn = noise_channels(n * 2 / FS + 2e-5, int(s * 10) + 105)[:n, 0]
            Nn = np.mean(np.abs(Yn) ** 2)
            S = moving_sum(np.abs(Y) ** 2, L)
            meas.append(np.mean(S > a * L * Nn))
        th = [T.pd(10 ** (s / 10), a, L) for s in snr_db]
        lab = 'L = %d, a = %.2f (Pfa 1e-4 per sample)' % (L, a)
        ax.plot(snr_db, th, c + '-', label='theory ' + lab)
        ax.plot(snr_db, meas, c + 'o', ms=4, label='measured ' + lab)
        if L == 1:
            ok = all(within_mc(m, p, n, 6) or abs(m - p) < 0.02 for m, p in zip(meas, th))
            check(ok, 'E2 L = 1 per-sample Pd matches Marcum Q1 at every SNR (-2..16 dB)')
            num('E2_snr_pd90_L1_db', 10 * math.log10(T.snr_for_pd(0.9, a, 1)))
        else:
            num('E2_meas_pd_L4', list(map(float, meas)))
    ax.set_xlabel('per-channel SNR (dB) = pulse power / noise power in ONE 20 MHz channel')
    ax.set_ylabel('Pr{ sample above T }')
    ax.set_title('Detection probability per sample, steady pulse (Swerling 0)')
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e2_pd.png'))
    plt.close(fig)


# ---------------------------------------------------------------------------------------------------------------- E3
NOTES = D.DetParams(L=1, K=10, F=10, a_hi8=48, a_lo8=24, C=3, H=80, min_pw=2, name='notes (L1, 6x/3x, C3, H80)')


def design(leff, false_starts_per_s=1e-3, H=40, close_prob=0.99, L=4):
    """Pick a_hi / a_lo for an L-sample moving sum from the MEASURED effective dof (E1):
       a_hi : Pr{S > a_hi mean} = false_starts_per_s / fs_ch    (one confirm sample: the moving sum already smooths)
       a_lo : (1 - p_lo)^H >= close_prob  ->  p_lo = 1 - close_prob^(1/H)   (the gate closes after a pulse)"""
    from scipy import special
    le = leff[L]
    p_hi = false_starts_per_s / FS_CH
    a_hi = special.gammainccinv(le, p_hi) / le
    p_lo = 1 - close_prob ** (1.0 / H)
    a_lo = special.gammainccinv(le, p_lo) / le
    return a_hi, a_lo, p_hi, p_lo


def e3(leff):
    print('E3 hangover / hysteresis')
    p_lo_notes = T.pfa_single(3.0)
    num('E3_notes_p_lo', p_lo_notes)
    num('E3_notes_close_prob_H80', T.hangover_close_prob(p_lo_notes, 80))
    num('E3_notes_mean_close_samples', T.mean_samples_to_close(p_lo_notes, 80))
    a_hi, a_lo, p_hi, p_lo = design(leff)
    a_hi8, a_lo8 = int(math.ceil(a_hi * 8)), int(math.ceil(a_lo * 8))
    prop = D.DetParams(L=4, K=10, F=10, a_hi8=a_hi8, a_lo8=a_lo8, C=2, H=40, min_pw=4,
                       name='proposed (L4, %.3gx/%.3gx, C2, H40)' % (a_hi8 / 8, a_lo8 / 8))
    num('E3_design', dict(a_hi=a_hi, a_lo=a_lo, p_hi=p_hi, p_lo=p_lo, a_hi8=a_hi8, a_lo8=a_lo8))
    # pulse train: CW at ch0 centre, PW 2 us, PRI 50 us, per-channel SNR 15 dB, 4 ms
    em = [dict(name='A', kind='cw', f0=1e6, pw=2e-6, pri=50e-6, snr_db=15 + NOISE_GAIN_DB, start=130e-6)]
    x, truth = W.scenario(em, 4e-3, FS, NOISE_DBFS, seed=31)
    Y, t = C.channelize(x, FS, SCALE)
    res = {}
    fig, ax = plt.subplots(2, 1, figsize=(11, 5.5))
    for k, p in enumerate((NOTES, prop)):
        pd, tr = D.detect(Y[:, 0].real, Y[:, 0].imag, 0, p, trace=True)
        pws = np.array([d.pw for d in pd]) / FS_CH * 1e6
        res[p.name] = pws
        num('E3_%s_n' % ('notes' if k == 0 else 'prop'), len(pd))
        num('E3_%s_pw_us_median' % ('notes' if k == 0 else 'prop'), float(np.median(pws)) if len(pws) else None)
        num('E3_%s_pw_us_max' % ('notes' if k == 0 else 'prop'), float(np.max(pws)) if len(pws) else None)
        i0 = int((truth[3]['toa'] + 64 / FS) * FS_CH) - 40
        sl = slice(i0, i0 + 400)
        tt = (np.arange(sl.start, sl.stop) - i0) / FS_CH * 1e6
        S = tr['S'][sl] / p.L
        Nn = tr['N'][sl]
        ax[k].semilogy(tt, np.maximum(S, 1), 'C0', lw=0.7, label='S / L (power)')
        ax[k].semilogy(tt, Nn * p.a_hi8 / 8, 'r--', lw=1, label='T_hi = %.3g N' % (p.a_hi8 / 8))
        ax[k].semilogy(tt, Nn * p.a_lo8 / 8, 'm:', lw=1.2, label='T_lo = %.3g N' % (p.a_lo8 / 8))
        ax[k].fill_between(tt, 1, 1e6, where=tr['gate'][sl] > 0, color='g', alpha=0.15, label='gate (in_pulse)')
        ax[k].axvspan(1.0, 3.0, color='k', alpha=0.06)
        ax[k].set_ylim(1e3, 3e6)
        ax[k].set_title('%s: reported PW median %.2f us, max %.2f us (true 2.00 us, grey)' %
                        (p.name, np.median(pws), np.max(pws)), fontsize=9)
        ax[k].legend(fontsize=7, loc='upper right', ncol=4)
    ax[1].set_xlabel('time (us) around one pulse')
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e3_hangover.png'))
    plt.close(fig)
    nn, pp = res[NOTES.name], res[prop.name]
    check(len(nn) and np.median(nn) > 2.5, 'E3 notes T_lo = 3 N: after the pulse noise keeps reloading the 80-sample hangover '
          '-> PW over-read (median %.2f us for a 2.00 us pulse); theory: gate closes within H with prob (1-e^-3)^80 = %.3f'
          % (np.median(nn) if len(nn) else 0, T.hangover_close_prob(p_lo_notes, 80)))
    check(len(pp) == len(truth) and abs(np.median(pp) - 2.0) < 0.15,
          'E3 proposed: %d of %d pulses, PW median %.2f us (true 2.00)' % (len(pp), len(truth), np.median(pp) if len(pp) else 0))
    # false starts of the proposed design on 50 ms of noise
    Yn = noise_channels(0.05, 77)
    fa = sum(len(D.detect(Yn[:, k].real, Yn[:, k].imag, k, prop)[0]) for k in range(4))
    num('E3_prop_false_pdw_in_200ms_channel_time', fa)
    check(fa <= 2, 'E3 proposed: false PDWs on 4 x 50 ms of noise = %d (design 1e-3 /s per channel)' % fa)
    return prop


# ---------------------------------------------------------------------------------------------------------------- E4
def e4():
    print('E4 channel plan')
    f, R = C.response(FS)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    cen = C.centres(FS)
    for k in range(4):
        ax.plot(f / 1e6, R[k], label='ch%d (centre %+d MHz)' % (k, cen[k] / 1e6))
    ax.set_ylim(-160, 5)
    ax.set_xlim(-40, 40)
    ax.set_xticks(range(-40, 41, 10))
    ax.axhline(-6, color='k', lw=0.6, ls=':')
    ax.set_xlabel('input frequency (MHz, relative to the lane LO), lane BW 80 MHz')
    ax.set_ylabel('gain (dB)')
    ax.set_title('Real v6 1:4 channelizer (taps of v6_tap_rom_m4): flat to +-8 MHz, -6 dB crossover at +-10 / +-30 MHz')
    ax.legend(fontsize=7, ncol=4)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e4_channels.png'))
    plt.close(fig)
    i = np.argmin(abs(f - 10e6))
    check(abs(R[0][i] + 6.02) < 0.1 and abs(R[1][i] + 6.02) < 0.1, 'E4 crossover +10 MHz: ch0 %.2f dB, ch1 %.2f dB'
          % (R[0][i], R[1][i]))
    num('E4_centres_mhz', list(map(float, cen / 1e6)))


# ---------------------------------------------------------------------------------------------------------------- E5
def tch(i):
    """input time (s) of channel sample index i (may be fractional): (2 i - 1 - 64) / fs"""
    return (2 * np.asarray(i, float) - 1 - C.GROUP_DELAY) / FS


def e5(prop):
    print('E5 TOA / PW accuracy')
    rows = []
    cen = C.centres(FS)
    for s in (9, 10, 11, 12, 15, 20, 30):
        em = [dict(name='A', kind='cw', f0=2e6, pw=1e-6, pri=20e-6, snr_db=s + NOISE_GAIN_DB, start=130e-6)]
        x, truth = W.scenario(em, 6e-3, FS, NOISE_DBFS, seed=50 + s)
        Y, t = C.channelize(x, FS, SCALE)
        pd, _ = D.detect(Y[:, 0].real, Y[:, 0].imag, 0, prop)
        tt = np.array([d['toa'] for d in truth])
        e_raw, e_50, e_end, e_e50, e_pw, hit = [], [], [], [], [], 0
        for d in pd:
            ta = tch(d.toa)
            j = np.argmin(abs(tt - ta))
            if abs(tt[j] - ta) < 0.5e-6:
                hit += 1
                ft = PD.features([d], Y, cen, FS_CH)
                t50, te50 = tch(ft['toa50']), tch(ft['end50'])
                e_raw.append((ta - tt[j]) * 1e9)
                e_50.append((t50 - tt[j]) * 1e9)
                e_end.append((tch(d.end) - truth[j]['end']) * 1e9)
                e_e50.append((te50 - truth[j]['end']) * 1e9)
                e_pw.append(((te50 - t50) - (truth[j]['end'] - tt[j])) * 1e9)
        st = lambda v: (float(np.mean(v)), float(np.std(v))) if v else (None, None)
        rows.append(dict(snr=s, pd=hit / len(truth), n=len(truth), false=len(pd) - hit, raw=st(e_raw), t50=st(e_50),
                         end=st(e_end), end50=st(e_e50), pw=st(e_pw)))
    num('E5_rows', rows)
    fig, ax = plt.subplots(1, 2, figsize=(11, 3.8))
    s = [r['snr'] for r in rows]
    for key, lab, mk in (('raw', 'TOA = first sample over T_hi (FPGA)', 'o-'), ('t50', 'TOA at 50 % of peak (refined)', 's-'),
                         ('end', 'END = last sample over T_lo (FPGA)', '^-'), ('end50', 'END at 50 % (refined)', 'v-'),
                         ('pw', 'PW = END50 - TOA50', 'd-')):
        ax[0].errorbar(s, [r[key][0] for r in rows], [r[key][1] for r in rows], fmt=mk, capsize=3, label=lab)
    ax[0].axhline(0, color='k', lw=0.6)
    ax[0].set_xlabel('per-channel SNR (dB)')
    ax[0].set_ylabel('error vs truth (ns), mean +- 1 std')
    ax[0].set_title('Timing error after removing the 64-sample (800 ns) filter delay', fontsize=9)
    ax[0].legend(fontsize=7)
    ax[1].plot(s, [r['pd'] for r in rows], 'o-')
    ax[1].set_ylim(0, 1.05)
    ax[1].set_xlabel('per-channel SNR (dB)')
    ax[1].set_ylabel('fraction of pulses reported')
    ax[1].set_title('Pulse detection probability, 1 us CW pulse, proposed detector', fontsize=9)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e5_toa_pw.png'))
    plt.close(fig)
    r15 = [r for r in rows if r['snr'] == 15][0]
    num('E5_calibration_ns', dict(toa50=r15['t50'][0], end50=r15['end50'][0], pw=r15['pw'][0]))
    check(r15['pw'][1] < 15 and r15['end50'][1] < 15, 'E5 SNR 15 dB: PW from the 50 %% edges: constant offset %.1f ns '
          '(calibrated out), std %.1f ns; END50 std %.1f ns vs raw FPGA END std %.1f ns'
          % (r15['pw'][0], r15['pw'][1], r15['end50'][1], r15['end'][1]))
    check(r15['pd'] > 0.98 and abs(r15['t50'][0]) < 30 and r15['t50'][1] < 15,
          'E5 SNR 15 dB: %.0f %% reported; TOA (50 %% refined) bias %.1f ns std %.1f ns; raw threshold TOA bias %.0f ns '
          '(SNR-dependent: %.0f ns at 12 dB, %.0f ns at 30 dB)' % (100 * r15['pd'], r15['t50'][0], r15['t50'][1],
          r15['raw'][0], [r for r in rows if r['snr'] == 12][0]['raw'][0], rows[-1]['raw'][0]))


# ---------------------------------------------------------------------------------------------------------------- E6
EMITTERS = [
    dict(name='E1 CW pulse', kind='cw', f0=3e6, pw=1e-6, pri=50e-6, pattern='const', snr_db=10, start=130e-6),
    dict(name='E2 LFM 60 MHz', kind='lfm', f0=-5e6, bw=60e6, pw=20e-6, pri=None, pattern='stagger',
         stagger=[180e-6, 230e-6], snr_db=10, start=155e-6),
    dict(name='E3 Barker-13', kind='barker13', f0=-20e6, pw=6.5e-6, pri=125e-6, pattern='jitter', jitter=0.05,
         snr_db=10, start=141e-6),
    dict(name='E4 NB at crossover', kind='cw', f0=10.5e6, pw=2e-6, pri=80e-6, pattern='const', snr_db=12, start=171e-6),
]
TRUE_CLASS = {'cw': 'cw', 'lfm': 'lfm', 'barker13': 'barker13'}


GAP = 20                    # stitch gap, channel samples (0.5 us): chirp pieces OVERLAP at the -6 dB crossover


def run_chain(Y, t, prop, neigh, gap=GAP):
    pdws = D.detect_all(Y, prop)
    old = PD.NEIGH
    PD.NEIGH = neigh
    groups = PD.stitch(pdws, gap)
    PD.NEIGH = old
    cen = C.centres(FS)
    pulses = []
    for g in groups:
        ft = PD.features(g, Y, cen, FS_CH)
        ft['cls'] = PD.classify(ft)
        ft['t_toa'] = float(tch(ft['toa50']))
        ft['t_end'] = float(tch(ft['end']))
        pulses.append(ft)
    return pdws, pulses


def collided(truth, guard=GAP / FS_CH):
    """truth pulses within the stitch gap of a pulse of ANOTHER emitter (two radars on at once): the stitcher merges
    those when they sit in neighbouring channels, by design."""
    out = set()
    for i, a in enumerate(truth):
        for j in range(i + 1, len(truth)):
            b = truth[j]
            if b['toa'] > a['end'] + guard:
                break
            if b['emitter'] != a['emitter']:
                out |= {i, j}
    return out


def match(truth, pulses, tol=0.3e-6):
    """truth index -> pulse index: the pulse whose (refined) TOA is within tol of the true TOA."""
    tp = np.array([p['t_toa'] for p in pulses]) if pulses else np.zeros(0)
    m = {}
    for i, d in enumerate(truth):
        if len(tp):
            j = int(np.argmin(abs(tp - d['toa'])))
            if abs(tp[j] - d['toa']) < tol:
                m[i] = j
    return m


def e6(prop):
    print('E6 full scenario')
    em = []
    for e in EMITTERS:
        e = dict(e)
        if e['pri'] is None:
            e['pri'] = e['stagger'][0]
        em.append(e)
    x, truth = W.scenario(em, 4e-3, FS, NOISE_DBFS, seed=61)
    Y, t = C.channelize(x, FS, SCALE)
    coll = collided(truth)
    num('E6_collided', len(coll))
    notes_neigh = {(a, b) for a in range(4) for b in range(4) if abs(a - b) == 1}
    summary = {}
    for tag, neigh in (('proposed', PD.NEIGH), ('notes |dch|=1', notes_neigh)):
        pdws, pulses = run_chain(Y, t, prop, neigh)
        m = match(truth, pulses)
        per = {}
        for e in EMITTERS:
            idx = [i for i, d in enumerate(truth) if d['emitter'] == e['name'] and i not in coll]
            got = [pulses[m[i]] for i in idx if i in m]
            want = 'cw' if e['kind'] == 'cw' else e['kind']
            per[e['name']] = dict(truth=len(idx), found=len(got),
                                  class_ok=sum(1 for p in got if p['cls'] == want),
                                  classes=sorted({p['cls'] for p in got}),
                                  masks=sorted({p['mask'] for p in got}),
                                  pw_us=float(np.median([p['pw'] for p in got]) / FS_CH * 1e6) if got else None,
                                  f_mhz=float(np.median([p['f_mhz'] for p in got])) if got else None,
                                  bw_mhz=float(np.median([p['bw_mhz'] for p in got])) if got else None,
                                  toa_err_ns=float(np.std([(p['t_toa'] - truth[i]['toa']) * 1e9 for i, p in
                                                           zip([i for i in idx if i in m], got)])) if got else None)
        used = set(m.values())
        extra = sum(1 for j in range(len(pulses)) if j not in used)
        summary[tag] = dict(per=per, unmatched=extra, n_pdw=len(pdws), n_pulses=len(pulses), n_truth=len(truth))
        if tag == 'proposed':
            P_prop, pdw_prop, m_prop = pulses, pdws, m
    num('E6_summary', summary)
    di = PD.deinterleave(P_prop, FS_CH)
    pri_rows = []
    for (key, pwk), r in di.items():
        pri_rows.append(dict(cls=key[0], f_mhz=key[1] * 2.0, pw_us=pwk / FS_CH * 1e6, n=r['n'],
                             pri_us=r['pri'] * 1e6 if r.get('pri') else None, pattern=r.get('pattern'),
                             levels_us=[v * 1e6 for v in r.get('levels', [])], spread=r.get('spread')))
    pri_rows.sort(key=lambda r: -r['n'])
    num('E6_pri', pri_rows)
    sp = summary['proposed']['per']
    for e in EMITTERS:
        s_ = sp[e['name']]
        check(s_['found'] >= 0.95 * s_['truth'] and s_['class_ok'] >= 0.95 * s_['found'],
              'E6 %s: %d / %d (not collided) pulses, class right %d %s, masks %s, PW %.2f us, f %.1f MHz, BW %.1f MHz, '
              'TOA std %.0f ns' % (e['name'], s_['found'], s_['truth'], s_['class_ok'], s_['classes'], s_['masks'],
                                   s_['pw_us'] or 0, s_['f_mhz'] or 0, s_['bw_mhz'] or 0, s_['toa_err_ns'] or 0))
    nt = summary['notes |dch|=1']['per']
    check((nt['E2 LFM 60 MHz']['pw_us'] or 0) < 15 and summary['notes |dch|=1']['unmatched'] > 0,
          'E6 notes neighbour rule |ch_a - ch_b| == 1 misses the ch3 <-> ch0 pair (-20 / 0 MHz): the 20 us chirp is cut '
          'at 0 MHz -> PW %.2f us + %d orphan pieces (proposed rule: PW %.2f us, %d orphans)'
          % (nt['E2 LFM 60 MHz']['pw_us'] or 0, summary['notes |dch|=1']['unmatched'], sp['E2 LFM 60 MHz']['pw_us'],
             summary['proposed']['unmatched']))
    def row(cls, f):
        c = [r for r in pri_rows if r['cls'] == cls and abs(r['f_mhz'] - f) <= 2.5 and r['pri_us']]
        return c[0] if c else dict(pri_us=0, pattern='none', levels_us=[], n=0, spread=0)
    r1, r2, r3, r4 = row('cw', 3), row('lfm', -5), row('barker13', -20), row('cw', 10.5)
    check(abs(r1['pri_us'] - 50) < 0.1 and r1['pattern'] == 'const', 'E6 PRI CW pulse: %.3f us %s (truth 50 const)'
          % (r1['pri_us'], r1['pattern']))
    check(abs(r4['pri_us'] - 80) < 0.1 and r4['pattern'] == 'const', 'E6 PRI crossover NB: %.3f us %s (truth 80 const)'
          % (r4['pri_us'], r4['pattern']))
    lv = sorted(r2['levels_us'])
    check(r2['pattern'] == 'stagger' and len(lv) == 2 and abs(lv[0] - 180) < 0.2 and abs(lv[1] - 230) < 0.2,
          'E6 PRI LFM: %s levels %s us (truth stagger 180 / 230)' % (r2['pattern'], ['%.2f' % v for v in lv]))
    tb = np.diff([d['toa'] for d in truth if d['emitter'] == 'E3 Barker-13']) * 1e6
    num('E6_barker_true_d1_median_us', float(np.median(tb)))
    check(r3['pattern'] == 'jitter' and abs(r3['pri_us'] - np.median(tb)) < 1.0,
          'E6 PRI Barker: %.2f us %s, spread %.1f %% (truth: nominal 125 jitter +-5 %% uniform; this draw median %.2f us, '
          'rms spread %.1f %%)' % (r3['pri_us'], r3['pattern'], 100 * (r3['spread'] or 0), np.median(tb),
                                  100 * np.std(tb) / np.mean(tb)))
    # figure: spectrogram + PDW boxes, first 1 ms
    fig, ax = plt.subplots(2, 1, figsize=(11, 7), gridspec_kw=dict(height_ratios=[3, 1.3]))
    seg = x[:int(1e-3 * FS)]
    ax[0].specgram(seg, NFFT=256, Fs=FS / 1e6, noverlap=192, cmap='viridis', sides='twosided', vmin=-110, vmax=-40)
    for p in P_prop:
        if p['t_toa'] > 1e-3:
            continue
        lo = p['f_mhz'] - max(p['bw_mhz'], 1) / 2
        ax[0].add_patch(plt.Rectangle((p['t_toa'] * 1e6, lo), (p['t_end'] - p['t_toa']) * 1e6, max(p['bw_mhz'], 1),
                                      fill=False, ec='w', lw=1))
        ax[0].text(p['t_toa'] * 1e6, lo + max(p['bw_mhz'], 1) + 0.5, p['cls'], color='w', fontsize=6)
    ax[0].set_ylabel('frequency (MHz)')
    ax[0].set_title('Lane input (80 MHz) with the detected, stitched and classified pulses (white boxes), first 1 ms')
    for d in pdw_prop:
        if t[d.toa] > 1e-3:
            continue
        ax[1].plot([t[d.toa] * 1e6, t[d.end] * 1e6], [d.ch, d.ch], lw=4, solid_capstyle='butt')
    ax[1].set_yticks(range(4))
    ax[1].set_yticklabels(['ch0  0 MHz', 'ch1 +20', 'ch2 +-40', 'ch3 -20'])
    ax[1].set_xlim(0, 1000)
    ax[1].set_xlabel('time (us)')
    ax[1].set_title('Per-channel PDWs from the FPGA detector (one bar = one PDW)')
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e6_scenario.png'))
    plt.close(fig)
    # PRI histograms
    fig, ax = plt.subplots(1, len(EMITTERS), figsize=(12, 2.8))
    for i, e in enumerate(EMITTERS):
        want = 'cw' if e['kind'] == 'cw' else e['kind']
        ps = sorted([P_prop[m_prop[i]]['t_toa'] for i, d in enumerate(truth) if d['emitter'] == e['name'] and i in m_prop])
        ts = np.array(ps)
        if len(ts) > 3:
            d = np.concatenate([ts[o:] - ts[:-o] for o in range(1, 4)]) * 1e6
            ax[i].hist(d, bins=np.arange(0, d.max() + 5, 2.0), color='C%d' % i)
        ax[i].set_title(e['name'], fontsize=8)
        ax[i].set_xlabel('TOA difference (us), orders 1-3')
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, 'e6_pri.png'))
    plt.close(fig)
    return truth, P_prop


# ---------------------------------------------------------------------------------------------------------------- E7
def e7(truth, pulses):
    dur = 4e-3
    cont = 4 * FS_CH * 4 * 8                           # 4 channels x 40 MS/s x 4 B (sc16) x 8 bit
    gated_samples = sum((p['pw']) * len(p['chans']) for p in pulses)
    gated = gated_samples * 4 * 8 / dur + len(pulses) * 16 * 8 / dur
    num('E7', dict(continuous_gbps=cont / 1e9, gated_mbps=gated / 1e6, duty_channel_time=gated_samples / (4 * FS_CH * dur)))
    check(gated < cont / 5, 'E7 data: continuous 4 channels %.2f Gb/s; pulses only (IQ + 16 B PDW) %.1f Mb/s in this scenario'
          % (cont / 1e9, gated / 1e6))


def main():
    t0 = time.time()
    leff = e1()
    e2(leff)
    prop = e3(leff)
    num('proposed_params', prop.__dict__)
    e4()
    e5(prop)
    truth, pulses = e6(prop)
    e7(truth, pulses)
    num('theory_table', T.table_alpha())
    num('iir', {K: dict(tau_us=T.iir_tau_samples(K) / FS_CH * 1e6, m_eff=T.iir_m_eff(K),
                        ca_alpha_pfa1e6=T.ca_cfar_alpha(1e-6, T.iir_m_eff(K))) for K in (8, 10, 12)})
    num('gated_floor_bias_db', {a: 10 * math.log10(T.gated_floor_bias(a)) for a in (3, 6, 9.21)})
    nf = sum(1 for c in RES['checks'] if not c['ok'])
    RES['verdict'] = 'PASS' if nf == 0 else 'FAIL (%d)' % nf
    RES['seconds'] = time.time() - t0

    def clean(o):
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating, np.integer)):
            return o.item()
        return o
    json.dump(clean(RES), open(os.path.join(OUT, 'results.json'), 'w'), indent=1)
    print('== %s  (%d checks, %.0f s)  -> %s' % (RES['verdict'], len(RES['checks']), RES['seconds'], OUT))
    return 0 if nf == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
