#!/usr/bin/env python3
"""Checker for tb_exp_unit: v4 exp_shifter vs the original, exhaustive.
Line: <ref_iq hex> <v4_iq hex> <v4_tuser hex> <sat>. Record n = input n (FIFO order):
I = n & 0xFFFF, Q = (n*40503 + 12345) & 0xFFFF, BLK_EXP = (n >> 16) & 7, avg_len 0 -> shift = e - 2."""
import sys
def s16(u): return u - 65536 if u & 0x8000 else u
def pcorr(v):
    u = v & 0xFFFF
    return ((0xFFFF if u >> 15 else 0) << 32) | (u << 16) | (0xFFFF if u & 1 else 0)
def v3(v, s):                       # exact original slice for shift s (-7..7)
    h, l = 31 - s, 16 - s
    return s16((pcorr(v) >> l) & 0xFFFF)
def ovf(v, s):                      # left shift overflow: top s+1 bits not all equal
    if s <= 0: return False
    top = (v & 0xFFFF) >> (15 - s)
    return top not in (0, (1 << (s + 1)) - 1)
def clamp(v): return -32768 if (v & 0x8000) else 32767
mode, path = int(sys.argv[1]), sys.argv[2]
n = bad_ref = bad_v4 = bad_sat = wraps_seen = clamps = 0
first = []
sats = []; wants = []
FIFO_LAT = 3   # sat_event marks the FIFO WRITE of a record; output FIFO latency = 3 in continuous flow
for line in open(path):
    r, d, u, sat = line.split(); r = int(r, 16); d = int(d, 16); u = int(u, 16); sat = int(sat)
    I = n & 0xFFFF; Q = (n * 40503 + 12345) & 0xFFFF; e = (n >> 16) & 31
    # RTL sign-extends the 5-bit exponent ({curr_shift[4], curr_shift}), so 16..31 are -16..-1;
    # shift arms saturate at +/-7 (default arm: >= 8 -> [24:9], <= -8 -> [38:23]).
    es = e - 32 if e >= 16 else e
    s = max(min(es - 2, 7), -7)
    if ((u >> 16) & 0x1F) != e or (u & 0xF) != (n & 0xF): bad_ref += 1   # tuser alignment
    ri, rq = s16(r >> 16), s16(r & 0xFFFF); di, dq = s16(d >> 16), s16(d & 0xFFFF)
    if (ri, rq) != (v3(I, s), v3(Q, s)): bad_ref += 1
    oi, oq = ovf(I, s), ovf(Q, s)
    if oi or oq: wraps_seen += 1
    if mode == 2:
        want, want_sat = (s16(I), s16(Q)), 0
    elif mode == 0:
        want, want_sat = (v3(I, s), v3(Q, s)), 0
    else:
        want = (clamp(I) if oi else v3(I, s), clamp(Q) if oq else v3(Q, s)); want_sat = int(oi or oq)
    if (di, dq) != want:
        bad_v4 += 1
        if len(first) < 5: first.append((n, e, hex(I), hex(Q), (di, dq), want))
    sats.append(sat); wants.append(want_sat)
    clamps += sat
    n += 1
bad_sat = sum(1 for j in range(n - FIFO_LAT) if sats[j] != wants[j + FIFO_LAT])
if sum(sats) != sum(wants): bad_sat += abs(sum(sats) - sum(wants))
print(f"MODE {mode}: records {n} (expect 2097152)")
print(f"  reference (original) == exact v3 slice model + tuser aligned : {'PASS' if bad_ref == 0 else 'FAIL %d' % bad_ref}")
print(f"  negative control: original output WRAPPED on                 : {wraps_seen} records (must be > 0)")
print(f"  v4 output == expected ({'raw mantissa' if mode == 2 else 'v3 bit-exact incl. wraps' if mode == 0 else 'v3 where no overflow, correct-sign clamp where overflow'}) : {'PASS' if bad_v4 == 0 else 'FAIL %d' % bad_v4}")
print(f"  sat_event exactly on clamped records (write-aligned, lat 3)   : {'PASS' if bad_sat == 0 else 'FAIL %d' % bad_sat}   (clamps flagged: {clamps})")
for f in first: print("   first mismatch:", f)
ok = n == 2097152 and bad_ref == 0 and bad_v4 == 0 and bad_sat == 0 and wraps_seen > 0
print("  VERDICT:", "PASS" if ok else "FAIL"); sys.exit(0 if ok else 1)
