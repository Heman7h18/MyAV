# v6.1 copy of v6/sim/coherent_v6/model/check_sys.py: + run<R>_v61_hdr (every packet A6, >= 6 words) and run<R>_w3
# (the W3 frame index of packet k identical on every DF lane = the AoA alignment of the v6.1 index).
"""v6 block 9 checker (DESIGN.md section 3): check_sys.py --dir <run dir> [--ref <reference run dir>]
Reads the bench logs of one run (sim.log + log_*.txt) and prints PASS / FAIL lines and RESULT PASS / FAIL.
The expectations depend on the run's own config line (SYS CONFIG scn neg retune nrun): a negative control (neg 1 / 2)
is expected to FAIL the checks named in DESIGN.md -- this checker reports the plain checks; run_sys.sh decides."""
import argparse, os, re, sys

ap = argparse.ArgumentParser()
ap.add_argument('--dir', required=True)
ap.add_argument('--ref', default=None)
A = ap.parse_args()
res = []


def rep(name, ok, text):
    res.append(bool(ok))
    print('%s %s %s' % ('PASS' if ok else 'FAIL', name, text))


def load(d):
    L = dict(ev=[], rb={}, rbs=[], stat={}, cfg=None, tk=None, lanes={}, end=None, timeouts=[])
    for line in open(os.path.join(d, 'sim.log'), errors='replace'):
        f = line.split()
        if not f:
            continue
        if f[0] == 'EV':
            L['ev'].append((int(f[1]), f[2], f[3:]))
        elif f[0] == 'RB' and len(f) == 4:
            L['rbs'].append((int(f[1]), int(f[2]), int(f[3], 16), len(L['ev'])))
        elif f[0] == 'STAT':
            L['stat'].setdefault(int(f[1]), []).append(dict(zip(f[2::2], [int(v) for v in f[3::2]])))
        elif line.startswith('SYS CONFIG'):
            L['cfg'] = dict(zip(f[2::2], f[3::2]))
        elif line.startswith('SYS TK'):
            L['tk'] = (int(f[3]), int(f[5]))
        elif line.startswith('SYS LANE'):
            L['lanes'][int(f[2])] = dict(zip(f[3::2], [int(v) for v in f[4::2]]))
        elif line.startswith('SYS END'):
            L['end'] = int(f[3])
        elif line.startswith('TIMEOUT') or 'FATAL' in line or 'Fatal' in line or line.startswith('ERROR'):
            L['timeouts'].append(line.strip())
    L['c'], L['o'], L['r'], L['d'], L['a'] = {}, {}, {}, {}, {}
    L['cc'], L['oc'] = {}, {}         # ce_clk counter of each core input / output word (last log field)
    for l in range(4):
        cw, cc = {}, {}
        for line in open(os.path.join(d, 'log_c%d.txt' % l)):
            f = line.split()
            if f[0] == 'G':
                cw.setdefault(int(f[1]), []); cc.setdefault(int(f[1]), [])
            else:
                cw.setdefault(int(f[0]), []).append(f[1])
                cc.setdefault(int(f[0]), []).append(int(f[2]) if len(f) > 2 else None)
        L['c'][l], L['cc'][l] = cw, cc
        ow, oc = {}, {}
        for line in open(os.path.join(d, 'log_o%d.txt' % l)):
            f = line.split()
            ow.setdefault(int(f[0]), []).append((f[1], int(f[2])))
            oc.setdefault(int(f[0]), []).append(int(f[3]) if len(f) > 3 else None)
        L['o'][l], L['oc'][l] = ow, oc
        pk, cur = [], None
        for line in open(os.path.join(d, 'log_r%d.txt' % l)):
            f = line.split()
            if f[0] == 'P':
                # the timestamp field is filled by the Ettus pull_pkt only when has_time = 1
                # (sim_cvita_lib.svh:359-360); with has_time 0 it is the never-written field (x): not read
                ht = int(f[4])
                cur = dict(type=int(f[1]), len=int(f[2]), seq=int(f[3]), ht=ht, eob=int(f[5]),
                           time=(int(f[6]) if ht else None), n=int(f[7]), w=[])
                pk.append(cur)
            elif any(ch not in '0123456789abcdef' for ch in f[0].lower()):
                L['xpkt'] = L.get('xpkt', 0) + 1          # an X / Z in a packet word: reported by no_x_packets
                cur['w'] += [-1, -1]
            else:
                v = int(f[0], 16)
                cur['w'] += [v >> 32, v & 0xFFFFFFFF]
        L['r'][l] = pk
        L['d'][l] = [tuple(int(v) for v in line.split()[1:]) for line in open(os.path.join(d, 'log_d%d.txt' % l))]
        L['a'][l] = [line.split()[1:] for line in open(os.path.join(d, 'log_a%d.txt' % l))]
    return L


