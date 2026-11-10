"""Builds v6/rtl/core/docs/v6_core_lesson.html from lesson_template.html + the REAL clock-by-clock trace
docs/trace/trace_core.csv (docs/trace/run_trace.sh: the same run as the Vivado GUI -- S2 stimulus, bursts 364/200).
Follows ONE frame through every stage; every number on the page is computed here from the trace, with the models the
gate uses (fft4_model, chk_core.model_shift), and the script asserts that the trace agrees with them.
Run: ~/miniforge3/envs/sdr_env/bin/python -I mk_lesson.py"""
import csv
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'fft4', 'model'))
sys.path.insert(0, os.path.join(HERE, '..', 'model'))
import fft4_model as F4  # noqa: E402
import chk_core as CC  # noqa: E402

EDGE0, PER = 9499.678, 4.667                  # rising edge before trace row 0; clock period of the testbench
R = list(csv.DictReader(open(os.path.join(HERE, 'trace', 'trace_core.csv'))))
h = lambda r, k: int(r[k], 16)
s16 = lambda v: ((v & 0xFFFF) - 65536) if v & 0x8000 else (v & 0xFFFF)
edge = lambda n: EDGE0 + n * PER
esc = lambda s: s.replace('&', '&amp;').replace('<', '&lt;')

# ---------------------------------------------------------------- the frame (circ_buffer rows 16..19)
C0 = 16
assert all(R[C0 + k]['circ_valid'] == '1' and h(R[C0 + k], 'circ_phase') == k for k in range(4))
circ = [h(R[C0 + k], 'circ_data') for k in range(4)]
x = [(s16(w), s16(w >> 16)) for w in circ]                    # circ word: [15:0] re, [31:16] im
swp = lambda w: ((w & 0xFFFF) << 16) | (w >> 16)
P0 = [j for j, r in enumerate(R) if r['pfb_valid'] == '1' and h(r, 'pfb_tdata_s') in [swp(w) for w in circ]][0]
pfb = [h(R[P0 + k], 'pfb_tdata_s') for k in range(4)]
assert [h(R[P0 + k], 'pfb_phase') for k in range(4)] == [0, 1, 2, 3]
side = 0 if [swp(pfb[k]) for k in range(4)] == circ else 1
assert side == 1 and [swp(pfb[(k + 2) & 3]) for k in range(4)] == circ or side == 0
exp = F4.frame_words(x)
F0 = [j for j, r in enumerate(R) if r['fft_valid'] == '1' and h(r, 'fft_data') == exp[0][0]][0]
assert [(h(R[F0 + k], 'fft_data'), h(R[F0 + k], 'fft_user')) for k in range(4)] == [(e[0], e[1]) for e in exp]
sh = CC.model_shift([('%08x' % e[0], '%04x' % e[1], str(e[2])) for e in exp])
S0 = [j for j, r in enumerate(R) if r['shf_valid'] == '1' and h(r, 'shf_data') == sh[0][0]][0]
assert [h(R[S0 + k], 'shf_data') for k in range(4)] == [s[0] for s in sh]
O0 = [j for j, r in enumerate(R) if r['out_valid'] == '1' and h(r, 'out_data') == sh[0][0]][0]
assert [h(R[O0 + k], 'out_data') for k in range(4)] == [s[0] for s in sh]
X = F4.dft4_inverse(x)
e, Xr = F4.bfp(X)
(x0r, x0i), (x1r, x1i), (x2r, x2i), (x3r, x3i) = x
A, B, Cc, Dd = (x0r + x2r, x0i + x2i), (x1r + x3r, x1i + x3i), (x0r - x2r, x0i - x2i), (x1r - x3r, x1i - x3i)
sv = h(R[S0], 'shift_val'); sv = sv - 128 if sv & 64 else sv

def iq(w):                                                    # (hi, lo) halves as signed
    return s16(w >> 16), s16(w)

def cplx(t):
    return '%d %s j%d' % (t[0], '+' if t[1] >= 0 else '-', abs(t[1]))

