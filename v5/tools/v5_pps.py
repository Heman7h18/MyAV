#!/usr/bin/python3
"""v5_pps.py -- packets per second the X310 sends over the 10 GbE cable, per antenna, one line per second.
Local only (HemP / Avgarde Systems), 2026-10-30. A COUNTER, not a decoder: it reads only the first 62 bytes of each
frame (Ethernet 14 + IPv4 20 + UDP 8 + CHDR 8 + gate W0..W2 12, chan_pkt_gate.v:6-8), so it keeps up with the
230-600 k packets/s of 40-50 MS/s where v5_wire_decode.py (~50-60 k/s) cannot. Never sends anything, never talks to UHD.

LIVE, per antenna (tcpdump -s 64: only the headers are copied; the kernel still reports each frame's full length):
  sudo tcpdump -i enp3s0 -B 262144 -s 64 -U -w - 'udp and src host 192.168.40.2' | nice -n 19 taskset -c 11 /usr/bin/python3 v5/tools/v5_pps.py --if enp3s0
NIC ONLY (no sudo, no tcpdump -- the kernel's own counters, all traffic on the port, no per-antenna split):
  /usr/bin/python3 v5/tools/v5_pps.py --if enp3s0
SAVED capture:
  /usr/bin/python3 v5/tools/v5_pps.py --file /tmp/usrp.pcap

One line per second (seconds from the capture's timestamps = this PC's clock):
  HH:MM:SS  <pkt/s>  <Gb/s L2>  | antN <pkt/s> k<open channels> F<frames/packet> lost <n> ... | other <n> | NIC <pkt/s> drop <n> | seen <%>
    pkt/s, Gb/s  gate data packets (W0 marker A5) seen by the capture; Gb/s = Ethernet header..payload (no FCS / preamble /
                 gap, same as the kernel counts; the cable carries +24 B per packet more, shown in the summary)
    k, F         mean open channels per packet (popcount of W0 mask) and mean frames per packet ((CHDR length-8)/4-3)/k
    lost         packets missing by the CHDR seq (12 bit, per SID): lost after the FPGA's framer -- cable, NIC or capture
    other        frames from the USRP that are not gate data (command responses, flow-control / status packets)
    NIC          rx_packets of the interface over the same clock second (ALL traffic on the port, from the kernel, no sudo)
                 and drop = rx_dropped + rx_missed_errors + rx_fifo_errors in that second. '-' = second not sampled.
    seen         capture packets / NIC packets: below 100 % the CAPTURE missed packets (tcpdump prints "dropped by kernel"
                 on Ctrl-C) -- the host can still have them all.
A second is printed when a packet of a later second arrives (so no false zero while tcpdump still holds data), at most
~2.5 s late. Ctrl-C prints the summary. --selftest checks the counting on synthetic frames.
"""
import argparse
import os
import select
import struct
import sys
import time

POP = bytes(bin(i).count("1") for i in range(65536))
CH = struct.Struct(">III")                  # CHDR word0 high, SID, gate W0 -- big-endian on the wire
WIRE_EXTRA = 4 + 8 + 12                     # FCS, preamble + SFD, inter-frame gap: on the cable, not in pcap / kernel
NIC_KEYS = ("rx_packets", "rx_bytes", "rx_dropped", "rx_missed_errors", "rx_fifo_errors")


def nic_read(ifn):
    d = {}
    for k in NIC_KEYS:
        try:
            with open("/sys/class/net/%s/statistics/%s" % (ifn, k)) as f:
                d[k] = int(f.read())
        except OSError:
            return None
    return d


class Sid:
    __slots__ = ("ant", "last", "pk", "by", "kk", "rec", "lost", "odd", "T_pk", "T_by", "T_lost", "T_odd", "max_pk")

    def __init__(self, ant):
        self.ant, self.last = ant, None
        self.pk = self.by = self.kk = self.rec = self.lost = self.odd = 0
        self.T_pk = self.T_by = self.T_lost = self.T_odd = self.max_pk = 0


