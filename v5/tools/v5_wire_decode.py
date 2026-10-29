#!/usr/bin/python3
"""v5_wire_decode.py -- every packet the X310 puts on the Ethernet cable, decoded in the terminal, down to the bits.
Local only (HemP / Avgarde Systems), 2026-10-29. Built from host_v4/v45_wire_decode.py (unchanged) for the v5 image
on the new PC (10 GbE port enp3s0, USRP 192.168.40.2, up to 66.67 MS/s per chain). Field positions checked against
chan_pkt_gate.v (W0/W1/W2), chdr_framer.v / chdr_eth_framer.v (CHDR, big-endian, no padding) and v4_reconstruct.hpp.

It never sends anything and never talks to UHD or the USRP. But capturing is NOT free: tcpdump's tap adds kernel work
on the same receive path rx_channelize_v5 uses, and this decoder uses a full CPU core. At 40-50 MS/s that load can
cost the host packets (kernel / NIC-ring drops were seen on 2026-10-28 under other CPU load). So at high rates run the
decoder at low priority on its own core, give tcpdump a bigger buffer, and watch the host's ovf counters:

LIVE (--immediate-mode: packets reach the decoder at once, not in 1-second batches):
  sudo tcpdump -i enp3s0 --immediate-mode -B 65536 -U -s 0 -w - 'udp and src host 192.168.40.2' | nice -n 19 taskset -c 11 /usr/bin/python3 v5/tools/v5_wire_decode.py
  ... | nice -n 19 taskset -c 11 /usr/bin/python3 v5/tools/v5_wire_decode.py --hex --max-lines 2        every byte of 2 packets/s
  ... | nice -n 19 taskset -c 11 /usr/bin/python3 v5/tools/v5_wire_decode.py --bits --max-lines 1       every bit of 1 packet/s
  (the 1 GbE port is the same card: use src host 192.168.10.2). A second's line is printed when the first packet of
  a later second arrives, or, while nothing arrives, 1.5 s after the clock has passed it.
SAVED (the decoder then reads every packet the CAPTURE got, at its own pace; the capture itself can still drop
at 40-50 MS/s -- tcpdump's "dropped by kernel" on exit says how many):
  sudo tcpdump -i enp3s0 -B 262144 -s 0 -c 500000 -w /tmp/usrp.pcap 'udp and src host 192.168.40.2'
  /usr/bin/python3 v5/tools/v5_wire_decode.py --file /tmp/usrp.pcap --quiet

What you see
  per packet : time, antenna, CHDR seq / length / SID, gate seq, epoch, W1 (first gate frame), F frames x k channels
               ("*" = closed early), mask, flags (C cap hit, O channel-order error, D frames dropped = gate closed,
               X DISCARD), power of every channel in it (dBFS), and "<<<" with every problem:
               RULE = the FPGA broke chan_pkt_gate.v's rules or flagged C / O / X itself (includes: gate seq skipped while
                      the CHDR seq is continuous, W1 jump with no D/O/X flag, early close not followed by O);
               GAP  = CHDR seq numbers missing: packets lost AFTER the FPGA's framer -- on the wire, in the NIC, or by the
                      capture (the decoder cannot tell which; see tcpdump's counters on exit)
  --hex      : the whole frame byte by byte, layer by layer (Ethernet, VLAN, IPv4, UDP, CHDR, W0..W2), then every payload
               word: its 4 wire bytes, frame, channel, I, Q (signed 16-bit, I = bits 31:16); trailing bytes too
  --bits     : additionally every header field in binary, split at its field boundaries (MACs, IPv4, UDP, CHDR, W0..W2),
               and every payload word as I 16 | Q 16
  per second : packets/s, records/s, Mb/s, frames/s -- of the DECODED packets only (at < 100 % coverage the cable
               carries more) --, the DDC rate the frame numbers imply (snapped to 200 MHz / N), channels active, and
               COVERAGE <= packets decoded / (decoded + missing by the CHDR seq). Missing = lost after the FPGA (wire, NIC
               or capture). A missing packet that carried flag D / O hides why W1 jumped; the count is from the CHDR seq,
               so it stays right (except whole multiples of 4096, which are flagged when the frame numbers show them).
  end        : GATE RULES PASS / FAIL (exit code 1 on FAIL) and CONTINUITY, separately. Data packets without the A5 marker
               are listed as NOT GATE DATA and not judged.
LIMITS: this decoder does ~60 k small (one channel) / ~50 k all-open packets per second (measured 2026-10-29,
i5-12400F, synthetic capture); at 40-50 MS/s the X310 sends 230-600 k/s. Live it then shows coverage well below 100 %:
most of the missing packets are then dropped by the CAPTURE (tcpdump prints "N packets dropped by kernel" on Ctrl-C),
not by the host. "dropped by interface" in tcpdump's lines means the NIC itself dropped -- the host loses those too.
Options: --fcap N (the host's --fcap, default 22), --lo HZ or ANT:HZ,ANT:HZ (LO per antenna, for channel frequency labels; none -> labels without frequency),
--rate SPS or ANT:SPS,... (DDC rate; default: measured from the frame numbers), --ant N, --all (print every packet),
--max-lines N (at most N normal AND N problem packets printed per second, default 15), --quiet (summaries + at most
--max-lines problem packets per second), --selftest.
"""
import argparse
import math
import os
import queue
import signal
import socket
import struct
import sys
import threading
import time

try:
    import numpy as np
except ImportError:                     # works without numpy, only slower
    np = None