T = {}
T['T_FIRST'] = '%.1f' % edge(P0)
T['T_LAST'] = '%.1f' % edge(O0 + 4)
T['WIN_A'], T['WIN_B'] = '%.0f' % (edge(P0) - 15), '%.0f' % (edge(O0 + 4) + 15)
T['LAT_CIRC'], T['LAT_FFT'], T['LAT_SHF'], T['LAT_OUT'] = C0 - P0, F0 - P0, S0 - P0, O0 - P0
T['SIDE'] = str(side)
T['E'] = str(e)
T['SHIFT'] = str(sv)
# stage table
rows = [('PFB output (<code>pfb_tdata_s</code>)', P0, ['%08x' % w for w in pfb], ['I %d, Q %d' % iq(w) for w in pfb], 'tag 0,1,2,3'),
        ('the wire swap (<code>pfb_tdata</code>)', P0, ['%08x' % swp(w) for w in pfb], ['re %d, im %d' % (iq(swp(w))[1], iq(swp(w))[0]) for w in pfb], 'same numbers, halves exchanged'),
        ('circ_buffer output (<code>circ_tdata</code>)', C0, ['%08x' % w for w in circ], ['re %d, im %d' % (a, b) for a, b in x], 'slot 0..3; side %d%s' % (side, ' (rotated by 2)' if side else '')),
        ('fft4 output (<code>fft_tdata_s</code>, <code>fft_tuser_raw</code>)', F0, ['%08x / %04x' % (e_[0], e_[1]) for e_ in exp], ['ch%d: re %d, im %d' % (k, s16(e_[0]), s16(e_[0] >> 16)) for k, e_ in enumerate(exp)], 'BLK_EXP %d' % e),
        ('exp_shifter output (<code>shift_tdata</code>)', S0, ['%08x' % s[0] for s in sh], ['ch%d: re %d, im %d' % ((k,) + iq(s[0])) for k, s in enumerate(sh)], 'shift %d' % sv),
        ('core output (<code>m_axis_tdata</code>)', O0, ['%08x' % h(R[O0 + k], 'out_data') for k in range(4)], ['ch%d' % (h(R[O0 + k], 'out_user') & 15) for k in range(4)], 'tuser [3:0] = channel')]
t = ['<div class="tw"><table class="mono"><thead><tr><th>stage</th><th>on the wires (ns)</th><th>word 0</th><th>word 1</th><th>word 2</th><th>word 3</th><th>note</th></tr></thead><tbody>']
for name, r0, ws, vs, note in rows:
    t.append('<tr><td class="sans">%s</td><td>%.1f &hellip; %.1f</td>%s<td class="sans">%s</td></tr>' % (
        name, edge(r0), edge(r0 + 4), ''.join('<td>%s<br><span class="mut">%s</span></td>' % (w, v) for w, v in zip(ws, vs)), note))
t.append('</tbody></table></div>')
T['STAGES'] = '\n'.join(t)
# butterfly worked example
T['X0'], T['X1'], T['X2'], T['X3'] = [cplx(v) for v in x]
T['A'], T['B'], T['C'], T['D'] = cplx(A), cplx(B), cplx(Cc), cplx(Dd)
T['XX0'], T['XX1'], T['XX2'], T['XX3'] = [cplx(v) for v in X]
T['XR0'], T['XR1'], T['XR2'], T['XR3'] = [cplx(v) for v in Xr]
T['MAXABS'] = str(max(abs(c) for v in X for c in v))
T['OUT0'], T['OUT1'], T['OUT2'], T['OUT3'] = ['%d %s j%d' % (iq(s[0])[0], '+' if iq(s[0])[1] >= 0 else '-', abs(iq(s[0])[1])) for s in sh]
# rotation demo on this frame: channels with and without the rotation
z = np.array([complex(a, b) for a, b in x])
undo = np.roll(z, 2) if side else z
Xa, Xb = np.fft.ifft(z) * 4, np.fft.ifft(undo) * 4
T['ROT'] = ' '.join('ch%d: %s' % (k, '%+.0f' % (Xb[k] / Xa[k]).real if abs(Xa[k]) > 0 else 'n/a') for k in range(4))
# the two sides next to each other: the frame before (side 0) and this one (side 1)
Cp, Pp = C0 - 4, P0 - 4
assert all(R[Cp + k]['circ_valid'] == '1' and R[Pp + k]['pfb_valid'] == '1' for k in range(4))
assert [swp(h(R[Pp + k], 'pfb_tdata_s')) for k in range(4)] == [h(R[Cp + k], 'circ_data') for k in range(4)]
t = ['<div class="tw"><table class="mono"><thead><tr><th>circ slot k</th><th>frame before (side 0): word</th><th>came from PFB phase</th>'
     '<th>this frame (side 1): word</th><th>came from PFB phase</th></tr></thead><tbody>']
