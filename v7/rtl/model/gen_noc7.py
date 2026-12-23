"""v7 (2026-12-23): the v6.1 wrapper scenarios for noc_block_channelizer_v7 (NOC_ID / VERSION of v7, fcap reset 344, 512 flush
zeros, 16-bit masks in RB_STATUS, packets W0 A8 + ant + mask, 8 header words). v6.1 text below.
v6.1 copy of v6/rtl/noc/model/gen_noc.py (VERSION map 2, fcap reset 347, SR_MODE / RB_MODE 160 + scenario
mode, packet check for A6 channelizer and A7 raw packets). v6 block 7: scenario generator + checker for tb/tb_noc.sv (DESIGN.md revision 4, section 6).

  gen_noc.py gen   --scn NAME --dir D [--seed S]     script.txt, stim.hex, taps.hex, plusargs.txt, expect.json
  gen_noc.py check --dir D                           reads the logs, prints PASS / FAIL lines and RESULT

Expectations come from the design text and the models (time gate of block 6 DESIGN.md 2, resampler model of block 5),
never from the RTL: readbacks are checked field by field against the register model below, the core input against
128 zeros + the resampler model of exactly the samples the time gate must pass, every CHDR packet leaving the wrapper
against the core's output beats, the release edge against the testbench's own ready events.
"""
import argparse, json, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
_V6 = os.path.join(HERE, '..', '..', '..', 'v6', 'rtl')
sys.path.insert(0, os.path.join(_V6, 'resamp', 'model'))
sys.path.insert(0, os.path.join(_V6, 'v61', 'model'))
FL = 512                                                       # flush zeros after a release
import dbfs_model as DB                                         # noqa: E402  (v6.1 W4 code)
import resamp_model as M                                       # noqa: E402

OP = dict(W=1, R=2, Q=3, C=4, P=5, E=6, RST=7, F=8, X=9, Z=10, U=11, RS=12, TL=13, COLL=14, PORTS=15, QUIET=16,
          CLR=18, STAT=19)
IDLE, ARMED, RUN = 0, 1, 2
S_PK = 364
NEW0, OLD0, ZERO0, SAT0 = 100_000, 10_000, 200_000, 150_000
ONES64 = (1 << 64) - 1

# settings registers: name -> (address, width, reset (lane l))
REG = dict(thr=(137, 16, 2033), fcap=(138, 9, 344), win=(140, 12, 818), lo=(144, 32, 0), ant=(145, 8, None),
           step=(146, 32, 0), t_lo=(147, 32, 0xFFFFFFFF), t_hi=(148, 32, 0xFFFFFFFF), ntick=(149, 16, 0),
           gmask=(150, 4, None), k=(157, 4, 8), tmo=(158, 20, 65536), tw_ptr=(154, 14, 0))
SR_SOFT, SR_ARM, SR_HALT, SR_TDONE, SR_TW_DATA, SR_BCAST, SR_CLRF = 139, 151, 152, 153, 155, 156, 159
SR_MODE = 160                       # v6.1: 1 = raw requested
RB = dict(num_taps=128, status=131, frame_count=134, inst=136, fft_max=137, pfb_msb=138, fault=141, version=142,
          sync=144, t_first=145, t_rel=146, t_go=147, vita_first=148, cnt=149, rs=150, tw_sum=151, cfg0=152, cfg1=153,
          t_used=154, cfg2=155, sync2=156, used=157, used2=158, t_start=159, mode=160)
VERSION = 0x5637001000000001
NOC_ID = 0x56374348414E3136
SYNC_BITS = ['state0', 'state1', 'gate_open', 'vita_ok', 'late', 'early', 'rst_seen', 'arm_ref', 'eob', 'time_err',
             'ffull', 'mask_err', 'member_missing', 'ready', 'fill', 'quiet']


def pack(i, q):
    return ((i & 0xFFFF) << 16) | (q & 0xFFFF)


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def tw_checksum(taps):
    tsum = 0
    for r, row in enumerate(taps):
        for j, t in enumerate(row):
            tsum = ((((tsum << 1) | (tsum >> 31)) & 0xFFFFFFFF) + (((r * 32 + j) << 18) ^ (t & 0xFFFFFFFF))) & 0xFFFFFFFF
    return tsum


class Lane:
    def __init__(self, l):
        self.l = l
        self.reg = {k: (v[2] if v[2] is not None else (l if k == 'ant' else 1 << l)) for k, v in REG.items()}
        self.t_lo_w = self.t_hi_w = 0
        self.load = 0
        self.bcast = 0
        self.arms = []           # accepted arms: dict(T, n, lo, ant, gmask, load, step)
        self.pk = []             # queued packets: dict(ht, eob, time, n, s, epoch)


