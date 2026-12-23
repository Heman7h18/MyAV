"""v7 (2026-12-23): reference model of v7_chan_pkt_gate (M = 16), written from the packet format in docs / the RTL header, not
from the RTL logic. Same event / output files and rules as v6/rtl/v61/model/gate_model.py; differences: 16 channels, 8 header
words (W0 A8 + ant + mask, W1 lo, W2 10000000, W3 index, W4..W7 one dBFS code per channel number, FF = not sent), cap 344,
and the dBFS code of a packet closed early counts every sample sent.
  gate_model7.py check EV OUT [--overload]"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'v6', 'rtl', 'v61', 'model'))
from dbfs_model import code, code_float, iq_pow


HP = 344                                               # payload words: 352 - 8 header words


def popc(m):
    return bin(m).count('1')




def model(ev_lines):
    pkts, op, aligned, exp, fcnt = [], None, False, 0, 0
    model.float_codes = []

    def emit(p):
        on = [c for c in range(16) if p['mask'] >> c & 1]
        cs = [code(p['sum'][c], p['n'][c]) if c in on else 0xFF for c in range(16)]
        model.float_codes.append([(c, code_float(p['sum'][c], p['n'][c])) for c in on])
        w47 = [(cs[4 * i] << 24) | (cs[4 * i + 1] << 16) | (cs[4 * i + 2] << 8) | cs[4 * i + 3] for i in range(4)]
        hdr = [(0xA8 << 24) | (p['ant'] << 16) | p['mask'], p['lo'], 16 << 24, p['idx']] + w47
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
        aligned, exp = True, (ch + 1) % 16
        if ch == 0 and op is None and mask != 0:
            k = popc(mask)
            fc = 1 if fcap == 0 else min(fcap, HP)
            op = dict(mask=mask, F=min(fc, HP // k), lo=lo, ant=ant, fd=0, words=[], last=max(c for c in range(16) if mask >> c & 1),
                      idx=f_now, sum=[0] * 16, n=[0] * 16)
            assert op['F'] * k <= HP
        if op is not None and op['mask'] >> ch & 1:
            op['words'].append(d)
            op['sum'][ch] += iq_pow(d)                     # v7: every sample sent counts
            op['n'][ch] += 1
            if ch == op['last']:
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
    hdr_ok = all(len(p) >= 9 and p[0] >> 24 == 0xA8 and p[0] & 0xFFFF != 0 and p[2] == 0x10000000 and len(p) <= 352 for p in got)
    rep('headers_marker', hdr_ok, 'every output packet starts A8 with a non-zero mask, W2 = 10000000, has a payload, <= 352 words')
    fdiff = max([abs(((e[4 + c // 4] >> (24 - 8 * (c % 4))) & 0xFF) - fc) for e, fcs in zip(exp, model.float_codes) for c, fc in fcs] or [0])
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
    lens = sorted(set(len(p) - 8 for p in exp))
    print('MODEL packets %d words %d payload lengths %s' % (len(exp), nexp, lens[:12] + (['...'] if len(lens) > 12 else [])))
    print('RESULT', 'PASS' if ok else 'FAIL')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