class Counter:
    def __init__(self, ifn=None, out=print):
        self.ifn, self.out = ifn, out
        self.sids = {}                      # SID -> Sid
        self.other = self.T_other = 0
        self.cur = None                     # open second (capture time)
        self.first = None
        self.nic = {}                       # wall second -> counters sampled just after that second began
        self.pending = []                   # closed seconds waiting for their NIC sample: (sec, line parts, total pk, wall)
        self.secs = 0

    # ---------------------------------------------------------------- per packet (hot path)
    def feed(self, buf, i, n):
        """count every complete pcap record in buf[i:n]; returns the offset of the first incomplete one"""
        rh, ch, sids, pop = self.rh, CH.unpack_from, self.sids, POP
        while i + 16 <= n:
            ts, _, cap, orig = rh(buf, i)
            j = i + 16
            if j + cap > n:
                break
            if ts != self.cur:
                self.roll(ts)
            o = j + 42                      # fast path: no VLAN, IPv4 without options, UDP
            if not (cap >= 62 and buf[j + 12] == 8 and buf[j + 13] == 0 and buf[j + 14] == 0x45 and buf[j + 23] == 17):
                o = self.slow(buf, j, cap)
            if o < 0:
                self.other += 1
            else:
                hi, sid, w0 = ch(buf, o)
                if hi >> 30 or (w0 >> 24) != 0xA5:      # not a data packet, or data without the gate marker
                    self.other += 1
                else:
                    s = sids.get(sid)
                    if s is None:
                        s = sids[sid] = Sid((w0 >> 20) & 15)
                    k = pop[w0 & 0xFFFF]
                    s.pk += 1
                    s.by += orig
                    s.kk += k
                    s.rec += ((hi & 0xFFFF) - (16 if hi & 0x20000000 else 8)) // 4 - 3
                    seq = (hi >> 16) & 0xFFF
                    if s.last is not None:
                        d = (seq - s.last - 1) & 0xFFF
                        if d < 2048:
                            s.lost += d
                        else:
                            s.odd += 1      # repeated / reordered seq: not counted as lost
                    s.last = seq
            i = j + cap
        return i

    @staticmethod
    def slow(buf, j, cap):
        """offset of the CHDR header, or -1 (VLAN tag, IP options, short or non-UDP frames)"""
        e = j + 12
        if cap >= 18 and buf[e] == 0x81 and buf[e + 1] == 0x00:
            e += 4
        if cap < e - j + 2 or buf[e] != 8 or buf[e + 1] != 0:
            return -1
        ip = e + 2
        if cap < ip - j + 20 or buf[ip] >> 4 != 4 or buf[ip + 9] != 17:
            return -1
        o = ip + (buf[ip] & 15) * 4 + 8
        return o if o + 12 <= j + cap else -1

    # ---------------------------------------------------------------- per second
    def roll(self, ts):
        if self.cur is None:
            self.cur = self.first = ts
            return
        if ts < self.cur:                   # a packet stamped earlier than the open second: count it there
            return
        self.close(self.cur)
        for s in range(self.cur + 1, min(ts, self.cur + 11)):
            self.close(s)                   # empty seconds in between (at most 10 printed)
        if ts > self.cur + 11:
            self.out("          ... no packets for %d s" % (ts - self.cur - 1))
        self.cur = ts

    def close(self, sec):
        tot_pk = tot_by = 0
        parts = []
        for sid in sorted(self.sids, key=lambda x: (self.sids[x].ant, x)):
            s = self.sids[sid]
            tot_pk += s.pk
            tot_by += s.by
            if s.pk:
                parts.append("ant%d %8s k%4.1f F%4.1f lost %s%s" % (
                    s.ant, "{:,}".format(s.pk), s.kk / s.pk, s.rec / s.kk if s.kk else 0.0,
                    "{:,}".format(s.lost), " odd %d" % s.odd if s.odd else ""))
            elif s.last is not None:
                parts.append("ant%d %8s" % (s.ant, "0"))
            s.T_pk += s.pk; s.T_by += s.by; s.T_lost += s.lost; s.T_odd += s.odd
            s.max_pk = max(s.max_pk, s.pk)
            s.pk = s.by = s.kk = s.rec = s.lost = s.odd = 0
        tag = " (partial)" if sec == self.first else ""
        head = "%s %10s pkt/s %7.3f Gb/s" % (time.strftime("%H:%M:%S", time.localtime(sec)), "{:,}".format(tot_pk),
                                             tot_by * 8e-9)
        body = " | ".join(parts) if parts else "no gate data"
        oth = " | other %d" % self.other
        self.T_other += self.other
        self.other = 0
        self.secs += 1
        if self.ifn:
            self.pending.append((sec, head + " | " + body + oth, tot_pk, tag, time.time()))
            self.flush_pending()
        else:
            self.out(head + " | " + body + oth + tag)

    def nic_sample(self, now):
        w = int(now)
        if self.ifn and w not in self.nic:
            c = nic_read(self.ifn)
            if c:
                self.nic[w] = c
                for old in [x for x in self.nic if x < w - 30]:
                    del self.nic[old]
        self.flush_pending()

    def flush_pending(self, force=False):
        while self.pending:
            sec, line, tot, tag, wall = self.pending[0]
            a, b = self.nic.get(sec), self.nic.get(sec + 1)
            if a and b:
                npk = b["rx_packets"] - a["rx_packets"]
                drop = sum(b[k] - a[k] for k in NIC_KEYS[2:])
                seen = " | seen %5.1f %%" % (100.0 * tot / npk) if npk else ""
                self.out("%s | NIC %s pkt/s drop %d%s%s" % (line, "{:,}".format(npk), drop, seen, tag))
            elif force or time.time() - wall > 2.5 or (self.nic and min(self.nic) > sec):
                self.out("%s | NIC -%s" % (line, tag))
            else:
                return
            self.pending.pop(0)

    def summary(self, cap_secs):
        self.flush_pending(force=True)
        o = self.out
        o("=== summary: %d s" % self.secs)
        for sid in sorted(self.sids, key=lambda x: (self.sids[x].ant, x)):
            s = self.sids[sid]
            n = max(self.secs, 1)
            o("    ant%d SID %d.%d>%d.%d  %s packets, mean %s pkt/s, max %s pkt/s, %.3f Gb/s L2 / %.3f Gb/s on the cable, "
              "lost %s (by CHDR seq)%s" % (
                  s.ant, sid >> 24, (sid >> 16) & 255, (sid >> 8) & 255, sid & 255, "{:,}".format(s.T_pk),
                  "{:,.0f}".format(s.T_pk / n), "{:,}".format(s.max_pk), s.T_by * 8e-9 / n,
                  (s.T_by + WIRE_EXTRA * s.T_pk) * 8e-9 / n, "{:,}".format(s.T_lost),
                  ", repeated/reordered %d" % s.T_odd if s.T_odd else ""))
        o("    other (non-gate) frames: %d" % self.T_other)


