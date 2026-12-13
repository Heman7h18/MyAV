"""v6 block 9: ADC stimulus files (262,144 samples = one radio_clk period of the bench's ROM index, {I, Q} 16 bit).
   gen_stim.py <out.hex> <seed> <f_mhz> <gate_phase>
   a complex tone at f_mhz (200 MS/s ADC) gated on / off with period 32,768 samples (16,384 quiet, 16,384 tone; the
   tone half starts at gate_phase), amplitude 6,000, plus Gaussian noise sigma 40 LSB on both rails."""
import sys, numpy as np
out, seed, f, ph = sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])
L, P = 262144, 32768
rng = np.random.default_rng(seed)
n = np.arange(L)
on = ((n - ph) % P) >= P // 2
x = 6000.0 * np.exp(2j * np.pi * f * 1e6 / 200e6 * n) * on + rng.normal(0, 40, L) + 1j * rng.normal(0, 40, L)
i = np.clip(np.round(x.real), -32768, 32767).astype(np.int64) & 0xFFFF
q = np.clip(np.round(x.imag), -32768, 32767).astype(np.int64) & 0xFFFF
with open(out, 'w') as fh:
    fh.write('\n'.join('%04x%04x' % (a, b) for a, b in zip(i, q)) + '\n')
print('wrote', out, L, 'samples, f', f, 'MHz, gate phase', ph)
