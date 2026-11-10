"""Compare two beat files (one '<tdata> <tlast> <phase>' line per accepted beat).
Usage: python3 -I cmp_beats.py <reference> <run>   ->   prints "<run beats> <ref beats> <differing> <first diff | ->"
(differences counted over the common length)."""
import sys
a = [l.split() for l in open(sys.argv[1]) if l.strip()]
b = [l.split() for l in open(sys.argv[2]) if l.strip()]
n = min(len(a), len(b))
d = [i for i in range(n) if a[i] != b[i]]
print('%d %d %d %s' % (len(b), len(a), len(d), d[0] if d else '-'))