def runs_of(pk_list, eob_index):
    """split a packet list into runs at EOB packets (the stop of each run ends with an EOB)"""
    out, cur = [], []
    for p in pk_list:
        cur.append(p)
        if p[eob_index]:
            out.append(cur); cur = []
    if cur:
        out.append(cur)
    return out


L = load(A.dir)
cfg = L['cfg'] or {}
scn, neg, retune, nrun = int(cfg.get('scn', -1)), int(cfg.get('neg', -1)), int(cfg.get('retune', 0)), int(cfg.get('nrun', 0))
ddcf = int(cfg.get('ddcf', '0'), 16)    # DDC frequency word of the DF / TMO / cap4 lanes (tb plusarg DDCF)
NAME = {0: 'df', 1: 'mon', 2: 'tmo', 3: 'cap4'}.get(scn, '?')
act = [0, 1, 2, 3] if scn == 3 else [0, 2]
print('# run %s: scn %s neg %d retune %d nrun %d ddcf %08x' % (A.dir, NAME, neg, retune, nrun, ddcf))
rep('config', L['cfg'] is not None and L['end'] is not None and not L['timeouts'],
    'config line read, the run ended normally (SYS END at %s), no TIMEOUT / fatal line %s' % (L['end'], L['timeouts'][:3]))
rep('no_x', all(L['lanes'].get(l, {}).get('xio', 1) == 0 for l in act),
    'no X in any core input / output word on lanes %s' % act)
rep('no_x_packets', L.get('xpkt', 0) == 0, 'packet words with X / Z at the testbench: %d' % L.get('xpkt', 0))

ev = L['ev']
T_of = {}            # (lane, run) -> commanded start time (RSTART lines, in order)
rs_count = {}
for c, k, a in ev:
    if k == 'RSTART':
        l = int(a[0]); rs_count[l] = rs_count.get(l, 0) + 1
        T_of[(l, rs_count[l])] = int(a[1])
# (lane, run) -> the T the LANE was armed with (SR_T_START, written by cfg_lane / the retune, tb_sys.sv): RUN1 / RUN2 lines
# hold it for every active lane, RETUNE for lane 2's second run. It differs from the radio command time on purpose in
# tmo (lane 2's radio command is late) and neg 1 (lane 2's radio command is T + 1).
armT = {}
for c, k, a in ev:
    if k in ('RUN1', 'RUN2'):
        for l in range(4):
            armT[(l, int(k[3]))] = int(a[1])
    elif k == 'RETUNE':
        armT[(2, 2)] = int(a[1])
rel = {}             # lane -> [cnt of each release]
for c, k, a in ev:
    if k == 'REL':
        rel.setdefault(int(a[0]), []).append(c)
rdy = {}
for c, k, a in ev:
    if k == 'RDY':
        rdy.setdefault(int(a[0]), []).append(c)


def rb_after(l, addr, n_end):
    """the readbacks of lane l at addr, in order"""
    return [v for (ll, aa, v, _) in L['rbs'] if ll == l and aa == addr]


tk = L['tk']
if neg != 2:
    # >= 30,000 radio_clk compared = 150 us after the sync pulse, past every timed start of every scenario (T = sync + ~6,600)
    rep('tk_sync', tk is not None and tk[0] > 30000 and tk[1] == 0,
        'radio cores 0 / 1: vita_time equal on every radio_clk after the sync pulse (%s compared, %s mismatched)' % tk if tk else 'no TK line')

