#!/usr/bin/python3
"""eth_peek.py -- what is actually on the USRP's Ethernet cable, packet by packet (read-only, never sends anything).
Local only (HemP / Avgarde Systems), 2026-10-29. Pure Python standard library.

Decodes every layer of the X310 <-> PC traffic:
  Ethernet -> IPv4 -> UDP -> RFNoC 3 CHDR (UHD 3.15, big-endian on Ethernet):
      word 0 = [31:30] type (0 data, 1 flow control, 2 command, 3 command response) | [29] has_time | [28] EOB / error
               | [27:16] 12-bit sequence | [15:0] packet length in bytes (header included)
      word 1 = SID = src addr.endpoint > dst addr.endpoint      (+ 64-bit time when has_time)
  -> inside data packets from the v5 channelizer, the gate packet (chan_pkt_gate.v):
      W0 = {A5, ant[3:0], mode 00, ver 01, mask[15:0]}   W1 = gate frame number of the first frame
      W2 = {seq[7:0], epoch[7:0], flags[7:0], 00}       then F frames x k words (open channels ascending),
      each word = one sample, I = bits[31:16], Q = bits[15:0] (signed 16-bit)
UDP port 49152 = the X310 firmware (ZPU) control link: listed, not decoded.

Two ways to get packets (Linux needs root or a capture capability to see another program's UDP traffic):
  1) LIVE (sudo): the tool opens a raw socket. Python decodes ~50-150 k packets/s, far less than 2 x 50 MS/s with
     channels open (~600 k/s): the kernel then drops packets FOR THE TOOL ONLY (counted and printed), never for UHD.
       sudo /usr/bin/python3 v5/tools/eth_peek.py --if enp3s0 --show 20 --secs 10
  2) RECORD with tcpdump (fast, C), DECODE here (no root needed). Best at high rates. -s 192 keeps headers + the
     first ~35 samples of each packet and keeps the file small:
       sudo tcpdump -i enp3s0 -s 192 -c 300000 -w /tmp/usrp.pcap udp and host 192.168.40.2
       /usr/bin/python3 v5/tools/eth_peek.py --pcap /tmp/usrp.pcap --show 20
Other options: --dev 192.168.40.2 (USRP address; 192.168.10.2 on the 1 GbE port), --show N (decode the first N packets
in full), --every 1.0 (summary period), --selftest (builds a synthetic capture and checks the decoder).
"""
import argparse, os, socket, struct, sys, tempfile, time
from collections import defaultdict

TYPES = {0: "DATA", 1: "FLOWCTL", 2: "CMD", 3: "RESP"}
FW_PORT = 49152


def sid_str(sid):
    return "%d.%d>%d.%d" % (sid >> 24, (sid >> 16) & 255, (sid >> 8) & 255, sid & 255)


def s16(x):
    return x - 65536 if x & 0x8000 else x


def parse_frame(buf):
    """Ethernet frame -> dict, or None if not IPv4/UDP. Works on truncated captures (tcpdump -s)."""
    if len(buf) < 42:
        return None
    eth_type = struct.unpack_from("!H", buf, 12)[0]
    off = 14
    if eth_type == 0x8100:                                       # VLAN tag
        eth_type = struct.unpack_from("!H", buf, 16)[0]; off = 18
    if eth_type != 0x0800:
        return None
    ihl = (buf[off] & 15) * 4
    if buf[off + 9] != 17:                                       # not UDP
        return None
    src = socket.inet_ntoa(buf[off + 12:off + 16]); dst = socket.inet_ntoa(buf[off + 16:off + 20])
    u = off + ihl
    if len(buf) < u + 8:
        return None
    sport, dport, ulen = struct.unpack_from("!HHH", buf, u)
    return {"src": src, "dst": dst, "sport": sport, "dport": dport, "udp_len": ulen - 8, "payload": buf[u + 8:]}