class Scn:
    def __init__(self, a):
        self.a = a
        rng = np.random.default_rng(a.seed)
        self.stim = [0] * 262144
        old = rng.normal(0, 4000, 60_000).round().clip(-32768, 32767).astype(int)
        for k in range(30_000):
            self.stim[OLD0 + k] = pack(int(old[2 * k]), int(old[2 * k + 1]))
        r2 = np.random.default_rng(5)
        n = np.arange(25_000)
        tone = (12000 * np.exp(2j * np.pi * 0.2 * n)).round()
        for k in range(60_000):          # per 30,000: 3,000 of near-silence (the detector's floor), then a tone (ch1)
            if k % 30_000 < 3000:
                self.stim[NEW0 + k] = pack(int(r2.normal(0, 30)), int(r2.normal(0, 30)))
            else:
                self.stim[NEW0 + k] = pack(int(tone[k % 25_000].real), int(tone[k % 25_000].imag))
        for k in range(8000):            # SAT0: the NEW0 content with a full-scale step (-FS for 200, +FS for 200):
            self.stim[SAT0 + k] = self.stim[NEW0 + k]   # the real taps' overshoot saturates the resampler output
        for k in range(3500, 3900):
            v = -32767 if k < 3700 else 32767
            self.stim[SAT0 + k] = pack(v, v)
        self.lines = []
        self.nstat = {0: 0, 2: 0}
        self.nrel = {0: 0, 2: 0}          # accepted arms since the start (each scenario releases every accepted arm it checks)
        self.L = {0: Lane(0), 2: Lane(2)}
        self.reads = []                  # one entry per R / RS op, in script order
        self.checks = {}
        self.r = 1.0
        self.H = M.identity_taps()       # the resampler's power-up INIT (block 5)
        self.loaded = None               # taps of a load through lane 0 (file taps.hex)

    # ---------------------------------------------------------------- script ops
    def op(self, name, *a):
        if name == 'STAT':
            self.nstat[a[0]] += 1
        self.lines.append('%d %s' % (OP[name], ' '.join(str(int(v)) for v in a)))

    def w(self, l, addr, data):
        """settings write; the register model follows (the lane's own state is not modelled here)"""
        L = self.L[l]
        self.op('W', l, addr, data & 0xFFFFFFFF)
        for k, (ad, wd, _) in REG.items():
            if ad == addr:
                L.reg[k] = data & ((1 << wd) - 1)
                if k == 't_lo':
                    L.t_lo_w = 1
                if k == 't_hi':
                    L.t_hi_w = 1
        if addr == SR_ARM:
            L.load = data & 1
        if addr == SR_TW_DATA:
            L.reg['tw_ptr'] = (L.reg['tw_ptr'] + 1) & 0x3FFF

    def set(self, l, **kw):
        for k, v in kw.items():
            if k == 'T':
                self.w(l, REG['t_lo'][0], v & 0xFFFFFFFF)
                self.w(l, REG['t_hi'][0], v >> 32)
            else:
                self.w(l, REG[k][0], v)

    def arm(self, l, load=0, accepted=True):
        L = self.L[l]
        self.w(l, SR_ARM, load)
        if accepted:
            T = ((L.reg['t_hi'] << 32) | L.reg['t_lo']) if (L.t_lo_w and L.t_hi_w) else ONES64
            L.arms.append(dict(T=T, n=L.reg['ntick'], lo=L.reg['lo'], ant=L.reg['ant'], gmask=L.reg['gmask'],
                               load=load, step=L.reg['step']))
            L.reg['t_lo'] = L.reg['t_hi'] = 0xFFFFFFFF
            L.t_lo_w = L.t_hi_w = 0
            self.nrel[l] += 1

    def run_check(self, key, group, K=8, **kw):
        """the run just proven: per lane its accepted-arm index and its run number (the bench counts core releases)"""
        self.checks[key] = dict(group=list(group), K=K, ai={str(l): len(self.L[l].arms) - 1 for l in group},
                                rn={str(l): self.nrel[l] for l in group}, **kw)

    def rd(self, l, name, exp=None, mask=ONES64, desc=''):
        self.op('R', l, RB[name])
        self.reads.append(dict(l=l, addr=RB[name], name=name, exp=exp, mask=mask, desc=desc))

    def rds(self, l, addr, exp=None, desc=''):
        self.op('RS', l, addr)
        self.reads.append(dict(l=l, addr=addr, name='shell%d' % addr, exp=exp, mask=ONES64, desc=desc, shell=1))

    def q(self, l, ht, eob, time, n, sidx):
        L = self.L[l]
        L.pk.append(dict(ht=ht, eob=eob, time=time, n=n, s=sidx, epoch=len(L.arms)))
        self.op('Q', l, ht, eob, time, n, sidx)

    def burst(self, l, t0, N, S, npk, sidx, eob_last=True, last_n=None):
        for k in range(npk):
            n = last_n if (last_n and k == npk - 1) else S
            self.q(l, 1, int(eob_last and k == npk - 1), t0 + k * N * S, n, sidx + k * S)

    # ---------------------------------------------------------------- expected readbacks from the register model
    def cfg(self, l):
        L = self.L[l]; g = L.reg
        cfg0 = g['lo'] | g['ant'] << 32 | g['gmask'] << 40 | g['k'] << 44 | L.load << 48 | L.bcast << 49
        cfg1 = g['step'] | g['ntick'] << 32 | g['fcap'] << 48
        cfg2 = g['thr'] | g['win'] << 16 | g['tmo'] << 32
        tst = g['t_hi'] << 32 | g['t_lo']
        return dict(cfg0=cfg0, cfg1=cfg1, cfg2=cfg2, t_start=tst)

    def rd_cfg(self, l, desc):
        c = self.cfg(l)
        for k in ('cfg0', 'cfg1', 'cfg2', 't_start'):
            self.rd(l, k, c[k], desc=desc)
        self.rd(l, 'rs', self.L[l].reg['tw_ptr'] << 48, mask=0x3FFF << 48, desc=desc + ' (tw pointer)')
        self.op('PORTS', l)
        self.checks.setdefault('ports', []).append(dict(l=l, g=dict(self.L[l].reg), desc=desc))

    def write(self, d):
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, 'script.txt'), 'w').write('\n'.join(self.lines) + '\n')
        open(os.path.join(d, 'stim.hex'), 'w').write(''.join('%08x\n' % v for v in self.stim))
        taps = self.loaded if self.loaded is not None else M.identity_taps()
        open(os.path.join(d, 'taps.hex'), 'w').write(''.join('%07x\n' % (t & 0x1FFFFFF) for row in taps for t in row))
        open(os.path.join(d, 'plusargs.txt'), 'w').write(
            '-testplusarg SCRIPT=script.txt -testplusarg STIM=stim.hex -testplusarg TAPS=taps.hex -testplusarg OUT=log\n')
        e = dict(reads=self.reads, checks=self.checks, scn=self.a.scn,
                 lanes={str(l): dict(arms=L.arms, pk=L.pk) for l, L in self.L.items()},
                 H=[[int(t) for t in row] for row in self.H], twsum=tw_checksum(taps),
                 Hload=None if self.loaded is None else [[int(t) for t in row] for row in self.loaded],
                 stim_new=self.stim)
        json.dump(e, open(os.path.join(d, 'expect.json'), 'w'))


# ---------------------------------------------------------------- scenarios
def scn_regs(s):
    """items 1-3: identity, constants, every register's reset value, alternating patterns + all ones + 0 on each
    register (every readback field and the value at the lane / controller ports), BCAST while not pending, unknown
    addresses (read: default word; write: nothing changes, the command path keeps answering)"""
    for l in (0, 2):
        s.rds(l, 0, NOC_ID, 'noc_shell RB_NOC_ID')
        s.rd(l, 'version', VERSION)
        s.rd(l, 'inst', l)
        s.op('STAT', l)
        for k in ('num_taps', 'fft_max', 'pfb_msb'):
            s.rd(l, k, None, desc='const')
        s.rd(l, 'sync', 0, mask=0x1FFFFFFF & ~(1 << 15), desc='reset')    # quiet [15] depends on the time since reset
        s.rd(l, 't_used', ONES64, desc='reset')
        s.rd(l, 'used', 0); s.rd(l, 'used2', 0)
        s.rd(l, 'fault', 0)
        s.rd(l, 'sync2', 0, mask=0xFFFF3F00, desc='reset (clr counters: the connect clears)')
        s.rd_cfg(l, 'reset values')
        s.rd(l, 'mode', 0, desc='reset: channelizer (MON + channelizer at power-up)')
    for l in (0, 2):
        for k, (ad, wd, _) in REG.items():
            for v in (0xFFFFFFFF, 0x55555555, 0xAAAAAAAA, 0):
                s.w(l, ad, v)
                s.rd_cfg(l, '%s <- %08x' % (k, v))
        s.w(l, SR_BCAST, 1)               # not pending: dropped
        s.rd(l, 'cfg0', 0, mask=1 << 49, desc='BCAST written while no load is pending reads 0')
        s.rd(l, 'version', VERSION, desc='after the BCAST write')
        s.op('R', l, 200); s.reads.append(dict(l=l, addr=200, name='unknown', exp=0x0BADC0DE0BADC0DE, mask=ONES64, desc='address 200'))
        for ad in (129, 130, 131, 132, 133, 134, 135, 141, 142, 143, 161, 200, 255):
            s.op('W', l, ad, 0xDEADBEEF)
        s.rd_cfg(l, 'after writes to unused addresses')
        s.rd(l, 'version', VERSION, desc='command path still answers')
        s.rd(l, 'mode', 0, desc='writes to 161 / 200 / 255 leave SR_MODE alone')
    for l in (0, 2):                      # SR_MODE on an IDLE lane: only bit 0 is kept; own gmask -> accepted at once
        s.set(l, gmask=1 << l)
        s.w(l, SR_MODE, 0xFFFFFFFE)
        s.rd(l, 'mode', 0, mask=0xFFFFFFFF, desc='0xFFFFFFFE: bit 0 only -> 0')
        s.w(l, SR_MODE, 1)
        s.op('C', 20)
        s.rd(l, 'mode', 1 << 16 | 3, mask=0xFFFFFFFF, desc='raw requested + active, 1 switch (no packet in flight)')
        s.w(l, SR_MODE, 0)
        s.op('C', 20)
        s.rd(l, 'mode', 2 << 16, mask=0xFFFFFFFF, desc='back: 2 switches')
        s.set(l, gmask=5)                 # DF group: raw refused (and the refusal reads back)
        s.w(l, SR_MODE, 1)
        s.op('C', 20)
        s.rd(l, 'mode', 2 << 16 | 5, mask=0xFFFFFFFF, desc='gmask 5: requested, refused, not active')
        s.set(l, gmask=1 << l)            # refusal lifted by the live gmask -> active
        s.op('C', 20)
        s.rd(l, 'mode', 3 << 16 | 3, mask=0xFFFFFFFF, desc='own gmask again: active, 3 switches')
        s.w(l, SR_MODE, 0)
        s.op('C', 20)
        s.rd(l, 'mode', 4 << 16, mask=0xFFFFFFFF, desc='channelizer again, 4 switches')
    s.op('X')


