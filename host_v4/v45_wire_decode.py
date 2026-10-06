#!/usr/bin/env python3
"""v45_wire_decode.py -- decode the v4.5 gated channelizer packets straight off the Ethernet wire.

Reads a pcap stream (live from tcpdump, or a saved file) and prints, per packet, what the FPGA
actually sent: CHDR header (type, seq, length, SID) and the gate's own header
  W0 = {A5, ant[3:0], mode[1:0], ver[1:0], mask[15:0]}   W1 = first frame number
  W2 = {seq[7:0], epoch[7:0], flags[7:0], 00}            payload = F frames x k records
plus the power of every channel in the payload. It checks every packet against the gate's rules
(chan_pkt_gate.v, FROZEN_DESIGN_v4.md section C) and keeps per-antenna error counters.

It only READS copies of packets. It never sends anything and never touches UHD or the USRP;
the capture copy is made by the kernel, the host program's own socket still gets every packet.

Live (the capture needs root; this script does not):
  sudo tcpdump -i enp0s25 -U -s 0 -w - 'udp and src host 192.168.10.2' | python3 host_v4/v45_wire_decode.py
Saved capture:
  sudo tcpdump -i enp0s25 -s 0 -w cap.pcap 'udp and src host 192.168.10.2'   (Ctrl-C to stop)
  python3 host_v4/v45_wire_decode.py --file cap.pcap --all
Options:
  --lo HZ       LO the host requested (default 446.10625e6) -- for channel frequency labels
  --rate SPS    DDC rate (default 200e3): channel spacing = rate / 16
  --ant N       show only antenna N
  --all         print every packet (default: at most --max-lines per second, summaries always)
  --max-lines N per-second cap on packet lines (default 15)
  --quiet       summaries only
Stdlib only (python3, no numpy, no scapy). Local work, never published.
"""
import argparse
import math
import signal
import struct
import sys
import time

