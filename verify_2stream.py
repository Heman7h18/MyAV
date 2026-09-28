#!/usr/bin/env python3
"""
verify_2stream.py -- live-RF validation of TWO simultaneous channelizer streams.

Subscribes to both instances' ZMQ endpoints, de-interleaves 16 channels from
each, and reports per-channel power side by side.

THE TEST: both antennas are tuned to the same LO and both see the same walkie,
so when you key it the SAME channel index must light up on BOTH instances.
That proves each chain independently maps RF to the right channel.

Read-only. Touches no hardware, no files. Run it while rx_channelize_multi_v3
is streaming.

  python3 verify_2stream.py                 # 8 s measure
  python3 verify_2stream.py --secs 15
  python3 verify_2stream.py --a tcp://127.0.0.1:5555 --b tcp://127.0.0.1:5556
"""
import sys, time
import numpy as np
try:
    import zmq
except ImportError:
    sys.exit("need pyzmq:  conda activate sdr_env  (or pip install pyzmq)")

A   = "tcp://127.0.0.1:5555"
B   = "tcp://127.0.0.1:5556"
SEC = 8.0
LO  = 446105006.0          # ACHIEVED LO, not the request
SP  = 12500.0              # channel spacing = fs/M

a = sys.argv
for i, t in enumerate(a):
    if t == "--a":    A = a[i+1]
    if t == "--b":    B = a[i+1]
    if t == "--secs": SEC = float(a[i+1])
    if t == "--lo":   LO = float(a[i+1])

def chan_freq(k):
    return LO + k*SP if k < 8 else LO - (16-k)*SP

def grab(ep, secs):
    ctx = zmq.Context()
    s = ctx.socket(zmq.SUB)
    s.setsockopt(zmq.SUBSCRIBE, b"")
    s.setsockopt(zmq.RCVTIMEO, 1500)
    s.connect(ep)
    buf, t0 = [], time.time()
    while time.time() - t0 < secs:
        try:
            buf.append(s.recv())
        except zmq.Again:
            pass
    s.close(); ctx.term()
    if not buf:
        return None
    raw = np.frombuffer(b"".join(buf), dtype="<f4")
    iq  = raw[0::2] + 1j*raw[1::2]
    n   = (len(iq)//16)*16
    if n == 0:
        return None
    return iq[:n].reshape(-1, 16).T          # [16][N]

def levels(ch):
    out = []
    for k in range(16):
        r = float(np.sqrt(np.mean(np.abs(ch[k])**2)))
        out.append(20*np.log10(r) if r > 0 else -200.0)
    return out

print("\n=== two-stream live-RF validation ===")
print("  A = %s     B = %s" % (A, B))
print("  measuring %.0f s -- HOLD PTT AND TALK NOW\n" % SEC)

ca = grab(A, SEC)
cb = grab(B, SEC)

if ca is None: print("  A: NO DATA on %s" % A)
if cb is None: print("  B: NO DATA on %s" % B)
if ca is None or cb is None:
    sys.exit("\n  -> is rx_channelize_multi_v3 running with --inst 0,1 ?")

la, lb = levels(ca), levels(cb)
ha, hb = int(np.argmax(la)), int(np.argmax(lb))

print("  ch   frequency        inst0 dBFS   inst1 dBFS   delta")
print("  " + "-"*56)
for k in range(16):
    mk = ""
    if k == ha and k == hb: mk = "  <== HOT ON BOTH"
    elif k == ha:           mk = "  <== hot on inst0 only"
    elif k == hb:           mk = "  <== hot on inst1 only"
    print("  %2d   %10.4f MHz   %8.2f     %8.2f    %+6.2f%s"
          % (k, chan_freq(k)/1e6, la[k], lb[k], lb[k]-la[k], mk))

# noise floor = median of the 14 non-hot channels
rest_a = sorted(la[k] for k in range(16) if k != ha)
rest_b = sorted(lb[k] for k in range(16) if k != hb)
fa, fb = rest_a[len(rest_a)//2], rest_b[len(rest_b)//2]

print("\n  samples: inst0 %d/ch   inst1 %d/ch" % (ca.shape[1], cb.shape[1]))
print("  hot channel   inst0 = ch%-2d (%.4f MHz)   inst1 = ch%-2d (%.4f MHz)"
      % (ha, chan_freq(ha)/1e6, hb, chan_freq(hb)/1e6))
print("  peak          inst0 %.2f dBFS          inst1 %.2f dBFS" % (la[ha], lb[hb]))
print("  noise floor   inst0 %.2f dBFS          inst1 %.2f dBFS" % (fa, fb))
print("  SNR           inst0 %.2f dB            inst1 %.2f dB" % (la[ha]-fa, lb[hb]-fb))

print("\n  === VERDICT ===")
ok = True
if la[ha]-fa < 10 or lb[hb]-fb < 10:
    print("  INCONCLUSIVE -- SNR under 10 dB on at least one chain.")
    print("                 Was the walkie keyed for the whole measurement?")
    ok = False
elif ha == hb:
    print("  PASS -- both chains put the signal in ch%d (%.4f MHz)." % (ha, chan_freq(ha)/1e6))
    print("          Two independent radio -> DDC -> channelizer paths agree.")
else:
    print("  FAIL -- inst0 says ch%d, inst1 says ch%d. The two chains disagree." % (ha, hb))
    ok = False
if ok and abs(la[ha]-lb[hb]) > 12:
    print("  NOTE -- %.1f dB level difference between chains. Expected if the two"
          % abs(la[ha]-lb[hb]))
    print("          antennas differ; suspicious if they are the same type and placement.")
print()
