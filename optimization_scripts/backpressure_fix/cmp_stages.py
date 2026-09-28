#!/usr/bin/env python3
"""Compare per-stage AXI transfer streams between the LEAN and THROTTLED runs.

Both runs feed the identical stimulus to the identical core.  Backpressure may
only change WHEN a beat is transferred, never its VALUE or ORDER.  So for a
correct core every stage's transfer sequence must be identical.  The first
stage that diverges is the module that mishandles the stall -- everything
downstream of it diverges as a consequence.

Stage order (dataflow):
    buf  -> pfb -> circ -> fft -> exp -> down -> fin
"""
import os
import numpy as np

SCR = '/tmp/claude-1000/-home-avgarde-MyAV/56dcc636-5da4-48c2-86bf-82d3094d087b/scratchpad/'
STAGES = [('buf', 'input_buffer out'),
          ('pfb', 'pfb_2x out'),
          ('circ', 'circ_buffer out'),
          ('fft', 'xfft out'),
          ('exp', 'exp_shifter out'),
          ('down', 'downselect out'),
          ('fin', 'count_cycle / final out')]


def load(p):
    if not os.path.exists(p):
        return None
    raw = open(p, 'rb').read()
    n = len(raw) // 8
    return np.frombuffer(raw[:n * 8], dtype='>u8')


print("=" * 78)
print("PER-STAGE DIVERGENCE: lean vs throttled (same core, same stimulus)")
print("=" * 78)
print("  %-6s %-24s %9s %9s   %s" % ("stage", "module", "lean", "thr", "first divergence"))
print("  " + "-" * 74)

first_bad = None
for tag, desc in STAGES:
    L = load(SCR + 'instrlean_%s.bin' % tag)
    T = load(SCR + 'instrthr_%s.bin' % tag)
    if L is None or T is None:
        print("  %-6s %-24s %9s %9s   (missing)"
              % (tag, desc, 'n/a' if L is None else len(L), 'n/a' if T is None else len(T)))
        continue
    n = min(len(L), len(T))
    if n == 0:
        print("  %-6s %-24s %9d %9d   (empty)" % (tag, desc, len(L), len(T)))
        continue
    eq = L[:n] == T[:n]
    if eq.all():
        verdict = "IDENTICAL over %d beats" % n
    else:
        idx = int(np.argmin(eq))
        verdict = "*** DIVERGES at beat %d ***" % idx
        if first_bad is None:
            first_bad = (tag, desc, idx, L, T)
    print("  %-6s %-24s %9d %9d   %s" % (tag, desc, len(L), len(T), verdict))

print()
if first_bad is None:
    print("  VERDICT: no stage diverged -- core is stall-transparent in this window.")
else:
    tag, desc, idx, L, T = first_bad
    print("=" * 78)
    print("FIRST FAULTING STAGE: %s  (%s)  at beat %d" % (tag, desc, idx))
    print("=" * 78)
    lo = max(0, idx - 4)
    for i in range(lo, min(len(L), len(T), idx + 6)):
        mark = "  <== FIRST DIFF" if i == idx else ""
        print("   beat %6d   lean %016X   thr %016X%s" % (i, L[i], T[i], mark))
    print()
    print("  Everything downstream of %s diverges as a consequence; the fault" % tag)
    print("  is in this module's handling of a mid-stream tready deassertion.")
