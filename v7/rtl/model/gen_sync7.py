#!/usr/bin/env python3
"""v7 (2026-12-23): the v6.1 lane scenarios for 1:16 lanes: 512 flush zeros (FL), packets W0 A8 + ant + mask, 8 header words,
dBFS per channel number. v6.1 text below ("128 zeros" reads 512).
v6.1 (2026-12-12): the block 6 generator / checker + v6.1 packet headers (W0 A6, 5 header words), script op O
(mode request), scenarios raw / sw / swbp / rawre and the v6.1 output checks (check61). Block 6 text below.
v6 block 6: scenario generator + checker for tb_sync (DESIGN.md rev 4, section 5).

  gen_sync.py gen   --scn NAME --dir D [--cad 1,2,3,4] [--old KIND] [--oldlen N] [--seed S]
        writes D/script.txt, D/stim.hex, D/taps.hex, D/expect.json, D/plusargs.txt
  gen_sync.py check --dir D [--run D2 ...]
        reads D/sim.log + D/log_c<l>.txt (+ the expectations), prints PASS / FAIL lines, exit 1 on any FAIL

The source model follows DESIGN.md section 1: a timed start at T gives packets of S samples stamped T + 1, then
+ N x S (N = DDC decimation in radio ticks per lane sample), has_time from a switch, EOB on the last packet.
The expected core input of lane l = 128 zeros + resample(x) where x = the samples of every packet the time gate must
pass (the first packet with has_time and time >= T, then every packet until and including the EOB packet), computed
with the bit-exact block 5 model (v6/rtl/resamp/model/resamp_model.py).
"""
import argparse, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_V6 = os.path.join(HERE, '..', '..', '..', 'v6', 'rtl')
sys.path.insert(0, os.path.join(_V6, 'resamp', 'model'))
sys.path.insert(0, os.path.join(_V6, 'v61', 'model'))
from dbfs_model import code as dbfs_code, iq_pow  # noqa: E402
import resamp_model as M  # noqa: E402

NL = 4
FL = 512                                   # flush zeros after a release (v6: 128)
OP = dict(Q=1, A=2, H=3, D=4, S=5, F=6, L=7, N=8, P=9, W=10, E=11, Z=12, U=13, V=14, K=15, X=16, Y=17, R=18, M=19,
          J=20, T=21, G=22, O=23)
IDLE, ARMED, RUN = 0, 1, 2


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def pack(i, q):
    return ((i & 0xFFFF) << 16) | (q & 0xFFFF)


class Scn:
    """builds a script; keeps, per lane, every queued packet and the arm parameters, so the checker can derive the
    expected time-gate decisions without looking at the RTL"""

    def __init__(self, seed, stim_n=262144):
        rng = np.random.default_rng(seed)
        self.rng = rng
        i = rng.normal(0, 4000, stim_n).round().clip(-32768, 32767).astype(int)
        q = rng.normal(0, 4000, stim_n).round().clip(-32768, 32767).astype(int)
        self.stim = [pack(a, b) for a, b in zip(i, q)]
        self.lines = []
        self.pk = {l: [] for l in range(NL)}       # per lane: list of dicts (in queue order), 'epoch' = arm count at queue time
        self.arms = {l: [] for l in range(NL)}
        self.sidx = 0                              # next free stimulus index (for fresh content)
        self.expect = {}
        self.nsoft = {l: 0 for l in range(NL)}     # wrapper soft resets per lane (op S)
        self.nhard = 0                             # hard resets (op R)

    def op(self, name, *a):
        if name == 'K':
            self.expect['K'], self.expect['TMO'] = a[0], a[1]
        if name == 'S':
            self.nsoft[a[0]] += 1
        if name == 'R':
            self.nhard += 1
        self.lines.append('%d %s' % (OP[name], ' '.join(str(int(v)) for v in a)))

    def take(self, n):
        s = self.sidx
        self.sidx += n
        assert self.sidx < len(self.stim)
        return s

    def q(self, l, ht, eob, time, n, sidx=None, cut=0):
        if sidx is None:
            sidx = self.take(n)
        self.pk[l].append(dict(ht=ht, eob=eob, time=time, n=n, s=sidx, arm=len(self.arms[l])))
        self.op('Q', l, ht, eob, time, n, sidx, cut)

    def burst(self, l, t0, N, S, npk, eob_last=True, ht=1, sidx=None):
        """npk packets of S samples, first time t0, + N*S each; EOB on the last one"""
        for k in range(npk):
            s = None if sidx is None else sidx + k * S
            self.q(l, ht, int(eob_last and k == npk - 1), t0 + k * N * S, S, s)

    def arm(self, l, gmask, load, tstart, ntick, lo=0, ant=None):
        self.arms[l].append(dict(gmask=gmask, load=load, t=tstart, n=ntick, lo=lo, ant=l if ant is None else ant))
        self.op('A', l, gmask, load, tstart, ntick, lo, l if ant is None else ant)

    def write(self, d, taps, step, extra=''):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'script.txt'), 'w').write('\n'.join(self.lines) + '\n')
        open(os.path.join(d, 'stim.hex'), 'w').write(''.join('%08x\n' % v for v in self.stim))
        open(os.path.join(d, 'taps.hex'), 'w').write(''.join('%07x\n' % (t & 0x1FFFFFF) for row in taps for t in row))
        tsum = 0
        for r, row in enumerate(taps):
            for j, t in enumerate(row):
                tsum = ((((tsum << 1) | (tsum >> 31)) & 0xFFFFFFFF) + (((r * 32 + j) << 18) ^ (t & 0xFFFFFFFF))) & 0xFFFFFFFF
        self.expect['step'] = step
        self.expect['twsum'] = tsum
        self.expect['pk'] = self.pk
        self.expect['arms'] = self.arms
        self.expect['nsoft'] = self.nsoft
        self.expect['nhard'] = self.nhard
        json.dump(self.expect, open(os.path.join(d, 'expect.json'), 'w'))
        open(os.path.join(d, 'plusargs.txt'), 'w').write(
            '-testplusarg SCRIPT=script.txt -testplusarg STIM=stim.hex -testplusarg TAPS=taps.hex '
            '-testplusarg STEP=%d -testplusarg OUT=log %s\n' % (step, extra))


# ---------------------------------------------------------------- scenarios
# Every scenario fills s.expect: 'group' (lanes checked), per lane 'L': {l: {'corein': 'exact'|'prefix'|'none',
# 'flags': {readback: value} overrides, 'eob': 0/1}}, 'timing': [(kind, args)], 'same_out': [[l1, l2]] (final-run
# core output identical), 'pkt': {l: [(lo, ant)]} (GATING = 1 header check).
S_PK = 364
TONE0, ZERO0 = 150_000, 175_000          # stimulus regions: a strong tone, zeros
NEW0 = 200_000                            # the new-burst content shared by lanes


def base(a, seed_tone=True):
    s = Scn(a.seed)
    n = np.arange(25_000)
    tone = (12000 * np.exp(2j * np.pi * 0.2 * n)).round()      # 0.2 fin = 0.246 fout at r 0.8137: channel 1
    for k in range(25_000):
        s.stim[TONE0 + k] = pack(int(tone[k].real), int(tone[k].imag))
        s.stim[ZERO0 + k] = 0
    rng = np.random.default_rng(5)
    for k in range(60_000):                # NEW0: per 30,000 samples, 3,000 of near-silence (the detector's floor), then
        if k % 30_000 < 3000:              # the tone -> at GATING = 1 the core opens channel 1 and sends packets
            s.stim[NEW0 + k] = pack(int(rng.normal(0, 30)), int(rng.normal(0, 30)))
        else:
            s.stim[NEW0 + k] = s.stim[TONE0 + (k % 25_000)]
    s.sidx = 1000
    s.expect['L'] = {}
    s.expect['timing'] = []
    s.expect['same_out'] = []
    return s, M.design_taps(a.r), M.step_of(a.r)


def lane_exp(s, l, **kw):
    e = dict(corein='exact', flags={})
    e.update(kw)
    s.expect['L'][l] = e


def prerun(s, lanes, N, T):
    """an old stream while the lanes are IDLE (discarded), then drained"""
    for l in lanes:
        s.burst(l, T - 4_000_000 + 1, N, S_PK, 2, eob_last=True)
    for l in lanes:
        s.op('E', l)
    s.op('W', 1100)                       # quiet: 1024 clocks with the core output idle


def arms(s, lanes, gm, load, T, N, gap=2000, lo=0x12345678):
    for i, l in enumerate(lanes):
        g = gm[l] if isinstance(gm, dict) else gm
        s.arm(l, g, load, T, N, lo=lo + l, ant=l)
        if gap and i + 1 < len(lanes):
            s.op('W', gap)


