#!/usr/bin/env python3
"""v7 decimator study (2026-12-23): what is lost when every second output frame of the 1:16 channelizer (2x oversampled) is not sent.
Uses the integer taps of the FPGA (v7_tap_rom_m16.v) and the direct-form model the RTL core bench checks against. Channel
spacing D = lane BW / 16; 2x output rate = 2 D, 1x output rate = D.   python3 v7/decimator/decim_study.py"""
import os, re, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); M = 16
t = open(HERE + '/../rtl/src/v7_tap_rom_m16.v').read()
v = {int(a): int(b, 2) for a, b in re.findall(r"rom\[(\d+)\]\s*=\s*25'b([01]+)", t)}
h = np.array([v[i] - (1 << 25 if v[i] >> 24 else 0) for i in range(512)], float) / 2 ** 24 / M     # unity gain at a channel centre

def chan(x, hop, w=None):
    """frames x M channels, one frame every `hop` inputs; same convention as model/chk_core7.py"""
    n = np.arange(len(x)); out = []
    for k in range(M):
        y = np.convolve(x * np.exp(-2j * np.pi * k * n / M), h if w is None else w)[511:len(x)]
        out.append(y[::hop])
    return np.array(out).T
db = lambda a: 20 * np.log10(np.abs(a) + 1e-15)
rng = np.random.default_rng(1)

print('1) the FPGA filter, offset from the channel centre in channel spacings D (1x folds 0.5 + d onto 0.5 - d)')
H = np.abs(np.fft.fft(h, 1 << 18)); H /= H[0]; f = np.arange(1 << 18) / (1 << 18) * M; g = lambda o: db(np.interp(o, f, H))
print('   half width  wanted dB   alias dB   alias below wanted')
for o in (.30, .35, .40, .42, .44, .45, .46, .48, .50): print('   +-%.2f D   %7.2f   %8.1f   %8.1f dB' % (o, g(o), g(1 - o), g(o) - g(1 - o)))

print('2) dropping whole frames = the 1x channelizer with the same filter: max |difference| =', end=' ')
x = rng.normal(size=20000) + 1j * rng.normal(size=20000)
print('%.1e' % np.abs(chan(x, 8)[::2] - chan(x, 16)).max())

print('3) dropping every second WORD of the output stream instead: words are ch 0, 1, 2 .. 15 in turn -> channels left:',
      sorted(set((np.arange(64) % 16)[::2])), '(8 of 16 channels gone)')

print('4) a DMR-like 12.5 kHz wide signal in a channel of D = 1.25 MHz (0.01 D), at different places; error of the 1x stream against')
print('   the same signal low-passed and decimated ideally (dB below the signal), and what a neighbour signal of equal level does')
N = 1 << 16; nb = np.convolve(rng.normal(size=N) + 1j * rng.normal(size=N), np.hanning(1601), 'same'); nb /= np.sqrt(np.mean(np.abs(nb) ** 2)); n = np.arange(N)
for o in (0, .2, .4, .45, .5):
    y2 = chan(nb * np.exp(2j * np.pi * (5 + o) / M * n), 8)[:, 5]; p = np.mean(np.abs(y2) ** 2)
    i2 = chan(nb * np.exp(2j * np.pi * (5 + 1 - o) / M * n), 8)[:, 5]        # a signal at the folded place (0.5 + (0.5 - o))
    print('   offset %.2f D: signal %6.2f dB; interferer that folds onto it at 1x: %7.1f dB below' % (o, db(np.sqrt(p)), db(np.sqrt(p)) - db(np.sqrt(np.mean(np.abs(i2) ** 2)))))

print('5) a signal wider than one channel, put together again from ALL 16 channels: for every frequency nu inside a channel the 16')
print('   lines nu + m (m = 0..15) must be solved from the channel samples; smallest / largest singular value (0 = cannot be recovered)')
G = lambda o: np.interp(abs((o + 8) % 16 - 8), f[:1 << 17], H[:1 << 17])
for r, nm in ((2, '2x'), (1, '1x')):                              # r samples per D and channel; lines r apart fold together
    c = {}
    for nu in (0.0, 0.2, 0.4, 0.45, 0.49, 0.5):
        A = np.array([[G(nu + m - k) * np.exp(2j * np.pi * ph * ((nu + m - k + 8) % 16 - 8) / r) for m in range(16)] for k in range(16) for ph in range(r)])
        sv = np.linalg.svd(A, compute_uv=False); c[nu] = sv[-1] / sv[0]
    print('   %s: ' % nm + '  '.join('nu %.2f D: %.3f' % kv for kv in c.items()))

print('6) IQ on the wire, one lane, all 16 channels open (packet = 8 header + 336 IQ words = 1450 B incl. CHDR, UDP, IP, Ethernet, gap)')
print('   lane BW    2x: Gb/s   packets/s  |  1x: Gb/s   packets/s')
for bw in (20, 40, 80, 100):
    a = [(bw * 1e6 * d / 336 * 1450 * 8 / 1e9, bw * 1e3 * d / 336) for d in (2, 1)]
    print('   %3d MHz     %7.2f   %6.0f k    |   %7.2f   %6.0f k' % (bw, *a[0], *a[1]))
