#!/usr/bin/env python3
"""What the AGC would send towards the FPGA for the bands the lanes are looking at NOW (2026-12-22, read-only).

The live core feed (127.0.0.1:5310) is only READ: the plan bands of every lane and the bands looked at during --secs seconds.
A PRIVATE agc_service is started on a free port with this script playing the core: for each band it gets the first-visit
(lookup) decision -- the same one the live core would get for that band's first look with AGC=1 -- and the three 6-byte packets
are printed byte-exact (LNA, DCA, GAIN; byte 0 = type << 6 | seq, bytes 1-4 = LO / 2 little-endian, byte 5 = LNA bits / DCA code /
2945 gain x 2). The live core is never connected to this AGC: no gain changes, nothing written anywhere.
  python3 tools/agc_words_now.py [--secs 10] [--comp-is-lane 2]"""
import argparse, json, os, socket, struct, subprocess, sys, tempfile, time

APP = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
AGC = os.path.join(APP, "AGC", "build", "agc_service")
ap = argparse.ArgumentParser()
ap.add_argument("--secs", type=float, default=10)
ap.add_argument("--comp-is-lane", default="2")
a = ap.parse_args()

# ---- 1. the live bands (read only)
bands = {}                               # (lane, cf) -> (name, where)
s = socket.create_connection(("127.0.0.1", 5310), timeout=3)
f = s.makefile()
t0 = time.time()
while time.time() - t0 < a.secs:
    o = json.loads(f.readline())
    if o.get("type") == "plan":
        for b in o["bands"]:
            bands.setdefault((o["lane"], int(b["cf"])), (b["name"], "plan"))
    elif o.get("type") == "look":
        k = (o["lane"], int(o["cf"]))
        bands[k] = (o.get("band", ""), "LOOKED AT NOW (gain %.1f dB)" % o.get("gain", float("nan")))
s.close()


# ---- 2. a private agc_service, this script as its core (the AGC wire format of the core, AGC/README.md)
def frame(ftype, scope, lane, tag, payload=b""):
    return b"AGCW" + struct.pack("<BBBBII", 1, ftype, scope, lane, tag, len(payload)) + payload


def read_frame(c):
    h = b""
    while len(h) < 16:
        d = c.recv(16 - len(h))
        if not d: return None
        h += d
    _, ftype, scope, lane, tag, n = struct.unpack_from("<BBBBII", h, 4)
    p = b""
    while len(p) < n:
        d = c.recv(n - len(p))
        if not d: return None
        p += d
    return dict(type=ftype, scope=scope, lane=lane, tag=tag, payload=p)


def lookup_input(lane, tag, lo_hz):      # a MON look input without IQ = first visit -> lookup decision
    w = [0xA7 << 24 | lane << 16, int(lo_hz // 2), 0xFEFFFFFF, tag, 0xFFFFFFFF]
    pkt = struct.pack(">5I", *w)
    return frame(2, 0, lane, tag, struct.pack("<BBHff", 0, 1, 0, 0.0, 0.0) + struct.pack("<H", len(pkt)) + pkt)


ls = socket.socket(); ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); ls.bind(("127.0.0.1", 0)); ls.listen(1); ls.settimeout(10)
log = tempfile.NamedTemporaryFile(prefix="agc_words_", suffix=".log", delete=False).name
pr = subprocess.Popen([AGC, "--core", "127.0.0.1:%d" % ls.getsockname()[1], "--comp-is-lane", a.comp_is_lane],
                      cwd=os.path.join(APP, "AGC"), stdout=open(log, "w"), stderr=subprocess.STDOUT)
rows = []
try:
    c, _ = ls.accept(); c.settimeout(5)
    read_frame(c)                        # HELLO
    for tag, (lane, cf) in enumerate(sorted(bands), start=1):
        c.sendall(lookup_input(lane, tag, cf))
        while True:
            fr = read_frame(c)
            if fr is None or fr["type"] == 3: break
        if fr is None: break
        p = fr["payload"]
        j = json.loads(p[18:].decode() or "{}")
        rows.append((lane, cf, bands[(lane, cf)], p[:18], j))
finally:
    pr.terminate(); pr.wait(10); ls.close()

print("AGC words per band (lookup = first visit; what the core hands on for the FPGA; NOT sent anywhere now)")
print("packet = [type<<6|seq] [LO/2 little-endian, 4 bytes] [value]   LNA value = LNA bits, DCA value = code (0.5 dB), GAIN = 2945 dB x 2\n")
for lane, cf, (name, where), pk, j in rows:
    hx = [" ".join("%02X" % x for x in pk[6 * i:6 * i + 6]) for i in range(3)]
    print("lane %d  %10.4f MHz  %-22s %s" % (lane, cf / 1e6, name[:22], where))
    print("        LNA  %s   -> LNA bits %s (%d LNA on)" % (hx[0], format(pk[5], "04b"), bin(pk[5]).count("1")))
    print("        DCA  %s   -> DCA code %d = %.1f dB" % (hx[1], pk[11], pk[11] / 2))
    print("        GAIN %s   -> 2945 RX gain %.1f dB   (AGC: %s, P %s dBm)" % (hx[2], pk[17] / 2, j.get("action", "?"),
                                                                        j.get("p_dbm", j.get("lookup_p_dbm", "?"))))
print("\n%d bands; private AGC log: %s" % (len(rows), log))
