#!/usr/bin/env python3
"""Checker for tb_gate_unit. Every payload word embeds {true_frame[11:0], ch[3:0], pat[15:0]},
pat = (frame*31 + ch*7) & 0xFFFF, so each word is checked bit-exactly against its position."""
import sys
FMAX = {k: 349 // k for k in range(1, 17)}
outs = [(int(a, 16), int(b)) for a, b in (l.split() for l in open(sys.argv[1]))]
evs = [l.split() for l in open(sys.argv[2])]
# ---- split output into packets
pkts, cur = [], []
for w, last in outs:
    cur.append(w)
    if last: pkts.append(cur); cur = []
res = []; chk = lambda n, ok, d="": res.append((n, bool(ok), d))
chk("no trailing fragment (every output word belongs to a closed packet)", not cur, f"{len(cur)} words")
# v4.5: a run that never finished its end-of-run drain (timeout / deadlock) must FAIL, not skip
evs_all = [l.split() for l in open(sys.argv[2])]
chk("testbench finished normally: input stopped, gate fully drained, no timeout/deadlock",
    any(e and e[0] == "S" and e[1] != "99" for e in evs_all) and not any(e and e[0] == "T" for e in evs_all))
# ---- events: epochs, per-frame gate state, losses
epoch_of_evt, frames, losses, stats, resets = 0, {}, [], None, []
for e in evs:
    if e[0] == "R": resets.append((epoch_of_evt, int(e[3]))); epoch_of_evt = int(e[2])
    elif e[0] == "F": frames.setdefault(epoch_of_evt, []).append((int(e[1]), int(e[2], 16), int(e[3])))
    elif e[0] == "L": losses.append((epoch_of_evt, int(e[1]), int(e[2])))
    elif e[0] == "S": stats = (int(e[1]), int(e[2], 16))
# ---- per packet
bad_hdr = bad_len = bad_word = 0; early = 0; last_epoch = -1; seq_exp = 0; notes = []
starts = {}                                     # (epoch, true first frame) -> packet mask
for p in pkts:
    w0, w1, w2 = p[0], p[1], p[2]
    mark, ant, mode, ver, m = w0 >> 24, (w0 >> 20) & 15, (w0 >> 18) & 3, (w0 >> 16) & 3, w0 & 0xFFFF
    seq, ep, fl = w2 >> 24, (w2 >> 16) & 255, (w2 >> 8) & 255
    if ep != last_epoch: seq_exp, last_epoch = 0, ep
    # v4.5: W2 flag bit 3 = a packet was discarded -- must never appear
    if (mark, ant, mode, ver) != (0xA5, 2, 0, 1) or m == 0 or seq != seq_exp or (w2 & 0xFF) or (fl & 0x08): bad_hdr += 1
    seq_exp = (seq + 1) & 255
    chs = [c for c in range(16) if m >> c & 1]; k = len(chs); L = len(p) - 3
    if L == 0 or L % k:
        early += 1; notes.append(f"short/partial packet ep{ep} W1={w1} len={L} k={k}")
    tf0 = p[3] >> 20 if L else None
    starts[(ep, tf0)] = m
    for j, w in enumerate(p[3:]):
        fexp = (tf0 + j // k) & 0xFFF; cexp = chs[j % k]
        if (w >> 20, (w >> 16) & 15, w & 0xFFFF) != (fexp, cexp, (fexp * 31 + cexp * 7) & 0xFFFF):
            bad_word += 1
            if bad_word <= 3: notes.append(f"word mismatch ep{ep} W1={w1} j={j}: got {w:08x}")
    F = L // k if k else 0
    # F must equal the expected value unless the packet was closed early by a loss
    if L % k == 0 and F not in range(1, min(22, FMAX[k]) + 1): bad_len += 1
chk("every header: A5, ant 2, mode 0, ver 1, mask!=0, seq +1 per packet, spare byte 0, no discard flag", bad_hdr == 0, f"bad {bad_hdr}")
chk("every payload word bit-exact at its (frame, channel) position", bad_word == 0, f"bad {bad_word}")
chk("frames-per-packet within 1..min(22, 349/k)", bad_len == 0, f"bad {bad_len}")
chk("short packets only where an upstream loss was injected", early <= len(losses), f"short {early}, losses {len(losses)}")
# ---- coverage: every frame the gate saw with mask!=0 and no open packet started a packet; none otherwise
miss = extra = 0
last_tf = max(tf for tf, _, _ in frames[max(frames)])
for ep, fl_ in frames.items():
    for tf, mr, po in fl_:
        started = (ep, tf) in starts
        if not po and mr != 0 and not started:
            near_loss = any(le == ep and abs(lt - tf) <= 1 for le, lt, _ in losses)
            cut = any(re_ep == ep and 0 <= r_tf - tf <= 22 for re_ep, r_tf in resets) or (ep == max(frames) and tf >= last_tf - 22)
            if not near_loss and not cut: miss += 1
        if (not po and mr == 0 and started): extra += 1
chk("a packet starts at every frame where mask!=0 and no packet was open", miss == 0, f"missed {miss}")
chk("no packet starts on a frame whose latched mask was 0 (nothing sent when quiet)", extra == 0, f"extra {extra}")
# ---- W1 = gate frame count; after reset restarts at 0
w1_ok = all((p[1] == (p[3] >> 20) - sum(1 for le, lt, lc in losses if lc == 0 and le == ((p[2] >> 16) & 255) and lt <= (p[3] >> 20))) for p in pkts if len(p) > 3)
chk("W1 == frames counted by the gate (true frame minus lost ch0s), restarts at 0 after reset", w1_ok)
if stats:
    chk("input NEVER stalled (v4.5 zero-stall gate: s_ready constant 1)", stats[0] == 0, f"max {stats[0]}")
    chk("no buffer overflow (flags_sticky[3] == 0)", not (stats[1] >> 3 & 1), f"flags {stats[1]:02x}")
print(f"  packets {len(pkts)}, words {len(outs)}, epochs seen {sorted({(p[2] >> 16) & 255 for p in pkts})}")
for n in notes[:6]: print("   note:", n)
for n, ok, d in res: print(f"  {'PASS' if ok else 'FAIL'}  {n}  {d}")
print("  VERDICT:", "PASS" if all(ok for _, ok, _ in res) else "FAIL")