def stale_after_arm(s, lanes, N, T):
    for l in lanes:
        s.burst(l, T - 2_000_000 + 1, N, S_PK, 2, eob_last=False)
        s.q(l, 0, 0, 0, 100)
        s.burst(l, T - 1_000_000 + 1, N, S_PK, 1, eob_last=True)


def loadtaps(s, lanes):
    for l in lanes:
        s.op('L', l)
        s.op('D', l)


def cads(s, a, lanes):
    for l in lanes:
        s.op('N', l, a.cad[l])


def scn_df(a, lanes=(0, 2), N=None):
    s, H, step = base(a)
    N = N or a.n
    T = 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, lanes, sum(1 << l for l in lanes), 1, T, N)
    stale_after_arm(s, lanes, N, T)
    loadtaps(s, lanes)
    s.op('W', 500)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    if len(lanes) > 1:
        s.expect['same_out'].append(list(lanes))
    return s, H, step


def scn_df4(a):
    return scn_df(a, lanes=(0, 1, 2, 3), N=7)


def scn_tmo(a, k):
    """lane k becomes ready first; the others only after the timeout -> release at first ready + TMO + 1, late on the
    others; the late lanes then get a stale and an untimed packet and their timed burst while in RUN"""
    s, H, step = base(a)
    lanes = (0, 1, 2, 3)
    N, T, TMO = a.n, 10_000_000, 1500
    cads(s, a, lanes)
    s.op('K', 8, TMO)
    prerun(s, lanes, N, T)
    arms(s, lanes, 0xF, 1, T, N, gap=500)
    loadtaps(s, lanes)
    s.burst(k, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('U', k, RUN)
    for l in lanes:
        if l != k:
            s.burst(l, T - 3_000_000 + 1, N, S_PK, 1, eob_last=False)
            s.q(l, 0, 0, 0, 50)
            s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l, flags=dict(late=int(l != k)))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('tmo', list(lanes), TMO))
    s.expect['same_out'].append(list(lanes))
    return s, H, step


def scn_fill(a):
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    s.op('K', 8, 0xFFFFF)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('U', 0, RUN)
    s.burst(2, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0)
    lane_exp(s, 2, flags=dict(late=1))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('fill', 0, 0xFFFFF))
    s.expect['same_out'].append([0, 2])
    return s, H, step


def scn_idle(a):
    """armed lanes that only ever see stale / untimed packets: no ready, no timeout, no release for 66 x TMO"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T, TMO = a.n, 10_000_000, 1500
    s.op('K', 8, TMO)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    for k in range(10):
        for l in lanes:
            s.burst(l, T - 3_000_000 + 1 + k * 10_000, N, S_PK, 1, eob_last=False)
            s.q(l, 0, 0, 0, 64)
        s.op('W', 10_000)
    for l in lanes:
        lane_exp(s, l, corein='none', eob=0, flags=dict(state=ARMED, rel_cnt=0))
    s.op('X')
    s.expect['group'] = list(lanes)
    return s, H, step


def scn_mon(a, stale_mask=False):
    """DF pair running; lane 0 hops (halt, drain, quiet, arm alone with load = 0 and a new T / LO) while lane 2 keeps
    running untouched; an arm on the RUNNING lane 2 is refused. stale_mask: lane 0 re-armed with the old DF mask 5"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T, T2 = a.n, 10_000_000, 30_000_000
    cads(s, a, lanes)
    s.op('K', 8, 1000)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    s.burst(0, T + 1, N, S_PK, 8, sidx=NEW0)
    s.burst(2, T + 1, N, S_PK, 3 * a.npk, sidx=NEW0)
    s.op('Z', 0, 1500)
    s.op('H', 0)
    s.op('E', 0)
    s.op('W', 1200)
    s.arm(2, 5, 0, T2, N)                 # refused: lane 2 is RUNNING
    s.arms[2].pop()                        # (not an accepted arm)
    s.arm(0, 5 if stale_mask else 1, 0, T2, N, lo=0x0BADCAFE, ant=0)
    s.burst(0, T2 - 500_000 + 1, N, S_PK, 1, eob_last=True)
    s.burst(0, T2 + 1, N, S_PK, a.npk, sidx=NEW0 + 30_000)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, flags=dict(rel_cnt=2, tw_cnt=0, member_missing=int(stale_mask)), load=0, runs=2)
    lane_exp(s, 2, flags=dict(arm_ref=1), runs=1)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('tmo', [0], 1000) if stale_mask else ('kwin', [0]))
    return s, H, step


def scn_mon2(a):
    """two MON lanes armed together, own masks, data at different times: independent releases; plus a DF pair
    (1, 3) beside a MON lane (2) when a.npk is odd"""
    s, H, step = base(a)
    lanes = (0, 1, 2, 3)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    gm = {0: 1, 1: 0xA, 2: 4, 3: 0xA}
    arms(s, lanes, gm, 1, T, N, gap=300)
    loadtaps(s, lanes)
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('W', 6000)
    for l in (1, 2, 3):
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0]), ('kwin', [2]), ('kwin', [1, 3]), ('differ', 0, 2)]
    s.expect['same_out'].append([0, 1, 2, 3])
    return s, H, step


def scn_mask(a):
    """lane 0 armed with gmask 0 (self missing) -> G_0 = {0}, mask_err; lane 2 gmask 4 normal; lane 3 armed with
    gmask 9 = {0, 3} while G_0 = {0}: asymmetric -> mask_err on 3; lane 3's K window (0 and 3 both ready) releases 0
    and 3 on one clock, every member of G_3 ARMED -> no member_missing"""
    s, H, step = base(a)
    lanes = (0, 2, 3)
    N, T, TMO = a.n, 10_000_000, 1500
    cads(s, a, lanes)
    s.op('K', 8, TMO)
    prerun(s, lanes, N, T)
    arms(s, lanes, {0: 0, 2: 4, 3: 9}, 1, T, N, gap=300)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, flags=dict(mask_err=1))
    lane_exp(s, 2)
    lane_exp(s, 3, flags=dict(mask_err=1))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0, 3]), ('kwin', [2])]
    return s, H, step


def scn_mmiss(a):
    """lane 0 armed with gmask 5, lane 2 never armed: released by the timeout, member_missing"""
    s, H, step = base(a)
    N, T, TMO = a.n, 10_000_000, 1500
    s.op('K', 8, TMO)
    prerun(s, (0,), N, T)
    arms(s, (0,), 5, 1, T, N)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('E', 0)
    lane_exp(s, 0, flags=dict(member_missing=1))
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('tmo', [0], TMO))
    return s, H, step


def scn_kcancel(a):
    """lane 2 is halted on the clock the group's AND first rises: the K window restarts, lane 0 is released by the
    timeout (member_missing); lane 2 stays IDLE"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T, TMO = a.n, 10_000_000, 1500
    s.op('K', 8, TMO)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    s.op('Y', 0, 2)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, flags=dict(member_missing=1))
    lane_exp(s, 2, corein='none', eob=0, flags=dict(state=IDLE, rel_cnt=0, rel_taken=0))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('tmo', [0, 2], TMO))
    return s, H, step


def scn_kintmo(a):
    """the timeout expires inside the K window (K 10, TMO 5, both lanes ready together): ONE release"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    s.op('K', 10, 5)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('tmo', list(lanes), 5), ('inside_k', list(lanes), 10)]
    s.expect['same_out'].append(list(lanes))
    return s, H, step