def prerun(s, lanes, N, T):
    for l in lanes:
        s.burst(l, T - 4_000_000 + 1, N, S_PK, 2, OLD0 + 1000 * l)
    for l in lanes:
        s.op('E', l)
    s.op('C', 1500)


def scn_df(s, K2=10):
    """item 8 (+ 6): a DF pair end to end through the crossbar, identity taps, r 1.0, N 3: stale timed packets and an
    untimed packet after the arm, then a timed burst from T + 1 ending in an ODD-length EOB packet; second run with
    K = K2 on lane 0's register (the controller takes K / TMO from lane 0)"""
    N, T, T2 = 3, 10_000_000, 60_000_000
    lanes = (0, 2)
    prerun(s, lanes, N, T)
    for l in lanes:
        s.set(l, lo=0x0D4B82D7 + l, ant=0x40 + l, ntick=N, gmask=5, T=T)
    for l in lanes:
        s.arm(l)
        s.op('C', 300)
    for l in lanes:                       # stale + untimed after the arm
        s.burst(l, T - 2_000_000 + 1, N, S_PK, 2, OLD0 + 3000 + 1000 * l, eob_last=False)
        s.q(l, 0, 0, 0, 100, OLD0 + 9000)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, 32, NEW0, last_n=S_PK - 1)   # v7: 14 -> 32 (a 1:16 channel has 4 x fewer frames)
    for l in lanes:
        s.op('E', l)
    s.op('C', 3000)
    for l in lanes:
        s.op('QUIET', l)
    s.run_check('run1', [0, 2], K=8)
    for l in lanes:
        prove(s, l)
    # run 2: halt, drain, K on lane 0, re-arm (T must be written again)
    for l in lanes:
        s.w(l, SR_HALT, 1)
    for l in lanes:
        s.op('QUIET', l)
    s.op('C', 1500)
    s.set(0, k=K2)
    for l in lanes:
        s.set(l, T=T2, lo=0x01020304 + l, fcap=115)       # 3 channels x 115 frames + 3 = 348 words: even packets
        s.arm(l)
        s.op('C', 200)
    for l in lanes:
        s.burst(l, T2 + 1, N, S_PK, 10, NEW0)
    s.op('Z', 0, 1500)
    s.rd(0, 'frame_count', None, desc='mid run 2')
    for l in lanes:
        s.op('E', l)
    s.op('C', 3000)
    for l in lanes:
        s.op('QUIET', l)
    s.run_check('run2', [0, 2], K=K2)
    for l in lanes:
        prove(s, l)
        s.op('STAT', l)
        s.rd(l, 'status', None, desc='status'); s.rd(l, 'frame_count', None, desc='end')
        s.rd(l, 'fault', 0)
    s.checks['packets'] = [0, 2]
    s.op('X')


def prove(s, l):
    """the proof readbacks of a lane's run (checked against the model / events by the checker), then the lane's live
    status at the same (quiet) moment"""
    for k in ('sync', 't_first', 't_rel', 't_go', 'vita_first', 't_used', 'used', 'used2', 'sync2', 'rs'):
        s.rd(l, k, None, desc='proof')
    s.checks.setdefault('prove_stat', {}).setdefault(str(l), []).append(s.nstat[l])
    s.op('STAT', l)


def scn_mode(s):
    """v6.1: run 1 = lane 0 alone in MON (gmask own bit), identity taps, N 3: SR_MODE 1 mid-stream, 0 later -> A6 and A7
    packets, every one whole, == the core beats, raw payload == the core input at W3; run 2 = DF pair (gmask 5) with
    SR_MODE 1 written before the arm -> refused, every packet A6; RB_MODE read back after each run"""
    N, T, T2 = 3, 10_000_000, 60_000_000
    prerun(s, (0, 2), N, T)
    s.set(0, T=T, ntick=N, gmask=1, lo=0x0A0B0C0D, ant=3)
    s.arm(0)
    s.op('C', 300)
    s.burst(0, T + 1, N, S_PK, 30, NEW0)
    s.op('Z', 0, 2500)
    s.w(0, SR_MODE, 1)
    s.op('Z', 0, 6500)
    s.w(0, SR_MODE, 0)
    s.op('E', 0)
    s.op('C', 3000)
    s.op('QUIET', 0)
    s.rd(0, 'mode', 2 << 16, mask=0xFFFFFFFFFFFF, desc='run 1 end: channelizer, 2 switches, 0 raw discards')
    s.run_check('run1', [0], K=8)
    prove(s, 0)
    s.w(0, SR_HALT, 1)
    s.op('QUIET', 0)
    s.op('C', 1500)
    for l in (0, 2):
        s.set(l, T=T2, ntick=N, gmask=5, lo=0x01020304 + l, ant=l)
    s.w(0, SR_MODE, 1)
    for l in (0, 2):
        s.arm(l, load=0)
        s.op('C', 200)
    for l in (0, 2):
        s.burst(l, T2 + 1, N, S_PK, 32, NEW0)                   # v7: 12 -> 32
    for l in (0, 2):
        s.op('E', l)
    s.op('C', 3000)
    for l in (0, 2):
        s.op('QUIET', l)
    s.rd(0, 'mode', 2 << 16 | 5, mask=0xFFFFFFFFFFFF, desc='DF: raw requested + refused, not active, still 2 switches')
    s.run_check('run2', [0, 2], K=8)
    for l in (0, 2):
        prove(s, l)
    s.checks['packets'] = [0, 2]
    s.checks['raw_runs'] = {'0': [1]}
    s.op('X')


SCN = dict(regs=scn_regs, df=scn_df, mode=scn_mode)



def sync_exp(**kw):
    """expected RB_SYNC bits (value, mask) for the named single bits; state given separately"""
    v = m = 0
    for k, b in kw.items():
        if k == 'state':
            v |= b; m |= 3
        else:
            i = SYNC_BITS.index(k); v |= b << i; m |= 1 << i
    return v, m


def rsync(s, l, desc, **kw):
    v, m = sync_exp(**kw)
    s.rd(l, 'sync', v, mask=m, desc=desc)


def scn_flags1(s):
    """item 4 (a): arm / refused arm / halt / soft reset / mask_err / arm_quiet / ld_pending; the T rules: a refused
    arm does not consume T, an arm without T or with one half latches all ones (nothing passes, even a packet time
    above 2^32), the shadows keep what the arm latched"""
    N, T1, T2 = 3, 10_000_000, 20_000_000
    l = 0
    s.op('C', 1500)
    rsync(s, l, 'idle, quiet', state=IDLE, quiet=1)
    s.set(l, T=T1, ntick=N, gmask=1, lo=0x11111111, ant=7)
    s.arm(l, load=1)
    rsync(s, l, 'armed, load pending', state=ARMED, quiet=0, arm_ref=0)
    s.rd(l, 'sync', 1 << 28, mask=1 << 28, desc='ld_pending')
    s.rd(l, 't_start', ONES64, desc='T registers back to all ones after the arm')
    s.rd(l, 'sync2', 0, mask=3 << 10, desc='T written bits cleared by the arm')
    s.set(l, T=T2)
    s.rd(l, 'sync2', 3 << 10, mask=3 << 10, desc='both T halves written')
    s.arm(l, load=0, accepted=False)               # ARMED: refused
    rsync(s, l, 'second arm refused', state=ARMED, arm_ref=1)
    s.set(l, lo=0x22222222, ant=9)                 # later writes do not change the shadows
    s.rd(l, 'used', 0x11111111 | 7 << 32 | 1 << 40 | 1 << 48, desc='shadows of the accepted arm')
    s.rd(l, 't_used', T1)
    s.w(l, SR_HALT, 1)
    rsync(s, l, 'halt -> IDLE, no rst_seen', state=IDLE, rst_seen=0)
    s.op('C', 1200)
    s.arm(l, load=0)                               # accepted, T2 still in the registers (the refused arm kept it)
    s.rd(l, 't_used', T2, desc='a refused arm does not consume T')
    s.w(l, SR_SOFT, 1)
    rsync(s, l, 'soft reset while ARMED -> IDLE + rst_seen', state=IDLE, rst_seen=1)
    s.op('C', 1200)
    s.arm(l, load=0)                               # no T written since the last arm
    s.rd(l, 't_used', ONES64, desc='arm without T: all ones')
    s.q(l, 1, 0, (1 << 33) + 5, 50, NEW0)          # a timed packet far above 2^32: still stale
    s.op('E', l); s.op('C', 300)
    s.rd(l, 'sync', 1 << 32 | ARMED, mask=0xFFFF << 32 | 3, desc='it is stale (count 1), the lane stays ARMED')
    for half, bit, probe in (('t_lo', 10, 0xFFFFFFFF_00000005), ('t_hi', 11, (1 << 33) + 5)):
        s.w(l, SR_HALT, 1); s.op('C', 1200)
        s.w(l, REG[half][0], 0)                    # one half only (HI 0 / LO 0: T would be < 2^32 or 0)
        s.rd(l, 'sync2', 1 << bit, mask=3 << 10, desc='only the %s written bit set' % half)
        s.arm(l, load=0)
        s.rd(l, 't_used', ONES64, desc='one half (%s) only: all ones' % half)
        # the lane's own latched T (not only the shadow): a timed packet the half-written T would pass is stale
        s.q(l, 1, 0, probe, 50, NEW0)
        s.op('E', l); s.op('C', 300)
        s.rd(l, 'sync', 1 << 32 | ARMED, mask=0xFFFF << 32 | 3,
             desc='one half (%s) only: a packet at %#x is stale (count 1), the lane stays ARMED' % (half, probe))
    s.w(l, SR_HALT, 1); s.op('C', 1200)
    s.set(l, gmask=4)                              # without self
    s.arm(l, load=0)
    rsync(s, l, 'gmask without self -> mask_err', state=ARMED, mask_err=1)
    s.w(l, SR_HALT, 1)
    s.op('X')


