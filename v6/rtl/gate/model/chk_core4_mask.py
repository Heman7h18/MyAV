"""v6 block 4 -- detector behaviour inside the whole core (tb_core_gated, detector live). Reads the mask log
"<samples sent> <mask>" (one line per change) and the tone windows of gen_core4_stim.py. Checks:
  ON   : in each window the mask equals exactly the set of active tones from 600 samples after the start to the end
  OFF  : 2,500 samples after each window (hang 4 ticks = 2048 clocks = at most ~1,000 samples) the mask is 0 until
         the next window
  QUIET: the mask is 0 before the first window
--hard (stimulus with hard on / off steps): a step splatters into the neighbouring channels for about one filter length,
  so the neighbours may open and are held for one hang (v5 behaviour, see README); then ON = the tone channels are in
  the mask from 600 samples after the start, and the mask equals them exactly from 1,800 samples on (hang 4 ticks =
  2048 clocks <= ~1,000 samples at any tested rhythm); the extra channels seen are printed as INFO.
Usage: chk_core4_mask.py <mask.txt> [--hard]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_core4_stim import NS, WIN  # noqa: E402

ch = [(0, 0)]
for ln in open(sys.argv[1]):
    s, m = ln.split()
    ch.append((int(s), int(m)))


def mask_at(n):
    m = 0
    for s, v in ch:
        if s <= n:
            m = v
    return m


starts = sorted({(a, b) for _, a, b in WIN})
res = []
hard = '--hard' in sys.argv
for a, b in starts:
    want = sum(1 << k for k, a2, b2 in WIN if (a2, b2) == (a, b))
    if hard:
        bad = [(n, mask_at(n)) for n in range(a + 600, b, 100) if mask_at(n) & want != want]
        res.append(('ON  window %d-%d: tone channels %s open from +600' % (a, b, format(want, '04b')), not bad, 'wrong at %s' % bad[:3]))
        bad = [(n, mask_at(n)) for n in range(a + 1800, b, 100) if mask_at(n) != want]
        res.append(('ON  window %d-%d: mask == %s from +1800' % (a, b, format(want, '04b')), not bad, 'wrong at %s' % bad[:3]))
        extra = 0
        for n in range(a, b, 20):
            extra |= mask_at(n) & ~want
        print('INFO MASK onset window %d-%d: extra channels opened by the step: %s' % (a, b, format(extra, '04b')))
    else:
        pts = range(a + 600, b, 100)
        bad = [(n, mask_at(n)) for n in pts if mask_at(n) != want]
        res.append(('ON  window %d-%d: mask == %s' % (a, b, format(want, '04b')), not bad, 'wrong at %s' % bad[:3]))
nxt = [a for a, _ in starts[1:]] + [NS]
for (a, b), c in zip(starts, nxt):
    pts = range(b + 2500, c, 100)
    bad = [(n, mask_at(n)) for n in pts if mask_at(n) != 0]
    res.append(('OFF after %d until %d: mask == 0' % (b, c), not bad, 'wrong at %s' % bad[:3]))
bad = [(n, mask_at(n)) for n in range(0, starts[0][0], 100) if mask_at(n) != 0]
res.append(('QUIET before %d: mask == 0' % starts[0][0], not bad, 'wrong at %s' % bad[:3]))
res.append(('log has changes', len(ch) > 6, '%d changes' % (len(ch) - 1)))
for n, ok, d in res:
    print('%s MASK %s %s' % ('PASS' if ok else 'FAIL', n, '' if ok else d))
print('RESULT', 'PASS' if all(ok for _, ok, _ in res) else 'FAIL')