MARK = 0xA5
MAX_GAP_FRAMES = 1 << 21          # v5_emit.hpp: W1 further back than this = a reset
LIVE_GRACE = 1.5                   # s: tcpdump -U without --immediate-mode delivers up to its 1 s timeout late
MAX_INCL = 262144                  # a pcap record larger than this is corruption, not a frame
FMAX = {k: 349 // k for k in range(1, 17)}
FLAG_TXT = ("C", "O", "D", "X")        # [0] cap hit, [1] order error, [2] frames dropped (gate closed), [3] DISCARD
TYPES = {0: "DATA", 1: "FLOW-CTRL", 2: "COMMAND", 3: "CMD-RESP"}
BIT60 = {0: "EOB", 1: "ack", 2: "ack-req", 3: "error"}
FW_PORT = 49152
MASTER = 200e6
CORE_MAX = 71.43e6

XFORMS = (0, 1, 2, 3)
XFORM_TXT = {0: "items in order, I in [31:16] (as the gate wrote them)",
             1: "32-bit items swapped within each 64-bit line", 2: "16-bit halves swapped in each item",
             3: "items swapped within 64-bit lines AND 16-bit halves swapped"}


def xform(w, t):
    """Undo a word-layout difference: t bit 0 = swap item pairs, bit 1 = swap 16-bit halves."""
    if t & 1:
        w = [w[i ^ 1] if (i ^ 1) < len(w) else w[i] for i in range(len(w))]
    if t & 2:
        w = [((x & 0xFFFF) << 16) | (x >> 16) for x in w]
    return w


def flags_str(f):
    return "".join(FLAG_TXT[b] if (f >> b) & 1 else "-" for b in range(4))


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def bits(v, widths, total=32):
    """v in binary, split into fields of the given widths (MSB first)"""
    s, out, pos = format(v, "0%db" % total), [], 0
    for wd in widths:
        out.append(s[pos:pos + wd]); pos += wd
    return "|".join(out)


def bbin(b):
    return " ".join(format(x, "08b") for x in b)


def db(p, n):
    return 10 * math.log10(p / n / 1073741824.0) if n and p > 0 else -999.0     # dBFS, full scale 32768


def per_ant(spec):
    """'446e6' -> {None: 446e6};  '0:446e6,2:950e6' -> {0: 446e6, 2: 950e6}"""
    if not spec:
        return {}
    out = {}
    for part in spec.split(","):
        if ":" in part:
            a, v = part.split(":", 1); out[int(a)] = float(v)
        else:
            out[None] = float(part)
    return out


def snap_rate(sps):
    """measured DDC rate -> (rate, text): snapped to 200 MHz / N when within 2 %; (None, text) if implausible"""
    if not sps or sps <= 0 or sps > CORE_MAX * 1.05:
        return None, "implausible (%.2f MS/s)" % (sps / 1e6 if sps else 0)
    n = round(MASTER / sps)
    if n >= 3 and abs(MASTER / n - sps) / sps < 0.02:
        return MASTER / n, "%.4f MS/s (200 MHz / %d)" % (MASTER / n / 1e6, n)
    return sps, "~%.3f MS/s (not 200 MHz / N)" % (sps / 1e6)


class AntState:
    def __init__(self):
        self.reset_counts()
        self.chdr_seq = {}            # per SID
        self.seq = None
        self.epoch = None
        self.next_w1 = None
        self.short_pending = False
        self.f_prev = None            # frames in the previous packet (missing-packet estimate)
        self.rate = None              # last measured DDC rate (snapped), its text and when
        self.rate_txt = None
        self.rate_t = None
        self.tot = {"pkts": 0, "words": 0, "rule": 0, "gap_events": 0, "missing": 0, "dup": 0, "reorder": 0, "ambiguous": 0}
        self.last = {}                # per SID: (W1, W2, words) of the last packet (duplicate check)
        self.flag_tot = [0, 0, 0, 0]
        self.kinds = {}

    def reset_counts(self):
        self.pk = self.wire = self.pay = self.frames = self.rule = self.missing = self.flags_or = 0
        self.chpk = [0] * 16
        self.chpow = [0.0] * 16
        self.chn = [0] * 16
        self.rate_pts = None          # (ts, W1) first / latest packet of this second, same epoch only


def channel_power(words, chans):
    """sum of I^2+Q^2 and sample count per channel over the payload (words = payload only)"""
    k = len(chans)
    pw, cnt = [0.0] * 16, [0] * 16
    if not k or len(words) == 0:
        return pw, cnt
    if np is not None and len(words) >= 2 * k:
        a = np.asarray(words).astype(np.uint32)
        I = (a >> 16).astype(np.uint16).view(np.int16).astype(np.float64)
        Q = (a & 0xFFFF).astype(np.uint16).view(np.int16).astype(np.float64)
        p = I * I + Q * Q
        full = (len(p) // k) * k
        s = p[:full].reshape(-1, k).sum(axis=0)
        for i, c in enumerate(chans):
            pw[c] += float(s[i]); cnt[c] += full // k
        for i in range(full, len(p)):
            pw[chans[i - full]] += float(p[i]); cnt[chans[i - full]] += 1
        return pw, cnt
    for i, x in enumerate(words):
        c = chans[i % k]
        I, Q = s16(x >> 16), s16(x & 0xFFFF)
        pw[c] += I * I + Q * Q
        cnt[c] += 1
    return pw, cnt


class Decoder:
    def __init__(self, a, out=print):
        self.a, self.out = a, out
        self.lo = per_ant(a.lo)
        self.rate_arg = per_ant(a.rate)
        self.ants = {}
        self.endian = None
        self.xform = None
        self.other = 0
        self.non_udp = 0
        self.frags = 0
        self.trunc = 0
        self.non_gate_src = {}
        self.sid_ant = {}                 # SID -> antenna, for packets in a gate stream that are not gate packets
        self.non_gate_data = 0
        self.non_gate_total = 0
        self.printed = 0              # normal packets printed this second
        self.printed_bad = 0          # packets with problems printed this second (own budget: never crowded out)
        self.suppressed = 0           # packets with problems this second that were not printed
        self.sec = None
        self.first_ts = None
        self.last_ts = None
        self.npk = 0
        self.live = False

    # ------------------------------------------------------------------ labels
    def rate_for(self, ant):
        r = self.rate_arg.get(ant, self.rate_arg.get(None))
        if r:
            return r
        st = self.ants.get(ant)
        return st.rate if st else None

    def label(self, ant, k):
        lo, r = self.lo.get(ant, self.lo.get(None)), self.rate_for(ant)
        if lo is None or not r:
            return "ch%d" % k
        return "ch%d(%.4f MHz)" % (k, (lo + (k if k < 8 else k - 16) * r / 16.0) / 1e6)

    # ------------------------------------------------------------------ CHDR
    def chdr(self, b):
        """Return (type, has_time, eob, seq, length, sid, words, endian, hdr_len) or None."""
        if len(b) < 8:
            return None
        for e in ((self.endian,) if self.endian else (">", "<")):
            if e == ">":
                hi, sid = struct.unpack_from(">II", b, 0)
            else:
                q, = struct.unpack_from("<Q", b, 0)
                hi, sid = q >> 32, q & 0xFFFFFFFF
            ln = hi & 0xFFFF
            if ln < 8 or ln > len(b) or ln % 4:
                continue
            typ, ht, eob, seq = (hi >> 30) & 3, (hi >> 29) & 1, (hi >> 28) & 1, (hi >> 16) & 0xFFF
            off = 16 if ht else 8
            if off > ln:
                continue
            body = b[off:ln]
            n = len(body) // 4
            if e == ">":                # numpy view of the payload when available (no per-word Python objects)
                words = np.frombuffer(body, dtype=">u4", count=n) if np is not None else list(struct.unpack_from(">%dI" % n, body, 0))
            else:                       # little-endian 64-bit lines, first item in the upper half
                words = []
                for i in range(0, n - n % 2, 2):
                    q, = struct.unpack_from("<Q", body, 4 * i)
                    words += [q >> 32, q & 0xFFFFFFFF]
                if n % 2:
                    q, = struct.unpack_from("<Q", body + b"\0\0\0\0", 4 * (n - 1))
                    words.append(q >> 32)
            return typ, ht, eob, seq, ln, sid, words, e, off
        return None

    # ------------------------------------------------------------------ one captured frame
    def frame(self, ts, fr, orig=None):
        self.npk += 1
        self.first_ts = ts if self.first_ts is None else self.first_ts
        self.last_ts = ts
        u = udp_layers(fr)
        if u is None:
            self.non_udp += 1                 # ARP, IPv6, non-UDP, or too short to hold the headers
            return
        if u["frag"]:
            self.frags += 1                   # an IP fragment: the X310 never fragments, so this is something else
            return
        need = max(orig or 0, u["ip_off"] + u["ip_len"])          # the frame's real size: pcap orig_len, or the IP length
        if need > len(fr):
            self.truncated(ts, u, need, len(fr))
            return
        self.packet(ts, fr, u)

    def seq_only(self, ts, ant, st, sid, cseq):
        """a packet that used a CHDR seq number but cannot be decoded: book the gap before it, then move the seq on"""
        ps = st.chdr_seq.get(sid)
        gap = ((cseq - ps - 1) & 0xFFF) if ps is not None else 0
        if gap:
            st.missing += gap; st.tot["missing"] += gap; st.tot["gap_events"] += 1
            st.kinds["missing"] = st.kinds.get("missing", 0) + 1
            if self.may_print(True):
                self.out("%s ant%d sid %s chdr#%4d  <<< GAP at least %d packets missing before this one (CHDR seq %d->%d): "
                         "lost on the wire, in the NIC OR dropped by the capture" % (tstr(ts), ant, sid_str(sid), cseq, gap, ps, cseq))
        st.chdr_seq[sid] = cseq
        st.next_w1, st.short_pending = None, False

    def truncated(self, ts, u, orig, kept):
        """cut by the capture's snaplen: not decodable, but its CHDR / gate seqs keep the tracking honest"""
        self.trunc += 1
        b = u["payload"]
        if self.may_print(True):
            self.out("%s %s -> %s  <<< TRUNCATED by the capture: %d of %d bytes kept (capture with -s 0): not decoded" % (
                tstr(ts), u["src"], u["dst"], kept, orig))
        if len(b) >= 20 and self.endian in (None, ">"):
            hi, sid, w0, w1, w2 = struct.unpack_from(">IIIII", b, 0)
            if (hi >> 29) == 0 and (w0 >> 24) == MARK:
                ant = (w0 >> 20) & 15
                st = self.ants.get(ant)
                if st is not None and st.epoch == (w2 >> 16) & 255:
                    self.seq_only(ts, ant, st, sid, (hi >> 16) & 0xFFF)
                    st.seq = w2 >> 24

    def may_print(self, problem):
        """at most --max-lines normal AND --max-lines problem packets per second (problems are never crowded out)"""
        if self.a.all:
            return True
        if problem:
            if self.printed_bad < self.a.max_lines:
                self.printed_bad += 1
                return True
            self.suppressed += 1
            return False
        if self.a.quiet or self.printed >= self.a.max_lines:
            return False
        self.printed += 1
        return True

    def packet(self, ts, fr, u):
        b = u["payload"]
        if u["sport"] == FW_PORT or u["dport"] == FW_PORT:
            self.other += 1
            self.show_other(ts, fr, u, "X310 firmware (ZPU) control link, UDP 49152 -- not CHDR")
            return
        c = self.chdr(b)
        if c is None:
            self.other += 1
            self.show_other(ts, fr, u, "not a CHDR packet")
            return
        typ, ht, eob, cseq, ln, sid, w, e, hoff = c
        if typ == 0 and len(w) >= 3:
            if self.xform is None:
                for t in XFORMS:
                    v = xform([int(x) for x in w[:4]], t)
                    if (v[0] >> 24) == MARK and (v[2] & 0xFF) == 0:
                        self.xform = t
                        self.out("# word layout: %s" % XFORM_TXT[t])
                        break
            if self.xform:
                w = xform([int(x) for x in w], self.xform)
        if typ != 0 or len(w) < 3 or (int(w[0]) >> 24) != MARK:
            if typ == 0 and len(w) >= 3:
                self.non_gate_data += 1
                self.non_gate_total += 1
                self.non_gate_src[u["src"]] = self.non_gate_src.get(u["src"], 0) + 1
                ga = self.sid_ant.get(sid)
                if ga is not None:
                    # inside a gate stream: the FPGA sent a data packet that is not a gate packet (a rule break), and it
                    # used a CHDR seq number -- book it so the next gate packet is not charged a false wire loss
                    st = self.ants[ga]
                    self.seq_only(ts, ga, st, sid, cseq)
                    st.seq = None
                    st.rule += 1; st.tot["rule"] += 1
                    st.kinds["non-A5 in gate stream"] = st.kinds.get("non-A5 in gate stream", 0) + 1
                    if self.may_print(True):
                        self.out("%s ant%d sid %s chdr#%4d  <<< RULE data packet WITHOUT the A5 marker inside the gate stream "
                                 "(W0 %08x)" % (tstr(ts), ga, sid_str(sid), cseq, int(w[0])))
            else:
                self.other += 1
            self.show_other(ts, fr, u, "CHDR %s seq %d len %d SID %s" % (TYPES[typ], cseq, ln, sid_str(sid)), c)
            return
        if self.endian is None:
            self.endian = e
            self.out("# wire format: %s-endian CHDR, gate marker A5 found" % ("big" if e == ">" else "little"))
        w0, w1, w2 = int(w[0]), int(w[1]), int(w[2])
        ant, mode, ver, mask = (w0 >> 20) & 15, (w0 >> 18) & 3, (w0 >> 16) & 3, w0 & 0xFFFF
        seq, ep, fl, spare = w2 >> 24, (w2 >> 16) & 255, (w2 >> 8) & 255, w2 & 255
        chans = [k for k in range(16) if (mask >> k) & 1]
        k = len(chans)
        nw = len(w) - 3
        st = self.ants.setdefault(ant, AntState())
        self.sid_ant[sid] = ant
        ps = st.chdr_seq.get(sid)
        if ps is not None:
            back = (ps - cseq) & 0xFFF
            if back == 0 and st.last.get(sid) == (w1, w2, nw):
                st.tot["dup"] += 1                              # the same packet twice: a capture artefact, not the FPGA
                if self.may_print(True) and (self.a.ant is None or ant == self.a.ant):
                    self.out("%s ant%d sid %s chdr#%4d  <<< DUPLICATE in the capture (same CHDR seq, W1, W2): skipped" % (
                        tstr(ts), ant, sid_str(sid), cseq))
                return
            if 1 <= back <= 64 and st.tot["missing"] > 0:
                # an older packet arriving after a newer one (whose gap counted it missing): reordered on the way
                st.tot["reorder"] += 1; st.tot["missing"] -= 1; st.tot["pkts"] += 1; st.pk += 1
                st.missing = max(0, st.missing - 1)
                if self.may_print(True) and (self.a.ant is None or ant == self.a.ant):
                    self.out("%s ant%d sid %s chdr#%4d  <<< REORDERED (arrived after chdr#%d): counted as received, not "
                             "checked" % (tstr(ts), ant, sid_str(sid), cseq, ps))
                return
        rules, gaps = [], []
        # ---- the gate's own rules (chan_pkt_gate.v); C / O / X are problems the FPGA reports itself
        if mode != 0 or ver != 1:
            rules.append(("mode/ver", "mode/ver %d/%d" % (mode, ver)))
        if spare != 0 or (fl & 0xF0):
            rules.append(("W2 spare", "W2 spare/flags %08x" % w2))
        if k == 0:
            rules.append(("mask 0", "mask 0 (the gate never sends an empty mask)"))
        F = nw // k if k else 0
        fmax = min(self.a.fcap, FMAX[k]) if k else 0
        # short = closed early (channel-order error): a partial frame, or fewer whole frames than F_l (the gate's F_l is
        # min(fcap, floor(349/k)) and only an order error ends a packet before it -- chan_pkt_gate.v nat / ord_err)
        short = bool(k) and (nw % k != 0 or F < fmax)
        if k and nw % k == 0 and not (1 <= F <= fmax):
            rules.append(("F range", "F=%d outside 1..%d" % (F, fmax)))
        if k and nw % k and F >= fmax:
            rules.append(("short too long", "short packet with %d whole frames + %d words (max %d frames)" % (F, nw % k, fmax)))
        if nw > 349:
            rules.append(("> 349 words", "%d payload words > 349" % nw))
        for b_, name, txt in ((0, "flag C", "flag C (frame cap hit)"), (1, "flag O", "flag O (channel-order error: records lost upstream)"),
                              (3, "flag X", "flag X DISCARD (gate buffer overflowed)")):
            if fl >> b_ & 1:
                rules.append((name, txt)); st.flag_tot[b_] += 1
        if fl & 4:
            st.flag_tot[2] += 1
        # ---- continuity.
        # The CHDR seq (12 bit, per SID) is made by the framer AFTER the gate and is NOT restarted by an epoch change
        # (SR 139 only bumps the epoch; the framer's seq is cleared only when the host builds a new streamer): it is the
        # one counter of what reached the cable. The gate seq (8 bit, delivered packets) and W1 restart with each epoch.
        new_ep = st.epoch is not None and ep != st.epoch
        if st.epoch is None or new_ep:
            if new_ep:
                self.out("# ant%d: epoch %d -> %d (restart: gate seq and W1 start again; the CHDR seq runs on)" % (ant, st.epoch, ep))
            st.epoch, st.seq, st.next_w1, st.short_pending, st.f_prev = ep, None, None, False, None
            st.rate_pts = None
        seq_gap = ((cseq - ps - 1) & 0xFFF) if ps is not None else 0
        w1_back = st.next_w1 is not None and ((w1 - st.next_w1) & 0xFFFFFFFF) >= 0x80000000
        if seq_gap and cseq == 0 and seq == 0 and (new_ep or w1_back):   # a 4095 -> 0 wrap alone is NOT a restart
            self.out("# ant%d: CHDR seq restarted at 0 (new streamer or ce_rst): not counted as missing" % ant)
            seq_gap = 0
        gseq_gap = ((seq - st.seq - 1) & 255) if st.seq is not None else 0
        w1_jump = 0
        if st.next_w1 is not None:
            dd = (w1 - st.next_w1) & 0xFFFFFFFF
            if dd >= 0x80000000:
                back = 0x100000000 - dd
                if back > MAX_GAP_FRAMES or (w1 < 4096 and seq == 0):   # far backwards: ce_rst / reset (v4_reconstruct.hpp)
                    self.out("# ant%d: W1 went back %d frames to %d with gate seq %d: core reset (ce_rst?), tracking restarted"
                             % (ant, back, w1, seq))
                    st.seq, st.next_w1, st.short_pending, st.f_prev, gseq_gap = None, None, False, None, 0
                    st.rate_pts = None
                else:
                    rules.append(("W1 overlap", "W1 %d overlaps the previous packet (expected >= %d): the gate never repeats a "
                                                "frame" % (w1, st.next_w1)))
            else:
                w1_jump = dd
        explained = fl & 0b1110            # O (closed early), D (gate closed), X (packet discarded) explain skipped frames
        if seq_gap:
            # packets lost between the FPGA's framer and this program: on the wire, in the NIC, or in the capture
            hint = ""
            if w1_jump and st.f_prev and not explained:
                by_w1 = w1_jump / float(st.f_prev)
                if by_w1 >= seq_gap + 2048:
                    hint = "; W1 +%d frames would be ~%d packets if the gate stayed open (then 4096 x n more: the seq wrapped)" % (
                        w1_jump, by_w1)
            if st.seq is not None and gseq_gap != (seq_gap & 255):
                rules.append(("gate seq skip", "gate seq %d->%d skips %d but the CHDR seq only %d: %d packets lost INSIDE the "
                                               "FPGA (between gate and framer)" % (st.seq, seq, gseq_gap, seq_gap & 255,
                                                                                    (gseq_gap - seq_gap) & 255)))
            gaps.append(("missing", "at least %d packets missing before this one (CHDR seq %d->%d%s): lost on the wire, in the NIC OR "
                         "dropped by the capture%s" % (seq_gap, ps, cseq, ", gate seq %d->%d" % (st.seq, seq) if st.seq is not None
                                                       else "", hint)))
            st.missing += seq_gap; st.tot["missing"] += seq_gap; st.tot["gap_events"] += 1
        elif gseq_gap:
            rules.append(("gate seq skip", "gate seq %d->%d skips %d packets while the CHDR seq is continuous: lost INSIDE the "
                                           "FPGA (between gate and framer)" % (st.seq, seq, gseq_gap)))
        elif w1_jump and not explained:
            if w1_jump >= 4096 * min(self.a.fcap, 21):
                # 4096 lost packets (both seqs wrapped exactly) carry >= 4096 x min(fcap, 21) frames unless closed early;
                # a smaller jump cannot be such a loss. Counted as the minimum, 4096 (a lost D packet can make W1 jump more).
                est = 4096
                gaps.append(("W1 jump, seqs continuous", "W1 +%d frames with continuous seqs and no D/O/X flag: EITHER >= 4096 "
                             "packets lost (both seqs wrapped exactly) OR the gate skipped frames without a flag -- cannot tell"
                             % w1_jump))
                st.missing += est; st.tot["missing"] += est; st.tot["gap_events"] += 1; st.tot["ambiguous"] += 1
            else:
                rules.append(("W1 jump unflagged", "W1 +%d frames with continuous CHDR and gate seqs and no D/O/X flag: the gate "
                                                   "skipped frames without saying so" % w1_jump))
        if not seq_gap and st.short_pending and not fl & 2:
            rules.append(("short w/o O", "previous packet was closed early but this one has no flag O"))
        st.chdr_seq[sid] = cseq
        st.last[sid] = (w1, w2, nw)
        st.short_pending = short
        st.seq = seq
        st.f_prev = F if F else st.f_prev
        st.next_w1 = (w1 + (F if not short else -(-nw // k))) & 0xFFFFFFFF
        pw, cnt = channel_power(w[3:], chans)
        # ---- bookkeeping
        st.pk += 1
        st.wire += ln + 42 + 24 + (4 if u["vlan"] else 0)     # CHDR + UDP/IP/Eth (+VLAN) + FCS/preamble/IFG
        st.pay += nw
        st.frames += F
        st.flags_or |= fl
        st.rate_pts = (st.rate_pts[0], (ts, w1)) if st.rate_pts else ((ts, w1), (ts, w1))
        st.tot["pkts"] += 1
        st.tot["words"] += nw
        for c2 in chans:
            st.chpk[c2] += 1
            st.chpow[c2] += pw[c2]
            st.chn[c2] += cnt[c2]
        if rules:
            st.rule += 1
            st.tot["rule"] += 1
        for key, _ in rules + gaps:
            st.kinds[key] = st.kinds.get(key, 0) + 1
        # ---- print
        if self.a.ant is not None and ant != self.a.ant:
            return
        if not self.may_print(bool(rules or gaps)):
            return
        pws = " ".join("ch%d %6.1f" % (c2, db(pw[c2], cnt[c2])) for c2 in chans)
        txt = "; ".join(["RULE " + t for _, t in rules] + ["GAP " + t for _, t in gaps])
        self.out("%s ant%d sid %s chdr#%4d %4dB | seq %3d ep %d W1 %10d F %2d%s k %2d mask %04x fl %s | %s%s" % (
            tstr(ts), ant, sid_str(sid), cseq, ln, seq, ep, w1, F, "*" if short else " ", k, mask, flags_str(fl), pws,
            "  <<< " + txt if txt else ""))
        if self.a.hex:
            self.dump(fr, u, c, w, chans)

    # ------------------------------------------------------------------ byte / bit dumps
    def show_other(self, ts, fr, u, what, c=None):
        if self.a.ant is not None or not self.may_print(False):
            return
        self.out("%s %s:%d -> %s:%d  udp %d B  %s" % (tstr(ts), u["src"], u["sport"], u["dst"], u["dport"], len(u["payload"]), what))
        if self.a.hex:
            self.dump(fr, u, c, None, None)

    def dump(self, fr, u, c, w, chans):
        o, B = self.out, self.a.bits
        o("    +-- frame %d B on the wire (captured %d) ---------------------------------------------------" % (u["frame_len"], len(fr)))
        o("    | ETH   %s   dst %s  src %s" % (hx(fr[0:12]), mac(fr[0:6]), mac(fr[6:12])))
        if B:
            o("    |       %s   (destination MAC 48)" % bbin(fr[0:6]))
            o("    |       %s   (source MAC 48)" % bbin(fr[6:12]))
        if u["vlan"]:
            tci = struct.unpack_from(">H", fr, 14)[0]
            o("    | VLAN  %s   TPID 8100  PCP %d  DEI %d  VLAN id %d" % (hx(fr[12:16]), tci >> 13, (tci >> 12) & 1, tci & 0xFFF))
            if B:
                o("    |       %s   (TPID 16 | PCP 3 | DEI 1 | VLAN id 12)" % bits(struct.unpack_from(">I", fr, 12)[0], (16, 3, 1, 12)))
        o("    | TYPE  %s   %04x (IPv4)" % (hx(fr[u["ip_off"] - 2:u["ip_off"]]), u["eth_type"]))
        if B:
            o("    |       %s   (EtherType 16)" % bits(u["eth_type"], (16,), 16))
        ip = fr[u["ip_off"]:u["ip_off"] + u["ihl"]]
        fo = struct.unpack_from(">H", ip, 6)[0]
        o("    | IPv4  %s   %s -> %s  total %d  id %d  DF %d MF %d frag %d  ttl %d  proto 17 (UDP)  checksum %04x" % (
            hx(ip), u["src"], u["dst"], u["ip_len"], struct.unpack_from(">H", ip, 4)[0], (fo >> 14) & 1, (fo >> 13) & 1,
            fo & 0x1FFF, ip[8], struct.unpack_from(">H", ip, 10)[0]))
        if B:
            I = lambda off: struct.unpack_from(">I", ip, off)[0]
            o("    |       %s   (version 4 | IHL 4 | DSCP 6 | ECN 2 | total length 16)" % bits(I(0), (4, 4, 6, 2, 16)))
            o("    |       %s   (identification 16 | flags 3: 0,DF,MF | fragment offset 13)" % bits(I(4), (16, 3, 13)))
            o("    |       %s   (TTL 8 | protocol 8 | header checksum 16)" % bits(I(8), (8, 8, 16)))
            o("    |       %s   (source address 32)" % bits(I(12), (8, 8, 8, 8)))
            o("    |       %s   (destination address 32)" % bits(I(16), (8, 8, 8, 8)))
            if len(ip) > 20:
                o("    |       %s   (IP options)" % bbin(ip[20:]))
        ud = fr[u["udp_off"]:u["udp_off"] + 8]
        o("    | UDP   %s   sport %d  dport %d  len %d  checksum %04x" % (hx(ud), u["sport"], u["dport"], u["udp_len"],
                                                                        struct.unpack_from(">H", ud, 6)[0]))
        if B:
            o("    |       %s   (source port 16 | destination port 16)" % bits(struct.unpack_from(">I", ud, 0)[0], (16, 16)))
            o("    |       %s   (length 16 | checksum 16)" % bits(struct.unpack_from(">I", ud, 4)[0], (16, 16)))
        b = u["payload"]
        if c is None:
            for i in range(0, len(b), 16):
                o("    | %04x  %s" % (i, hx(b[i:i + 16])))
                if B:
                    o("    |       %s" % bbin(b[i:i + 16]))
        else:
            typ, ht, eob, cseq, ln, sid, words_raw, e, hoff = c
            hi = struct.unpack_from(">I", b, 0)[0] if e == ">" else (struct.unpack_from("<Q", b, 0)[0] >> 32)
            o("    | CHDR  %s   type %s  has_time %d  %s %d  seq %d  length %d B  SID %s" % (
                hx(b[0:8]), TYPES[typ], ht, BIT60[typ], eob, cseq, ln, sid_str(sid)))
            if B:
                o("    |       word0 = %s   (type 2 | time 1 | %s 1 | seq 12 | length 16)" % (bits(hi, (2, 1, 1, 12, 16)), BIT60[typ]))
                o("    |       SID   = %s   (src addr 8 | src ep 8 | dst addr 8 | dst ep 8)" % bits(sid, (8, 8, 8, 8)))
            if ht:
                tv = struct.unpack_from(">Q" if e == ">" else "<Q", b, 8)[0]
                o("    | TIME  %s   %d ticks" % (hx(b[8:16]), tv))
                if B:
                    o("    |       %s" % bits(tv, (32, 32), 64))
            if w is None:                # non-gate CHDR: raw words
                for i, x in enumerate(int(v) for v in words_raw):
                    o("    | %4d  %s   %08x%s" % (i, hx(b[hoff + 4 * i:hoff + 4 * i + 4]), x, "   " + format(x, "032b") if B else ""))
            else:
                w = [int(x) for x in w]
                w0, w1, w2 = w[0], w[1], w[2]
                o("    | W0    %s   marker %02x  ant %d  mode %d  ver %d  mask %04x = ch %s" % (
                    hx(b[hoff:hoff + 4]), w0 >> 24, (w0 >> 20) & 15, (w0 >> 18) & 3, (w0 >> 16) & 3, w0 & 0xFFFF, ",".join(map(str, chans))))
                if B:
                    o("    |       %s   (marker 8 | ant 4 | mode 2 | ver 2 | mask 16, bit n = channel n)" % bits(w0, (8, 4, 2, 2, 16)))
                o("    | W1    %s   first gate frame %d" % (hx(b[hoff + 4:hoff + 8]), w1))
                if B:
                    o("    |       %s   (gate frame number 32)" % bits(w1, (32,)))
                o("    | W2    %s   gate seq %d  epoch %d  flags %s (C cap, O order, D dropped, X discard)  spare %02x" % (
                    hx(b[hoff + 8:hoff + 12]), w2 >> 24, (w2 >> 16) & 255, flags_str((w2 >> 8) & 255), w2 & 255))
                if B:
                    o("    |       %s   (seq 8 | epoch 8 | flags 8: bit0 C bit1 O bit2 D bit3 X | spare 8)" % bits(w2, (8, 8, 8, 8)))
                k = len(chans)
                for i, x in enumerate(w[3:]):
                    f, j = divmod(i, k) if k else (0, 0)
                    p = hoff + 12 + 4 * i
                    o("    | %4d  %s   frame %2d  %-5s I %+6d  Q %+6d%s" % (
                        i + 3, hx(b[p:p + 4]), f, "ch%d" % chans[j] if k else "?", s16(x >> 16), s16(x & 0xFFFF),
                        "   " + bits(x, (16, 16)) if B else ""))
            tail = b[ln:]
            if tail:
                o("    | pad   %s   (%d bytes after the CHDR length)" % (hx(tail), len(tail)))
        trailer = fr[u["frame_len"]:]
        if trailer:
            o("    | ETH pad %s   (%d bytes of Ethernet padding)" % (hx(trailer), len(trailer)))
        o("    +------")

    # ------------------------------------------------------------------ per-second summary
    def tick(self, now):
        s = int(now)
        if self.sec is None:
            self.sec = s
            return
        if s <= self.sec:
            return
        self.report(self.sec, partial_start=(self.first_ts if self.first_ts is not None and int(self.first_ts) == self.sec else None))
        empty = s - self.sec - 1
        if empty > 0:
            self.out("=== %s .. %s  %d second%s with no gate packets (silence: no channel open, or no stream)" % (
                tstr(self.sec + 1, False), tstr(s - 1, False), empty, "s" if empty > 1 else ""))
        self.sec = s

    def report(self, sec, partial_start=None, partial_end=None):
        o = self.out
        t_from = partial_start if partial_start is not None else float(sec)
        t_to = partial_end if partial_end is not None else float(sec + 1)
        dt = max(1e-3, t_to - t_from)
        tag = "" if (partial_start is None and partial_end is None) else "  (partial second: %.2f s)" % dt
        shown = [a for a in sorted(self.ants) if self.a.ant is None or a == self.a.ant]
        if not any(self.ants[a].pk for a in shown):
            o("=== %s  no gate packets this second (silence: no channel open, or no stream)%s" % (tstr(sec, False), tag))
        some = any(self.ants[a].pk for a in shown)
        for ant in shown:
            st = self.ants[ant]
            if not st.pk and not st.missing:
                if some:
                    o("=== %s ant%d: no packets this second (its channels all closed, or its stream stopped)%s" % (
                        tstr(sec, False), ant, tag))
                st.reset_counts(); continue
            if st.rate_pts:
                (t1, g1), (t2, g2) = st.rate_pts
                if t2 - t1 >= 0.1 and ((g2 - g1) & 0xFFFFFFFF) < 0x80000000:
                    st.rate, st.rate_txt = snap_rate(8.0 * ((g2 - g1) & 0xFFFFFFFF) / (t2 - t1))
                    st.rate_t = t2
            if self.rate_arg.get(ant, self.rate_arg.get(None)):
                rate_txt = "DDC %.4f MS/s (--rate)" % (self.rate_for(ant) / 1e6)
                if st.rate and st.rate_t is not None and st.rate_t >= sec and abs(st.rate / self.rate_for(ant) - 1) > 0.02:
                    rate_txt += " BUT the frame numbers say %s" % st.rate_txt
            elif st.rate_txt and st.rate_t is not None and st.rate_t >= sec:
                rate_txt = "DDC %s (measured)" % st.rate_txt
            elif st.rate_txt:
                rate_txt = "DDC %s (measured %.0f s ago)" % (st.rate_txt, (sec + 1) - st.rate_t)
            else:
                rate_txt = "DDC rate not measured yet"
            sent = st.pk + st.missing
            cov = "coverage %s%d of %d (%.1f %%)%s" % ("<= " if st.missing else "", st.pk, sent, 100.0 * st.pk / sent if sent else 100.0,
                                                    "  <-- packets missing: wire, NIC OR capture" if st.missing else "")
            act = " ".join("%s %3.0f%% %6.1fdBFS" % (self.label(ant, c2), 100.0 * st.chpk[c2] / st.pk, db(st.chpow[c2], st.chn[c2]))
                           for c2 in range(16) if st.chpk[c2]) if st.pk else "none"
            if dt < 0.1:                         # too short a piece of a second for a meaningful rate
                o("=== %s ant%d: %d pkts %d rec %.3f Mbit %d frames seen in %.1f ms (too short for rates)  %s  flags %s  "
                  "rule errors %d  %s%s | active: %s" % (tstr(sec, False), ant, st.pk, st.pay, st.wire * 8 / 1e6, st.frames,
                                                         dt * 1e3, rate_txt, flags_str(st.flags_or), st.rule, cov, tag, act))
            else:
                o("=== %s ant%d: %7.0f pkt/s %10.0f rec/s %7.3f Mb/s  frames %8.0f/s (decoded packets only)  %s  flags %s  "
                  "rule errors %d  %s%s | active: %s" % (tstr(sec, False), ant, st.pk / dt, st.pay / dt, st.wire * 8 / dt / 1e6,
                                                         st.frames / dt, rate_txt, flags_str(st.flags_or), st.rule, cov, tag, act))
            st.reset_counts()
        if self.suppressed:
            o("=== %d more packets with problems this second were not printed (--max-lines %d)" % (self.suppressed, self.a.max_lines))
        if self.non_gate_data:
            o("=== %d data packets WITHOUT the A5 marker this second (not gate packets: another stream or image; not judged)"
              % self.non_gate_data)
            self.non_gate_data = 0
        self.printed = self.printed_bad = self.suppressed = 0

    def final(self):
        if self.npk == 0:
            self.out("no packets read at all: did tcpdump start (sudo password, interface name, filter)?")
            return 2
        if self.sec is not None and self.last_ts is not None and int(self.last_ts) == self.sec:
            self.report(self.sec, partial_start=self.first_ts if int(self.first_ts) == self.sec else None, partial_end=self.last_ts)
        o = self.out
        o("\n================ SUMMARY")
        if not self.ants:
            o("no gate packets seen (silence the whole time, wrong interface/filter, or not a gated image)")
        rule_bad, missing = 0, 0
        for ant in sorted(self.ants):
            st = self.ants[ant]
            rule_bad += st.tot["rule"]; missing += st.tot["missing"]
            kinds = ", ".join("%s x%d" % (k, v) for k, v in sorted(st.kinds.items())) or "none"
            sent = st.tot["pkts"] + st.tot["missing"]
            o("ant%d: %d packets decoded, %d payload records; %d packets break a gate rule or carry C/O/X; at least %d packets "
              "missing in %d gaps (coverage <= %.2f %%); %d reordered, %d duplicated in the capture; flags C %d O %d D %d X %d; "
              "kinds: %s" % (
                  ant, st.tot["pkts"], st.tot["words"], st.tot["rule"], st.tot["missing"], st.tot["gap_events"],
                  100.0 * st.tot["pkts"] / sent if sent else 100.0, st.tot["reorder"], st.tot["dup"], st.flag_tot[0], st.flag_tot[1], st.flag_tot[2],
                  st.flag_tot[3], kinds))
        dups = sum(st.tot["dup"] for st in self.ants.values())
        o("captured frames %d; other device packets (control / flow / non-CHDR): %d; not IPv4/UDP: %d; IP fragments: %d; "
          "truncated by the capture: %d; duplicates in the capture: %d" % (self.npk, self.other, self.non_udp, self.frags,
                                                                             self.trunc, dups))
        if self.non_gate_total:
            o("NOT GATE DATA : %d data packets WITHOUT the A5 marker (from %s): another stream or image, not judged below" % (
                self.non_gate_total, ", ".join("%s x%d" % kv for kv in sorted(self.non_gate_src.items()))))
        if missing:
            o("Missing packets are lost on the wire, in the NIC OR dropped by the capture: tcpdump's 'N packets dropped by kernel' (shown on "
              "Ctrl-C) are capture drops; 'dropped by interface' are NIC drops, which the host suffers too. Both can happen at "
              "once; the host's own S lines (uhd_ovf, late) tell what the host received.")
        amb = sum(st.tot["ambiguous"] for st in self.ants.values())
        o("GATE RULES : %s" % (("PASS (every decoded gate packet obeyed the rules, no C/O/X flag)" + (
            " -- BUT %d W1 jump(s) with continuous seqs could be an unflagged frame skip OR >= 4096 lost packets: cannot tell"
            % amb if amb else "")) if self.ants and not rule_bad else
                               ("FAIL (see 'kinds' per antenna above)" if rule_bad else "NOTHING TO JUDGE")))
        o("CONTINUITY : %s" % ("no packet missing" if self.ants and not missing else
                               ("at least %d packets missing (wire, NIC OR capture; each gap can hide 4096 x n more: the CHDR seq is 12 bits)" % missing if missing else "NOTHING TO JUDGE")))
        return 1 if rule_bad else 0


# ---------------------------------------------------------------------- helpers
def tstr(ts, frac=True):
    return time.strftime("%H:%M:%S", time.localtime(ts)) + (".%06d" % int((ts % 1) * 1e6) if frac else "")


def sid_str(sid):
    return "%d.%d>%d.%d" % (sid >> 24, (sid >> 16) & 255, (sid >> 8) & 255, sid & 255)


def hx(b):
    return " ".join("%02x" % x for x in b)


def mac(b):
    return ":".join("%02x" % x for x in b)


def udp_layers(fr):
    """Ethernet (+VLAN) / IPv4 / UDP offsets and fields of one captured frame, or None."""
    if len(fr) < 14:
        return None
    et = struct.unpack_from(">H", fr, 12)[0]
    o, vlan = 14, False
    if et == 0x8100:
        if len(fr) < 18:
            return None
        et = struct.unpack_from(">H", fr, 16)[0]
        o, vlan = 18, True
    if et != 0x0800 or len(fr) < o + 20:
        return None
    ihl = (fr[o] & 15) * 4
    if fr[o] >> 4 != 4 or ihl < 20 or fr[o + 9] != 17 or len(fr) < o + ihl + 8:
        return None
    frag = (struct.unpack_from(">H", fr, o + 6)[0] & 0x3FFF) != 0      # MF set or fragment offset != 0
    tot = struct.unpack_from(">H", fr, o + 2)[0]
    u = o + ihl
    sport, dport, ulen = struct.unpack_from(">HHH", fr, u)
    return {"frag": frag, "eth_type": et, "vlan": vlan, "ip_off": o, "ihl": ihl, "ip_len": tot, "udp_off": u, "sport": sport, "dport": dport,
            "udp_len": ulen, "src": socket.inet_ntoa(fr[o + 12:o + 16]), "dst": socket.inet_ntoa(fr[o + 16:o + 20]),
            "frame_len": min(len(fr), o + tot), "payload": fr[u + 8: min(u + ulen, o + tot, len(fr))]}


def pcap_packets(f):
    gh = f.read(24)
    if len(gh) < 24:
        return
    magic = struct.unpack("<I", gh[:4])[0]
    if magic in (0xA1B2C3D4, 0xA1B23C4D):
        e = "<"
    elif magic in (0xD4C3B2A1, 0x4D3CB2A1):
        e = ">"
    else:
        sys.exit("not a pcap stream (pcapng is not supported: use tcpdump -w, not dumpcap)")
    nano = magic in (0xA1B23C4D, 0x4D3CB2A1)
    link = struct.unpack(e + "I", gh[20:24])[0]
    if link != 1:
        sys.exit("link type %d: capture on the Ethernet interface (enp3s0)" % link)
    while True:
        rh = f.read(16)
        if len(rh) < 16:
            return
        sec, frac, incl, orig = struct.unpack(e + "IIII", rh)
        if incl > MAX_INCL:
            sys.stderr.write("corrupt pcap record (captured length %d bytes): stopping here\n" % incl)
            return
        data = f.read(incl)
        if len(data) < incl:
            return
        yield sec + frac / (1e9 if nano else 1e6), data, orig


def run_stream(d, packets):
    """saved capture (or an old one piped in): the seconds follow the packet timestamps"""
    for ts, fr, orig in packets:
        d.tick(ts)
        d.frame(ts, fr, orig)


def run_live(d, packets):
    """live pipe: a reader thread feeds a bounded queue; a 0.2 s timeout drives the per-second lines during silence.
    When the decoder is slower than the stream the queue, then the pipe fill and tcpdump drops (shown as coverage)."""
    q = queue.Queue(maxsize=20000)

    def reader():
        try:
            for item in packets:
                q.put(item)
        finally:
            q.put(None)
    threading.Thread(target=reader, daemon=True).start()
    while True:
        try:
            item = q.get(timeout=0.2)
        except queue.Empty:
            d.tick(time.time() - LIVE_GRACE)      # libpcap may still hold packets of the last second
            continue
        if item is None:
            return
        d.tick(item[0])
        d.frame(*item)


# ---------------------------------------------------------------------- self-test (synthetic captures)
def selftest():
    import io
    dev, pc = "192.168.40.2", "192.168.40.1"

    def eth_ip_udp(src, dst, sport, dport, payload):
        ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + 8 + len(payload), 0, 0, 64, 17, 0, socket.inet_aton(src), socket.inet_aton(dst))
        return bytes.fromhex("ecb931aebe62") + bytes.fromhex("00802f000001") + b"\x08\x00" + ip + struct.pack("!HHHH", sport, dport, 8 + len(payload), 0) + payload

    def chdr(typ, seq, sid, words):
        body = struct.pack("!%dI" % len(words), *words)
        return struct.pack("!II", (typ << 30) | ((seq & 0xFFF) << 16) | (8 + len(body)), sid) + body

    def gate(ant, mask, frame0, gseq, epoch, nframes, flags=0, extra=0):
        k = bin(mask).count("1")
        w = [(0xA5 << 24) | (ant << 20) | (1 << 16) | mask, frame0 & 0xFFFFFFFF, ((gseq & 255) << 24) | (epoch << 16) | (flags << 8)]
        for f in range(nframes):
            for i in range(k):
                w.append(((1000 * (i + 1)) & 0xFFFF) << 16 | ((-500 * (i + 1)) & 0xFFFF))
        w += [0x00010001] * extra
        return w

    def decode(frames, raw=None, **kw):
        buf = io.BytesIO()
        buf.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for item in sorted(frames, key=lambda x: x[0]):
            ts, fr = item[0], item[1]
            orig = item[2] if len(item) > 2 else len(fr)
            us = int(round((ts % 1) * 1e6))
            buf.write(struct.pack("<IIII", int(ts) + us // 1000000, us % 1000000, len(fr), orig)); buf.write(fr)
        if raw:
            buf.write(raw)
        buf.seek(0)
        lines = []
        args = dict(fcap=22, lo=None, rate=None, ant=None, all=False, quiet=False, max_lines=15, hex=False, bits=False)
        args.update(kw)
        d = Decoder(argparse.Namespace(**args), out=lines.append)
        run_stream(d, pcap_packets(buf))
        rc = d.final()
        return d, "\n".join(lines), rc

    fps = 5.0e6                                                   # 40 MS/s: 5 M frames/s

    def stream(ant, mask, F, n, t0=1000.0, drop=(), epoch=3, sid=0x000E0280, port=40000, seq0=0, flags_at=None, cseq0=None,
               w1_at=None, nf_at=None):
        """n packets; w1_at {i: extra W1 frames from packet i on}; nf_at {i: frames in packet i}"""
        out, w1x = [], 0
        cseq0 = seq0 if cseq0 is None else cseq0
        for i in range(n):
            w1x += (w1_at or {}).get(i, 0)
            nf = (nf_at or {}).get(i, F)
            if i in drop:
                continue
            fl = flags_at.get(i, 0) if flags_at else 0
            out.append((t0 + i * F / fps, eth_ip_udp(dev, pc, 49153, port, chdr(0, cseq0 + i, sid,
                                                                                gate(ant, mask, F * i + w1x, seq0 + i, epoch, nf, fl)))))
        return out
    checks = []
    d, t, rc = decode(stream(0, 0x0021, 22, 70000, t0=1000.5), lo="446e6")
    checks.append(("DDC 40.0000 MS/s (200 MHz / 5) (measured)" in t and "ch5(458.5000 MHz)" in t and rc == 0
                   and "CONTINUITY : no packet missing" in t, "clean 40 MS/s: rate snapped to 200 MHz/5, labels, PASS"))
    d, t, rc = decode(stream(0, 0x0021, 22, 2000, drop={700}))
    checks.append((rc == 0 and "GAP at least 1 packets missing" in t and "GATE RULES : PASS" in t and "at least 1 packets missing (" in t
                   and "RULE " not in t, "a dropped packet is a GAP (wire OR capture), never a gate-rule failure"))
    d, t, rc = decode(stream(0, 0x0021, 22, 9000, drop=set(range(1000, 5096))))
    checks.append((rc == 0 and d.ants[0].tot["missing"] == 4096, "4,096 missing packets found from the frame numbers"))
    fr = stream(1, 0x0003, 22, 10, flags_at={4: 1}, sid=0x00100288, port=40004)
    fr.append((1000.5, eth_ip_udp(dev, pc, 49153, 40006, chdr(0, 0, 0x00110290, gate(2, 0xFFFF, 0, 0, 1, 21, extra=9)))))
    d, t, rc = decode(fr)
    checks.append((rc == 1 and "flag C (frame cap hit)" in t and "short packet with 21 whole frames + 9 words" in t,
                   "flag C and an impossible short packet fail the gate rules"))
    a1 = stream(0, 0x0021, 22, 2000, t0=1000.1)
    a2 = stream(0, 0x0021, 22, 30000, t0=1000.1 + 2000 * 22 / fps + 0.002, epoch=4, cseq0=2000)
    d, t, rc = decode(a1 + a2)
    checks.append((rc == 0 and d.ants[0].tot["missing"] == 0 and "epoch 3 -> 4" in t and "4293" not in t
                   and "DDC 40.0000 MS/s" in t, "epoch change: gate seq + W1 restart, CHDR seq runs on, no false gap"))
    a1 = stream(0, 0x0021, 22, 2000, t0=1000.1, drop={1997, 1998, 1999})
    a2 = stream(0, 0x0021, 22, 3000, t0=1000.1 + 2000 * 22 / fps + 0.002, epoch=4, cseq0=2000, drop={0, 1})
    d, t, rc = decode(a1 + a2)
    checks.append((rc == 0 and d.ants[0].tot["missing"] == 5, "5 packets lost across an epoch change are counted (CHDR seq)"))
    d, t, rc = decode(stream(0, 0x0021, 22, 100, w1_at={30: 22}))
    checks.append((rc == 1 and "RULE W1 +22 frames with continuous CHDR and gate seqs" in t and d.ants[0].tot["missing"] == 0
                   and "GATE RULES : FAIL" in t, "W1 jump with continuous seqs and no flag = the FPGA's rule break (RULE, not GAP)"))
    fr = stream(0, 0x0021, 22, 100, w1_at={30: 22}, flags_at={30: 8})
    d, t, rc = decode(fr)
    checks.append((rc == 1 and "flag X DISCARD" in t and d.ants[0].tot["missing"] == 0 and "GAP" not in t,
                   "FPGA discard (flag X): a RULE, no packets counted missing"))
    d, t, rc = decode(stream(0, 0x0021, 22, 200, w1_at={100: 5000000}, flags_at={100: 4}, drop={100}))
    checks.append((rc == 0 and d.ants[0].tot["missing"] == 1, "the lost packet that carried flag D counts as 1 missing, not 225,000"))
    d, t, rc = decode(stream(0, 0x0020, 22, 100, nf_at={40: 10}))
    checks.append((rc == 1 and "closed early but this one has no flag O" in t, "early close on a whole frame (F < 22) needs flag O"))
    d, t, rc = decode(stream(0, 0x0020, 22, 100, nf_at={40: 10}, flags_at={41: 2}))
    checks.append((rc == 1 and "closed early" not in t and "flag O" in t and d.ants[0].tot["missing"] == 0,
                   "early close followed by flag O: only the O flag is reported"))
    fr = stream(0, 0x0021, 22, 100)
    fr.insert(50, (fr[49][0] + 1e-7, fr[49][1]))
    d, t, rc = decode(fr)
    checks.append((rc == 0 and "DUPLICATE in the capture" in t and d.ants[0].tot["missing"] == 0, "a duplicated packet is a capture artefact"))
    fr = stream(0, 0x0021, 22, 100)
    fr.append((1000.0005, eth_ip_udp("192.168.40.7", pc, 5000, 40000, chdr(0, 0, 0x1, [0x12345678, 1, 2, 3]))))
    d, t, rc = decode(fr)
    checks.append((rc == 0 and "NOT GATE DATA : 1 data packets" in t and "192.168.40.7 x1" in t, "a non-gate data packet is listed, not judged"))
    fr = stream(0, 0x0021, 22, 100)
    fr[60] = (fr[60][0], fr[60][1][:80], len(fr[60][1]))
    d, t, rc = decode(fr, raw=struct.pack("<IIII", 1001, 0, 0xFFFFFFF0, 0xFFFFFFF0) + b"xx")
    checks.append((rc == 0 and "TRUNCATED by the capture" in t and d.ants[0].tot["missing"] == 0 and "truncated by the capture: 1" in t,
                   "snaplen-truncated packet keeps the seqs; corrupt record length stops cleanly"))
    d, t, rc = decode(stream(0, 0x0021, 22, 2000, t0=1000.2) + stream(0, 0x0021, 22, 100, t0=1000.6, cseq0=0))
    checks.append((rc == 0 and "core reset" in t and "restarted at 0" in t and d.ants[0].tot["missing"] == 0,
                   "ce_rst in the same epoch (W1 and seqs back to 0): a reset, not a rule break"))
    d, t, rc = decode(stream(0, 0x0021, 22, 200, cseq0=4000, drop={90, 91, 92, 93, 94, 95}))
    checks.append((rc == 0 and d.ants[0].tot["missing"] == 6 and "restarted" not in t,
                   "CHDR seq wrapping 4095 -> 0 early in an epoch is not a restart: the loss is counted"))
    fr2 = stream(0, 0x0021, 22, 200)                                    # CHDR seq 98 -> 101 (2 lost), gate seq 98 -> 103 (4)
    fr = fr2[:99] + [(fr2[99][0], eth_ip_udp(dev, pc, 49153, 40000, chdr(0, 101, 0x000E0280, gate(0, 0x0021, 22 * 103, 103, 3, 22))))]
    d, t, rc = decode(fr)
    checks.append((rc == 1 and "lost INSIDE the FPGA" in t, "gate seq skipping more than the CHDR seq = loss inside the FPGA (RULE)"))
    d, t, rc = decode(stream(0, 0x0021, 22, 100, w1_at={30: 5000}))
    checks.append((rc == 1 and "RULE W1 +5000 frames" in t, "W1 jump too small to be 4096 lost packets: RULE, not GAP"))
    d, t, rc = decode(stream(0, 0x0021, 22, 9000, drop=set(range(1000, 5096))))
    checks.append((rc == 0 and "cannot tell" in t, "an exact 4096 loss is announced as ambiguous, not silently passed"))
    fr = stream(0, 0x0021, 22, 100, drop=set(range(40, 50)))
    fr[40] = (fr[40][0], fr[40][1][:80], len(fr[40][1]))
    d, t, rc = decode(fr)
    checks.append((d.ants[0].tot["missing"] == 10, "a loss right before a truncated packet is still counted"))
    fr = stream(0, 0x0021, 22, 100)
    b = bytearray(fr[50][1]); b[50] = 0; fr[50] = (fr[50][0], bytes(b))   # zero W0's marker byte (offset 42 + 8)
    d, t, rc = decode(fr)
    checks.append((rc == 1 and "WITHOUT the A5 marker inside the gate stream" in t and d.ants[0].tot["missing"] == 0,
                   "a non-A5 packet inside a gate stream: RULE, and no false wire loss after it"))
    fr = stream(0, 0x0021, 22, 100)
    fr[50], fr[51] = (fr[50][0], fr[51][1]), (fr[51][0], fr[50][1])
    d, t, rc = decode(fr)
    checks.append((rc == 0 and "REORDERED" in t and d.ants[0].tot["missing"] == 0, "two packets swapped in the capture: not a RULE"))
    fr = stream(0, 0x0021, 22, 100, flags_at={50: 1})
    fr.insert(51, (fr[50][0] + 1e-7, fr[50][1]))
    d, t, rc = decode(fr)
    checks.append((d.ants[0].flag_tot[0] == 1 and d.ants[0].tot["dup"] == 1, "a duplicated flagged packet counts its flag once"))
    d, t, rc = decode([])
    checks.append((rc == 2 and "no packets read at all" in t, "empty input: exit 2, says so"))
    d, t, rc = decode(stream(0, 0x0021, 22, 1000, t0=1000.2) + stream(0, 0x0021, 22, 1000, t0=1005.5, seq0=5000, epoch=5))
    checks.append(("4 seconds with no gate packets" in t, "silent seconds are reported, not folded into the rates"))
    d, t, rc = decode(stream(0, 0x0021, 22, 5000, drop=set(range(10, 5000, 10))), hex=True, max_lines=2)
    checks.append((t.count("+-- frame") <= 4 and "not printed (--max-lines 2)" in t, "--max-lines caps problem packets and dumps"))
    d, t, rc = decode(stream(0, 0x0021, 22, 3), hex=True, bits=True, all=True)
    checks.append(("| ETH   ec b9 31 ae be 62 00 80 2f 00 00 01" in t and "10100101|0000|00|01|0000000000100001" in t
                   and "(gate frame number 32)" in t
                   and "07 d0 fc 18   frame  0  ch5   I  +2000  Q  -1000   0000011111010000|1111110000011000" in t
                   and "11101100 10111001" in t, "--bits: Ethernet/IP/UDP bytes, W0..W2 fields, every payload word in binary"))
    junk = [(1000.0, b"\x00" * 13), (1000.0, b"\x00" * 12 + b"\x81\x00\x00"), (1000.0, b"\x00" * 12 + b"\x08\x00\x41" + b"\x00" * 40)]
    d, t, rc = decode(junk, hex=True)
    checks.append(("NOTHING TO JUDGE" in t, "truncated / bad frames are skipped without a crash"))
    ok = True
    for good, what in checks:
        print("  %s  %s" % ("PASS" if good else "FAIL", what)); ok &= bool(good)
    print("v5_wire_decode selftest:", "PASS" if ok else "FAIL")
    return ok


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file")
    p.add_argument("--lo", default=None, help="LO per antenna for labels: HZ or ANT:HZ,ANT:HZ (default: no frequency labels)")
    p.add_argument("--rate", default=None, help="DDC rate: SPS or ANT:SPS,... (default: measured from the frame numbers)")
    p.add_argument("--ant", type=int)
    p.add_argument("--fcap", type=int, default=22, help="the host's --fcap (default 22): a packet with fewer frames was closed early")
    p.add_argument("--all", action="store_true", help="print every packet (falls far behind at high rates)")
    p.add_argument("--quiet", action="store_true", help="summaries + at most --max-lines problem packets per second")
    p.add_argument("--max-lines", type=int, default=15, help="at most N normal and N problem packets printed per second (default 15)")
    p.add_argument("--hex", action="store_true", help="every byte of each printed packet, layer by layer")
    p.add_argument("--bits", action="store_true", help="also every header byte / 32-bit word in binary, by field")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        sys.exit(0 if selftest() else 1)
    if a.bits:
        a.hex = True
    if not 1 <= a.fcap <= 22:
        sys.exit("--fcap must be 1..22 (as the host's)")
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)      # quiet exit when piped into head / less
    if not a.file and os.isatty(0):
        sys.exit("feed me a pcap stream, e.g.:\n  sudo tcpdump -i enp3s0 -B 65536 -U -s 0 -w - 'udp and src host 192.168.40.2' | %s\n"
                 "or a saved capture: --file /tmp/usrp.pcap" % sys.argv[0])
    d = Decoder(a, out=lambda s: print(s, flush=True))
    try:
        if a.file:
            with open(a.file, "rb") as f:
                run_stream(d, pcap_packets(f))
        else:
            gen = pcap_packets(sys.stdin.buffer)
            first = next(gen, None)
            if first is not None:
                d.tick(first[0]); d.frame(*first)
                if abs(time.time() - first[0]) < 120:          # live: current timestamps (cat old.pcap | ... is not)
                    d.live = True
                    run_live(d, gen)
                else:
                    run_stream(d, gen)
    except KeyboardInterrupt:
        pass
    sys.exit(d.final())


if __name__ == "__main__":
    main()
