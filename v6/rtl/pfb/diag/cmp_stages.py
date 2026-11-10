"""Compare the accepted-beat sequences of a run against a reference run, stage by stage.
A correct pipeline gives the SAME sequence whatever the input cadence (only the clock timing changes).
Usage: python3 -I cmp_stages.py <ref out.txt> <run out.txt> [...more runs]
Prints per stage (buf = input_buffer->pfb, pfb = pfb->circ, circ = circ out): beats, first differing beat,
number of differing beats over the common length."""
import sys

def load(p):
    try:
        return [l.split() for l in open(p) if l.strip()]
    except FileNotFoundError:
        return None

def cmp(ref, run):
    if ref is None or run is None:
        return 'missing'
    n = min(len(ref), len(run))
    diffs = [i for i in range(n) if ref[i] != run[i]]
    first = diffs[0] if diffs else None
    s = 'beats %d/%d, ' % (len(run), len(ref))
    if first is None:
        s += 'IDENTICAL' + ('' if len(run) == len(ref) else ' (common part)')
    else:
        s += 'first diff at beat %d (ref %s / run %s), %d of %d differ' % (first, ' '.join(ref[first]), ' '.join(run[first]), len(diffs), n)
    return s

ref = sys.argv[1]
for run in sys.argv[2:]:
    print('== %s' % run)
    for tag, suf in (('buf ', '.buf'), ('pfb ', '.pfb'), ('circ', '')):
        print('   %s %s' % (tag, cmp(load(ref + suf), load(run + suf))))
    g = load(run + '.gap')
    if g:
        print('   clocks between PFB input beats: ' + ', '.join('%s:%s' % (a, b) for a, b in g))