def scn_flags2(s):
    """item 4 (b): member_missing (group member never armed), late + fill release (member armed, never ready),
    early_data (a passing packet before taps_done), time_err (a lost packet), each made 1 and 0 again"""
    N, T, T2, T3 = 3, 10_000_000, 30_000_000, 50_000_000
    prerun(s, (0, 2), N, T)
    s.set(0, tmo=300)                              # shorter than the hold FIFO's fill time: a real timeout
    s.set(0, T=T, ntick=N, gmask=5)                # lane 2 never armed
    s.arm(0)
    s.burst(0, T + 1, N, S_PK, 8, NEW0)
    s.op('E', 0); s.op('QUIET', 0)
    rsync(s, 0, 'released by the timeout with lane 2 not armed', state=RUN, member_missing=1, late=0)
    s.w(0, SR_HALT, 1); s.op('QUIET', 0); s.op('C', 1200)
    s.set(0, tmo=0xFFFFF)
    for l in (0, 2):
        s.set(l, T=T2, ntick=N, gmask=5)
        s.arm(l)
    s.burst(0, T2 + 1, N, S_PK, 8, NEW0)           # only lane 0 gets data: its hold FIFO fills -> fill release
    s.op('E', 0); s.op('QUIET', 0)
    rsync(s, 0, 'fill release, member present', state=RUN, member_missing=0, late=0)
    rsync(s, 2, 'released without data -> late', state=RUN, late=1)
    s.checks['fill'] = 0
    for l in (0, 2):
        s.w(l, SR_HALT, 1)
    s.op('QUIET', 0); s.op('C', 1200)
    s.set(0, tmo=3000, T=T3, ntick=N, gmask=1)
    s.arm(0, load=1)
    s.burst(0, T3 + 1, N, S_PK, 3, NEW0, eob_last=False)   # arrives before taps_done (no EOB: the run continues)
    s.op('C', 3000)
    s.w(0, SR_TDONE, 1)
    for k in range(3, 8):                          # packet 5 missing -> time_err
        if k != 5:
            s.q(0, 1, int(k == 7), T3 + 1 + k * N * S_PK, S_PK, NEW0 + k * S_PK)
    s.op('E', 0); s.op('QUIET', 0)
    rsync(s, 0, 'early data, then a lost packet', state=RUN, early=1, time_err=1, late=0, member_missing=0)
    s.op('X')


def scn_fault(s):
    """item 5: each fault input forced at the wrapper -> its RB_FAULT bit and bit 0; released -> back to 0"""
    s.op('C', 500)
    s.rd(0, 'fault', 0)
    for k in range(4):
        s.op('F', 0, k, 1)
        s.rd(0, 'fault', 1 | 1 << (k + 1), desc='forced %d' % k)
        s.op('F', 0, k, 2)
        s.rd(0, 'fault', 0, desc='released %d' % k)
    s.op('X')


def scn_bp(s):
    """item 9: a DF run with the testbench not reading for a long time (flow control fills, the framer stalls, the
    gate's backlog holds the core input, the hold FIFO fills): nothing lost or reordered, RB_FAULT 0"""
    N, T = 3, 10_000_000
    lanes = (0, 2)
    prerun(s, lanes, N, T)
    for l in lanes:
        s.set(l, T=T, ntick=N, gmask=5, lo=0x0A0B0C0D + l, ant=l)
        s.arm(l)
    for l in lanes:
        s.op('P', l, 1)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, 60, NEW0)
    s.op('C', 60000)
    for l in lanes:
        s.op('P', l, 0)
    for l in lanes:
        s.op('E', l)
    for l in lanes:
        s.op('QUIET', l)
    s.op('C', 3000)
    for l in lanes:
        s.rd(l, 'fault', 0)
        s.rd(l, 'sync', 1 << SYNC_BITS.index('ffull'), mask=1 << SYNC_BITS.index('ffull'), desc='hold FIFO was full')
        prove(s, l)
    s.run_check('run1', [0, 2], K=8)
    s.checks['packets'] = [0, 2]
    s.checks['ghold'] = [0, 2]
    s.op('X')


def scn_clr(s):
    """item 10: (a) clear on a quiet IDLE lane while its last old packet is inside the deframer, then arm + timed
    burst -> vita_first == T + 1, clr_bad 0, the last beat taken inside the hold logged; (b) clear in RUN ->
    IDLE + rst_seen + clr_bad; (d) SR_CLR_FLAGS clears clr_bad, an arm does not; (c) halt with the output held,
    clear within 1,024 clocks -> clr_bad; (e) writes to 125: bit 0 counts, 0 does not, bit 1 = flush level"""
    N, T, T2 = 3, 10_000_000, 40_000_000
    l = 0
    s.op('C', 1500)
    s.rd(l, 'sync2', None, desc='counters before')
    s.q(l, 1, 0, T - 3_000_000 + 1, 3000, OLD0)      # 3,000 samples: the bus brings them faster than the lane takes them
    s.op('CLR', l, 700)
    s.op('E', l); s.op('C', 1500)
    s.rd(l, 'sync2', None, desc='after the clear on an IDLE lane')
    s.set(l, T=T, ntick=N, gmask=1)
    s.arm(l)
    s.burst(l, T + 1, N, S_PK, 8, NEW0)
    s.op('E', l); s.op('QUIET', l)
    prove(s, l)
    s.run_check('run1', [0], K=8)
    s.checks['clr_a'] = 1
    # (b) clear in RUN
    s.op('CLR', l, 10)
    s.op('C', 2000)
    rsync(s, l, 'clear in RUN', state=IDLE, rst_seen=1)
    s.rd(l, 'sync2', 1 << 8, mask=1 << 8, desc='clr_bad after a clear in RUN')
    s.op('QUIET', l); s.op('C', 1500)
    s.set(l, T=T2)
    s.arm(l)
    s.rd(l, 'sync2', 1 << 8, mask=1 << 8, desc='an accepted arm does not clear clr_bad')
    s.w(l, SR_CLRF, 1)
    s.rd(l, 'sync2', 0, mask=1 << 8, desc='SR_CLR_FLAGS clears it')
    s.burst(l, T2 + 1, N, S_PK, 10, NEW0)
    s.op('E', l); s.op('C', 5000)
    s.op('P', l, 1)                                   # (c) output held, then halt and clear within 1,024 clocks
    s.op('C', 4000)
    s.w(l, SR_HALT, 1)
    s.op('C', 50)
    s.op('CLR', l, 0)
    s.op('P', l, 0)
    s.op('C', 3000)
    s.rd(l, 'sync2', 1 << 8, mask=1 << 8, desc='clear on an IDLE lane that is not quiet -> clr_bad')
    s.w(l, SR_CLRF, 1)
    s.rd(l, 'sync2', None, desc='before the 125 writes')
    s.w(l, 125, 1); s.w(l, 125, 0); s.w(l, 125, 2)
    s.rd(l, 'sync2', None, desc='after 125 <- 1, 0, 2')
    s.w(l, 125, 0)
    s.rd(l, 'sync2', None, desc='after 125 <- 0')
    s.w(l, 126, 2)                                    # flush level only (bit 0 = 0: no clear)
    s.rd(l, 'sync2', None, desc='after 126 <- 2')
    s.w(l, 126, 0)
    s.rd(l, 'sync2', None, desc='after 126 <- 0')
    s.checks['clr_e'] = 1
    s.op('X')


