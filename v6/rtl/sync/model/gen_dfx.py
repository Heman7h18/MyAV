"""block 6 DF arm-skew check (gate step 7; first run as an experiment in build/dfx): does a DF group with identical input (same rate, same samples) send
identical packets when the lanes are armed at different times and a channel CLOSES inside the run?
Detector hang shortened to 8 ticks (tb_dfx.v), tick 1024 clocks. Uses gen_sync.py's Scn / checker unchanged."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_sync as GS
import numpy as np

X0 = 60_000                            # stimulus region: noise 3,000, tone 9,000, noise 30,000, tone 9,000, noise 9,000

def scn(a):
    s, H, step = GS.base(a)
    rng = np.random.default_rng(7)
    n = np.arange(60_000)
    tone = (12000 * np.exp(2j * np.pi * 0.2 * n)).round()
    segs = [(3000, 0), (9000, 1), (30000, 0), (9000, 1), (9000, 0)]
    k = 0
    for ln, on in segs:
        for i in range(ln):
            if on:
                s.stim[X0 + k] = GS.pack(int(tone[k].real), int(tone[k].imag))
            else:
                s.stim[X0 + k] = GS.pack(int(rng.normal(0, 30)), int(rng.normal(0, 30)))
            k += 1
    lanes = (0, 1, 2, 3)
    N, T = 7, 10_000_000
    GS.cads(s, a, lanes)
    GS.prerun(s, lanes, N, T)
    GS.arms(s, lanes, 15, 1, T, N, gap=a.gap)       # the arms reach the lanes a.gap clocks apart (host writes one by one)
    GS.loadtaps(s, lanes)
    s.op('W', 500)
    for l in lanes:
        s.burst(l, T + 1, N, GS.S_PK, 165, sidx=X0)  # 60,060 samples
    for l in lanes:
        s.op('E', l)
        GS.lane_exp(s, l)
    s.op('W', 30000)
    s.op('X')
    s.expect['group'] = list(lanes)
    s.expect['timing'].append(('kwin', list(lanes)))
    s.expect['same_out'].append(list(lanes))
    return s, H, step

if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument('--dir'); p.add_argument('--gap', type=int, default=2000); p.add_argument('--seed', type=int, default=1)
    p.add_argument('--cad', default='1,1,1,1'); p.add_argument('--r', type=float, default=0.8137)
    p.add_argument('--n', type=int, default=7); p.add_argument('--npk', type=int, default=12); p.add_argument('--extra', default='')
    a = p.parse_args()
    a.cad = [int(v) for v in a.cad.split(',')]; a.scn = 'dfx'
    s, H, step = scn(a)
    s.expect['r'] = a.r
    s.write(a.dir, H, step, a.extra)
