"""v6 host replay check (DESIGN 9 step 3): an independent reference demux -- written from the packet spec (BUILD_PLAN B),
not from the C++ -- compared with the host's replay output files <prefix>_c<ch>.sc16. Input: either the core's own
output (block 7 capture log_o<i>.txt: "<run> <word hex> <tlast>", gen_noc.py core_out_packets) or what the testbench
received through the crossbar (log_r<i>.txt: "P <length> <seq> <ht> <eob>" + 64-bit payload lines, gen_noc.py
received()). With log_r the reference sees exactly the packets the host saw (a reset can cut a core packet on the
bus side, block 7 DESIGN 2), with log_o it also checks that nothing was lost between the core and the host.
Per packet: W2 slots -> k channels; F = (n - 3) // k whole frames; channel c gets its word of every frame, a channel
not in the packet gets F zero samples. Usage: python3 -I replay_ref.py <log_o> <prefix>. Prints PASS / FAIL."""
import struct, sys

log_o, pre = sys.argv[1], sys.argv[2]
pk, cur = [], []
lines = open(log_o).read().split('\n')
if any(l.startswith('P ') for l in lines):
    ln_ = None
    for l in lines:
        f = l.split()
        if not f:
            continue
        if f[0] == 'P':
            if ln_ is not None:
                pk.append(cur[:(ln_ - 8) // 4])
            ln_, cur = int(f[1]), []
        else:
            x = int(f[0], 16); cur += [x >> 32, x & 0xFFFFFFFF]
    if ln_ is not None:
        pk.append(cur[:(ln_ - 8) // 4])
    cur = []
else:
    for l in lines:
        f = l.split()
        if not f:
            continue
        cur.append(int(f[1], 16))
        if f[2] == '1':
            pk.append(cur); cur = []
ref = [[] for _ in range(4)]
for p in pk:
    w2 = p[2]
    sl = [(w2 >> (24 - 8 * s)) & 0xFF for s in range(4)]
    ch = [c for c in sl if c != 0xFF]
    k = len(ch); F = (len(p) - 3) // k
    for c in range(4):
        if c in ch:
            s = ch.index(c)
            ref[c] += [p[3 + f * k + s] for f in range(F)]
        else:
            ref[c] += [0] * F
ok = True
for c in range(4):
    raw = open('%s_c%d.sc16' % (pre, c), 'rb').read()
    got = [((i & 0xFFFF) << 16) | (q & 0xFFFF) for i, q in struct.iter_unpack('<hh', raw)]
    same = got == ref[c]
    ok = ok and same
    first = next((i for i in range(min(len(got), len(ref[c]))) if got[i] != ref[c][i]), None)
    print('  %s  channel %d: host %d samples, reference %d%s' % ('PASS' if same else 'FAIL', c, len(got), len(ref[c]),
          '' if same else ', first difference at %s' % first))
print('REPLAY_REF %s (%d packets, tail words without tlast %d)' % ('PASS' if ok else 'FAIL', len(pk), len(cur)))
sys.exit(0 if ok else 1)