def parse_chdr(p, udp_len):
    """CHDR header + payload words (as far as captured)."""
    if len(p) < 8:
        return None
    w0, sid = struct.unpack_from("!II", p, 0)
    h = {"type": w0 >> 30, "has_time": (w0 >> 29) & 1, "eob": (w0 >> 28) & 1, "seq": (w0 >> 16) & 0xFFF,
         "len": w0 & 0xFFFF, "sid": sid, "time": None}
    hdr = 8
    if h["has_time"]:
        if len(p) >= 16:
            h["time"] = struct.unpack_from("!Q", p, 8)[0]
        hdr = 16
    n_full = max(0, (min(h["len"], udp_len) - hdr) // 4)        # payload words in the packet
    n_cap = max(0, min(n_full, (len(p) - hdr) // 4))           # payload words actually captured
    h["n_words"] = n_full
    h["words"] = list(struct.unpack_from("!%dI" % n_cap, p, hdr)) if n_cap else []
    return h


def parse_gate(words, n_words):
    """v5 gate packet header (W0..W2) -> dict, or None if this is not a gate packet."""
    if len(words) < 3 or (words[0] >> 24) != 0xA5 or ((words[0] >> 16) & 3) != 1:
        return None
    w0, w1, w2 = words[0], words[1], words[2]
    mask = w0 & 0xFFFF; k = bin(mask).count("1")
    chans = [c for c in range(16) if mask >> c & 1]
    payload = n_words - 3
    g = {"ant": (w0 >> 20) & 15, "mask": mask, "chans": chans, "k": k, "frame0": w1, "gseq": w2 >> 24,
         "epoch": (w2 >> 16) & 255, "flags": (w2 >> 8) & 255, "frames": payload // k if k else 0,
         "rem": payload % k if k else payload}
    first = words[3:3 + k]                                       # the first frame, if captured
    g["first"] = [(chans[i], s16(w >> 16), s16(w & 0xFFFF)) for i, w in enumerate(first)]
    return g


FLAG_TXT = {1: "cap", 2: "ORDER-ERR", 4: "drop", 8: "DISCARD"}


def describe(pkt, ts, t0):
    """one-line + detail description of one decoded packet"""
    f = pkt["frame"]; h = pkt["chdr"]
    head = "%9.6f  %s:%d -> %s:%d  udp %4d B" % (ts - t0, f["src"], f["sport"], f["dst"], f["dport"], f["udp_len"])
    if f["sport"] == FW_PORT or f["dport"] == FW_PORT:
        return head + "  X310 firmware (ZPU) control"
    if h is None:
        return head + "  (not CHDR / too short)"
    out = head + "  CHDR %-7s seq %4d len %4d SID %s%s%s" % (TYPES[h["type"]], h["seq"], h["len"], sid_str(h["sid"]),
                                                              " t=%d" % h["time"] if h["time"] is not None else "",
                                                              " EOB" if h["eob"] and h["type"] == 0 else (" ERROR" if h["eob"] else ""))
    g = pkt.get("gate")
    if g:
        fl = ",".join(t for b, t in FLAG_TXT.items() if g["flags"] & b) or "-"
        out += "\n            v5 gate: ant %d  mask %04x = ch %s  frames %d%s  first gate frame %d  gate seq %d  epoch %d  flags %s" % (
            g["ant"], g["mask"], ",".join(map(str, g["chans"])), g["frames"], " + %d words (SHORT)" % g["rem"] if g["rem"] else "",
            g["frame0"], g["gseq"], g["epoch"], fl)
        if g["first"]:
            out += "\n            first frame I/Q: " + "  ".join("ch%d %+d%+dj" % c for c in g["first"][:8]) + (" ..." if len(g["first"]) > 8 else "")
    elif h["type"] == 0 and h["words"]:
        out += "\n            data words: " + " ".join("%08x" % w for w in h["words"][:6])
    return out


class Stats:
    """per-second summary per stream (SID): packets, bytes, lost packets (CHDR seq gaps), gate contents"""
    def __init__(self, dev):
        self.dev = dev; self.reset(); self.last_seq = {}; self.last_gate = {}; self.tot = defaultdict(int)

    def reset(self):
        self.s = defaultdict(lambda: {"pkts": 0, "bytes": 0, "lost": 0, "masks": 0, "frames": 0, "recs": 0, "fgap": 0,
                                       "epochs": set(), "flags": 0, "types": defaultdict(int), "dir": ""})
        self.other = 0

    def add(self, pkt):
        f = pkt["frame"]; h = pkt["chdr"]
        if h is None or f["sport"] == FW_PORT or f["dport"] == FW_PORT:
            self.other += 1; self.tot["other"] += 1; return
        key = (f["src"], f["sport"], h["sid"])
        st = self.s[key]; st["pkts"] += 1; st["bytes"] += f["udp_len"]; st["types"][h["type"]] += 1
        st["dir"] = "USRP->PC" if f["src"] == self.dev else ("PC->USRP" if f["dst"] == self.dev else "?")
        prev = self.last_seq.get(key)
        if prev is not None:
            gap = (h["seq"] - prev - 1) & 0xFFF
            if gap:
                st["lost"] += gap; self.tot["lost"] += gap
        self.last_seq[key] = h["seq"]; self.tot["pkts"] += 1
        g = pkt.get("gate")
        if g:
            st["masks"] |= g["mask"]; st["frames"] += g["frames"]; st["recs"] += g["frames"] * g["k"]
            st["epochs"].add(g["epoch"]); st["flags"] |= g["flags"]
            lg = self.last_gate.get(key)
            if lg and lg[0] == g["epoch"] and g["frame0"] != (lg[1] + lg[2]) & 0xFFFFFFFF:
                st["fgap"] += 1                                  # frames skipped by the gate (channels closed) -- normal
            self.last_gate[key] = (g["epoch"], g["frame0"], g["frames"])

    def report(self, dt, wall):
        lines = ["--- %s  (%.2f s) ---" % (time.strftime("%H:%M:%S", time.localtime(wall)), dt)]
        for (src, sport, sid), st in sorted(self.s.items(), key=lambda kv: -kv[1]["bytes"]):
            types = " ".join("%s %d" % (TYPES[t], n) for t, n in sorted(st["types"].items()))
            line = "  %-8s SID %-13s %8.0f pkt/s %8.2f Mb/s  %s" % (st["dir"], sid_str(sid), st["pkts"] / dt, st["bytes"] * 8 / dt / 1e6, types)
            if st["lost"]:
                line += "  LOST %d (CHDR seq gaps)" % st["lost"]
            if st["frames"]:
                chans = [c for c in range(16) if st["masks"] >> c & 1]
                line += "\n           gate: channels open %s | %.0f frames/s, %.0f records/s | epoch %s%s%s" % (
                    ",".join(map(str, chans)) or "-", st["frames"] / dt, st["recs"] / dt, ",".join(map(str, sorted(st["epochs"]))),
                    " | %d frame jumps (closed periods)" % st["fgap"] if st["fgap"] else "",
                    " | FLAGS %s" % ",".join(t for b, t in FLAG_TXT.items() if st["flags"] & b) if st["flags"] else "")
            lines.append(line)
        if self.other:
            lines.append("  other UDP (firmware / not CHDR): %d packets" % self.other)
        if not self.s and not self.other:
            lines.append("  (no UDP traffic to/from the USRP in this period)")
        return "\n".join(lines)


def decode(buf):
    f = parse_frame(buf)
    if f is None:
        return None
    h = None
    if f["sport"] != FW_PORT and f["dport"] != FW_PORT:
        h = parse_chdr(f["payload"], f["udp_len"])
    pkt = {"frame": f, "chdr": h}
    if h and h["type"] == 0:
        pkt["gate"] = parse_gate(h["words"], h["n_words"])
    return pkt


def wanted(pkt, dev):
    f = pkt["frame"]
    return dev in ("", f["src"], f["dst"])


# ------------------------------------------------------------------------------------------------ sources
def pcap_packets(path):
    with open(path, "rb") as fh:
        gh = fh.read(24)
        if len(gh) < 24:
            raise SystemExit("not a pcap file: %s" % path)
        magic = struct.unpack("<I", gh[:4])[0]
        if magic in (0xA1B2C3D4, 0xA1B23C4D):
            e = "<"
        elif magic in (0xD4C3B2A1, 0x4D3CB2A1):
            e = ">"
        else:
            raise SystemExit("not a classic pcap file (pcapng? record with tcpdump -w, not dumpcap)")
        nano = magic in (0xA1B23C4D, 0x4D3CB2A1)
        if struct.unpack(e + "I", gh[20:24])[0] != 1:
            raise SystemExit("link type is not Ethernet")
        while True:
            rh = fh.read(16)
            if len(rh) < 16:
                return
            sec, frac, incl, _orig = struct.unpack(e + "IIII", rh)
            yield sec + frac * (1e-9 if nano else 1e-6), fh.read(incl)


def live_packets(ifname, secs, stats_out):
    try:
        s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
    except PermissionError:
        raise SystemExit("live capture needs root: sudo /usr/bin/python3 %s --if %s ...  (or record with tcpdump, see --help)"
                         % (sys.argv[0], ifname))
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 64 << 20)
    s.bind((ifname, 0)); s.settimeout(0.2)
    t_end = time.time() + secs if secs > 0 else None
    try:
        while t_end is None or time.time() < t_end:
            try:
                buf = s.recv(65535)
            except socket.timeout:
                yield time.time(), None; continue
            yield time.time(), buf
    finally:
        try:                                                     # PACKET_STATISTICS: seen / dropped for THIS socket
            st = s.getsockopt(263, 6, 8); stats_out["kernel"] = struct.unpack("II", st)
        except OSError:
            pass
        s.close()


# ------------------------------------------------------------------------------------------------ run
def run(source, a):
    stats = Stats(a.dev); shown = 0; t0 = None; t_rep = None; first_wall = time.time()
    for ts, buf in source:
        if t0 is None and buf is not None:
            t0 = ts; t_rep = ts
        if buf is not None:
            pkt = decode(buf)
            if pkt and wanted(pkt, a.dev):
                if shown < a.show:
                    print(describe(pkt, ts, t0)); shown += 1
                    if shown == a.show:
                        print("... (--show %d reached; per-second summaries follow)\n" % a.show)
                stats.add(pkt)
        if t_rep is not None and ts - t_rep >= a.every:
            print(stats.report(ts - t_rep, ts if a.pcap else time.time())); stats.reset(); t_rep = ts
    if t_rep is not None and (stats.s or stats.other):
        print(stats.report(max(1e-3, (ts if t0 else first_wall) - t_rep), time.time()))
    print("\ntotal: %d CHDR packets, %d lost (CHDR sequence gaps, per stream), %d other UDP" %
          (stats.tot["pkts"], stats.tot["lost"], stats.tot["other"]))
    return stats


def selftest():
    """synthetic capture: 2 gate streams (one with a lost packet), a flow-control packet, a firmware packet."""
    def eth_ip_udp(src, dst, sport, dport, payload):
        ip = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + 8 + len(payload), 0, 0, 64, 17, 0, socket.inet_aton(src), socket.inet_aton(dst))
        return b"\x00" * 12 + b"\x08\x00" + ip + struct.pack("!HHHH", sport, dport, 8 + len(payload), 0) + payload

    def chdr(typ, seq, sid, words):
        body = struct.pack("!%dI" % len(words), *words)
        return struct.pack("!II", (typ << 30) | (seq << 16) | (8 + len(body)), sid) + body

    def gate(ant, mask, frame0, gseq, epoch, nframes, flags=0):
        k = bin(mask).count("1"); w = [(0xA5 << 24) | (ant << 20) | (1 << 16) | mask, frame0, (gseq << 24) | (epoch << 16) | (flags << 8)]
        for f in range(nframes):
            for i in range(k):
                w.append(((100 * i + f) & 0xFFFF) << 16 | ((-50 * i) & 0xFFFF))
        return w
    dev, pc = "192.168.40.2", "192.168.40.1"
    frames = []
    for n in range(10):                                          # stream A: ant 0, ch 0 + 5 (k=2 -> 22 frames per packet)
        if n == 4:
            continue                                             # lost packet (seq 4 missing)
        frames.append(eth_ip_udp(dev, pc, 49153, 40000, chdr(0, n, 0x000E0280, gate(0, 0x0021, 1000 + 22 * n, n, 7, 22))))
    for n in range(5):                                           # stream B: ant 2, all 16 open, 21 frames per packet
        frames.append(eth_ip_udp(dev, pc, 49153, 40002, chdr(0, n, 0x000F0290, gate(2, 0xFFFF, 500 + 21 * n, n, 9, 21))))
    frames.append(eth_ip_udp(pc, dev, 40000, 49153, chdr(1, 3, 0x0280000E, [0, 12345])))       # flow control ack
    frames.append(eth_ip_udp(pc, dev, 50000, FW_PORT, b"\x00" * 16))                            # firmware
    fd, path = tempfile.mkstemp(suffix=".pcap"); os.close(fd)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
        for i, fr in enumerate(frames):
            fh.write(struct.pack("<IIII", 1000, i * 100, len(fr), len(fr))); fh.write(fr)
    pk = [decode(b) for _, b in pcap_packets(path)]
    g0 = pk[0]["gate"]; gB = [p for p in pk if p.get("gate") and p["gate"]["ant"] == 2][0]["gate"]
    a = argparse.Namespace(dev=dev, show=0, every=10.0, pcap=path)
    import io, contextlib
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        st = run(pcap_packets(path), a)
    os.unlink(path)
    checks = [
        (g0 and g0["ant"] == 0 and g0["chans"] == [0, 5] and g0["frames"] == 22 and g0["epoch"] == 7 and g0["first"][1] == (5, 100, -50),
         "gate header + first-frame samples decoded (ant 0, ch 0,5, 22 frames, I/Q signed)"),
        (gB["k"] == 16 and gB["frames"] == 21 and gB["rem"] == 0, "all-open packet: 16 channels x 21 frames"),
        (pk[-2]["chdr"]["type"] == 1 and pk[-2].get("gate") is None, "flow-control packet recognised (type 1), not taken as data"),
        (pk[-1]["chdr"] is None, "firmware (UDP 49152) packet not decoded as CHDR"),
        (st.tot["lost"] == 1 and st.tot["pkts"] == 15 and st.tot["other"] == 1, "1 lost packet found from the CHDR sequence gap"),
        (sid_str(0x000E0280) == "0.14>2.128", "SID printed as addr.ep>addr.ep"),
    ]
    ok = True
    for good, what in checks:
        print("  %s  %s" % ("PASS" if good else "FAIL", what)); ok &= bool(good)
    print("eth_peek selftest:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--if", dest="ifn", default="enp3s0", help="interface for live capture (10G USRP port: enp3s0)")
    ap.add_argument("--pcap", default="", help="decode a tcpdump capture instead of capturing live")
    ap.add_argument("--dev", default="192.168.40.2", help="USRP address to keep ('' = all UDP)")
    ap.add_argument("--show", type=int, default=20, help="decode the first N packets in full")
    ap.add_argument("--every", type=float, default=1.0, help="seconds per summary")
    ap.add_argument("--secs", type=float, default=10.0, help="live: stop after this many seconds (0 = until Ctrl-C)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        raise SystemExit(0 if selftest() else 1)
    try:
        if a.pcap:
            run(pcap_packets(a.pcap), a)
        else:
            ks = {}
            try:
                run(live_packets(a.ifn, a.secs, ks), a)
            finally:
                if "kernel" in ks:
                    seen, dropped = ks["kernel"]
                    print("capture socket: %d packets given to this tool, %d dropped by the kernel FOR THIS TOOL ONLY "
                          "(Python too slow; UHD's own socket is not affected)%s" % (seen, dropped,
                          " -> use the tcpdump route for full counts" if dropped else ""))
    except KeyboardInterrupt:
        pass