def scn_rst(s):
    """item 11: ce_rst + bus_rst together in the middle of a DF run, reconnect, then a complete new run"""
    N, T, T2 = 3, 10_000_000, 30_000_000
    lanes = (0, 2)
    prerun(s, lanes, N, T)
    for l in lanes:
        s.set(l, T=T, ntick=N, gmask=5)
        s.arm(l)
    for l in lanes:
        s.burst(l, T + 1, N, S_PK, 30, NEW0)
    s.op('C', 9000)
    s.op('RST', 50)
    for l in lanes:                                   # the queues may still hold old packets: drained into IDLE lanes
        s.op('E', l)
    s.op('C', 2000)
    for l in lanes:
        s.L[l] = Lane(l)                              # the register model resets with the block
        s.rd(l, 't_used', ONES64, desc='after the reset')
        s.rd(l, 'sync', 0, mask=0xFFFF << 32 | 0x1FFF, desc='after the reset: IDLE, counters and flags 0')
        s.rd(l, 'cnt', None, desc='counter restarted')
        s.rd_cfg(l, 'after the reset')
    for l in lanes:
        s.set(l, T=T2, ntick=N, gmask=5)
        s.arm(l)
    for l in lanes:
        s.burst(l, T2 + 1, N, S_PK, 10, NEW0)
    for l in lanes:
        s.op('E', l)
    for l in lanes:
        s.op('QUIET', l)
    for l in lanes:
        prove(s, l)
    s.run_check('run1', [0, 2], K=8, after_reset=1)
    s.op('X')


def scn_bcast(s):
    """item 7 (part): SR_TW_BCAST only while the lane's own load is pending (a write before the arm or on a load-0 arm
    reads 0 and receives nothing), one-shot (0 after taps_done), lane 0 broadcasts only while it is loading, the own
    write wins a collision"""
    N, T = 3, 10_000_000
    s.op('C', 1500)
    s.w(2, SR_BCAST, 1)
    s.rd(2, 'cfg0', 0, mask=1 << 49, desc='BCAST before the arm: dropped')
    s.set(2, T=T, ntick=N, gmask=4); s.arm(2, load=0)
    s.w(2, SR_BCAST, 1)
    s.rd(2, 'cfg0', 0, mask=1 << 49, desc='BCAST on a load-0 arm: dropped')
    s.set(0, T=T, ntick=N, gmask=1); s.arm(0, load=1)
    s.w(0, REG['tw_ptr'][0], 0); s.L[0].reg['tw_ptr'] = 0
    for k in range(20):
        s.w(0, SR_TW_DATA, 0x100 + k)
    s.rd(0, 'rs', 20, mask=0x3FFF, desc='lane 0 took its 20 writes')
    s.rd(2, 'rs', 0, mask=0x3FFF, desc='lane 2 (load 0) received nothing')
    s.w(2, SR_HALT, 1); s.op('C', 1200)
    s.set(2, T=T); s.arm(2, load=1)
    s.w(2, SR_BCAST, 1)
    s.L[2].bcast = 1
    s.rd(2, 'cfg0', 1 << 49, mask=1 << 49, desc='BCAST while the load is pending')
    for k in range(20):
        s.w(0, SR_TW_DATA, 0x200 + k)
    s.rd(2, 'rs', 20, mask=0x3FFF, desc='lane 2 took the 20 broadcast writes')
    s.op('COLL', 2, 300, 0x1234)
    s.rd(2, 'rs', 21, mask=0x3FFF, desc='the collision: one write (the own one)')
    s.w(2, SR_TDONE, 1)
    s.L[2].bcast = 0
    s.rd(2, 'cfg0', 0, mask=1 << 49, desc='BCAST cleared at taps_done')
    for k in range(5):
        s.w(0, SR_TW_DATA, 0x300 + k)
    s.rd(2, 'rs', 21, mask=0x3FFF, desc='after taps_done: no more broadcast')
    s.w(0, SR_TDONE, 1)                               # lane 0 no longer loading
    s.w(2, SR_HALT, 1); s.op('C', 1200)
    s.set(2, T=T); s.arm(2, load=1); s.w(2, SR_BCAST, 1)
    for k in range(5):
        s.w(0, SR_TW_DATA, 0x400 + k)
    s.rd(2, 'rs', 0, mask=0x3FFF, desc='lane 0 not loading: broadcasts nothing')
    s.checks['coll'] = dict(ptr=0, data=0x1234)
    s.op('X')


def scn_tap(s):
    """item 7 + 8 with real taps: arm both lanes (load 1), BCAST on lane 2, 8,224 writes through lane 0, every lane
    tw_cnt 8224 / tw_err 0 / tw_sum == the host's checksum; then the DF run on those taps at r 0.8137"""
    N, T = 3, 30_000_000
    s.r = 0.8137
    taps = M.design_taps(s.r)
    s.loaded = taps
    step = M.step_of(s.r)
    prerun(s, (0, 2), N, T)
    for l in (0, 2):
        s.set(l, T=T, ntick=N, gmask=5, step=step, fcap=64)   # v7: + fcap 64 (SAT0 is short; 344 frames would need 2 x more)
        s.arm(l, load=1)
    s.w(2, SR_BCAST, 1)
    s.op('TL', 0)
    for l in (0, 2):
        s.rd(l, 'rs', 8224, mask=0x3FFF | 1 << 33, desc='tw_cnt 8224, tw_err 0')
        s.rd(l, 'tw_sum', tw_checksum(taps), mask=0xFFFFFFFF, desc='tw_sum == the host checksum')
        s.w(l, SR_TDONE, 1)
    for l in (0, 2):
        s.burst(l, T + 1, N, S_PK, 12, SAT0)
    for l in (0, 2):
        s.op('E', l)
    for l in (0, 2):
        s.op('QUIET', l)
    for l in (0, 2):
        prove(s, l)
    s.run_check('run1', [0, 2], K=8, sat=1)
    s.checks['packets'] = [0, 2]
    s.op('X')


SCN.update(flags1=scn_flags1, flags2=scn_flags2, fault=scn_fault, bp=scn_bp, clr=scn_clr, rst=scn_rst,
           bcast=scn_bcast, tap=scn_tap)

