"""Negative controls for the fft4 gate: write deliberately broken copies of src/fft4.v into build/.
Each mutant is an exact text replacement; the script refuses if the text is not found the expected number of
times (so a stale mutant can never silently equal the real file). Prints "name|what" per mutant.
Usage: python3 -I mk_mutants.py <src/fft4.v> <build dir>"""
import os, sys

MUT = {
  'halfdown': ('round half DOWN instead of to even',
               [(" + $signed({18'd0, x[1]})", "", 1), (" + $signed({18'd0, x[2]})", "", 1), (" + $signed({18'd0, x[3]})", "", 1)]),
  'halfup':   ('round half UP instead of to even',
               [("x[1]})", "1'b1})", 1), ("x[2]})", "1'b1})", 1), ("x[3]})", "1'b1})", 1)]),
  'forward':  ('forward DFT (X1 and X3 swapped)',
               [("v[2] <= cr - di;   v[3] <= ci + dr;", "v[2] <= cr + di;   v[3] <= ci - dr;", 1),
                ("v[6] <= cr + di;   v[7] <= ci - dr;", "v[6] <= cr - di;   v[7] <= ci + dr;", 1)]),
  'expmin':   ('never chooses e = 1', [("(&f1) ? 2'd1 :", "", 1)]),
  'slots':    ('5 frames into 4 buffer slots', [("(reserved_nx != 3'd4)", "(reserved_nx != 3'd5)", 1)]),
  'stallfull':('only 2 slots: refuses input at full rate', [("(reserved_nx != 3'd4)", "(reserved_nx != 3'd2)", 1)]),
  'unstable': ('output data changes while stalled',
               [("        o_last <= (rd_word == 2'd3);\n    end\n",
                 "        o_last <= (rd_word == 2'd3);\n    end else if (o_valid & ~m_axis_data_tready) begin\n"
                 "        o_data <= o_data ^ 32'h1;\n    end\n", 1)]),
  'noreset':  ('full_cnt not cleared by reset', [("        full_cnt <= 3'd0;\n", "", 1)]),
}

src, out = sys.argv[1], sys.argv[2]
text = open(src).read()
for name, (what, reps) in MUT.items():
    t = text
    for old, new, n in reps:
        if t.count(old) != n:
            sys.exit('mutant %s: "%s" found %d times, expected %d' % (name, old.strip(), t.count(old), n))
        t = t.replace(old, new)
    open(os.path.join(out, 'fft4_%s.v' % name), 'w').write(t)
    print('%s|%s' % (name, what))