def scn_relhalt(a):
    """lane 2 is halted on the very clock the group is released (halt wins): lane 2 IDLE, lane 0 released normally"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    s.op('V', 0, 2)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0)
    lane_exp(s, 2, corein='none', eob=0, flags=dict(state=IDLE, rel_cnt=1, rel_taken=0))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', [0, 2]))
    return s, H, step


def scn_arms(a):
    """refused arms: arm + wrapper soft reset on one clock (IDLE: arm lost, arm_refused, no rst_seen); arm right after
    a halt (core output not yet quiet); then accepted arms and a normal run"""
    s, H, step = base(a)
    N, T, T2 = a.n, 10_000_000, 40_000_000
    prerun(s, (0,), N, T)
    s.arm(0, 1, 1, T, N)
    s.op('S', 0)
    s.arms[0].pop()
    s.op('W', 1100)
    s.arm(0, 1, 1, T, N)                  # refused: lost to a halt on the same clock (IDLE: the halt does nothing else)
    s.op('H', 0)
    s.arms[0].pop()
    s.op('W', 1100)
    s.arm(0, 1, 1, T, N)                  # accepted
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, 6, sidx=NEW0)
    s.op('Z', 0, 1000)
    s.op('H', 0)
    s.op('W', 20)
    s.arm(0, 1, 0, T2, N)                 # refused: not quiet
    s.arms[0].pop()
    s.op('E', 0)
    s.op('W', 1100)
    s.op('W', 1)
    s.arm(0, 1, 0, T2, N)                 # accepted
    s.op('W', 1)
    s.op('A', 0, 1, 0, T2, N, 0, 0)       # refused: the same arm again on the next clock (ARMED, the quiet count still
                                          # full from IDLE -- only the state term refuses it)
    s.burst(0, T2 + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('E', 0)
    lane_exp(s, 0, flags=dict(rel_cnt=2, tw_cnt=0, arm_ref=1), load=0, runs=2)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('kwin', [0]))
    return s, H, step


def scn_restart(a):
    """lanes 0 and 2: different OLD streams (content random / tone, lengths differing mod 8 and mod 2048), halted,
    drained, re-armed (load 0) and fed the SAME new burst: the new runs' core output must be identical"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T0, T = a.n, 10_000_000, 50_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T0)
    arms(s, lanes, {0: 1, 2: 4}, 1, T0, N, gap=0)
    loadtaps(s, lanes)
    old = {0: (ZERO0 if a.old == 'zero' else None, 5 + a.seed % 4), 2: (TONE0, 9 + a.seed % 3)}
    for l in lanes:
        s.burst(l, T0 + 1, N, S_PK, old[l][1], sidx=old[l][0])
    s.op('Z', 0, 1234 + 8 * (a.seed % 5) + 3)
    s.op('H', 0)
    s.op('Z', 2, 2048 + 302 + 3 * (a.seed % 5))
    s.op('H', 2)
    for l in lanes:
        s.op('E', l)
    s.op('W', 1200)
    arms(s, lanes, 5, 0, T, N)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l, flags=dict(rel_cnt=2, tw_cnt=0), load=0, runs=2)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    s.expect['same_out'].append(list(lanes))
    return s, H, step


def scn_eob(a):
    """EOB ends the run; a later timed burst (an overflow restart by UHD) never enters; lane 2: a packet lost between
    the DDC and the lane -> time_err; lane 3: armed with a wrong n_tick -> time_err"""
    s, H, step = base(a)
    lanes = (0, 1, 2, 3)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, (0,), 1, 1, T, N)
    s.arm(1, 2, 1, T, N)
    s.arm(2, 4, 1, T, N)
    s.arm(3, 8, 1, T, N + 1)
    loadtaps(s, lanes)
    s.burst(0, T + 1, N, S_PK, 6, sidx=NEW0)
    s.burst(0, T + 1 + 40 * N * S_PK, N, S_PK, 6, sidx=NEW0 + 10_000)
    for k in range(a.npk):
        if k != 4:
            s.q(2, 1, int(k == a.npk - 1), T + 1 + k * N * S_PK, S_PK, NEW0 + k * S_PK)
    s.burst(3, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for k in range(a.npk):                # lane 1: packet 4 has has_time 0 but the expected time -> time_err
        s.q(1, int(k != 4), int(k == a.npk - 1), T + 1 + k * N * S_PK, S_PK, NEW0 + k * S_PK)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0)
    lane_exp(s, 1, flags=dict(time_err=1))
    lane_exp(s, 2, flags=dict(time_err=1))
    lane_exp(s, 3, flags=dict(time_err=1))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0]), ('kwin', [1]), ('kwin', [2]), ('kwin', [3])]
    return s, H, step


def scn_wsoft(a):
    """wrapper soft reset on lane 0 in the middle of its run: IDLE + rst_seen, its core input stops (prefix of the
    expected stream); lane 2 runs on untouched"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, lanes, {0: 1, 2: 4}, 1, T, N, gap=0)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('Z', 0, 1501)
    s.op('S', 0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, corein='prefix', eob=0, flags=dict(state=IDLE, rst_seen=1))
    lane_exp(s, 2)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0]), ('kwin', [2])]
    return s, H, step


def scn_hard(a):
    """a hard reset (ce_rst) while both lanes run, then a fresh arm (load 0: the resampler keeps its taps through
    ce_rst) and run: the guards hold through the reset, the new run is exact"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T, T2 = a.n, 10_000_000, 60_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('Z', 0, 1501)
    s.op('R', 7)
    for l in lanes:
        s.op('E', l)
    s.op('W', 1100)
    arms(s, lanes, 5, 0, T2, N)
    for l in lanes:
        s.burst(l, T2 + 1, N, S_PK, a.npk, sidx=NEW0 + 30_000)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l, flags=dict(tw_cnt=0, rel_cnt=2), load=0, runs=2)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    s.expect['same_out'].append(list(lanes))
    return s, H, step


def scn_early(a):
    """timed data offered during the tap load: held (early_data) until taps_done; every write lands"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('M', sum(1 << l for l in lanes))          # the tap loads of both lanes on the same clocks
    for l in lanes:
        s.op('D', l)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l, flags=dict(early=1))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    s.expect['same_out'].append(list(lanes))
    return s, H, step


def scn_bp(a):
    """1 sample / clock for a long burst with the core output stalled 600 of every 1000 clocks: the gate holds the
    core input, the hold FIFO fills, back-pressure reaches the source; nothing lost or reordered"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    for l in lanes:
        s.op('N', l, 1)
        s.op('P', l, 1)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, 40, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    s.op('W', 40000)
    for l in lanes:
        lane_exp(s, l, flags=dict(ffull=1))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    s.expect['same_out'].append(list(lanes))
    s.expect['need_ghold'] = list(lanes)
    return s, H, step


def scn_midpkt(a):
    """the arm lands in the MIDDLE of a timed packet (its first beat was discarded in IDLE): the tail is discarded,
    the gate opens on the next packet (vita_first = T + 1 + N x 364)"""
    s, H, step = base(a)
    N, T = a.n, 10_000_000
    s.op('N', 0, 4)
    prerun(s, (0,), N, T)
    s.op('W', 600)
    s.burst(0, T + 1, N, S_PK, 1, eob_last=False, sidx=NEW0)
    s.op('W', 400)                        # 100 of its 364 samples sent
    s.arm(0, 1, 1, T, N)
    loadtaps(s, (0,))
    for k in range(1, a.npk):
        s.q(0, 1, int(k == a.npk - 1), T + 1 + k * N * S_PK, S_PK, NEW0 + k * S_PK)
    s.op('E', 0)
    lane_exp(s, 0)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('kwin', [0]))
    return s, H, step


def scn_sclr(a):
    """in_sof_clr: on IDLE lane 2 (allowed, H4) it only clears the input FIFO -> lane 2 then arms and runs exactly;
    on RUNNING lane 0 (a host error) it breaks the run like a wrapper reset: IDLE + rst_seen, core input = a prefix"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    s.burst(2, T - 2_000_000 + 1, N, S_PK, 1, eob_last=False)
    s.op('W', 100)                        # lane 2: part of an old packet in flight
    s.op('F', 2)
    s.op('W', 1100)
    arms(s, lanes, {0: 1, 2: 4}, 1, T, N, gap=0)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('Z', 0, 1501)
    s.op('F', 0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, corein='prefix', eob=0, flags=dict(state=IDLE, rst_seen=1))
    lane_exp(s, 2)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0]), ('kwin', [2])]
    return s, H, step


def scn_tedge(a):
    """the time-gate boundary: lane 0 armed with t_start = the first packet's own time (passes: time >= t_start);
    lane 2 with t_start one tick later (the first packet is stale, the gate opens on the second)"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T = a.n, 10_000_000
    prerun(s, lanes, N, T)
    s.arm(0, 1, 1, T + 1, N)
    s.arm(2, 4, 1, T + 2, N)
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0]), ('kwin', [2])]
    return s, H, step


def scn_kclamp(a):
    """K register 15 -> clamped to 10 (K 0..4 -> 5): the DF pair is released 10 - 1 clocks after the AND rises"""
    s, H, step = scn_df(a)
    s.lines.insert(0, '%d 15 65536' % OP['K'])
    s.expect['K'], s.expect['Keff'] = 15, 10
    return s, H, step


def scn_pkt(a):
    """GATING = 1: a strong tone in one channel opens the gate's packets; every packet of a run carries that run's LO
    and antenna (W1 / W0), also after a MON hop with a new LO; and no packet of the old run follows the new arm"""
    s, H, step = base(a)
    N, T, T2 = a.n, 10_000_000, 80_000_000
    prerun(s, (0,), N, T)
    s.arm(0, 1, 1, T, N, lo=0x11112222, ant=0)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, eob_last=False, sidx=NEW0)
    s.op('E', 0)
    s.op('W', 3000)
    s.op('H', 0)
    s.op('W', 3000)
    s.arm(0, 1, 0, T2, N, lo=0x33334444, ant=0)
    s.burst(0, T2 + 1, N, S_PK, a.npk, sidx=NEW0 + 30_000)
    s.op('E', 0)
    s.op('W', 20000)
    lane_exp(s, 0, flags=dict(tw_cnt=0, rel_cnt=2), load=0, runs=2)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['pkt'] = {0: [[0x11112222, 0], [0x33334444, 0]]}
    return s, H, step