# ---------------------------------------------------------------- checker
def parse(d):
    rb, ev, ports, stat, cfg = [], [], [], {}, {}
    for ln in open(os.path.join(d, 'sim.log')):
        f = ln.split()
        if not f:
            continue
        if f[0] in ('RB', 'RBS'):
            rb.append((int(f[1]), int(f[2]), int(f[3], 16)))
        elif f[0] == 'EV':
            ev.append((int(f[1]), f[2], f[3:]))
        elif f[0] == 'COLL':
            cfg['coll'] = [int(v) for v in f[1:]]
        elif f[0] == 'PORTS':
            ports.append([int(v) for v in f[1:]])
        elif f[0] == 'STAT':
            stat.setdefault(int(f[1]), []).append([int(v) for v in f[2:]])
        elif ln.startswith('NOC END'):
            cfg['cycles'] = int(f[3])
        elif ln.startswith('NOC LANE'):
            cfg['lane%s' % f[2]] = dict(zip(f[3::2], [int(v) for v in f[4::2]]))
        elif f[0] in ('TIMEOUT', 'BAD') or 'without end op' in ln or 'Error' in ln or 'FATAL' in ln:
            cfg.setdefault('errors', []).append(ln.strip())
    return rb, ev, ports, stat, cfg


def core_in(d, l):
    runs, cur = {}, 0
    for ln in open(os.path.join(d, 'log_c%d.txt' % (0 if l == 0 else 1))):
        f = ln.split()
        if f[0] == 'G':
            cur = int(f[1]); runs[cur] = []
        else:
            runs.setdefault(int(f[0]), []).append(int(f[1], 16))
    return runs


def core_out_packets(d, l):
    pk, cur = [], []
    for ln in open(os.path.join(d, 'log_o%d.txt' % (0 if l == 0 else 1))):
        f = ln.split()
        cur.append(int(f[1], 16))
        if f[2] == '1':
            pk.append((int(f[0]), cur)); cur = []
    return pk, cur


def chdr_packets(d, l, kind):
    """kind 'w': the wrapper's own o_t* lines; returns [(hdr fields, payload words)]"""
    out, cur = [], []
    for ln in open(os.path.join(d, 'log_w%d.txt' % (0 if l == 0 else 1))):
        f = ln.split()
        cur.append(int(f[0], 16))
        if f[1] == '1':
            out.append(cur); cur = []
    res = []
    for p in out:
        h = p[0]
        hd = dict(type=h >> 62, ht=(h >> 61) & 1, eob=(h >> 60) & 1, seq=(h >> 48) & 0xFFF, length=(h >> 32) & 0xFFFF,
                  src=(h >> 16) & 0xFFFF, dst=h & 0xFFFF, lines=len(p))
        body = p[1 + hd['ht']:]
        nw = (hd['length'] - 8 - 8 * hd['ht']) // 4
        words = []
        for x in body:
            words += [x >> 32, x & 0xFFFFFFFF]
        if hd['type'] == 0:                  # data only: command responses (3) and flow control (1) share o_t*
            res.append((hd, words[:nw], words))
    return res, cur


def received(d, l):
    out, cur = [], None
    for ln in open(os.path.join(d, 'log_r%d.txt' % (0 if l == 0 else 1))):
        f = ln.split()
        if f[0] == 'P':
            cur = dict(length=int(f[1]), seq=int(f[2]), ht=int(f[3]), eob=int(f[4]), lines=[]); out.append(cur)
        else:
            cur['lines'].append(int(f[0], 16))
    return out


def model_core_in(e, l, stim, ai=None):
    """time gate of block 6 (DESIGN.md 2) for accepted arm number ai (default the last), resampler model, 128 zeros"""
    Le = e['lanes'][str(l)]
    if not Le['arms']:
        return None, None
    ai = len(Le['arms']) - 1 if ai is None else ai
    a = Le['arms'][ai]
    x, opened, ended, first, nst, nnot = [], False, False, None, 0, 0
    for p in Le['pk']:
        if p['epoch'] != ai + 1 or ended:
            continue
        if opened or (p['ht'] and p['time'] >= a['T']):
            if not opened:
                first = p['time']
            opened = True
            x += stim[p['s']:p['s'] + p['n']]
            if p['eob']:
                ended = True
        elif p['ht']:
            nst += 1
        else:
            nnot += 1
    H = e['H'] if a['load'] == 0 or e.get('Hload') is None else e['Hload']
    y, nsat = M.resample([(s16(v >> 16), s16(v)) for v in x], H, a['step'])
    return [0] * FL + [pack(i, q) for i, q in y], dict(first=first, nstale=nst, nnot=nnot, T=a['T'], nsat=nsat)


def cmd_check(a):
    d = a.dir
    e = json.load(open(os.path.join(d, 'expect.json')))
    rb, ev, ports, stat, cfg = parse(d)
    ok = True

    def rep(name, cond, text):
        nonlocal ok
        ok &= bool(cond)
        print('%s %s %s' % ('PASS' if cond else 'FAIL', name, text))

    rep('finish', 'cycles' in cfg and not cfg.get('errors'), 'cycles %s %s' % (cfg.get('cycles'), cfg.get('errors', '')[:3]))
    if 'cycles' not in cfg:
        print('RESULT FAIL'); return 1
    for l in (0, 2):
        rep('xio_%d' % l, cfg['lane%d' % l]['xio'] == 0, 'X in a core input / output beat: %d' % cfg['lane%d' % l]['xio'])
    # readbacks in script order
    rep('nreads', len(rb) == len(e['reads']), '%d readbacks logged, %d in the script' % (len(rb), len(e['reads'])))
    got, gp = {}, {}                       # gp: the proof readbacks only (prove()), in run order
    nbad = 0
    for i, (r, x) in enumerate(zip(e['reads'], rb)):
        got.setdefault((r['l'], r['name']), []).append(x[2])
        if r['desc'] == 'proof':
            gp.setdefault((r['l'], r['name']), []).append(x[2])
        if r['exp'] is not None:
            good = (x[0] == r['l'] and x[1] == r['addr'] and (x[2] & r['mask']) == (r['exp'] & r['mask']))
            if not good:
                nbad += 1
                if nbad <= 12:
                    rep('rb_%d' % i, False, 'lane %d %s (addr %d, %s): %016x, expected %016x under mask %016x'
                        % (r['l'], r['name'], r['addr'], r['desc'], x[2], r['exp'] & r['mask'], r['mask']))
    nexp = sum(1 for r in e['reads'] if r['exp'] is not None)
    rep('readbacks', nbad == 0, '%d readbacks with an expected value, %d wrong' % (nexp, nbad))
    # port values = the registers
    pc = e['checks'].get('ports', [])
    nbp = 0
    for c, p in zip(pc, ports):
        g = c['g']
        want = [c['l'], g['thr'], g['fcap'], g['win'], g['step'], g['lo'], g['ant'], g['ntick'], g['gmask']]
        if c['l'] == 0:
            want += [g['k'], g['tmo']]
        if p[:len(want)] != want:
            nbp += 1
            if nbp <= 5:
                rep('ports', False, '%s: lane ports %s, registers %s' % (c['desc'], p, want))
    if pc:
        rep('port_values', nbp == 0 and len(ports) == len(pc), '%d port dumps == the register model (thr fcap win step lo '
            'ant n_tick gmask; K / TMO at the controller from lane 0), %d wrong' % (len(pc), nbp))
    # constants
    for l in (0, 2):
        if (l, 'num_taps') in got and l in stat:
            st = stat[l][0]
            rep('const_%d' % l, got[(l, 'num_taps')][0] == st[6] and got[(l, 'fft_max')][0] == st[7] and
                got[(l, 'pfb_msb')][0] == st[8] and st[7] == 16,
                'RB 128 / 137 / 138 = %s, the core ports %s' % ([got[(l, k)][0] for k in ('num_taps', 'fft_max', 'pfb_msb')], st[6:9]))
    # runs
    stim = e['stim_new']
    for rk in ('run1', 'run2'):
        if rk not in e['checks']:
            continue
        c = e['checks'][rk]
        idx = 0 if rk == 'run1' else 1
        for l in c['group']:
            pass
    if 'run2' in e['checks'] or 'run1' in e['checks']:
        check_runs(e, d, gp, ev, stim, rep, stat)
    if 'packets' in e['checks']:
        for l in e['checks']['packets']:
            check_packets(e, d, l, rep)
    if 'status' in [r['name'] for r in e['reads']]:
        for l in (0, 2):
            if l in stat and (l, 'status') in got:
                st = stat[l][-1]
                w = got[(l, 'status')][-1]
                fl = dict(det_mask=w & 0xFFFF, gate_mask_open=(w >> 16) & 0xFFFF, det_occ=(w >> 32) & 31,
                          gate_flags=(w >> 40) & 0xFF, gate_seq=(w >> 48) & 0xFF)
                rep('status_%d' % l, [fl['det_mask'], fl['gate_mask_open'], fl['det_occ'], fl['gate_seq'], fl['gate_flags']]
                    == st[0:5] and w >> 56 == 0 and (w >> 37) & 7 == 0,
                    'RB_STATUS %016x == the core ports %s' % (w, st[0:5]))
                fc = got[(l, 'frame_count')]
                rep('frames_%d' % l, fc[-1] == st[5] and (l != 0 or fc[0] < fc[-1]),
                    'RB_FRAME_COUNT %s, the core port at the end %d (advancing)' % (fc, st[5]))
    check_special(e, got, ev, cfg, rep)
    print('RESULT', 'PASS' if ok else 'FAIL')
    return 0 if ok else 1


