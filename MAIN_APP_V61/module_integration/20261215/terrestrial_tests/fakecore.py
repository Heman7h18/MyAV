#!/usr/bin/env python3
# Offline stand-in for the MAIN_APP core, for the terrestrial module (2026-12-15):
#   :5302 lane 1 module port (protocol 2: MODH -> MONS; 'R' credit -> MONB entry; 'H' + 12 bytes = hold (logged))
#         DMR band 446.118528 MHz, 200 kS/s: TX_S of the real DMR recording shifted to OFFSET Hz, then GAP_S of noise, repeated, real time
#   :5310 core feed: {"type":"status","df_active":false} 5 per s
#   :5811 DF gate: records every DFPK ModuleRequest (cf, src)
import socket, struct, threading, time, sys, json, numpy as np
VEC, NOISE, LOG = sys.argv[1], sys.argv[2], sys.argv[3]
CF, RATE, ENT = 446118528.0, 200000.0, 50000
log = open(LOG, "w")
def say(s): log.write("%.3f %s\n" % (time.time(), s)); log.flush()
tx = np.fromfile(VEC, dtype=np.complex64); nz = np.fromfile(NOISE, dtype=np.complex64)[:8 * 200000]
stream = np.concatenate([tx, nz]).astype(np.complex64)
def module_port():
    srv = socket.create_server(("127.0.0.1", 5302)); 
    while True:
        c, _ = srv.accept(); threading.Thread(target=client, args=(c,), daemon=True).start()
def client(c):
    hello = c.recv(32); say("module hello %r" % hello[:16])
    c.sendall(b"MONS" + struct.pack("<IId", 2, 1, RATE))
    credit = 0; pos = 0; t0 = time.time(); sent = 0; c.setblocking(False); buf = b""
    while True:
        try:
            d = c.recv(4096)
            if d == b"": say("module closed"); return
            buf += d
        except BlockingIOError: pass
        while buf:
            if buf[0:1] == b"R": credit += 1; buf = buf[1:]
            elif buf[0:1] == b"H":
                if len(buf) < 13: break
                cf, ms = struct.unpack("<dI", buf[1:13]); say("HOLD %.4f MHz %d ms" % (cf / 1e6, ms)); buf = buf[13:]
            elif buf[0:1] == b"U": say("RELEASE"); buf = buf[1:]
            else: buf = buf[1:]
        due = int((time.time() - t0) * RATE / ENT)                 # entries due by now (real time)
        while sent < due:
            chunk = np.take(stream, range(pos, pos + ENT), mode="wrap"); pos = (pos + ENT) % len(stream); sent += 1
            if credit > 0:
                credit -= 1; c.setblocking(True); c.sendall(b"MONB" + struct.pack("<dI", CF, ENT) + chunk.tobytes()); c.setblocking(False)
        time.sleep(0.005)
def feed():
    srv = socket.create_server(("127.0.0.1", 5310))
    while True:
        c, _ = srv.accept()
        def run(c):
            try:
                while True: c.sendall((json.dumps({"type": "status", "df_active": False}) + "\n").encode()); time.sleep(0.2)
            except OSError: pass
        threading.Thread(target=run, args=(c,), daemon=True).start()
def gate():
    srv = socket.create_server(("127.0.0.1", 5811))
    while True:
        c, a = srv.accept(); say("gate: module connected")
        def rd(c):
            b = b""
            while True:
                d = c.recv(65536)
                if not d: return
                b += d
                while len(b) >= 32:
                    plen = struct.unpack("<I", b[24:28])[0]
                    if len(b) < 32 + plen: break
                    cf = struct.unpack("<d", b[32:40])[0]; src = b[40]; say("DF REQUEST cf %.4f MHz src %d" % (cf / 1e6, src)); b = b[32 + plen:]
        threading.Thread(target=rd, args=(c,), daemon=True).start()
for f in (module_port, feed, gate): threading.Thread(target=f, daemon=True).start()
say("fake core up: TX %.1f s + gap 8 s, offset from the recording file name" % (len(tx) / RATE))
while True: time.sleep(1)
