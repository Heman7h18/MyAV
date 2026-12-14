#!/usr/bin/env python3
"""pkt_table61.py (v6.1 manual check, 2026-12-13): the packets of a lane-bench run, readable.
   python3 pkt_table61.py DIR [--lanes 0,1,2,3] [--run R]
DIR holds log_o<lane>.txt (lane bench "run word tlast tuser"; system bench with --sys: "run word tlast clk"). Prints
  1 per lane, every packet: clock of W0, type (CHAN = A6 channelizer / RAW = A7), W3 (frame index; raw: sample index),
    channels (W2 slots), frames, dBFS per slot (W4 code / -2), length
  2 one table lined up by W3: for each (type, W3) which lanes sent it and whether their payloads are bit-identical
    (identical only when the lanes were fed identical input, e.g. df4; the AoA runs feed each lane its own antenna phase)
  3 mode switches per lane (CHAN <-> RAW) with the clock and W3 at which each happened
"""
import argparse, os

ap = argparse.ArgumentParser()
ap.add_argument('dir'); ap.add_argument('--lanes', default='0,1,2,3'); ap.add_argument('--run', type=int)
ap.add_argument('--sys', action='store_true', help='system bench logs (4th column = ce_clk counter; lane bench: tuser)')
a = ap.parse_args()
lanes = [int(x) for x in a.lanes.split(',')]


def packets(l):
    fn = os.path.join(a.dir, 'log_o%d.txt' % l)
    if not os.path.exists(fn):
        return []
    rows = [r.split() for r in open(fn) if r.strip()]
    if not rows:
        return []
    run = a.run if a.run is not None else max(int(r[0]) for r in rows)
    pk, cur, c0 = [], [], None
    for r in rows:
        if int(r[0]) != run:
            continue
        if not cur:
            c0 = int(r[3]) if (a.sys and len(r) > 3) else '-'
        cur.append(int(r[1], 16))
        if r[2] == '1':
            pk.append((c0, cur)); cur = []
    return pk


def desc(w):
    m = w[0] >> 24
    typ = {0xA6: 'CHAN', 0xA7: 'RAW'}.get(m, 'W0=%08x' % w[0])
    sl = [(w[2] >> (24 - 8 * k)) & 0xFF for k in range(4)] if len(w) > 2 else []
    ch = [c for c in sl if c not in (0xFF, 0xFE)]
    codes = [(w[4] >> (24 - 8 * k)) & 0xFF for k in range(4)] if len(w) > 4 else []
    if typ == 'RAW':
        db = ['%.1f' % (-codes[0] / 2)] if codes else []
        return typ, w[3], 'raw', 347, db
    k = max(1, len(ch))
    return typ, (w[3] if len(w) > 3 else -1), ''.join(map(str, ch)), (len(w) - 5) // k, ['%.1f' % (-c / 2) for c in codes[:len(ch)]]


P = {l: packets(l) for l in lanes}
for l in lanes:
    print('=== lane %d: %d packets' % (l, len(P[l])))
    print('    %-9s %-5s %-8s %-5s %-6s %-22s %s' % ('clock' if a.sys else 'k', 'type', 'W3', 'ch', 'frames', 'dBFS per channel', 'len'))
    for c0, w in P[l]:
        t, w3, ch, fr, db = desc(w)
        print('    %-9s %-5s %-8s %-5s %-6s %-22s %d' % (c0, t, w3, ch, fr, ' '.join(db), len(w)))
print('=== lined up by W3 (type, W3): lanes that sent it; "same" = payload bit-identical on those lanes')
keys = {}
for l in lanes:
    for c0, w in P[l]:
        t, w3, *_ = desc(w)
        keys.setdefault((t, w3), {})[l] = (c0, w[5:])
for (t, w3) in sorted(keys, key=lambda k: (k[1], k[0])):
    have = keys[(t, w3)]
    pl = [v[1] for v in have.values()]
    same = all(p == pl[0] for p in pl)
    miss = [l for l in lanes if l not in have]
    print('    %-5s W3 %-8d lanes %-10s %-5s clocks %s%s' % (t, w3, ','.join(map(str, sorted(have))), 'same' if same else 'diff',
          [have[l][0] for l in sorted(have)], '' if not miss else '   MISSING on %s' % miss))
print('=== mode switches (CHAN <-> RAW) per lane')
for l in lanes:
    prev, sw = None, []
    for c0, w in P[l]:
        t = desc(w)[0]
        if prev is not None and t != prev:
            sw.append('%s->%s at clock %s (W3 %d)' % (prev, t, c0, desc(w)[1]))
        prev = t
    print('    lane %d: %d switches %s' % (l, len(sw), sw))
