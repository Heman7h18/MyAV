"""v6 block 4 -- input stimulus for tb_core_gated (the whole 1:4 core with detector + gate): complex noise (sigma 20
LSB) plus tones near channel centres, switched on and off by SAMPLE index (so the detector's decisions follow the
signal, not the clock). Channel k centre = k * fs / 4 (natural order, ch2 = band edge +/- fs/2); tones sit +0.05
channel above the centre. Windows (samples): ch1 2k-5k, ch3 9k-12k, ch2 16k-19k, ch0 23k-26k, ch1 + ch3 30k-33k;
37k samples in all. Output: one hex word per sample, I [31:16], Q [15:0].
RAMP (optional 2nd argument, samples): raised-cosine switch-on / switch-off instead of a hard step. A hard step
splatters into every channel for about one filter length (128 taps); a ramp does not.
Usage: gen_core4_stim.py <out> [RAMP] ; prints the window table used by the checker."""
import sys

import numpy as np

WIN = [(1, 2000, 5000), (3, 9000, 12000), (2, 16000, 19000), (0, 23000, 26000), (1, 30000, 33000), (3, 30000, 33000)]
NS = 37000
AMP, SIG = 2000.0, 20.0


def main():
    ramp = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    rng = np.random.default_rng(41)
    n = np.arange(NS)
    x = rng.normal(0, SIG, NS) + 1j * rng.normal(0, SIG, NS)
    for k, a, b in WIN:
        on = ((n >= a) & (n < b)).astype(float)
        if ramp:
            r = 0.5 - 0.5 * np.cos(np.pi * np.clip((n - a) / ramp, 0, 1))
            r *= 0.5 - 0.5 * np.cos(np.pi * np.clip((b - n) / ramp, 0, 1))
            on = on * r
        x += on * AMP * np.exp(2j * np.pi * ((k + 0.05) / 4.0) * n)
    i = np.clip(np.round(x.real), -32768, 32767).astype(np.int64) & 0xFFFF
    q = np.clip(np.round(x.imag), -32768, 32767).astype(np.int64) & 0xFFFF
    with open(sys.argv[1], 'w') as fo:
        for a, b in zip(i, q):
            fo.write('%04x%04x\n' % (a, b))
    print('core4 stimulus: %d samples, ramp %d, windows %s' % (NS, ramp, WIN))


if __name__ == '__main__':
    main()