def sync2(w):
    return dict(tx=w & 0xF, rx=(w >> 4) & 0xF, bad=(w >> 8) & 1, hold=(w >> 9) & 1, tlo=(w >> 10) & 1,
                thi=(w >> 11) & 1, ftx=(w >> 12) & 1, frx=(w >> 13) & 1, out_pkts=(w >> 16) & 0xFFFF)


def check_special(e, got, ev, cfg, rep):
    c = e['checks']
    evs = lambda k, l: [t for t, kind, args in ev if kind == k and args and int(args[0]) == l]
    if 'fill' in c:
        l = c['fill']
        fl = evs('FILL', l)
        f = fl[-1] if fl else -9
        r0 = [t for t in evs('REL', 0) if t > f][:1]
        r2 = [t for t in evs('REL', 2) if t > f][:1]
        rep('fill_release', len(fl) == 1 and r0 and r2 and r0[0] == r2[0] == f + 2,
            'fill rose once, at %s; next release edge lane 0 %s lane 2 %s (= fill + 2: registered term, decision, '
            'registered release)' % (fl, r0, r2))
        tm = [t for t, kind, args in ev if kind == 'REL' and int(args[0]) == 0][:1]
        rd = [t for t, kind, args in ev if kind == 'RDY' and int(args[0]) == 0][:1]
        rep('tmo_release', tm and rd and tm[0] == rd[0] + 300, 'first run: released at %s = first ready %s + TMO 300'
            % (tm, rd))
    if 'clr_a' in c:
        tx = evs('CLRTX', 0)
        cb = evs('CLRBEAT', 0)
        de = [(t, int(args[1])) for t, kind, args in ev if kind == 'DFEMPTY' and int(args[0]) == 0]
        v = got[(0, 'sync2')]
        b, a_ = sync2(v[0]), sync2(v[1])
        D = [d for t, d in de if tx and t > tx[1] and t < tx[1] + 1000][:1] if len(tx) > 1 else []
        rep('clr_no_beat', len(tx) > 1 and len(cb) == 0, 'deframer beats taken within 64 clocks of a clear: %d (must be 0: '
            'the hold keeps the deframer\'s half-line state at 0)' % len(cb))
        rep('clr_fifo_reset', D and 0 < D[0] < 48, 'after the clear on an IDLE lane with an old packet inside the deframer, '
            'its FIFO reset emptied it %s clocks after clear_tx_seqnum (hold 64)' % D)
        rep('clr_counts', a_['tx'] - b['tx'] == 1 and a_['rx'] - b['rx'] == 1 and a_['bad'] == 0,
            'one UHD connect on a quiet IDLE lane: clr_tx_cnt %d -> %d, clr_rx_cnt %d -> %d, clr_bad %d'
            % (b['tx'], a_['tx'], b['rx'], a_['rx'], a_['bad']))
    if 'clr_e' in c:
        v = got[(0, 'sync2')]
        b, a_, z = sync2(v[-5]), sync2(v[-4]), sync2(v[-3])
        f1, f0 = sync2(v[-2]), sync2(v[-1])
        rep('clr_126_flush', f1['ftx'] == 1 and f0['ftx'] == 0 and f1['tx'] == z['tx'] == f0['tx'] and f1['bad'] == 0,
            '126 <- 2: flush_tx %d, clr_tx_cnt %d -> %d (bit 0 = 0: no clear); 126 <- 0: flush_tx %d'
            % (f1['ftx'], z['tx'], f1['tx'], f0['ftx']))
        rep('clr_125', a_['rx'] - b['rx'] == 1 and a_['tx'] == b['tx'] and a_['frx'] == 1 and z['frx'] == 0 and z['rx'] == a_['rx'],
            '125 <- 1, 0, 2: clr_rx_cnt %d -> %d (only bit 0 counts), clr_tx_cnt %d -> %d, flush_rx %d; 125 <- 0: flush_rx %d'
            % (b['rx'], a_['rx'], b['tx'], a_['tx'], a_['frx'], z['frx']))
    if 'coll' in c:
        x = cfg.get('coll')
        rep('collision', x is not None and x[0] == 1 and x[1] == c['coll']['ptr'] and x[2] == c['coll']['data'],
            'own write and broadcast write on one clock: lane write %s (we, addr, data, pointer) -> the own one (addr %d, data %d)'
            % (x, c['coll']['ptr'], c['coll']['data']))
    for l in c.get('ghold', []):
        rep('ghold_%d' % l, len(evs('GHOLD', l)) > 0, 'gate_hold rose %d times on lane %d (the hold path was used)'
            % (len(evs('GHOLD', l)), l))