def scn_khalt(a, late=False):
    """a = the first clock the group's all_r is high; decision clock = a + K - 2, release edge = a + K - 1.
    khalt: lane 2 halted during a + K - 3 (IDLE on the decision clock): the window cancels (all_r is registered: the
    trigger also needs every member ARMED on the decision clock); lane 0 is released by the timeout, member_missing.
    khalt2: lane 2 halted during the decision clock: too late, lane 0 is released on the K edge, member_missing (lane
    2 is not ARMED on the release edge); lane 2 gets the pulse but is IDLE"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T, K, TMO = a.n, 10_000_000, 8, 1500
    s.op('K', K, TMO)
    prerun(s, lanes, N, T)
    arms(s, lanes, 5, 1, T, N)
    loadtaps(s, lanes)
    s.op('J', 0, 2, K - 2 if late else K - 3)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, flags=dict(member_missing=1))
    lane_exp(s, 2, corein='none', eob=0, flags=dict(state=IDLE, rel_cnt=int(late), rel_taken=0))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kedge', [0, 2], 0) if late else ('tmo', [0, 2], TMO))
    return s, H, step


def scn_masym(a):
    """asymmetric masks: lane 0 armed with {0, 2}, lane 2 with {2} only. Only lane 0 gets data: its timeout releases
    lane 0 AND lane 2 (lane 2 is in lane 0's mask) on one edge, lane 2 late; mask_err on lane 0 (its member's mask
    differs). Lane 2's own terms never trigger (it is never ready before the release)"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T, TMO = a.n, 10_000_000, 1500
    s.op('K', 8, TMO)
    prerun(s, lanes, N, T)
    arms(s, lanes, {0: 5, 2: 4}, 1, T, N)
    loadtaps(s, lanes)
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('U', 0, RUN)
    s.burst(2, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, flags=dict(mask_err=1))
    lane_exp(s, 2, flags=dict(late=1))
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('tmo', [0, 2], TMO))
    return s, H, step


def scn_sclr3(a, hold=64):
    """in_sof_clr while an old packet is still arriving on an IDLE lane (the deframer's FIFOs are reset a few clocks
    AFTER the pulse, so beats of the cut packet follow it and its in_last never comes). The wrapper holds in_sof_clr
    (hold = 64 clocks): everything in that window is dropped and the next packet is a start of packet -> the first
    timed packet after the arm is x[0]. sclr3p (hold 1, a bare pulse) is the negative control: must FAIL"""
    s, H, step = base(a)
    N, T = a.n, 10_000_000
    s.burst(0, T - 4_000_000 + 1, N, S_PK, 2, eob_last=False)
    s.op('E', 0)
    s.q(0, 1, 0, T - 3_000_000 + 1, 120, cut=1)
    s.op('W', 100)                        # ~100 of its 120 beats taken
    s.op('G', 0, hold)
    s.op('E', 0)                          # the last ~20 beats arrive after the clear began; no in_last
    s.op('W', 1200)
    s.arm(0, 1, 1, T, N)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('E', 0)
    lane_exp(s, 0)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('kwin', [0]))
    return s, H, step


def scn_tmoclamp(a):
    """TMO 0 is clamped to 2: both lanes ready together, K 10 -> the timeout releases at first ready + 2"""
    s, H, step = scn_kintmo(a)
    for i, ln in enumerate(s.lines):
        if ln.startswith('%d ' % OP['K']):
            s.lines[i] = '%d 10 0' % OP['K']
    s.expect['TMO'] = 0
    s.expect['timing'] = [('tmo', [0, 2], 2), ('inside_k', [0, 2], 10)]
    return s, H, step


def scn_qdrain(a):
    """the drain half of the arm's quiet rule: lane 0 halted with its core output held (ready low): an arm 1,100
    clocks later (IDLE count full) is refused while the core output is still pending; output released, drained, the
    next arm is accepted and runs exactly"""
    s, H, step = base(a)
    N, T, T2 = a.n, 10_000_000, 40_000_000
    prerun(s, (0,), N, T)
    s.arm(0, 1, 1, T, N)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, 40, sidx=NEW0)
    s.op('Z', 0, 9000)
    s.op('P', 0, 3)                       # output held
    s.op('W', 300)
    s.op('H', 0)
    s.op('E', 0)
    s.op('W', 1100)
    s.op('A', 0, 1, 0, T2, N, 0, 0)       # refused: the core output is not quiet
    s.op('W', 50)
    s.op('P', 0, 0)
    s.op('W', 3000)                       # drained, then 1,024 quiet clocks
    s.arm(0, 1, 0, T2, N)                 # accepted
    s.burst(0, T2 + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('E', 0)
    lane_exp(s, 0, flags=dict(rel_cnt=2, tw_cnt=0, arm_ref=0), load=0, runs=2)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('kwin', [0]))
    s.expect['qdrain'] = 0
    return s, H, step


def scn_armfill(a):
    """lane 0's OLD mask is {0, 2}; lane 2 is armed alone in group {2, 3} (lane 3 never armed: no K release, the
    hold FIFO fills -> fill release, member_missing); lane 0 is armed (MON, mask {0}) on the clock lane 2's st_fill
    rises: on its first ARMED clock its terms must not use the old mask (no release, no late); it then runs normally"""
    s, H, step = base(a)
    lanes = (0, 2)
    N, T0, T = a.n, 10_000_000, 50_000_000
    s.op('K', 8, 0xFFFFF)
    prerun(s, lanes, N, T0)
    arms(s, lanes, 5, 1, T0, N)           # run 1: DF {0, 2} -> lane 0's mask latched 0101
    loadtaps(s, lanes)
    for l in lanes:
        s.burst(l, T0 + 1, N, S_PK, 6, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    s.op('W', 3000)
    for l in lanes:
        s.op('H', l)
    s.op('W', 1200)
    s.arm(2, 0xC, 0, T, N)                # lane 2 in group {2, 3}
    s.arms[0].append(dict(gmask=1, load=0, t=T, n=N, lo=0, ant=0))
    s.op('T', 2, 0, 1, 0, T, N, 0, 0)     # lane 0 armed on lane 2's fill
    s.burst(2, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('U', 0, ARMED)
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    for l in lanes:
        s.op('E', l)
    lane_exp(s, 0, flags=dict(rel_cnt=2, tw_cnt=0), load=0, runs=2)
    lane_exp(s, 2, flags=dict(rel_cnt=2, tw_cnt=0, member_missing=1), load=0, runs=2)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [0]), ('fill', 2, 0xFFFFF)]
    return s, H, step


def scn_sclr2(a):
    """IDLE lane 0: the last old packet is cut (no in_last, as when in_sof_clr resets the deframer), then in_sof_clr:
    the next packet must be taken as a start of packet -> the first timed packet after the arm is x[0]"""
    s, H, step = base(a)
    N, T = a.n, 10_000_000
    s.burst(0, T - 4_000_000 + 1, N, S_PK, 2, eob_last=False)
    s.q(0, 1, 0, T - 3_000_000 + 1, 200, cut=1)
    s.op('E', 0)
    s.op('W', 20)
    s.op('F', 0)
    s.op('W', 1100)
    s.arm(0, 1, 1, T, N)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('E', 0)
    lane_exp(s, 0)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('kwin', [0]))
    return s, H, step


def scn_sat(a):
    """stale_pkts saturates at 65535 (never wraps): 65,600 one-sample stale packets after the arm, then the run"""
    s, H, step = base(a)
    N, T = a.n, 10_000_000
    prerun(s, (0,), N, T)
    s.arm(0, 1, 1, T, N)
    for k in range(65_600):
        s.q(0, 1, 0, T - 3_000_000 + k, 1, ZERO0)
        if k % 200 == 199:
            s.op('E', 0)
    s.op('E', 0)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, sidx=NEW0)
    s.op('E', 0)
    lane_exp(s, 0)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['timing'].append(('kwin', [0]))
    return s, H, step