def open_pcap(g):
    if len(g) < 24:
        raise SystemExit("no pcap header on the input (is tcpdump writing with -w - ?)")
    m = g[:4]
    if m in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        return struct.Struct("<IIII").unpack_from
    if m in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        return struct.Struct(">IIII").unpack_from
    raise SystemExit("not a classic pcap stream (magic %s); pcapng is not supported -- use tcpdump -w" % m.hex())


def run(c, fd, live):
    buf = bytearray()
    c.rh = None
    hdr = b""
    last_data = time.time()
    warned = 0
    try:
        while True:
            now = time.time()
            if live:
                c.nic_sample(now)
                r, _, _ = select.select([fd], [], [], max(0.01, int(now) + 1.01 - now))
                if not r:
                    if time.time() - last_data > 3 and int(time.time() - last_data) // 5 > warned:
                        warned = int(time.time() - last_data) // 5
                        c.out("          ... nothing from tcpdump for %d s" % (time.time() - last_data))
                    continue
            d = os.read(fd, 1 << 20)
            if not d:
                break
            last_data, warned = time.time(), 0
            if c.rh is None:
                hdr += d
                if len(hdr) < 24:
                    continue
                c.rh = open_pcap(hdr[:24])
                d = hdr[24:]
            buf += d
            i = c.feed(buf, 0, len(buf))
            del buf[:i]
    except KeyboardInterrupt:
        pass
    if c.cur is not None:
        c.close(c.cur)
    c.summary(None)


def run_nic_only(ifn, out=print):
    prev = nic_read(ifn)
    if prev is None:
        raise SystemExit("no counters for interface %s (/sys/class/net/%s/statistics)" % (ifn, ifn))
    out("# %s, kernel counters only (all traffic on the port; for a per-antenna split pipe tcpdump in, see --help)" % ifn)
    t0 = time.time()
    try:
        while True:
            time.sleep(int(time.time()) + 1 - time.time() + 0.001)
            c, t1 = nic_read(ifn), time.time()
            dt = t1 - t0
            pk = (c["rx_packets"] - prev["rx_packets"]) / dt
            by = (c["rx_bytes"] - prev["rx_bytes"]) / dt
            drop = sum(c[k] - prev[k] for k in NIC_KEYS[2:])
            out("%s %10s pkt/s %7.3f Gb/s L2 %7.3f Gb/s on the cable  mean %5.0f B/pkt  drop %d" % (
                time.strftime("%H:%M:%S", time.localtime(t1 - 0.5)), "{:,.0f}".format(pk), by * 8e-9,
                (by + WIRE_EXTRA * pk) * 8e-9, by / pk if pk else 0, drop))
            prev, t0 = c, t1
    except KeyboardInterrupt:
        pass


