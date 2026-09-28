#!/usr/bin/env python3
"""
diag_eye.py -- capture the live signal ONCE, then analyse it properly.

Waits for you to press PTT, grabs a few seconds of the hot channel straight off
ZMQ, saves it, and measures the FM discriminator in HERTZ -- where DMR's symbol
levels have known values:

    outer symbols  +-1944 Hz
    inner symbols  +- 648 Hz

Any constant offset in those numbers is a CARRIER FREQUENCY ERROR, and it shows
up as a DC offset in the symbol eye.  DSD requires zero DC offset; a large one
lets sync match occasionally but never hold, which yields sync messages and
zero audio (dmr_voice.c:262 discards the first frame after each acquisition).

Saves capture_ch<N>.c8 so the same signal can be re-analysed offline without
needing you to transmit again.
"""
import sys, time
import numpy as np
try:
    import zmq
except ImportError:
    print("run in sdr_env"); sys.exit(1)

M, LO, CH_RATE = 16, 446105006.0, 25000.0
EP = "tcp://127.0.0.1:5555"
TRIG_DB, CAP_SECS = 12.0, 4.0


def grab(sock, dur):
    buf, t0 = [], time.time()
    try:
        while time.time() - t0 < dur:
            buf.append(sock.recv())
    except zmq.Again:
        return None
    return np.frombuffer(b"".join(buf), dtype='<c8') if buf else None


c = zmq.Context(); s = c.socket(zmq.SUB)
s.connect(EP); s.setsockopt(zmq.SUBSCRIBE, b""); s.setsockopt(zmq.RCVTIMEO, 3000)

print("="*70)
print(" waiting for PTT -- key the walkie and TALK, any time")
print("="*70)
hot = None
while hot is None:
    x = grab(s, 0.6)
    if x is None or len(x) < M*64:
        print("  no data on :5555 (rx_channelize running? link up?)"); time.sleep(2); continue
    n = (len(x)//M)*M; ch = x[:n].reshape(-1, M).T
    r = np.array([np.sqrt(np.mean(np.abs(ch[k])**2)) for k in range(M)])
    d = 20*np.log10(np.maximum(r, 1e-12)); med = np.median(d); k = int(np.argmax(d))
    bar = "".join("#" if d[j]-med > TRIG_DB else ("+" if d[j]-med > 6 else ".") for j in range(M))
    print(f"  [{bar}] loudest ch{k:2d} {d[k]:6.1f} dBFS  {d[k]-med:5.1f} dB over noise", flush=True)
    if d[k]-med >= TRIG_DB:
        hot = k

print(f"\nPTT on ch {hot}. capturing {CAP_SECS:.0f}s -- KEEP TALKING", flush=True)
x = grab(s, CAP_SECS)
s.close(); c.term()
n = (len(x)//M)*M
sig = x[:n].reshape(-1, M).T[hot]
fn = f"capture_ch{hot}.c8"; sig.astype('<c8').tofile(fn)
centre = LO + (hot if hot < 8 else hot-M)*12500.0
print(f"saved {fn}  {len(sig):,} samples @ {CH_RATE/1e3:.0f} kS/s  ch centre {centre/1e6:.6f} MHz")

# ---- analysis: instantaneous frequency in Hz -------------------------------
a = np.abs(sig)
gate = a > (0.35*np.percentile(a, 95))          # only look where there is carrier
inst = np.angle(sig[1:]*np.conj(sig[:-1])) * (CH_RATE/(2*np.pi))
inst = inst[gate[1:]]
print(f"\ncarrier present in {100*len(inst)/max(len(sig),1):.0f}% of the capture")
if len(inst) < 2000:
    print("  too little carrier -- were you holding PTT?"); sys.exit(1)

print(f"\nFM discriminator, in Hz  (DMR symbols should be +-1944 and +-648 Hz)")
for p in (1, 5, 25, 50, 75, 95, 99):
    print(f"   {p:3d}th percentile : {np.percentile(inst, p):+9.1f} Hz")
dc = np.median(inst)
print(f"\n   MEDIAN (= carrier frequency error) : {dc:+.1f} Hz")
print(f"   symbol eye DC offset               : {dc/1944:+.2f} of an outer symbol")
if abs(dc) > 300:
    print(f"   >>> LARGE OFFSET. DSD needs ~zero DC. This alone can prevent sync holding.")
    print(f"   >>> correction: shift the channel down by {dc:.0f} Hz")
else:
    print("   >>> offset is small; not the primary fault")

h, edges = np.histogram(inst, bins=80, range=(-4000, 4000))
mids = (edges[:-1]+edges[1:])/2
print("\nhistogram (peaks = the 4FSK levels):")
mx = h.max()
for i in range(0, 80, 2):
    v = max(h[i], h[i+1] if i+1 < 80 else 0)
    if v > mx*0.04:
        print(f"   {mids[i]:+7.0f} Hz | {'#'*int(50*v/mx)}")