SCN = {'df': scn_df, 'df4': scn_df4, 'fill': scn_fill, 'idle': scn_idle, 'mon': scn_mon,
       'monstale': lambda a: scn_mon(a, True), 'mon2': scn_mon2, 'mask': scn_mask, 'mmiss': scn_mmiss,
       'kcancel': scn_kcancel, 'kintmo': scn_kintmo, 'relhalt': scn_relhalt, 'arms': scn_arms,
       'restart': scn_restart, 'eob': scn_eob, 'hard': scn_hard, 'early': scn_early, 'bp': scn_bp,
       'midpkt': scn_midpkt, 'pkt': scn_pkt, 'wsoft': scn_wsoft, 'sclr': scn_sclr, 'tedge': scn_tedge,
       'kclamp': scn_kclamp, 'khalt': scn_khalt, 'qdrain': scn_qdrain, 'armfill': scn_armfill,
       'sclr2': scn_sclr2, 'sat': scn_sat, 'khalt2': lambda a: scn_khalt(a, True), 'masym': scn_masym,
       'sclr3': scn_sclr3, 'sclr3p': lambda a: scn_sclr3(a, 1), 'tmoclamp': scn_tmoclamp}
for _k in range(4):
    SCN['tmo%d' % _k] = (lambda k: (lambda a: scn_tmo(a, k)))(_k)


# ---------------------------------------------------------------- v6.1 scenarios (lane 0 alone, MON: gmask = own bit)
def v61_r(step):
    return 2 ** 32 / (2 ** 32 + step)


def v61_base(a, T=10_000_000):
    s, H, step = base(a)
    N = a.n
    cads(s, a, (0,))
    prerun(s, (0,), N, T)
    return s, H, step, N, T


def scn_raw(a):
    """raw requested before the arm: every packet of the run is a raw packet; content / index / dBFS exact"""
    s, H, step, N, T = v61_base(a)
    s.op('O', 0, 1)
    s.op('W', 10)
    s.arm(0, 1, 1, T, N, lo=0x0A0B0C0D, ant=0)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, eob_last=False, sidx=NEW0)
    s.op('E', 0)
    s.op('W', 3000)
    lane_exp(s, 0, corein='exact', eob=0)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['v61'] = dict(lane=0, raw_only=True, min_raw=int(a.npk * S_PK * v61_r(step) / 347) - 1, sw=1)
    return s, H, step


def scn_sw(a, bp=0):
    """tone in channel 1 (channelizer packets), mode toggled 6 times while samples flow (optionally with output
    back-pressure): no packet cut, every packet well-formed, raw content / index / dBFS exact, channelizer dBFS exact"""
    s, H, step, N, T = v61_base(a)
    s.op('P', 0, bp)
    s.arm(0, 1, 1, T, N, lo=0x01020304, ant=0)
    loadtaps(s, (0,))
    zlast = 3000 + 6 * a.swgap
    npk = max(a.npk, -(-(zlast + 2000) // int(S_PK * v61_r(step))) + 1)
    assert npk * S_PK <= 60_000, 'sw: %d packets exceed the NEW0 stimulus (60,000 samples)' % npk
    assert FL + int(npk * S_PK * v61_r(step)) >= zlast + 2000, 'sw: last Z wait %d not reachable' % zlast
    s.burst(0, T + 1, N, S_PK, npk, eob_last=False, sidx=NEW0)
    fed = 3000
    for k in range(6):
        fed += a.swgap
        s.op('Z', 0, fed)
        s.op('O', 0, 1 - k % 2)
    s.op('E', 0)
    s.op('W', 20000)
    lane_exp(s, 0, corein='exact', eob=0)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['v61'] = dict(lane=0, raw_only=False, min_raw=3, min_chan=3, sw=6)
    return s, H, step


def scn_swbp(a):
    return scn_sw(a, bp=2)


def scn_rawre(a):
    """raw mode, halt in the middle of a raw packet, MON hop (re-arm, new T / LO): run 2 starts at index 0, no raw
    packet of run 1 leaves after the new release, the arm waits for both paths to be empty (rel_cnt 2)"""
    s, H, step, N, T = v61_base(a)
    T2 = 40_000_000
    s.op('O', 0, 1)
    s.arm(0, 1, 1, T, N, lo=0x11112222, ant=0)
    loadtaps(s, (0,))
    s.burst(0, T + 1, N, S_PK, a.npk, eob_last=False, sidx=NEW0)
    s.op('Z', 0, FL + 3 * 347 + 200)      # mid-packet
    s.op('H', 0)
    s.op('E', 0)
    s.op('W', 1200)
    s.arm(0, 1, 0, T2, N, lo=0x33334444, ant=0)
    s.burst(0, T2 + 1, N, S_PK, a.npk, eob_last=False, sidx=NEW0 + 30_000)
    s.op('E', 0)
    s.op('W', 3000)
    lane_exp(s, 0, corein='exact', eob=0, flags=dict(tw_cnt=0, rel_cnt=2), load=0, runs=2)
    s.op('X')
    s.expect['group'] = [0]
    s.expect['v61'] = dict(lane=0, raw_only=True, min_raw=4, sw=1, runs=2)
    return s, H, step


SCN.update({'raw': scn_raw, 'sw': scn_sw, 'swbp': scn_swbp, 'rawre': scn_rawre})


# ---------------------------------------------------------------- v6.1 4-lane proofs (2026-12-13, HemP: "switching on all
# lanes", "proof that packet synchronisation works for AoA")
AOA0, AOA_NPK = 12_000, 89                # 4 lane regions of 89 x 364 = 32,396 samples from 12,000 (< TONE0 150,000)
AOA_F, AOA_AZ, AOA_EL, AOA_R = 5.8e9, 137.0, 90.0, 0.0185


def aoa_steer(az, el, f, r=AOA_R, ant0=0.0):
    """the AoA team's model (df/geometry.hpp): a_k = exp(j 2 pi f r / c sin(el) cos(az - psi_k)), psi_k = ant0 + 90 k"""
    k = np.arange(4)
    return np.exp(1j * 2 * np.pi * f * r / 299792458.0 * np.sin(np.radians(el)) * np.cos(np.radians(az - ant0 - 90.0 * k)))


def scn_aoa(a, mod=False):
    """DF group of all 4 lanes (one release edge), each lane fed the same source as seen by antenna l of the AoA team's
    4-element UCA (radius 18.5 mm, 5.8 GHz, az 137, horizon): x_l = A a_l s(t) + small independent noise. s = a CW at
    0.03 cycles / input sample (mod: + a shared random-walk phase). Quiet 3,000 / source 9,000 / quiet 14,000 (the
    channel closes: hang 8 ticks in the AoA snapshot) / source to the end. The checker (v61/aoa/aoa_proof.py) rebuilds
    channel 0 of every lane by W3 and runs the AoA team's MUSIC on it."""
    s, H, step = base(a)
    lanes = (0, 1, 2, 3)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, lanes, 0xF, 1, T, N, gap=700)
    loadtaps(s, lanes)
    L = AOA_NPK * S_PK
    q1, t1, g = 3000, 9000, 14000
    st = aoa_steer(AOA_AZ, AOA_EL, AOA_F)
    k = np.arange(L)
    ph = 2 * np.pi * 0.03 * k
    if mod:
        ph = ph + np.cumsum(np.random.default_rng(11).normal(0, 0.05, L))
    on = ((k >= q1) & (k < q1 + t1)) | (k >= q1 + t1 + g)
    for l in lanes:
        rng = np.random.default_rng(100 + l)
        x = np.where(on, 12000 * st[l] * np.exp(1j * ph), 0) + rng.normal(0, 30, L) + 1j * rng.normal(0, 30, L)
        x = np.round(x)
        b = AOA0 + l * L
        for i in range(L):
            s.stim[b + i] = pack(int(np.clip(x[i].real, -32768, 32767)), int(np.clip(x[i].imag, -32768, 32767)))
    assert s.sidx <= AOA0, 'aoa: fresh content reached the AoA regions (%d)' % s.sidx
    assert AOA0 + 4 * L <= TONE0
    s.op('W', 500)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, AOA_NPK, sidx=AOA0 + l * L)
    for l in lanes:
        s.op('E', l)
        lane_exp(s, l)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    s.expect['v61'] = dict(lanes=list(lanes), raw_only=False, min_raw=0, min_chan=2, sw=0)
    s.expect['aoa'] = dict(f=AOA_F, az=AOA_AZ, el=AOA_EL, r=AOA_R, mod=int(mod), f0=0.03, q1=q1, t1=t1, g=g, L=L)
    return s, H, step


