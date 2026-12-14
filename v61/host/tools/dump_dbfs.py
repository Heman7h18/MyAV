"""dump_dbfs.py -- writes "S F code" lines from the v6.1 bit-exact dBFS model (v6/rtl/v61/model/dbfs_model.py) for the host
unit test (test_v6_host <taps> <this file>): random S over the full range for F 1..347 + the edges. 2026-12-14.
usage: python3 -I dump_dbfs.py <MyAV root> <out file>"""
import random, sys
sys.path.insert(0, sys.argv[1] + '/v6/rtl/v61/model')
import dbfs_model as d
random.seed(7)
v = []
for _ in range(20000):
    f = random.randint(1, 347)
    s = random.randint(0, f * 2 ** 31) if random.random() < 0.5 else int(f * 2 ** random.uniform(-32, 31))
    v.append((s, f))
for f in (1, 2, 86, 115, 173, 347):
    for s in (0, 1, 3, 255, 256, 257, f, f << 30, f << 31, (f << 31) - 1):
        v.append((s, f))
with open(sys.argv[2], 'w') as o:
    for s, f in v:
        o.write('%d %d %d\n' % (s, f, d.code(s, f)))
