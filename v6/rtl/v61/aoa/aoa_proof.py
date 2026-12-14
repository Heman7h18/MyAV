#!/usr/bin/env python3
"""v6.1 AoA proof (2026-12-13): does W3 give the AoA code sample-aligned lanes?
   aoa_proof.py RUN_DIR      (a lane-bench run of scenario aoa4 / aoa4m: expect.json + log_o<l>.txt)
1 rebuild channel 0 of every lane FROM THE PACKETS ONLY, each sample keyed by its frame index (W3 + frame in packet)
2 lanes lined up by frame index only; the phase of lane l against lane 0 must be the antenna phase of the AoA team's
  steering model (a_l conj a_0) on every frame where the source is on
3 THEIR MUSIC (aoa::Engine::check, MAIN_APP_V6 AOA/aoa_bridge, unchanged) on the W3-aligned 4 x n block: az / el
  within 1 deg of the injected direction
negative controls (the same lane-phase check must FAIL, or the method must refuse):
  N1 lane 2 one frame late (a one-frame alignment error)  -> lane 2 phase off by the source's phase step per frame
  N2 lanes lined up by packet ARRIVAL ORDER (what a host without W3 does) -> phases wrong whenever the packet sets differ
  N3 today's main app (mon::v6_align cross-correlation in V6Radio::df_capture) on the same captures -> refuses a CW
  Their MUSIC on N1 / N2 is printed as INFO only: with one lane misaligned the covariance gets a second eigenvalue
  (proof run 20261213_153734: -48 dB vs -61 dB noise), their source count (threshold 10 dB) takes a 2-dimensional
  signal subspace, and that subspace still contains the true steering vector, so MUSIC can land on the right angle by
  luck; a pure 26.5 deg phase error on lane 2 (no second eigenvalue) gives az 308, 153 deg off. The phase check is the
  physical requirement of AoA (row l = a_l s), MUSIC's answer on a broken capture is not.
"""
import json, os, subprocess, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, 'build', 'aoa_w3_proof')
d = sys.argv[1]
e = json.load(open(os.path.join(d, 'expect.json')))
A = e['aoa']
fails = []


def rep(ok, name, text):
    print(('PASS ' if ok else 'FAIL ') + name + ' ' + text)
    if not ok:
        fails.append(name)


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def cx(w):
    return complex(s16((w >> 16) & 0xFFFF), s16(w & 0xFFFF))


def lane_packets(l):
    rows = [ln.split() for ln in open(os.path.join(d, 'log_o%d.txt' % l))]
    run = max(int(r[0]) for r in rows)
    pk, cur = [], []
    for r in rows:
        if int(r[0]) != run:
            continue
        cur.append(int(r[1], 16))
        if r[2] == '1':
            pk.append(cur)
            cur = []
    return pk


lanes = (0, 1, 2, 3)
ch0, order, info = {}, {}, {}
for l in lanes:
    ch0[l], order[l], info[l] = {}, [], []
    for p in lane_packets(l):
        if p[0] >> 24 != 0xA6:
            continue
        sl = [(p[2] >> (24 - 8 * k)) & 0xFF for k in range(4)]
        ch = [c for c in sl if c != 0xFF]
        k = len(ch)
        fr = (len(p) - 5) // k
        info[l].append((p[3], fr, ''.join(str(c) for c in ch)))
        if 0 not in ch:
            continue
        j = ch.index(0)
        for f in range(fr):
            v = cx(p[5 + f * k + j])
            ch0[l][p[3] + f] = v
            order[l].append(v)
    print('INFO lane %d packets (W3, frames, channels): %s' % (l, info[l]))

w3sets = [set(w for w, _, _ in info[l]) for l in lanes]
only = {l: sorted(w3sets[l] - set.intersection(*w3sets)) for l in lanes}
print('INFO packets present on some lanes only (W3 per lane): %s' % only)
common = sorted(set.intersection(*[set(ch0[l]) for l in lanes]))
rep(len(common) >= 2000, 'common_frames', 'channel-0 frames present on all 4 lanes (by W3): %d (%s .. %s)'
    % (len(common), common[:1], common[-1:]))