def check_runs(e, d, got, ev, stim, rep, stat):
    """every checked run (run1, run2: the proof readbacks taken after it, in order): core input == model; proof
    readbacks; one release edge = last first-ready + K"""
    arms, rels, rdy = {}, {}, {}
    for t, kind, args in ev:
        if kind == 'ARM':
            arms.setdefault(int(args[0]), []).append(t)
        elif kind == 'REL':
            rels.setdefault(int(args[0]), []).append(t)
        elif kind == 'RDY':
            rdy.setdefault(int(args[0]), []).append(t)
    for ri, rk in enumerate([k for k in ('run1', 'run2') if k in e['checks']]):
        c = e['checks'][rk]
        trs, firstrdy = [], {}
        for l in c['group']:
            ai, rn = c['ai'][str(l)], c['rn'][str(l)]
            exp, info = model_core_in(e, l, stim, ai)
            runs = core_in(d, l)
            gotc = runs.get(rn, [])
            bad = next((i for i, (u, v) in enumerate(zip(gotc, exp)) if u != v), None)
            rep('%s_corein_%d' % (rk, l), gotc == exp, 'lane %d run %d: %d core input words, model %d (128 zeros + '
                'resampler model of the samples the time gate must pass)%s'
                % (l, rn, len(gotc), len(exp), '' if gotc == exp else ' first difference %s' % bad))
            pi = sum(1 for k in ('run1', 'run2') if k in e['checks'] and k < rk and l in e['checks'][k]['group'])   # v6.1: this lane's own proof index
            sy = got[(l, 'sync')][pi]
            f = {n: (sy >> i) & 1 for i, n in enumerate(SYNC_BITS)}
            st = sy & 3
            stale, nnot = (sy >> 32) & 0xFFFF, (sy >> 48) & 0xFFFF
            rep('%s_sync_%d' % (rk, l), st == RUN and f['vita_ok'] and not f['late'] and not f['early'] and
                not f['rst_seen'] and not f['arm_ref'] and f['eob'] and not f['time_err'] and not f['mask_err'] and
                not f['member_missing'] and not f['gate_open'] and stale == info['nstale'] and nnot == info['nnot'] and
                (f['ffull'] == int(bool(e['checks'].get('ghold')))),
                'RB_SYNC %016x: state %d, vita_ok %d, eob %d, late %d time_err %d mask_err %d member_missing %d, ffull %d, '
                'stale %d (model %d) notime %d (model %d)' % (sy, st, f['vita_ok'], f['eob'], f['late'], f['time_err'],
                f['mask_err'], f['member_missing'], f['ffull'], stale, info['nstale'], nnot, info['nnot']))
            vf = got[(l, 'vita_first')][pi]
            rep('%s_vita_%d' % (rk, l), vf == info['first'] == info['T'] + 1, 'vita_first %d (model: first passing '
                'packet %s, T + 1 = %d)' % (vf, info['first'], info['T'] + 1))
            a = e['lanes'][str(l)]['arms'][ai]
            tu = got[(l, 't_used')][pi]
            rep('%s_tused_%d' % (rk, l), tu == a['T'], 'RB_T_USED %d == the T written before the arm %d' % (tu, a['T']))
            u, u2 = got[(l, 'used')][pi], got[(l, 'used2')][pi]
            rep('%s_used_%d' % (rk, l), u == (a['lo'] | a['ant'] << 32 | a['gmask'] << 40 | a['load'] << 48) and
                u2 == (a['step'] | a['n'] << 32), 'RB_USED %016x RB_USED2 %016x == lo %08x ant %d gmask %d load %d step '
                '%d n %d' % (u, u2, a['lo'], a['ant'], a['gmask'], a['load'], a['step'], a['n']))
            ps = e['checks'].get('prove_stat', {}).get(str(l), [])
            if pi < len(ps):
                stl = stat[l][ps[pi]]
                lv = (sy >> 16) & 0xFFF
                rsw = got[(l, 'rs')][pi]
                rep('%s_live_%d' % (rk, l), lv == stl[9] and stale == stl[10] and nnot == stl[11] and
                    (rsw >> 16) & 0xFFFF == stl[12] and lv > 0,
                    'RB lvl_max %d stale %d notime %d sat_cnt %d == the lane ports %s' % (lv, stale, nnot, (rsw >> 16) & 0xFFFF, stl[9:13]))
                if c.get('sat'):
                    rep('%s_sat_%d' % (rk, l), (rsw >> 16) & 0xFFFF == info['nsat'] and info['nsat'] > 0,
                        'resampler sat_cnt %d == model %d (the full-scale step through the real taps)' % ((rsw >> 16) & 0xFFFF, info['nsat']))
            if pi < len(ps):
                op_ = sync2(got[(l, 'sync2')][pi])['out_pkts']
                rep('%s_outpkts_%d' % (rk, l), op_ == stat[l][ps[pi]][13] % 65536, 'out_pkts %d == the packets the bench '
                    'saw the core hand to the framer since the last reset, %d' % (op_, stat[l][ps[pi]][13]))
            tr, tgo = got[(l, 't_rel')][pi], got[(l, 't_go')][pi]
            relev = [t for t in rels.get(l, []) if t > arms[l][ai if not c.get('after_reset') else -1] - 0] if l in arms else []
            rep('%s_trel_%d' % (rk, l), tr in rels.get(l, []) and tgo == tr + 1,
                't_rel %d is a release event of the lane %s, t_go %d == t_rel + 1' % (tr, rels.get(l), tgo))
            trs.append(tr)
            lastarm = max([t for t in arms[l] if t < tr] or [0])   # no arm before t_rel: trel above already FAILs
            firstrdy[l] = min([t for t in rdy.get(l, []) if lastarm < t < tr] or [0])
        if c.get('K'):
            rep('%s_kwin' % rk, len(set(trs)) == 1 and trs[0] == max(firstrdy.values()) + c['K'],
                'group %s released on one edge %s = last first-ready %d + K %d' % (c['group'], trs, max(firstrdy.values()), c['K']))
        tf = [got[(l, 't_first')][sum(1 for k in ('run1', 'run2') if k in e['checks'] and k < rk and l in e['checks'][k]['group'])] for l in c['group']]
        rep('%s_tfirst' % rk, all(tf) and max(tf) - min(tf) < 1000, 't_first %s (one crossbar port serialises both '
            'lanes in this bench: the skew is the bench\'s, block 9 measures the real one)' % tf)


def check_packets(e, d, l, rep):
    """every CHDR packet leaving lane l's block (its o_t*) == the core's output beats; header fields; the testbench's
    received packets == the same"""
    core, open_ = core_out_packets(d, l)
    wp, wopen = chdr_packets(d, l, 'w')
    rcv = received(d, l)
    arms = e['lanes'][str(l)]['arms']
    rep('npk_%d' % l, len(wp) >= 2 and len(wp) == len(core) and not wopen and not open_,
        'lane %d: %d CHDR packets out, %d core output packets, nothing left open' % (l, len(wp), len(core)))
    nb = 0
    nraw, cin = {}, core_in(d, l)
    rawok = e['checks'].get('raw_runs', {}).get(str(l), [])
    for i, ((hd, words, _), (run, cw)) in enumerate(zip(wp, core)):
        a = arms[run - 1] if 0 < run <= len(arms) else arms[-1]
        mg = cw[0] >> 24
        if mg == 0xA7:                    # raw: 5 + 347 words, W2 FEFFFFFF, payload == core input [128 + W3, + 347]
            nraw[run] = nraw.get(run, 0) + 1
            fi = cin.get(run, [])
            mag = (run in rawok and len(cw) == 352 and cw[2] == 0xFEFFFFFF and (cw[4] & 0xFFFFFF) == 0xFFFFFF
                   and cw[5:] == fi[FL + cw[3]: FL + cw[3] + 347] and cw[3] % 347 == 0
                   and cw[4] >> 24 == DB.code(sum(DB.iq_pow(w) for w in cw[5:]), 347))
        else:
            mag = mg == 0xA8 and len(cw) >= 9 and (cw[0] & 0xFFFF) != 0 and cw[2] == 0x10000000
        good = (hd['type'] == 0 and hd['ht'] == 0 and hd['eob'] == 0 and hd['length'] == 8 + 4 * len(cw) and
                words == cw and hd['seq'] == i % 4096 and (cw[0] >> 16 & 0xFF) == a['ant'] and cw[1] == a['lo'] and mag)
        if not good:
            nb += 1
            if nb <= 3:
                rep('pkt_%d_%d' % (l, i), False, 'hdr %s, %d words (core %d), W0 %08x W1 %08x (expected ant %d lo %08x)'
                    % (hd, len(words), len(cw), cw[0], cw[1], a['ant'], a['lo']))
    rep('pkts_%d' % l, nb == 0, 'lane %d: every packet: type data, no time, no EOB, length 8 + 4 x words, sequence '
        'number consecutive from 0, payload == the core beats, W0 == A6 (channelizer) or A7 (raw, only in runs %s: '
        '352 words, W2 FEFFFFFF, payload == core input at W3) / antenna, W1 == LO / 2 of its run; raw packets per run '
        '%s; odd and even lengths: %s' % (l, rawok, nraw, sorted({len(c) % 2 for _, c in core})))
    for r in rawok:
        rep('rawpk_%d_%d' % (l, r), nraw.get(r, 0) >= 3, 'lane %d run %d: %d raw packets (>= 3)' % (l, r, nraw.get(r, 0)))
    rb = [(r['length'], r['seq'], r['ht'], r['eob'], r['lines']) for r in rcv]
    wb = [(hd['length'], hd['seq'], hd['ht'], hd['eob'], None) for hd, _, _ in wp]
    same = len(rb) == len(wb) and all(x[:4] == y[:4] for x, y in zip(rb, wb))
    rep('rcv_%d' % l, same, 'the testbench received %d packets == the %d the block sent (header fields)' % (len(rb), len(wb)))


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest='cmd')
    p = sp.add_parser('gen')
    p.add_argument('--scn', default='df'); p.add_argument('--dir'); p.add_argument('--seed', type=int, default=1)
    p = sp.add_parser('check')
    p.add_argument('--dir')
    a = ap.parse_args()
    if a.cmd == 'gen':
        s = Scn(a)
        SCN[a.scn](s)
        s.write(a.dir)
    else:
        sys.exit(cmd_check(a))


if __name__ == '__main__':
    main()
