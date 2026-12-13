"""v6.1 (2026-12-12): v6 block 4 model + W0 A6, W3 frame index, W4 dBFS codes (dbfs_model.py), cap 347.
v6 block 4 -- reference model of the v6 packet gate (M = 4), written from the packet spec (BUILD_PLAN.md section B)
and the v5 gate's documented rules, not from the v6 RTL.

  packet = W0 {A5, ant, 0000}, W1 lo, W2 = channel numbers of the mask ascending in bytes [31:24] .. [7:0], FF = empty,
           then F frames x the masked channels (data unchanged); tlast on the last word
  a packet opens at a ch0 (in order) while none is open and mask != 0; mask, F, lo, ant are taken at that ch0
  F = min(clamp(fcap, 1, 349), floor(349 / k)), k = popcount(mask)
  frames with mask 0 (no packet open) are dropped
  channel order: after a ch0 the gate expects 1, 2, 3, 0, ... A record that breaks the order ends alignment: it is
  not stored, the open packet closes early (its last stored word gets tlast; if it had no word, nothing is sent), and
  records are dropped until the next ch0. Before the first ch0 (and after a reset) records are dropped.
  soft or hard reset: the open (uncommitted) packet is lost; packets completed before it are delivered.

Usage:
  gate_model.py check EV OUT [--overload]   -> prints PASS/FAIL lines; --overload: output must be whole model packets,
                                               in order, some may be missing (discarded whole), never a fragment
  OUT may hold "H" lines (hard reset): an unfinished packet before one is CUT (allowed only with --overload, one per H)
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dbfs_model import code, code_float, iq_pow


def popc(m):
    return bin(m).count('1')


def slots(m):
    w = [c for c in range(4) if m >> c & 1] + [0xFF] * 4
    return (w[0] << 24) | (w[1] << 16) | (w[2] << 8) | w[3]


def model(ev_lines):
    pkts, op, aligned, exp, fcnt = [], None, False, 0, 0
    model.float_codes = []

    def emit(p):
        chans = [c for c in range(4) if p['mask'] >> c & 1]
        cs = [code(p['sum'][c], p['fd']) for c in chans] + [0xFF] * (4 - len(chans))
        model.float_codes.append([code_float(p['sum'][c], p['fd']) for c in chans])
        w4 = (cs[0] << 24) | (cs[1] << 16) | (cs[2] << 8) | cs[3]
        hdr = [(0xA6 << 24) | (p['ant'] << 16), p['lo'], slots(p['mask']), p['idx'], w4]
        pkts.append(hdr + p['words'])

    for ln in ev_lines:
        t = ln.split()
        if not t:
            continue
        if t[0] in ('S', 'H'):
            op, aligned, exp, fcnt = None, False, 0, 0
            continue
        ch, d, mask, fcap, lo, ant = int(t[1]), int(t[2], 16), int(t[3]), int(t[4]), int(t[5], 16), int(t[6])
        f_now = fcnt                                       # the gate's fcnt before this record's increment
        if ch == 0:
            fcnt = (fcnt + 1) & 0xFFFFFFFF                 # every accepted ch0 counts (aligned or not)
        if not aligned and ch != 0:
            continue
        if aligned and ch != exp:
            aligned = False
            if op is not None and op['words']:
                emit(op)
            op = None
            continue
        aligned, exp = True, (ch + 1) % 4
        if ch == 0 and op is None and mask != 0:
            k = popc(mask)
            fc = 1 if fcap == 0 else min(fcap, 347)
            op = dict(mask=mask, F=min(fc, 347 // k), lo=lo, ant=ant, fd=0, words=[], last=max(c for c in range(4) if mask >> c & 1),
                      idx=f_now, sum=[0] * 4, pend=[0] * 4)
            assert op['F'] * k <= 347
        if op is not None and op['mask'] >> ch & 1:
            op['words'].append(d)
            op['pend'][ch] = iq_pow(d)
            if ch == op['last']:                           # a whole frame: its squares join the sums
                for c in range(4):
                    op['sum'][c] += op['pend'][c]
                op['pend'] = [0] * 4
                op['fd'] += 1
                if op['fd'] == op['F']:
                    emit(op)
                    op = None
    return pkts


def read_out(path):
    pk, cur, cuts, nh = [], [], 0, 0
    for ln in open(path):
        t = ln.split()
        if t[0] == 'H':
            nh += 1
            if cur:
                cuts += 1
            cur = []
            continue
        try:
            cur.append(int(t[0], 16))
        except ValueError:                             # X / Z from the simulator: never equal to a model word
            cur.append(-1)
        if int(t[1]):
            pk.append(cur)
            cur = []
    return (cuts, nh), pk, cur


def main():
    if len(sys.argv) < 4 or sys.argv[1] != 'check':
        print(__doc__)
        sys.exit(2)
    ev, out, ovl = sys.argv[2], sys.argv[3], '--overload' in sys.argv
    exp = model(open(ev))
    (cuts, nh), got, tail = read_out(out)
    ok = True

    def rep(name, cond, text):
        nonlocal ok
        ok &= bool(cond)
        print('%s %s %s' % ('PASS' if cond else 'FAIL', name, text))

    nexp = sum(len(p) for p in exp)
    rep('nonempty', len(exp) > 10 and nexp > 1000, 'model packets %d, words %d' % (len(exp), nexp))
    rep('no_fragment_at_end', not tail, 'words after the last tlast: %d' % len(tail))
    rep('hard_reset_cuts', cuts == 0 or (ovl and cuts <= nh), 'packets cut by a hard reset: %d (hard resets %d)' % (cuts, nh))
    hdr_ok = all(len(p) >= 6 and p[0] >> 24 == 0xA6 and p[0] & 0xFFFF == 0 and len(p) <= 352 for p in got)
    rep('headers_marker', hdr_ok, 'every output packet starts A6, W0[15:0] = 0, has a payload, <= 352 words')
    fdiff = max([abs(((e[4] >> (24 - 8 * i)) & 0xFF) - fc) for e, fcs in zip(exp, model.float_codes) for i, fc in enumerate(fcs)] or [0])
    rep('dbfs_vs_float', fdiff <= 1, 'model W4 codes vs float 10 log10: worst %d code(s) (0.5 dB each)' % fdiff)
    if not ovl:
        same = (got == exp)
        first = next((i for i in range(min(len(got), len(exp))) if got[i] != exp[i]), None)
        detail = 'packets %d vs model %d' % (len(got), len(exp))
        if first is not None:
            g, e = got[first], exp[first]
            j = next((i for i in range(min(len(g), len(e))) if g[i] != e[i]), min(len(g), len(e)))
            detail += '; first difference: packet %d word %d (got %s, model %s; lengths %d / %d)' % (
                first, j, '%08x' % g[j] if j < len(g) else '-', '%08x' % e[j] if j < len(e) else '-', len(g), len(e))
        rep('bitexact', same, detail)
    else:
        i = 0
        bad = 0
        for p in got:                                   # greedy in order; a miss does not consume the model list
            k = i
            while k < len(exp) and exp[k] != p:
                k += 1
            if k == len(exp):
                bad += 1
            else:
                i = k + 1
        rep('overload_whole_packets', bad == 0 and len(got) > 0,
            'output packets %d, model packets %d, output packets that are not a model packet in order: %d' % (len(got), len(exp), bad))
        rep('overload_lost_some', len(got) < len(exp), 'packets discarded: %d' % (len(exp) - len(got)))
    # payload length per header: F x k words (or fewer after an early close)
    lens = sorted(set(len(p) - 5 for p in exp))
    print('MODEL packets %d words %d payload lengths %s' % (len(exp), nexp, lens[:12] + (['...'] if len(lens) > 12 else [])))
    print('RESULT', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
