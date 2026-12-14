"""v6 host test helper: write the resampler model's tap tables (the golden reference, resamp_model.py) and their
tap-write checksums (gen_noc.py tw_checksum) as text, for test_v6_host.cpp. Read-only use of the model.
Usage: python3 -I dump_taps.py <MyAV root> <out file> r1 r2 ...
Out: per r one line "R <r repr> <checksum>" then 257 lines of 32 ints."""
import sys, importlib.util

root, out, rs = sys.argv[1], sys.argv[2], [float(a) for a in sys.argv[3:]]

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

rm = load('resamp_model', root + '/v6/rtl/resamp/model/resamp_model.py')

def tw_checksum(taps):                       # verbatim from v6/rtl/noc/model/gen_noc.py:48-53
    tsum = 0
    for r, row in enumerate(taps):
        for j, t in enumerate(row):
            tsum = ((((tsum << 1) | (tsum >> 31)) & 0xFFFFFFFF) + (((r * 32 + j) << 18) ^ (t & 0xFFFFFFFF))) & 0xFFFFFFFF
    return tsum

with open(out, 'w') as f:
    for r in rs:
        H = rm.design_taps(r)
        f.write('R %r %d %d\n' % (r, tw_checksum(H), rm.step_of(r) if r < 1.0 else 0))
        for row in H:
            f.write(' '.join(str(v) for v in row) + '\n')
print('wrote %d tables to %s' % (len(rs), out))