for k in range(4):
    t.append('<tr><td>%d</td><td>%08x</td><td>%d</td><td>%08x</td><td><b>%d</b></td></tr>' % (
        k, h(R[Cp + k], 'circ_data'), k, circ[k], (k + 2) & 3))
t.append('</tbody></table></div>')
T['ROTTAB'] = '\n'.join(t)
T['T_PREV'] = '%.1f' % edge(Cp)
T['T_CIRC'] = '%.1f' % edge(C0)
T['T_PFB'] = '%.1f' % edge(P0)
T['T_FFT'] = '%.1f' % edge(F0)
T['T_SHF'] = '%.1f' % edge(S0)
T['T_OUT'] = '%.1f' % edge(O0)
T['FFTLAT'] = F0 - (C0 + 3)
T['PFB0'], T['PFB1'], T['PFB2'], T['PFB3'] = ['%08x' % w for w in pfb]
T['CIRC0'], T['CIRC1'], T['CIRC2'], T['CIRC3'] = ['%08x' % w for w in circ]
T['SHF0'] = '%08x' % sh[0][0]
T['FFT0'] = '%08x' % exp[0][0]
# pipeline picture: valid strobes per stage over the 70 trace rows, this frame highlighted
lanes = [('PFB out', 'pfb_valid', P0), ('circ_buffer out', 'circ_valid', C0), ('fft4 out', 'fft_valid', F0),
         ('exp_shifter out', 'shf_valid', S0), ('core out', 'out_valid', O0)]
lw, cw, rh, top = 120, 10, 28, 28
W = lw + cw * len(R) + 10
H = top + rh * len(lanes) + 34
o = ['<svg class="pl" viewBox="0 0 %d %d" role="img" aria-label="Valid strobes of five stages over 70 clocks; the followed frame highlighted">' % (W, H)]
for j, (name, key, r0) in enumerate(lanes):
    y = top + j * rh
    o.append('<text class="rl" x="%d" y="%d" text-anchor="end">%s</text>' % (lw - 8, y + 17, name))
    for n, r in enumerate(R):
        if r[key] == '1':
            cls = 'on hit' if r0 <= n < r0 + 4 else 'on'
            o.append('<rect class="%s" x="%d" y="%d" width="%d" height="%d" rx="1"/>' % (cls, lw + n * cw + 1, y + 5, cw - 2, rh - 10))
for n in range(0, len(R), 10):
    o.append('<text class="tl" x="%d" y="%d" text-anchor="middle">%.0f</text>' % (lw + n * cw, H - 10, edge(n)))
o.append('<text class="tl" x="%d" y="%d" text-anchor="end">ns</text>' % (lw - 8, H - 10))
o.append('</svg>')
T['PIPE'] = '\n'.join(o)

page = open(os.path.join(HERE, 'lesson_template.html'), encoding='utf-8').read()
for k, v in T.items():
    page = page.replace('{{%s}}' % k, str(v))
left = [p for p in page.split('{{')[1:]]
assert not left, 'unfilled placeholders: %s' % [p.split('}}')[0] for p in left]
open(os.path.join(HERE, 'v6_core_lesson.html'), 'w', encoding='utf-8').write(page)
print('wrote v6_core_lesson.html; frame: pfb row %d, circ %d, fft %d, shf %d, out %d, side %d, e %d, shift %d' % (P0, C0, F0, S0, O0, side, e, sv))