nruns = 2 if (scn == 0 and neg == 0) else 1
# the effective DDC tuning (EV DDC lines): DF = DDCF on every DF lane, TMO / cap4 = 0, MON = lane 0 0 / lane 2 0x08000000
fq = {}
for c, k, a in L['ev']:
    if k == 'DDC':
        fq.setdefault(int(a[0]), []).append(int(a[2]))
want_fq = {l: ([ddcf] if scn == 0 else [0]) for l in act} if scn != 1 else {0: [0], 2: [0x08000000] + ([0x10000000] if retune else [])}
rep('ddc_freq', fq == want_fq, 'DDC frequency words written per lane %s (expected %s; DDCF %08x)' % (fq, want_fq, ddcf))
CUT = {}             # run -> {lane: ce_clk counter before which nothing of the run's last 2 DDC packets reached the lane}


def check_run(R, lanes, group_rel=True, expect_T=None):
    """D1..D6 for run R on the given lanes (all started at the same T)"""
    tag = 'run%d' % R
    # D1 radio: first packet of run R
    first = {}
    for l in lanes:
        ar = runs_of([(int(x[0]), int(x[1]), int(x[2]), int(x[3]), x[4]) for x in L['a'][l]], 3)
        if len(ar) < R:
            first[l] = None; continue
        pk = ar[R - 1]
        cont = all(pk[i + 1][2] == pk[i][2] + pk[i][1] for i in range(len(pk) - 1))
        first[l] = (pk[0][0], pk[0][2], pk[0][4], cont, len(pk), sum(p[1] for p in pk))
    ok1 = all(first[l] is not None for l in lanes)
    if ok1:
        cyc = set(first[l][0] for l in lanes); tim = set(first[l][1] for l in lanes); dat = set(first[l][2] for l in lanes)
        Ts = set(T_of.get((l, R)) for l in lanes)
        # rx_control_gen3: IBS_IDLE leaves on the edge where vita_time == T (time_compare.v:49 combinational `now`,
        # rx_control_gen3.v:178-186); the first strobe in IBS_RUNNING is the NEXT edge, start_time <= vita_time = T + 1
        # (:192-205). Same in the v5 RTL sim (T 1004001 -> first packet timestamp 1004002).
        ok1 = (len(cyc) == 1 and len(tim) == 1 and len(dat) == 1 and len(Ts) == 1 and None not in Ts and
               tim == set(t + 1 for t in Ts) and all(first[l][3] for l in lanes))
    rep('%s_radio_start' % tag, ok1,
        'radio channels %s: first sample (radio_clk cycle, timestamp, data) %s; commanded T %s; every packet time == '
        'previous + its length (no gap): %s; packets / samples %s' % (
            lanes, {l: first[l][:3] if first[l] else None for l in lanes}, ['%s (expected first timestamp T + 1)' % T_of.get((l, R)) for l in lanes],
            [first[l][3] if first[l] else None for l in lanes], [first[l][4:] if first[l] else None for l in lanes]))
    # D2 release edge
    rr = {l: (rel.get(l, [])[R - 1] if len(rel.get(l, [])) >= R else None) for l in lanes}
    trel = {l: rb_after(l, 146, 0) for l in lanes}
    trel_R = {l: (trel[l][R - 1] if len(trel[l]) >= R else None) for l in lanes}
    if group_rel:
        rep('%s_release_edge' % tag, None not in rr.values() and len(set(rr.values())) == 1 and
            len(set(trel_R.values())) == 1 and None not in trel_R.values(),
            'release (v6_rel) on ce_clk counter %s; RB_T_REL %s: one edge for lanes %s' % (rr, trel_R, lanes))
    # D3 vita_first == first DDC packet time >= T
    vf = {l: rb_after(l, 148, 0) for l in lanes}
    vf_R = {l: (vf[l][R - 1] if len(vf[l]) >= R else None) for l in lanes}
    dfirst = {}
    for l in lanes:
        dr = runs_of(L['d'][l], 3)
        T = armT.get((l, R))           # the lane's gate compares the DDC packet time with ITS armed T
        cand = [p for p in (dr[R - 1] if len(dr) >= R else []) if p[2] and p[4] >= T] if T is not None else []
        dfirst[l] = cand[0][4] if cand else None
    rep('%s_vita_first' % tag, None not in vf_R.values() and len(set(vf_R.values())) == 1 and
        all(vf_R[l] == dfirst[l] for l in lanes),
        'RB_VITA_FIRST %s == the first DDC packet time >= T at each lane input %s' % (vf_R, dfirst))
    # D4 core input identical
    ci = {l: L['c'][l].get(R, []) for l in lanes}
    cut = None
    if scn == 0 and ddcf != 0:
        # with a DDC frequency the stock DDC sends the end of its last output packet un-mixed: NCO phase forced to 0
        # while the radio's EOB packet is at the rate changer input (ddc.v:205; noc_block_ddc.v:249 tuser bit 124, not
        # gated by tvalid). How many samples depends on the DDC's internal timing at that moment, so equality there is
        # not a property of the design. Required: identity of everything the core took in / gave out BEFORE the run's
        # last 2 DDC packets reached the lane (the cut = lane-input tlast counter of the third-last packet; a core word
        # logged at counter <= cut cannot depend on a later lane-input beat). Whole-run equality: INFO
        cut = {}
        for l in lanes:
            dr = runs_of(L['d'][l], 3)
            cut[l] = dr[R - 1][-3][0] if len(dr) >= R and len(dr[R - 1]) >= 3 and dr[R - 1][-1][3] else None
        CUT[R] = cut
    if cut is not None and None not in cut.values() and all(None not in L['cc'][l].get(R, [None]) for l in lanes):
        k_in = {l: sum(1 for c in L['cc'][l][R] if c <= cut[l]) for l in lanes}
        n = min(k_in.values())
        same = all(ci[l][:n] == ci[lanes[0]][:n] for l in lanes)
        rep('%s_core_in' % tag, same and n >= nrun // 2,
            'core input of run %d identical on lanes %s over the %d words before the last 2 DDC packets reached the lane '
            '(>= %d; per lane %s, cut at counter %s; DDC frequency word %08x)' % (R, lanes, n, nrun // 2, k_in, cut, ddcf))
        nf = min(len(v) for v in ci.values())
        print('INFO %s_core_in_whole whole run: lengths %s, identical over the common %d words: %s' % (
            tag, [len(ci[l]) for l in lanes], nf, all(ci[l][:nf] == ci[lanes[0]][:nf] for l in lanes)))
    elif cut is not None:
        rep('%s_core_in' % tag, False, 'no cut point (DDC packets of run %d: EOB-terminated, >= 3?) or no counters in the '
            'core input log: %s' % (R, cut))
    else:
        n = min(len(v) for v in ci.values())
        same = all(ci[l][:n] == ci[lanes[0]][:n] for l in lanes)
        diff_at = None
        if not same:
            for l in lanes[1:]:
                for i in range(n):
                    if ci[l][i] != ci[lanes[0]][i]:
                        diff_at = (l, i); break
                if diff_at:
                    break
        rep('%s_core_in' % tag, same and n >= nrun,
            'core input of run %d identical on lanes %s over the common %d words (>= %d; lengths %s, they end at the '
            'untimed stops)%s' % (R, lanes, n, nrun, [len(ci[l]) for l in lanes], '' if same else ', first difference %s' % (diff_at,)))
    if scn == 0 and ddcf != 0:
        # bench mechanics (tb task pstop): every DF channel stopped at the end of the same radio packet. NEG 3 = the
        # unpaired stops (one write ~110-125 radio ticks, three writes per channel > one 364-tick packet): must FAIL here
        last = {}
        for l in lanes:
            ar = runs_of([(int(x[0]), int(x[1]), int(x[2]), int(x[3]), x[4]) for x in L['a'][l]], 3)
            last[l] = (ar[R - 1][-1][2], ar[R - 1][-1][3]) if len(ar) >= R else None
        rep('%s_stop_aligned' % tag, None not in last.values() and len(set(last.values())) == 1 and
            all(v[1] == 1 for v in last.values()),
            'run %d: last radio packet (time, eob) %s on lanes %s: the same radio packet ends every DF channel' % (R, last, lanes))
    # D5 core output + packets
    def masked(ws):
        # W0[23:16] = antenna (INST_ID) and W1 = LO / 2 differ by design (DESIGN.md D5); index = word in packet (tlast)
        out, i = [], 0
        for d, tl in ws:
            v = int(d, 16)
            out.append((v & ~0x00FF0000 if i == 0 else 0 if i == 1 else v, tl))
            i = 0 if tl else i + 1
        return out
    co = {l: masked(L['o'][l].get(R, [])) for l in lanes}
    m = min(len(v) for v in co.values())
    if cut is not None and None not in cut.values() and all(None not in L['oc'][l].get(R, [None]) for l in lanes):
        k_o = {l: sum(1 for c in L['oc'][l][R] if c <= cut[l]) for l in lanes}
        print('INFO %s_core_out_whole whole run: lengths %s, identical over the common %d words: %s' % (
            tag, [len(co[l]) for l in lanes], m, all(co[l][:m] == co[lanes[0]][:m] for l in lanes)))
        m = min(k_o.values())
        CUT[(R, 'pk')] = min(sum(1 for w in co[l][:k_o[l]] if w[1]) for l in lanes)   # whole packets before the cut
    elif cut is not None:
        m = 0
    same_o = all(co[l][:m] == co[lanes[0]][:m] for l in lanes)
    rep('%s_core_out' % tag, same_o and m > 0,
        'core output of run %d identical on lanes %s except W0[23:16] / W1 over the %s %d words (lengths %s)' % (
            R, lanes, 'common' if cut is None else 'pre-cut', m, [len(co[l]) for l in lanes]))
    return first


def packets_of_run(l, R):
    """testbench packets of lane l belonging to run R: by the lane's out_pkts at the end of each run (STAT opk)"""
    st = L['stat'].get(l, [])
    bounds = [0] + [s['opk'] for s in st]
    pk = [p for p in L['r'][l] if p['type'] == 0]
    if len(bounds) <= R:
        return []
    return pk[bounds[R - 1]:bounds[R]]


def check_packets(R, lanes):
    P = {l: packets_of_run(l, R) for l in lanes}
    n = min(len(v) for v in P.values())
    if (R, 'pk') in CUT:
        # DF with a DDC frequency: the packets closed before the cut (core output tlasts counted at counter <= cut)
        print('INFO run%d_packets_whole counts %s' % (R, [len(P[l]) for l in lanes]))
        n = min(n, CUT[(R, 'pk')])
    def body(p):
        w = list(p['w'])
        if w:
            w[0] &= ~0x00FF0000      # W0[23:16] = antenna (INST_ID): differs by design
        if len(w) > 1:
            w[1] = 0                 # W1 = LO / 2: set per lane on purpose
        return (p['len'], tuple(w))
    same = all([body(p) for p in P[l][:n]] == [body(p) for p in P[lanes[0]][:n]] for l in lanes)
    w1 = {l: sorted(set(p['w'][1] for p in P[l] if len(p['w']) > 1)) for l in lanes}
    ant = {l: sorted(set((p['w'][0] >> 16) & 0xFF for p in P[l] if p['w'])) for l in lanes}
    rep('run%d_packets' % R, same and n >= 2,
        'testbench packets of run %d identical on lanes %s except W0[23:16] / W1 (%d common, counts %s; antenna bytes '
        '%s, W1 %s)' % (R, lanes, n, [len(P[l]) for l in lanes], ant, [[hex(x) for x in w1[l]] for l in lanes]))
    hdr_ok = all(len(p['w']) >= 6 and p['w'][0] >> 24 == 0xA6 and (p['w'][0] & 0xFFFF) == 0 for l in lanes for p in P[l])
    rep('run%d_v61_hdr' % R, hdr_ok and n >= 2, 'v6.1: every packet of run %d on lanes %s has W0 = A6 (channelizer), '
        'W0[15:0] 0, >= 6 words (5 header + IQ)' % (R, lanes))
    if len(lanes) > 1:
        w3 = {l: [p['w'][3] for p in P[l][:n]] for l in lanes}
        rep('run%d_w3' % R, all(w3[l] == w3[lanes[0]] for l in lanes) and n >= 2 and w3[lanes[0]] == sorted(w3[lanes[0]]),
            'v6.1 AoA alignment: W3 (frame index) of packet k identical on lanes %s for all %d common packets, increasing '
            '(first %s, last %s)' % (lanes, n, w3[lanes[0]][:3], w3[lanes[0]][-2:]))
    rep('run%d_packet_fields' % R, all(ant[l] == [l] and w1[l] == [0x0D4B82D7 + l] for l in lanes),
        'every packet of lane l carries antenna byte l and W1 = the lane\'s SR_LO_HALF (0x0D4B82D7 + l)')


def check_proof(R, lanes, late_ok=()):
    for l in lanes:
        sy = rb_after(l, 144, 0); tu = rb_after(l, 154, 0); fl = rb_after(l, 141, 0); s2 = rb_after(l, 156, 0)
        if len(sy) < R:
            rep('run%d_proof_%d' % (R, l), False, 'no proof readback'); continue
        v = sy[R - 1]
        bits = dict(state=v & 3, vita_ok=(v >> 3) & 1, late=(v >> 4) & 1, early=(v >> 5) & 1, rst_seen=(v >> 6) & 1,
                    arm_refused=(v >> 7) & 1, eob=(v >> 8) & 1, time_err=(v >> 9) & 1, ffull=(v >> 10) & 1,
                    mask_err=(v >> 11) & 1, member_missing=(v >> 12) & 1, stale=(v >> 32) & 0xFFFF, notime=(v >> 48) & 0xFFFF)
        want = dict(state=0, vita_ok=1, late=1 if l in late_ok else 0, early=0, rst_seen=0, arm_refused=0, eob=1,
                    time_err=0, ffull=0, mask_err=0, member_missing=0, stale=0, notime=0)
        if l in late_ok:
            want.update(vita_ok=0, eob=0)
        bad = {k: bits[k] for k in want if bits[k] != want[k]}
        T = armT.get((l, R))           # RB_T_USED = the T the lane latched at arm (SR_T_START)
        ok = not bad and tu[R - 1] == T and fl[R - 1] == 0 and ((s2[R - 1] >> 8) & 1) == 0
        rep('run%d_proof_%d' % (R, l), ok,
            'lane %d RB_SYNC %016x %s; RB_T_USED %d == T %s; RB_FAULT %d; clr_bad %d' % (
                l, v, 'as expected' if not bad else 'differs: %s' % bad, tu[R - 1], T, fl[R - 1], (s2[R - 1] >> 8) & 1))


if scn in (0, 3):
    for R in range(1, nruns + 1):
        check_run(R, act)
        if scn == 0:
            check_packets(R, act)
        check_proof(R, act)
elif scn == 2:
    # TMO: lane 0 ready, lane 2 started late (refused): release on lane 0's first ready + TMO, both on one edge
    r0, r2 = rel.get(0, []), rel.get(2, [])
    first_rdy = min(rdy.get(0, [10 ** 18]))
    rep('tmo_release', len(r0) == 1 and len(r2) == 1 and r0[0] == r2[0] == first_rdy + 3000 and not rdy.get(2),
        'lanes 0 / 2 released on %s / %s; lane 0 first ready %s + TMO 3000 = %s; lane 2 never ready (%s)' % (
            r0, r2, first_rdy, first_rdy + 3000, rdy.get(2)))
    # the refused command: rx_control_gen3 sends ONE error packet instead of data (rx_control_gen3.v:122 ERR_LATECMD = 2,
    # :138 header with EOB, :252 data = the error code); log_a line: rcyc n time eob first_word
    a2 = L['a'][2]
    errpk = len(a2) == 1 and a2[0][3] == '1' and a2[0][4] == '00000002'
    rep('tmo_radio_refused', errpk and len(L['a'][0]) > 0,
        'radio channel 2 (command time in the past): only the ERR_LATECMD packet (EOB, data 00000002): %s %s; channel 0 sent %d'
        % (errpk, a2[:2], len(L['a'][0])))
    # a released lane without data gets only the release flush: 128 zero samples (v6/rtl/sync/DESIGN.md:89)
    c2 = L['c'][2].get(1, [])
    rep('tmo_lane2_no_input', len(c2) == 128 and all(w == '00000000' for w in c2) and len(L['c'][0].get(1, [])) >= nrun,
        'core input words: lane 0 %d (>= %d), lane 2 %d (must be the 128-zero release flush only: %s)'
        % (len(L['c'][0].get(1, [])), nrun, len(c2), sorted(set(c2))[:4]))
    check_proof(1, [0])
    check_proof(1, [2], late_ok=(2,))
elif scn == 1:
    # MON: each lane its own group: released on its own first ready + K (K 8), not waiting for the other
    for l in act:
        rr, rd = rel.get(l, []), rdy.get(l, [])
        rep('mon_own_release_%d' % l, len(rr) == (2 if (l == 2 and retune) else 1) and len(rd) == len(rr) and
            all(rr[i] == rd[i] + 8 for i in range(len(rr))),
            'lane %d: ready %s, released %s (= ready + K 8, its own group)' % (l, rd, rr))
    check_proof(1, [0])
    if A.ref:
        Rf = load(A.ref)
        for l in act:
            mine, ref = L['c'][l].get(1, []), Rf['c'][l].get(1, [])
            if l == 2 and retune:
                # lane 2's run 1 ends with the radio stop before the retune; its LAST DDC packet carries EOB, and the stock
                # DDC forces the NCO phase to 0 while that packet passes (ddc.v:205, sample_in_eob = noc_block_ddc.v:249),
                # so the end of it leaves un-mixed (gate 20261112_034507: its last 70 words rotate at -9.70 MHz = the raw ADC tone,
                # the words before at -3.45 MHz = tone + 6.25 MHz). The reference run does not stop there. Expected: every
                # word before that packet identical to the reference, differences only inside it (r 1.0: one core input
                # word per DDC sample after the 128-word release flush)
                n = min(len(mine), len(ref))
                dr = runs_of(L['d'][2], 3)
                le = dr[0][-1][1] if dr and dr[0][-1][3] else None
                d1 = next((i for i in range(n) if mine[i] != ref[i]), None)
                ndiff = sum(1 for i in range(n) if mine[i] != ref[i])
                ok = (le is not None and len(mine) == 128 + sum(p[1] for p in dr[0]) and n == len(mine) and
                      mine[:n - le] == ref[:n - le] and d1 is not None and ndiff == n - d1 and  # one contiguous tail
                      len(L['c'][l].get(2, [])) >= nrun // 2)
                rep('mon_retuned_in_%d' % l, ok,
                    'lane 2 run 1 (%d words = 128 flush + %d DDC packets) == reference over the %d words before its EOB '
                    'packet (%s samples); %d words differ, the first at %s (expected: one contiguous tail inside that packet = its un-mixed end); run 2 '
                    '(retuned) %d words' % (len(mine), len(dr[0]) if dr else 0, n - (le or 0), le, ndiff, d1,
                                            len(L['c'][l].get(2, []))))
                continue
            n = min(len(mine), len(ref))
            rep('mon_unaffected_in_%d' % l, n >= nrun and mine[:n] == ref[:n],
                'lane %d core input identical to the reference run (no retune) over %d words (lengths %d / %d)' % (
                    l, n, len(mine), len(ref)))
            mo, ro = L['o'][l].get(1, []), Rf['o'][l].get(1, [])
            m = min(len(mo), len(ro))
            rep('mon_unaffected_out_%d' % l, m > 0 and mo[:m] == ro[:m],
                'lane %d core output identical to the reference run over %d words (lengths %d / %d)' % (l, m, len(mo), len(ro)))
    if retune:
        T2 = T_of.get((2, 2))
        dr = runs_of(L['d'][2], 3)
        cand = [p for p in (dr[1] if len(dr) > 1 else []) if p[2] and p[4] >= (T2 or 0)]
        vf = rb_after(2, 148, 0)
        rep('mon_retune_vita', T2 is not None and cand and vf and vf[-1] == cand[0][4],
            'lane 2 after the retune: RB_VITA_FIRST %s == first DDC_2 packet time >= T_new %s (%s)' % (
                vf[-1] if vf else None, T2, cand[0][4] if cand else None))

print('RESULT %s (%d PASS, %d FAIL)' % ('PASS' if all(res) else 'FAIL', sum(res), len(res) - sum(res)))