MARK = 0xA5
FMAX = {k: 349 // k for k in range(1, 17)}
FLAG_TXT = ("C", "O", "D", "X")        # [0] cap hit, [1] order error, [2] frames dropped (mask 0), [3] DISCARD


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


class Chan:
    """Channel index -> frequency / PMR446 label."""

    def __init__(self, lo, rate):
        self.lo, self.sp = lo, rate / 16.0

    def freq(self, k):
        return self.lo + (k if k < 8 else k - 16) * self.sp

    def label(self, k):
        f = self.freq(k)
        n = round((f - 446.00625e6) / 12.5e3) + 1
        pmr = f" PMR{n}" if abs(self.sp - 12.5e3) < 1 and 1 <= n <= 16 and abs(f - (446.00625e6 + (n - 1) * 12.5e3)) < 100 else ""
        return f"ch{k}({f / 1e6:.5f}{pmr})"


class AntState:
    def __init__(self):
        self.reset_counts()
        self.chdr_seq = {}            # per SID
        self.seq = None
        self.epoch = None
        self.next_w1 = None
        self.short_pending = False
        self.tot = {"pkts": 0, "words": 0, "errors": 0}
        self.err_kinds = {}

    def reset_counts(self):
        self.pk = 0
        self.wire = 0
        self.pay = 0
        self.frames = 0
        self.chpk = [0] * 16
        self.chpow = [0.0] * 16
        self.chn = [0] * 16
        self.err = 0
        self.flags_or = 0
        self.w1_first = None
        self.w1_last = None


class Decoder:
    def __init__(self, a):
        self.a = a
        self.ch = Chan(a.lo, a.rate)
        self.ants = {}
        self.endian = None            # '>' or '<'
        self.xform = None             # word layout inside the CHDR body, found from the A5 marker
        self.other = 0                # non-gate packets from the device (other data / ctrl)
        self.non_gate_data = 0
        self.non_gate_total = 0
        self.lines_this_sec = 0
        self.sec = None
        self.t0 = None

    # ------------------------------------------------------------------ CHDR
    def chdr(self, b):
        """Return (type, has_time, eob, seq, length, sid, words, endian) or None."""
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
            body = b[off:ln]
            n = len(body) // 4
            if e == ">":
                words = list(struct.unpack_from(">%dI" % n, body, 0))
            else:                       # little-endian 64-bit lines, first item in the upper half
                words = []
                for i in range(0, n - n % 2, 2):
                    q, = struct.unpack_from("<Q", body, 4 * i)
                    words += [q >> 32, q & 0xFFFFFFFF]
                if n % 2:
                    q, = struct.unpack_from("<Q", body + b"\0\0\0\0", 4 * (n - 1))
                    words.append(q >> 32)
            return typ, ht, eob, seq, ln, sid, words, e
        return None

    # ------------------------------------------------------------------ one UDP payload
    def packet(self, ts, b):
        c = self.chdr(b)
        if c is None:
            self.other += 1
            return
        typ, ht, eob, cseq, ln, sid, w, e = c
        if typ == 0 and len(w) >= 3:
            if self.xform is None:
                for t in XFORMS:
                    v = xform(w[:4], t)
                    if (v[0] >> 24) == MARK and (v[2] & 0xFF) == 0:
                        self.xform = t
                        print(f"# word layout: {XFORM_TXT[t]}", flush=True)
                        break
            if self.xform:
                w = xform(w, self.xform)
        if typ != 0 or len(w) < 3 or (w[0] >> 24) != MARK:
            if typ == 0 and len(w) >= 3:
                self.non_gate_data += 1
                self.non_gate_total += 1
            else:
                self.other += 1
            return
        if self.endian is None:
            self.endian = e
            print(f"# wire format: {'big' if e == '>' else 'little'}-endian CHDR, gate marker found", flush=True)
        w0, w1, w2 = w[0], w[1], w[2]
        ant, mode, ver, mask = (w0 >> 20) & 15, (w0 >> 18) & 3, (w0 >> 16) & 3, w0 & 0xFFFF
        seq, ep, fl, spare = w2 >> 24, (w2 >> 16) & 255, (w2 >> 8) & 255, w2 & 255
        chans = [k for k in range(16) if (mask >> k) & 1]
        k = len(chans)
        nw = len(w) - 3
        st = self.ants.setdefault(ant, AntState())
        errs = []
        # ---- the gate's rules, word for word
        if mode != 0 or ver != 1:
            errs.append(f"mode/ver {mode}/{ver}")
        if spare != 0 or (fl & 0xF0):
            errs.append(f"W2 spare/flags {w2:08x}")
        if k == 0:
            errs.append("mask 0 (gate never sends an empty mask)")
        F = nw // k if k else 0
        short = bool(k) and nw % k != 0
        if k and not short and not (1 <= F <= min(22, FMAX[k])):
            errs.append(f"F={F} outside 1..{min(22, FMAX[k])}")
        if nw > 349:
            errs.append(f"{nw} payload words > 349")
        if fl & 8:
            errs.append("DISCARD flag (gate buffer overflowed)")
        # ---- continuity: CHDR seq per SID, gate seq / W1 per epoch
        ps = st.chdr_seq.get(sid)
        if ps is not None and cseq != (ps + 1) & 0xFFF:
            errs.append(f"CHDR seq {ps}->{cseq} (lost {(cseq - ps - 1) & 0xFFF} on the wire)")
        st.chdr_seq[sid] = cseq
        if st.epoch is None or ep != st.epoch:
            if st.epoch is not None:
                print(f"# ant{ant}: epoch {st.epoch} -> {ep} (soft reset: seq and W1 restart)", flush=True)
            st.epoch, st.seq, st.next_w1, st.short_pending = ep, None, None, False
        if st.seq is not None and seq != (st.seq + 1) & 255:
            errs.append(f"gate seq {st.seq}->{seq} (lost {(seq - st.seq - 1) & 255} packets)")
        if st.next_w1 is not None:
            gap = (w1 - st.next_w1) & 0xFFFFFFFF
            if gap >= 0x80000000:
                errs.append(f"W1 {w1} overlaps the previous packet (expected >= {st.next_w1})")
            elif gap and not (fl & 0b0110):
                errs.append(f"W1 jumped {gap} frames without flag D or O")
        if st.short_pending and not fl & 2:
            errs.append("previous packet was short (early close) but this one has no flag O")
        st.short_pending = short         # an early close: the NEXT packet must carry flag O
        st.seq = seq
        st.next_w1 = (w1 + (F if not short else -(-nw // k))) & 0xFFFFFFFF
        # ---- per-channel power over the packet
        pw = [0.0] * 16
        cnt = [0] * 16
        for i, x in enumerate(w[3:]):
            c = chans[i % k] if k else 0
            I, Q = s16(x >> 16), s16(x & 0xFFFF)
            pw[c] += I * I + Q * Q
            cnt[c] += 1
        # ---- bookkeeping
        st.pk += 1
        st.wire += ln + 42 + 24          # CHDR + UDP/IP/Eth + FCS/preamble/IFG
        st.pay += nw
        st.frames += F
        st.flags_or |= fl
        st.w1_first = w1 if st.w1_first is None else st.w1_first
        st.w1_last = (w1 + F) & 0xFFFFFFFF
        st.tot["pkts"] += 1
        st.tot["words"] += nw
        for c in chans:
            st.chpk[c] += 1
            st.chpow[c] += pw[c]
            st.chn[c] += cnt[c]
        if errs:
            st.err += 1
            st.tot["errors"] += 1
            for x in errs:
                key = x.split(" (")[0].split(" ")[0]
                st.err_kinds[key] = st.err_kinds.get(key, 0) + 1
        # ---- print
        if self.a.ant is not None and ant != self.a.ant:
            return
        show = self.a.all or (not self.a.quiet and self.lines_this_sec < self.a.max_lines) or errs
        if show and not (self.a.quiet and not errs):
            self.lines_this_sec += 1
            tstr = time.strftime("%H:%M:%S", time.localtime(ts)) + f".{int((ts % 1) * 1000):03d}"
            pws = " ".join(f"ch{c} {db(pw[c], cnt[c]):6.1f}" for c in chans)
            print(f"{tstr} ant{ant} sid {sid >> 16 & 0xFFFF:04x}>{sid & 0xFFFF:04x} chdr#{cseq:4d} {ln:4d}B | "
                  f"seq {seq:3d} ep {ep} W1 {w1:10d} F {F:2d}{'*' if short else ' '} k {k:2d} mask {mask:04x} "
                  f"fl {flags_str(fl)} | {pws}" + ("  <<< " + "; ".join(errs) if errs else ""), flush=True)

    # ------------------------------------------------------------------ per-second summary
    def tick(self, ts):
        s = int(ts)
        if self.sec is None:
            self.sec, self.t0 = s, ts
            return
        if s == self.sec:
            return
        dt = s - self.sec
        self.sec = s
        self.lines_this_sec = 0
        if not any(st.pk for st in self.ants.values()):
            print("=== no gate packets this second (silence: nothing active, or no stream)", flush=True)
        for ant in sorted(self.ants):
            st = self.ants[ant]
            if self.a.ant is not None and ant != self.a.ant:
                continue
            act = " ".join(f"{self.ch.label(c)} {100.0 * st.chpk[c] / st.pk:3.0f}% {db(st.chpow[c], st.chn[c]):6.1f}dBFS"
                           for c in range(16) if st.chpk[c]) if st.pk else "none (silence: nothing on the wire)"
            span = ((st.w1_last - st.w1_first) & 0xFFFFFFFF) if st.pk else 0
            print(f"=== ant{ant}: {st.pk / dt:6.0f} pkt/s  {st.pay / dt:8.0f} rec/s  {st.wire * 8 / dt / 1e6:6.3f} Mb/s wire  "
                  f"frames sent {st.frames / dt:6.0f}/s  W1 span {span / dt:6.0f}/s  flags {flags_str(st.flags_or)}  "
                  f"errors {st.err}  | active: {act}", flush=True)
            st.reset_counts()
        if self.non_gate_data:
            print(f"=== {self.non_gate_data} data packets WITHOUT the A5 marker this second -- "
                  f"is the v3 (ungated) image loaded? (packets of 1416 B = v3's 352 records)", flush=True)
            self.non_gate_data = 0

    def final(self):
        print("\n================ SUMMARY", flush=True)
        if not self.ants:
            print("no gate packets seen (silence the whole time, wrong interface/filter, or not the v4.5 image)")
        bad = 0
        for ant in sorted(self.ants):
            st = self.ants[ant]
            bad += st.tot["errors"]
            kinds = ", ".join(f"{k} x{v}" for k, v in sorted(st.err_kinds.items())) or "none"
            print(f"ant{ant}: {st.tot['pkts']} packets, {st.tot['words']} payload records, "
                  f"{st.tot['errors']} packets with errors ({kinds})")
        print(f"other device packets (control/flow/non-CHDR): {self.other}")
        if self.non_gate_total:
            print(f"{self.non_gate_total} data packets WITHOUT the A5 marker: the ungated v3 image, or another stream")
            bad += 1
        print("WIRE VERDICT:", "PASS (every gate packet obeyed the rules)" if self.ants and not bad else
              ("FAIL" if bad else "NOTHING TO JUDGE"))
        return 1 if bad else 0


def db(p, n):
    return 10 * math.log10(p / n / 1073741824.0) if n and p > 0 else -999.0     # dBFS, full scale 32768


# ---------------------------------------------------------------------- pcap reader (stdlib)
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
        sys.exit(f"link type {link}: capture on the Ethernet interface (enp0s25)")
    while True:
        rh = f.read(16)
        if len(rh) < 16:
            return
        sec, frac, incl, _ = struct.unpack(e + "IIII", rh)
        data = f.read(incl)
        if len(data) < incl:
            return
        yield sec + frac / (1e9 if nano else 1e6), data


def udp_payload(fr):
    if len(fr) < 14:
        return None
    et = struct.unpack_from(">H", fr, 12)[0]
    o = 14
    if et == 0x8100:
        et = struct.unpack_from(">H", fr, 16)[0]
        o = 18
    if et != 0x0800 or len(fr) < o + 20:
        return None
    ihl = (fr[o] & 15) * 4
    if fr[o + 9] != 17:
        return None
    tot = struct.unpack_from(">H", fr, o + 2)[0]
    u = o + ihl
    ulen = struct.unpack_from(">H", fr, u + 4)[0]
    return fr[u + 8: min(u + ulen, o + tot, len(fr))]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--file")
    p.add_argument("--lo", type=float, default=446.10625e6)
    p.add_argument("--rate", type=float, default=200e3)
    p.add_argument("--ant", type=int)
    p.add_argument("--all", action="store_true")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--max-lines", type=int, default=15)
    a = p.parse_args()
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)      # quiet exit when piped into head / less
    d = Decoder(a)
    f = open(a.file, "rb") if a.file else sys.stdin.buffer
    try:
        for ts, fr in pcap_packets(f):
            d.tick(ts)
            u = udp_payload(fr)
            if u is not None:
                d.packet(ts, u)
    except KeyboardInterrupt:
        pass

    if d.sec is not None:
        d.tick(d.sec + 1.0)
    sys.exit(d.final())


if __name__ == "__main__":
    main()