# ---- 2: per-frame phase of lane l vs lane 0 against the steering model
out = subprocess.check_output([BIN, 'steer', str(A['az']), str(A['el']), str(A['f'])]).decode().split('\n')
a = np.array([complex(*map(float, x.split())) for x in out if x.strip()])
k4 = np.arange(4)
apy = np.exp(1j * 2 * np.pi * A['f'] * A['r'] / 299792458.0 * np.sin(np.radians(A['el'])) * np.cos(np.radians(A['az'] - 90.0 * k4)))
rep(np.allclose(a, apy, atol=1e-9), 'steering_model', 'stimulus phases (gen_sync61.aoa_steer) == the AoA team\'s df::steering')
X = np.array([[ch0[l][f] for f in common] for l in lanes])
strong = np.abs(X[0]) > 2000
ns = int(strong.sum())
worst, rms = [], []
for l in (1, 2, 3):
    err = np.degrees(np.angle(X[l, strong] * np.conj(X[0, strong]) * np.conj(a[l] * np.conj(a[0]))))
    worst.append(float(np.max(np.abs(err)))); rms.append(float(np.sqrt(np.mean(err ** 2))))
rep(ns >= 1000 and max(worst) < 2.0, 'lane_phase', 'W3-aligned, %d frames with the source on: phase of lanes 1 / 2 / 3 vs lane 0 '
    'minus the antenna phase: worst %s deg, rms %s deg (limit 2 deg)' % (ns, ['%.3f' % w for w in worst], ['%.3f' % r for r in rms]))


def music(M, tag):
    fn = os.path.join(d, 'aoa_%s.txt' % tag)
    with open(fn, 'w') as f:
        f.write('15 %d\n' % M.shape[1])
        for row in M:
            for v in row:
                f.write('%.1f %.1f\n' % (v.real, v.imag))
    r = subprocess.run([BIN, 'music', str(A['f']), str(A['az']), str(A['el']), fn], capture_output=True, text=True).stdout.strip()
    kv = dict(x.split('=') for x in r.split()[1:])
    return r, (float(kv['err_deg']) if kv.get('found') == '1' else 999.0)


r0, e0 = music(X, 'w3')
rep(e0 <= 1.0, 'music_w3', 'THEIR MUSIC on the W3-aligned 4 x %d block: %s (injected az %.0f el %.0f, limit 1 deg)'
    % (X.shape[1], r0, A['az'], A['el']))

# ---- negative controls
def phase_off(M):
    """per lane, the mean phase of lane l vs lane 0 minus the antenna phase (deg), over frames with the source on"""
    on = np.abs(M[0]) > 2000
    return [float(np.degrees(np.angle(np.mean(M[l, on] * np.conj(M[0, on])) * np.conj(a[l] * np.conj(a[0]))))) for l in lanes]


idx = {f: i for i, f in enumerate(common)}
sh = [f for f in common if f + 1 in idx]
X1 = np.array([[ch0[l][f + (1 if l == 2 else 0)] for f in sh] for l in lanes])
p1 = phase_off(X1)
r1, e1 = music(X1, 'n1_shift')
rep(abs(p1[2]) > 10.0, 'n1_one_frame', 'negative control, lane 2 one frame late: lane phase errors %s deg (lane 2 must be '
    '> 10 deg off); INFO their MUSIC: %s' % (['%.1f' % x for x in p1], r1))
n = min(len(order[l]) for l in lanes)
X2 = np.array([order[l][:n] for l in lanes])
p2 = phase_off(X2)
r2, e2 = music(X2, 'n2_order')
same_sets = all(w3sets[l] == w3sets[0] for l in lanes)
if same_sets:
    print('INFO n2_arrival_order: every lane sent the same packets (same W3 set): arrival order == W3 here; %s' % r2)
else:
    rep(max(abs(x) for x in p2) > 10.0, 'n2_arrival_order', 'negative control, lanes lined up by packet arrival order '
        '(no W3), lanes\' packet sets differ: lane phase errors %s deg (must be > 10 deg off on some lane); INFO their '
        'MUSIC: %s' % (['%.1f' % x for x in p2], r2))
x3 = subprocess.run([BIN, 'xcorr', os.path.join(d, 'aoa_n2_order.txt')], capture_output=True, text=True).stdout.strip()
print('INFO n3_today: mon::v6_align (V6Radio::df_capture) on the arrival-order captures: ' + x3.replace('\n', '; '))
if not A['mod']:
    rep('ok=0' in x3.split('\n')[1] or 'ok=0' in x3, 'n3_today_refuses_cw', 'today\'s cross-correlation refuses this CW on '
        'at least one lane (that lane is returned as zeros = no AoA): %s' % x3.replace('\n', '; '))
print('AOA SUMMARY W3: their MUSIC az err %.2f deg over %d frames, lane phase worst %.3f deg; one frame late -> lane 2 '
      '%.1f deg off; arrival order -> worst lane %.1f deg off; packets on some lanes only: %s' % (e0, X.shape[1], max(worst),
      abs(p1[2]), max(abs(x) for x in p2), {l: len(v) for l, v in only.items() if v}))
print('AOA RESULT ' + ('PASS' if not fails else 'FAIL ' + ', '.join(fails)))
