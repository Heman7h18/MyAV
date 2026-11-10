"""Negative control for the block 2 gate: v6_pfb_2x with the tag shift moved one edge LATE (tvalid_d[7]).
(The other direction, tvalid_d[5], is the unmodified theseus original, run as its own negative control.)
Usage: python3 -I mk_mutants.py <src/v6_pfb_2x.v> <out dir>"""
import os, sys
src, out = sys.argv[1], sys.argv[2]
t = open(src).read()
old = "if (tvalid_d[6] == 1'b1) begin          // v6:"
if t.count(old) != 1:
    sys.exit('mutant d7: target found %d times' % t.count(old))
open(os.path.join(out, 'v6_pfb_2x_d7.v'), 'w').write(t.replace(old, "if (tvalid_d[7] == 1'b1) begin          // MUTANT d7:"))
print('d7|tag shifted one edge late (tvalid_d[7])')