def selftest():
    """synthetic pcap: 2 antennas over 3 seconds, known counts, one seq gap, one non-gate frame, one VLAN frame"""
    def frame(sid, seq, ant, mask, F, vlan=False):
        k = POP[mask]
        words = 3 + F * k
        chdr = struct.pack(">II", (seq << 16) | (8 + 4 * words), sid)
        w = struct.pack(">III", (0xA5 << 24) | (ant << 20) | (1 << 16) | mask, 1000, 0) + b"\0" * (4 * F * k)
        udp = struct.pack(">HHHH", 49153, 49666, 8 + len(chdr) + len(w), 0) + chdr + w
        ip = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 0, 0x4000, 16, 17, 0,
                         bytes([192, 168, 40, 2]), bytes([192, 168, 40, 1])) + udp
        eth = b"\xec\xb9\x31\xae\xbe\x62\x00\x80\x2f\x36\x45\x07" + (b"\x81\x00\x00\x05" if vlan else b"") + b"\x08\x00"
        return eth + ip

    recs, exp = [], {}
    t = 2000000000
    seq = {0: 4090, 2: 0}                   # ant0 wraps 4095 -> 0
    for sec, n0, n2 in ((0, 5, 3), (1, 7, 4), (2, 2, 1)):
        for i in range(n0):
            recs.append((t + sec, frame(0x02C00014, seq[0] & 0xFFF, 0, 0xFFFF, 21)))
            seq[0] += 1
        for i in range(n2):
            recs.append((t + sec, frame(0x02D00015, seq[2] & 0xFFF, 2, 0x0009, 22, vlan=(i == 0))))
            seq[2] += 1
            if sec == 1 and i == 1:
                seq[2] += 3                 # 3 packets lost
        exp[t + sec] = (n0, n2)
    recs.insert(4, (t, b"\0" * 60))         # non-UDP frame -> other
    pc = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 64, 1)
    for ts, fr in recs:
        cap = fr[:64]
        pc += struct.pack("<IIII", ts, 0, len(cap), len(fr)) + cap
    lines = []
    c = Counter(out=lines.append)
    c.rh = struct.Struct("<IIII").unpack_from
    # feed in odd-sized chunks so records are split across reads
    buf = bytearray()
    for i in range(24, len(pc), 37):
        buf += pc[i:i + 37]
        del buf[:c.feed(buf, 0, len(buf))]
    c.close(c.cur)
    c.summary(None)
    ok = True

    def check(name, cond):
        nonlocal ok
        print("  %-58s %s" % (name, "PASS" if cond else "FAIL"))
        ok &= bool(cond)
    a0 = c.sids[0x02C00014]
    a2 = c.sids[0x02D00015]
    check("3 per-second lines", sum(1 for l in lines if l[:1].isdigit()) == 3)
    check("ant0 total 14 packets", a0.T_pk == 14)
    check("ant2 total 8 packets (VLAN frame counted)", a2.T_pk == 8)
    check("ant0 seq wrap 4095 -> 0 not counted as lost", a0.T_lost == 0)
    check("ant2 lost 3 by CHDR seq", a2.T_lost == 3)
    check("other = 1 (non-UDP frame)", c.T_other == 1)
    check("second 1 line shows 11 pkt/s, ant0 k16 F21, ant2 k2 F22",
          any(" 11 pkt/s" in l and "k16.0 F21.0" in l and "k 2.0 F22.0" in l for l in lines))
    check("full frame length used (snaplen 64): ant0 bytes", a0.T_by == 14 * (14 + 20 + 8 + 8 + 4 * (3 + 21 * 16)))
    for l in lines:
        print("    " + l)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--if", dest="ifn", default="enp3s0", help="interface for the NIC column / NIC-only mode (default enp3s0)")
    p.add_argument("--file", help="read a saved pcap instead of stdin")
    p.add_argument("--no-nic", action="store_true", help="no NIC column")
    p.add_argument("--selftest", action="store_true")
    a = p.parse_args()
    if a.selftest:
        return selftest()
    if a.file:
        with open(a.file, "rb") as f:
            run(Counter(), f.fileno(), live=False)
        return 0
    if sys.stdin.isatty():
        run_nic_only(a.ifn)
        return 0
    run(Counter(None if a.no_nic else a.ifn), sys.stdin.fileno(), live=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