def scn_sw4(a):
    """all 4 lanes in MON (each its own group), the same tone, mode toggled 6 times on EVERY lane while samples flow,
    scheduled in CLOCKS (as a host writes registers): toggles 1, 3, 5 written to all 4 lanes back to back (the same
    instant), toggles 2, 4, 6 staggered (lane l 700 l clocks later); a.swgap clocks between toggles (> one channelizer
    packet of the slowest lane: 694 core samples x cadence / r clocks). Waiting on a lane's fed count instead (runs
    20261213 sw4c / rerun) let a fast lane's next toggle fire in the same clock as the slow lane's, so its request
    flipped back before any packet boundary and (correctly) no switch happened. Checks: every packet of every lane whole
    and well-formed, raw == core feed at W3, exactly 6 switches per lane"""
    s, H, step = base(a)
    lanes = (0, 1, 2, 3)
    N, T = a.n, 10_000_000
    cads(s, a, lanes)
    prerun(s, lanes, N, T)
    arms(s, lanes, {l: 1 << l for l in lanes}, 1, T, N, gap=300)
    loadtaps(s, lanes)
    cmax = max(a.cad[l] for l in lanes)
    assert a.swgap > 694 * cmax / v61_r(step) + 3 * 700, 'sw4: swgap %d clocks < one packet of the slowest lane' % a.swgap
    span = 3000 * cmax + 6 * a.swgap + 3 * 3 * 700 + 6000          # clocks from the release to after the last toggle
    npl = {l: -(-int(span / a.cad[l] / v61_r(step)) // S_PK) + 2 for l in lanes}
    assert max(npl.values()) * S_PK <= 60_000, 'sw4: %s packets exceed the NEW0 stimulus (60,000 samples)' % npl
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, npl[l], eob_last=False, sidx=NEW0)
    for l in lanes:
        s.op('Z', l, 3000)                 # every lane streaming, detector warmed up
    for k in range(6):
        s.op('W', a.swgap)
        if k % 2 == 0:
            for l in lanes:
                s.op('O', l, 1 - k % 2)
        else:
            for l in lanes:
                if l:
                    s.op('W', 700)
                s.op('O', l, 1 - k % 2)
    for l in lanes:
        s.op('E', l)
    s.op('W', 20000)
    for l in lanes:
        lane_exp(s, l, corein='exact', eob=0)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'] += [('kwin', [l]) for l in lanes]
    s.expect['v61'] = dict(lanes=list(lanes), raw_only=False, min_raw=3, min_chan=3, sw=6)
    return s, H, step


SCN.update({'aoa4': scn_aoa, 'aoa4m': lambda a: scn_aoa(a, True), 'sw4': scn_sw4})


def check61(d, e, rep):
    """v6.1 output checks of lane v['lane'] (or of every lane in v['lanes'], names suffixed _<lane>), every run:
    packets well-formed; raw = the core feed after the 128 flush zeros at index W3 (exact), W3 = k x 347, W4 = dbfs
    code; channelizer W4 = dbfs code of the payload's whole frames; W3 increasing per type within a run; switch counters"""
    v = e['v61']
    if 'lanes' in v:
        for l in v['lanes']:
            check61_lane(d, v, l, lambda n, c, m, l=l: rep('%s_%d' % (n, l), c, m))
    else:
        check61_lane(d, v, v['lane'], rep)


def check61_lane(d, v, l, rep):
    cin = {}
    for ln in open(os.path.join(d, 'log_c%d.txt' % l)):
        f = ln.split()
        if f[0] == 'G':
            continue
        cin.setdefault(int(f[0]), []).append(int(f[1], 16))
    runs = sorted({int(ln.split()[0]) for ln in open(os.path.join(d, 'log_o%d.txt' % l))})
    nraw = nchan = 0
    bad = []
    for r in runs:
        pk = packets(d, l, r)
        feed = cin.get(r, [])[FL:]
        lr = lc = -1
        for i, p in enumerate(pk):
            m = p[0] >> 24
            if m == 0xA7:
                nraw += 1
                if len(p) != 352 or p[2] != 0xFEFFFFFF or p[0] & 0xFFFF or (p[4] & 0xFFFFFF) != 0xFFFFFF:
                    bad.append('run %d pkt %d raw shape len %d W2 %08x W4 %08x' % (r, i, len(p), p[2], p[4]))
                    continue
                ix = p[3]
                if ix % 347 or ix <= lr:
                    bad.append('run %d pkt %d raw W3 %d (previous %d)' % (r, i, ix, lr))
                lr = ix
                if feed[ix:ix + 347] != p[5:]:
                    bad.append('run %d pkt %d raw payload != core feed [%d:+347]' % (r, i, ix))
                mc = dbfs_code(sum(iq_pow(w) for w in p[5:]), 347)
                if (p[4] >> 24) != mc:
                    bad.append('run %d pkt %d raw W4 %02x model %02x' % (r, i, p[4] >> 24, mc))
            elif m == 0xA8:
                nchan += 1
                if v.get('raw_only'):
                    bad.append('run %d pkt %d channelizer packet in a raw-only run' % (r, i))
                ch = [c for c in range(16) if p[0] >> c & 1]
                k = len(ch)
                pl = len(p) - 8
                if not k or pl <= 0 or pl % k or len(p) > 352 or p[2] != 0x10000000:
                    bad.append('run %d pkt %d channelizer shape W2 %08x len %d' % (r, i, p[2], len(p)))
                    continue
                if p[3] <= lc:
                    bad.append('run %d pkt %d channelizer W3 %d not increasing (previous %d)' % (r, i, p[3], lc))
                lc = p[3]
                fr = pl // k
                cs = [0xFF] * 16
                for j, c in enumerate(ch):
                    cs[c] = dbfs_code(sum(iq_pow(p[8 + f * k + j]) for f in range(fr)), fr)
                w4 = [(cs[4 * i4] << 24) | (cs[4 * i4 + 1] << 16) | (cs[4 * i4 + 2] << 8) | cs[4 * i4 + 3] for i4 in range(4)]
                if p[4:8] != w4:
                    bad.append('run %d pkt %d channelizer W4..W7 %s model %s' % (r, i, ['%08x' % v for v in p[4:8]], ['%08x' % v for v in w4]))
            else:
                bad.append('run %d pkt %d unknown W0 %08x (len %d)' % (r, i, p[0], len(p)))
    rep('v61_packets', not bad and nraw >= v.get('min_raw', 0) and nchan >= v.get('min_chan', 0),
        'lane %d: %d raw + %d channelizer packets, every one whole and well-formed, raw == core feed at W3, W4 == model%s'
        % (l, nraw, nchan, '' if not bad else ' BAD (%d): %s' % (len(bad), bad[:4])))
    mode = {}
    for ln in open(os.path.join(d, 'sim.log')):
        if ln.startswith('SYNC MODE %d ' % l):
            f = ln.split()
            mode = {f[i]: int(f[i + 1]) for i in range(3, len(f) - 1, 2)}
    rep('v61_mode', mode.get('sw') == v['sw'] and mode.get('raw_disc') == 0 and mode.get('raw_disc_seen') == 0,
        'switches %s (expected %d), raw discards %s, channelizer packets drained %s'
        % (mode.get('sw'), v['sw'], mode.get('raw_disc'), mode.get('g_drained')))


# ---------------------------------------------------------------- checker
def parse_log(d):
    lanes = {}
    cfg = {}
    for ln in open(os.path.join(d, 'sim.log')):
        if ln.startswith('SYNC LANE '):
            f = ln.split()
            l = int(f[2])
            kv = {f[i]: f[i + 1] for i in range(3, len(f) - 1, 2)}
            lanes[l] = {k: int(v) for k, v in kv.items()}
        elif ln.startswith('SYNC DET '):
            f = ln.split()
            cfg.setdefault('det', {})[int(f[2])] = tuple(int(f[i + 1]) for i in range(3, len(f) - 1, 2))
        elif ln.startswith('SYNC END'):
            cfg['cycles'] = int(ln.split()[3])
        elif ln.startswith('TIMEOUT') or ln.startswith('BAD OP') or 'SCRIPT ended' in ln:
            cfg.setdefault('errors', []).append(ln.strip())
    return lanes, cfg


def core_in(d, l):
    """core input beats of the LAST run: list of 32-bit words"""
    runs = {}
    p = os.path.join(d, 'log_c%d.txt' % l)
    for ln in open(p):
        f = ln.split()
        if f[0] == 'G':
            runs[int(f[1])] = []
        else:
            runs.setdefault(int(f[0]), []).append(int(f[1], 16))
    if not runs:
        return 0, []
    k = max(runs)
    return k, runs[k]


def expected_core_in(e, l):
    """apply the time-gate rules of DESIGN.md 2 to lane l's packets queued for its LAST arm (and those still in
    flight from before it, which must all be discarded), then the resampler model, then the 128-zero flush"""
    arms = e['arms'][str(l)]
    if not arms:
        return None, None
    a = arms[-1]
    T = a['t']
    x, opened, ended, first, nstale, nnot = [], False, False, None, 0, 0
    for p in e['pk'][str(l)]:
        if p['arm'] < len(arms):
            continue                       # queued before the last arm (the scenarios drain the source before arming)
        if ended:
            continue
        if opened or (p['ht'] and p['time'] >= T):
            if not opened:
                first = p['time']
            opened = True
            x += e['stim_cache'][p['s']:p['s'] + p['n']]
            if p['eob']:
                ended = True
        else:
            if p['ht']:
                nstale += 1
            else:
                nnot += 1
    H = e['H']
    y, _ = M.resample([(s16(v >> 16), s16(v)) for v in x], H, e['step'])
    return [0] * FL + [pack(i, q) for i, q in y], dict(first=first, nstale=nstale, nnot=nnot)


def outs(d, l, run, gating):
    """core output beats of one run: data only at GATING = 0 (count_cycle's tlast depends on the rhythm), data + last +
    user at GATING = 1 with each packet's W0 (antenna) and W1 (LO) replaced by a placeholder -- they differ per lane by
    design and are checked separately (hdr_*)"""
    r, k = [], 0
    for ln in open(os.path.join(d, 'log_o%d.txt' % l)):
        f = ln.split()
        if int(f[0]) == run:
            if gating == 0:
                r.append(f[1])
            else:
                r.append(' '.join(['W%d' % k if k < 2 else f[1]] + f[2:]))
                k = 0 if f[2] == '1' else k + 1
    return r


def packets(d, l, run):
    pk, cur = [], []
    for ln in open(os.path.join(d, 'log_o%d.txt' % l)):
        f = ln.split()
        if int(f[0]) != run:
            continue
        cur.append(int(f[1], 16))
        if f[2] == '1':
            pk.append(cur)
            cur = []
    return pk


def cmd_check(a):
    d = a.dir
    e = json.load(open(os.path.join(d, 'expect.json')))
    e['stim_cache'] = [int(v, 16) for v in open(os.path.join(d, 'stim.hex'))]
    e['H'] = M.design_taps(e['r'])
    lanes, cfg = parse_log(d)
    gating = int(open(os.path.join(d, 'sim.log')).read().split('SYNC CONFIG GATING ')[1].split()[0])
    K, TMO = e.get('Keff', e.get('K', 8)), e.get('TMO', 65536)
    ok = True

    def rep(name, cond, text):
        nonlocal ok
        ok &= bool(cond)
        print('%s %s %s' % ('PASS' if cond else 'FAIL', name, text))

    rep('finish', 'cycles' in cfg and not cfg.get('errors'), 'cycles %s %s' % (cfg.get('cycles'), cfg.get('errors', '')))
    if 'cycles' not in cfg:
        print('RESULT FAIL')
        return 1
    grp = e['group']
    for l in grp:
        L, X = lanes[l], e['L'][str(l)]
        fl = dict(late=0, state=RUN, rel_cnt=1, rel_taken=1, eob=X.get('eob', 1), time_err=0, rst_seen=0, arm_ref=0, early=0,
                  ffull=0, mask_err=0, member_missing=0, up_stall=0, frame_err=0, g_order=0, g_disc=0)
        L['g_order'], L['g_disc'] = (L['gflags'] >> 1) & 1, (L['gflags'] >> 3) & 1   # gate: order error, packet discarded
        fl.update(X['flags'])
        exp, info = expected_core_in(e, l)
        run, got = core_in(d, l)
        if X['corein'] == 'exact':
            good = got == exp
        elif X['corein'] == 'prefix':
            good = len(got) > FL and got == exp[:len(got)] and len(got) < len(exp)
        else:                              # 'none': never released after its last arm -> no core input at all
            good = run == 0 and len(got) == 0 and L['fed'] == 0
        bad = next((i for i, (u, v) in enumerate(zip(got, exp)) if u != v), None)
        rep('corein_%d' % l, good, 'lane %d (%s) run %d: %d core input words, model %d (128 zeros + resampler model of '
            'the samples the time gate must pass)%s' % (l, X['corein'], run, len(got), len(exp),
                                                         '' if good else ' first difference at %s' % bad))
        if 'runs' in X:
            rep('runs_%d' % l, L['runs'] == X['runs'], 'runs %d (expected %d)' % (L['runs'], X['runs']))
        if X['corein'] != 'none':
            rep('vita_%d' % l, L['vita_first'] == info['first'] and L['vita_ok'] == 1,
                'vita_first %d (model %d: the first packet with has_time and time >= T), vita_ok %d'
                % (L['vita_first'], info['first'], L['vita_ok']))
        ns, nn = min(info['nstale'], 65535), min(info['nnot'], 65535)      # 16-bit counters saturate
        rep('drops_%d' % l, L['stale'] == ns and L['notime'] == nn,
            'stale %d / notime %d (model %d / %d, saturating at 65535)' % (L['stale'], L['notime'], info['nstale'], info['nnot']))
        rep('guards_%d' % l, L['v_rst'] == 0 and L['v_settle'] == 0 and L['v_hold'] == 0 and L['unstable'] == 0
            and L['v_cfg'] == 0 and L['xdet'] == 0 and L['xio'] == 0,
            'core input offered in reset %d / in settle %d / during the PFB tap config %d, resampler input in the arm '
            'hold %d, unstable source %d, X in the detector state %d / in a core input or output beat %d'
            % (L['v_rst'], L['v_settle'], L['v_cfg'], L['v_hold'], L['unstable'], L['xdet'], L['xio']))
        trel_ok = (L['t_rel'] == L['tb_rel']) if fl['rel_taken'] else (L['t_rel'] == 0)
        rep('release_%d' % l, L['rel_cnt'] == fl['rel_cnt'] and trel_ok and L['late'] == fl['late']
            and L['state'] == fl['state'],
            'release pulses %d (exp %d), t_rel %d (testbench %d; 0 if the lane must not take it), late %d (exp %d), '
            'state %d (exp %d)'
            % (L['rel_cnt'], fl['rel_cnt'], L['t_rel'], L['tb_rel'], L['late'], fl['late'], L['state'], fl['state']))
        # t_go: the lane starts on the first clock after its release where it is settled; 0 if not released since the arm
        tgo = max(L['t_rel'] + 1, L['t_set']) if fl['rel_taken'] and fl['state'] == RUN else None
        rep('tgo_%d' % l, (L['t_go'] == tgo) if tgo is not None else (L['t_go'] == 0 or fl['state'] != RUN or not fl['rel_taken']),
            't_go %d (expected %s = max(t_rel + 1, settled %d))' % (L['t_go'], tgo, L['t_set']))
        rep('lvlmax_%d' % l, L['lvl_max'] == L['lvmax'], 'hold FIFO max level %d (testbench %d)' % (L['lvl_max'], L['lvmax']))
        eo = int(fl['state'] == RUN and not fl['eob'] and X['corein'] != 'none')
        rep('open_%d' % l, L['open'] == eo, 'gate_open %d (expected %d: RUN, no EOB)' % (L['open'], eo))
        if X.get('load', 1):
            rep('load_%d' % l, L['tw_cnt'] == 8224 and L['tw_err'] == 0 and L['tw_sum'] == e['twsum'],
                'tw_cnt %d tw_err %d tw_sum %d (host %d)' % (L['tw_cnt'], L['tw_err'], L['tw_sum'], e['twsum']))
        else:
            rep('load_%d' % l, L['tw_cnt'] == 0 and L['tw_err'] == 0, 'no load: tw_cnt %d tw_err %d' % (L['tw_cnt'], L['tw_err']))
        ncr = 1 + len(e['arms'][str(l)]) + e['nsoft'][str(l)] + e['nhard']
        rep('crst_%d' % l, L['crst'] == ncr, 'core reset pulses %d (power-up 1 + accepted arms %d + wrapper soft resets %d '
            '+ hard resets %d = %d)' % (L['crst'], len(e['arms'][str(l)]), e['nsoft'][str(l)], e['nhard'], ncr))
        keys = ('eob', 'time_err', 'rst_seen', 'arm_ref', 'early', 'ffull', 'mask_err', 'member_missing', 'up_stall', 'frame_err',
                'g_order', 'g_disc')
        rep('flags_%d' % l, all(L[k] == fl[k] for k in keys),
            ' '.join('%s %d%s' % (k, L[k], '' if L[k] == fl[k] else '(exp %d)' % fl[k]) for k in keys))
    for t in e['timing']:
        kind = t[0]
        if kind in ('kwin', 'tmo'):
            g = t[1]
            for l in g:                    # ready = ARMED, FIFO not empty, settled: first ready clock from first principles
                if lanes[l]['t_rdy']:
                    want = max(lanes[l]['t_first'] + 1, lanes[l]['t_set'])
                    rep('ready_%d' % l, lanes[l]['t_rdy'] == want and lanes[l]['t_set'] > 0,
                        'lane %d first ready at %d = max(first write %d + 1, settled %d)'
                        % (l, lanes[l]['t_rdy'], lanes[l]['t_first'], lanes[l]['t_set']))
            rl = [l for l in g if e['L'][str(l)]['flags'].get('rel_taken', 1)]
            tr = {lanes[l]['t_rel'] for l in rl}
        if kind == 'kwin':
            tf = max(lanes[l]['t_rdy'] for l in g)
            ta = {lanes[l]['t_all'] for l in g}
            rep('kwin_%s' % '_'.join(map(str, g)), all(lanes[l]['t_rdy'] for l in g) and ta == {tf + 1}
                and tr == {tf + K},
                'group %s: AND high at %s (= last first-ready %d + 1), released at %s (= + K - 1, K %d)'
                % (g, sorted(ta), tf, sorted(tr), K))
        elif kind == 'tmo':
            tmo = t[2]
            tf = min(lanes[l]['t_rdy'] for l in g if lanes[l]['t_rdy'] > 0)
            rep('tmo_%s' % '_'.join(map(str, g)), tr == {tf + tmo},
                'lanes %s released at %s (= first ready %d + TMO %d)' % (rl, sorted(tr), tf, tmo))
        elif kind == 'kedge':              # released on the K edge although a member left: last first-ready + K
            g = t[1]
            tf = max(lanes[l]['t_rdy'] for l in g)
            trk = {lanes[l]['t_rel'] for l in g if e['L'][str(l)]['flags'].get('rel_taken', 1)}
            rep('kedge_%s' % '_'.join(map(str, g)), trk == {tf + K},
                'released at %s (= last first-ready %d + K %d: a halt on the decision clock is too late)' % (sorted(trk), tf, K))
        elif kind == 'fill':
            l, tmo = t[1], t[2]
            rep('fill_%d' % l, 1024 <= lanes[l]['lvl_rel'] <= 1027 and lanes[l]['t_rel'] < lanes[l]['t_rdy'] + tmo,
                'lane %d: released at %d with the hold FIFO at %d (half full 1024 + the 3-clock trigger path; TMO %d '
                'not reached)' % (l, lanes[l]['t_rel'], lanes[l]['lvl_rel'], tmo))
        elif kind == 'released':
            rep('released_%d' % t[1], lanes[t[1]]['state'] == RUN and lanes[t[1]]['rel_cnt'] >= 1, 'lane %d released' % t[1])
        elif kind == 'differ':
            rep('independent_%d_%d' % (t[1], t[2]), lanes[t[1]]['t_rel'] != lanes[t[2]]['t_rel'],
                'MON lanes released independently: %d / %d' % (lanes[t[1]]['t_rel'], lanes[t[2]]['t_rel']))
        elif kind == 'inside_k':
            g, k = t[1], t[2]
            tr = {lanes[l]['t_rel'] for l in g}
            ta = min(lanes[l]['t_all'] for l in g)
            rep('one_release_%s' % '_'.join(map(str, g)), len(tr) == 1 and min(tr) < ta + k - 1
                and all(lanes[l]['rel_cnt'] == 1 for l in g),
                'timeout inside the K window: one release at %s (K window would end at %d), pulses %s'
                % (sorted(tr), ta + k - 1, [lanes[l]['rel_cnt'] for l in g]))
    for g in e['same_out']:
        # GATING 0: the PFB sample memory is not cleared by a reset; the flush zeros (z per lane = leading zero samples
        # of the run's core input, at most 128) push the old content out, so the z / 2 frames (2 z words at M = 4)
        # they produce carry it and differ between lanes with different old streams. Compared from the first frame
        # whose PFB window holds a new sample. A lane without the flush (z 0) is compared from word 0. GATING 1: whole
        # output (the detector's 256-frame warm-up covers the flush frames).
        o, sk = [], []
        for l in g:
            z = 0
            if gating == 0:
                for w in core_in(d, l)[1][:FL + 1]:
                    if w != 0 or z == FL:
                        break
                    z += 1
            sk.append(2 * z)
            o.append(outs(d, l, lanes[l]['runs'], gating)[2 * z:])
        rep('same_out_%s' % '_'.join(map(str, g)), all(v == o[0] for v in o) and len(o[0]) > 0 and len(set(sk)) == 1,
            'final-run core output identical on lanes %s (%s words each%s; GATING %d: %s)'
            % (g, [len(v) for v in o], ', from word %s = the first frame with a new sample' % sk if gating == 0 else '',
               gating, 'data' if gating == 0 else 'data + last + user'))
    if gating == 1:
        det = cfg.get('det', {})
        for g in e['same_out']:
            dv = [det.get(l) for l in g]
            rep('det_%s' % '_'.join(map(str, g)), all(v == dv[0] for v in dv) and dv[0] is not None,
                'detector state (P, current and previous floor minima, 4 channels) identical on lanes %s%s'
                % (g, '' if all(v == dv[0] for v in dv) else ' DIFFER: %s' % [v[:4] for v in dv]))
        for l in sorted({l for g in e['same_out'] for l in g}):
            a_ = e['arms'][str(l)][-1]
            pk = packets(d, l, lanes[l]['runs'])
            w0 = (0xA8 << 24) | (a_['ant'] << 16)
            badp = [p[:2] for p in pk if len(p) < 9 or p[0] & 0xFFFF0000 != w0 or not p[0] & 0xFFFF or p[1] != a_['lo']]
            rep('hdr_%d' % l, len(pk) > 0 and not badp,
                'lane %d final run: %d packets, every W0 == %08x and W1 == LO %08x of its last arm%s'
                % (l, len(pk), w0, a_['lo'], '' if not badp else ' BAD %s' % badp[:3]))
    for l in e.get('need_ghold', []):
        rep('ghold_%d' % l, lanes[l]['ghold'] > 0, 'gate_hold was high %d clocks (the hold path was exercised)' % lanes[l]['ghold'])
    for l, runs in (e.get('pkt', {}) if gating == 1 else {}).items():
        l = int(l)
        for r, (lo, ant) in enumerate(runs, start=1):
            pk = packets(d, l, r)
            w0 = (0xA8 << 24) | (ant << 16)
            badp = [p[:2] for p in pk if len(p) < 9 or p[0] & 0xFFFF0000 != w0 or not p[0] & 0xFFFF or p[1] != lo]
            rep('pkt_%d_run%d' % (l, r), len(pk) > 0 and not badp,
                'run %d: %d packets, every W0 == %08x and W1 == LO %08x%s' % (r, len(pk), w0, lo, '' if not badp else ' BAD %s' % badp[:3]))
    if 'v61' in e:
        check61(d, e, rep)
    print('RESULT', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


def cmd_cmp(a):
    """final-run core output of lane --lane identical across run directories"""
    o = []
    for d in a.dirs:
        lanes, _ = parse_log(d)
        g = int(open(os.path.join(d, 'sim.log')).read().split('SYNC CONFIG GATING ')[1].split()[0])
        o.append(outs(d, a.lane, lanes[a.lane]['runs'], g))
    same = all(v == o[0] for v in o) and len(o[0]) > 0
    print('%s cmp lane %d: final-run core output identical across %d runs (%s words)'
          % ('PASS' if same else 'FAIL', a.lane, len(o), [len(v) for v in o]))
    return 0 if same else 1


def cmd_gen(a):
    a.cad = [int(v) for v in a.cad.split(',')]
    s, H, step = SCN[a.scn](a)
    s.expect['r'] = a.r
    s.write(a.dir, H, step, a.extra)


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('gen')
    p.add_argument('--scn', default='df'); p.add_argument('--dir'); p.add_argument('--cad', default='1,1,1,1')
    p.add_argument('--r', type=float, default=0.8137); p.add_argument('--n', type=int, default=3)
    p.add_argument('--npk', type=int, default=16); p.add_argument('--same', type=int, default=1)
    p.add_argument('--seed', type=int, default=1); p.add_argument('--extra', default='')
    p.add_argument('--old', default='rand'); p.add_argument('--swgap', type=int, default=1400)
    p = sp.add_parser('check')
    p.add_argument('--dir')
    p = sp.add_parser('cmp')
    p.add_argument('--lane', type=int, default=0); p.add_argument('dirs', nargs='+')
    a = ap.parse_args()
    if a.cmd == 'gen':
        cmd_gen(a)
    elif a.cmd == 'cmp':
        sys.exit(cmd_cmp(a))
    else:
        sys.exit(cmd_check(a))


if __name__ == '__main__':
    main()
