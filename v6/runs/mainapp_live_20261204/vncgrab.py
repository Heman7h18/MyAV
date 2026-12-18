#!/usr/bin/env python3
"""Grab one frame from a Qt 'vnc' platform server (RFB 3.8, no auth, raw encoding) -> PNG.
   vncgrab.py PORT OUT.png"""
import socket, struct, sys, time
from PIL import Image

port, out = int(sys.argv[1]), sys.argv[2]
s = None
for _ in range(60):
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=10); break
    except OSError:
        time.sleep(0.25)
if s is None: sys.exit("no vnc server")

def rx(n):
    b = b""
    while len(b) < n:
        c = s.recv(n - len(b))
        if not c: raise EOFError
        b += c
    return b

ver = rx(12)
if ver.startswith(b"RFB 003.003"):
    s.sendall(ver)
    if struct.unpack(">I", rx(4))[0] != 1: sys.exit("needs auth")
else:
    s.sendall(b"RFB 003.008\n")
    n = rx(1)[0]; types = rx(n)
    if 1 not in types: sys.exit("needs auth: %r %r" % (ver, types))
    s.sendall(b"\x01")
    if struct.unpack(">I", rx(4))[0] != 0: sys.exit("security failed")
s.sendall(b"\x01")                                   # shared
w, h = struct.unpack(">HH", rx(4)); rx(16); name = rx(struct.unpack(">I", rx(4))[0])
# pixel format 32bpp, little endian, true colour, r<<16 g<<8 b
s.sendall(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
s.sendall(struct.pack(">BxH i", 2, 1, 0))              # encodings: raw
s.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, w, h))    # full update request
img = Image.new("RGB", (w, h))
got = 0
while got < w * h:
    t = rx(1)[0]
    if t != 0:
        if t == 2: continue                              # bell
        if t == 3: rx(3); rx(struct.unpack(">I", rx(4))[0]); continue
        sys.exit("msg %d" % t)
    rx(1); nr = struct.unpack(">H", rx(2))[0]
    for _ in range(nr):
        x, y, rw, rh, enc = struct.unpack(">HHHHi", rx(12))
        data = rx(rw * rh * 4)
        tile = Image.frombuffer("RGBX", (rw, rh), data, "raw", "BGRX", 0, 1).convert("RGB")
        img.paste(tile, (x, y)); got += rw * rh
    if got < w * h:
        s.sendall(struct.pack(">BBHHHH", 3, 1, 0, 0, w, h))
img.save(out)
print(out, w, h)
