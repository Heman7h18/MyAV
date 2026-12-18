#!/usr/bin/env python3
# Offline stand-in for the MAIN_APP core's lane 1 at 50 MSps, for the terrestrial Search (CoreLaneDevice) test (2026-12-15).
#   PORT: module port, protocol 2 (MODH/MODT -> MONS lane 1 50e6; 'R' credit -> entry; 'H' cf,ms = hold = the lane LO; 'U' release)
#   Entries: ENT_S of 50 MSps around the held centre: complex noise over 50 MHz + the real DMR recording (10 Sep walkie) at RF_HZ when it
#   falls inside +-25 MHz of the centre (streamed upsampling 200 k -> 50 M, phase continuous). Paced to at most real time.
import socket, struct, sys, threading, time, numpy as np
from scipy.signal import resample_poly
PORT, SRC, LOG = int(sys.argv[1]), sys.argv[2], sys.argv[3]
RF_HZ = float(sys.argv[4]) if len(sys.argv) > 4 else 446.1078e6
RATE, UP, ENT_S = 50e6, 250, 0.1
log = open(LOG, "w")
def say(s): log.write("%.3f %s\n" % (time.time(), s)); log.flush()
bb = resample_poly(np.fromfile(SRC, dtype=np.complex64).astype(np.complex128), 8, 1)          # 25 k -> 200 kS/s, 21 s
bb = bb / np.sqrt(np.mean(np.abs(bb) ** 2))
NOISE = None                                  # pre-generated noise pool, sliced cyclically (generation per block was too slow)
class Gen:                                    # 200 k -> 50 M linear interpolation (images at k x 200 kHz, far below the noise) + mixer
    def __init__(self, cf):
        global NOISE
        if NOISE is None:
            r = np.random.default_rng(7); NOISE = ((r.standard_normal(40_000_000) + 1j * r.standard_normal(40_000_000)) * 0.02).astype(np.complex64)
        self.cf, self.pos, self.n, self.last = cf, 0, 0, 0j
        self.npos = int(cf) % len(NOISE)
        m = int(ENT_S * RATE); off = RF_HZ - cf
        self.base = np.exp(2j * np.pi * off * np.arange(m) / RATE).astype(np.complex64) if abs(off) < 24e6 else None
        self.step = np.exp(2j * np.pi * off * m / RATE)
        self.ph = 1 + 0j
    def block(self):
        nb = int(ENT_S * 200e3); m = nb * UP
        out = wrap_slice(NOISE, self.npos, m); self.npos = (self.npos + m) % len(NOISE)
        if self.base is not None:
            x = wrap_slice(BB, self.pos, nb); self.pos = (self.pos + nb) % len(BB)
            prev = np.concatenate([[self.last], x[:-1]]); self.last = x[-1]
            y = (prev[:, None] + (x - prev)[:, None] * W[None, :]).reshape(-1)    # k-th output of step j: prev + (x - prev) * k / 250
            out += np.complex64(0.05) * y * self.base * np.complex64(self.ph)
            self.ph *= self.step
        self.n += m
        return out

W = (np.arange(1, UP + 1) / UP).astype(np.float32)
BB = bb.astype(np.complex64)
def wrap_slice(a, i, n):
    if i + n <= len(a): return a[i:i + n].copy()
    return np.concatenate([a[i:], np.resize(a, n - (len(a) - i))])
def client(c):
    hello = c.recv(32); say("hello %r" % hello[:24])
    timed = hello[:4] == b"MODT"
    c.sendall(b"MONS" + struct.pack("<IId", 2, 1, RATE))
    credit, cf, gen, buf, t0, sent_s = 0, None, None, b"", time.time(), 0.0
    c.setblocking(False)
    while True:
        try:
            d = c.recv(4096)
            if d == b"": say("closed"); return
            buf += d
        except BlockingIOError: pass
        except OSError: return
        while buf:
            if buf[:1] == b"R": credit += 1; buf = buf[1:]
            elif buf[:1] == b"H":
                if len(buf) < 13: break
                f, ms = struct.unpack("<dI", buf[1:13]); buf = buf[13:]
                if cf is None or abs(f - cf) > 1: cf = f; gen = Gen(f); say("HOLD %.4f MHz (DMR %s)" % (f / 1e6, "in view at %+.4f MHz" % ((RF_HZ - f) / 1e6) if abs(RF_HZ - f) < 24e6 else "outside"))
            elif buf[:1] == b"U": say("RELEASE"); cf = None; gen = None; buf = buf[1:]
            else: buf = buf[1:]
        if gen is None or credit == 0 or sent_s > time.time() - t0:
            time.sleep(0.002); continue
        x = gen.block(); credit -= 1; sent_s += ENT_S
        hdr = (b"MONT" + struct.pack("<dIqI", cf, len(x), 0, 0)) if timed else (b"MONB" + struct.pack("<dI", cf, len(x)))
        c.setblocking(True); c.sendall(hdr + x.tobytes()); c.setblocking(False)
        if sent_s > time.time() - t0 + 1: t0 = time.time() - sent_s            # never run ahead of real time by more than 1 s
srv = socket.create_server(("127.0.0.1", PORT))
say("fake 50 MSps lane on :%d, DMR at %.4f MHz" % (PORT, RF_HZ / 1e6))
g = Gen(434e6); t = time.time(); [g.block() for _ in range(5)]; say("generator speed: 0.5 s of IQ in %.2f s" % (time.time() - t))
while True:
    c, _ = srv.accept(); threading.Thread(target=client, args=(c,), daemon=True).start()
