#!/usr/bin/env python3
"""
check_chain.py -- walk the whole pipeline and say WHERE it breaks.

Run it while you HOLD PTT and TALK.  It taps the live chain at three points and
prints a verdict for each, so you can see for yourself which stage is at fault
instead of guessing.

  STAGE 1  ZMQ :5555   16 channels from the FPGA        -> is RF arriving?
                                                        -> WHICH channel is hot?
  STAGE 2  ZMQ :5556   decoded PCM from DSD             -> is DSD making audio?
  STAGE 3  sink monitor  what PulseAudio is playing     -> does it reach speakers?

Each stage is independent: whichever is the FIRST to fail is the real fault.
"""
import os, subprocess, sys, tempfile, time
import numpy as np

try:
    import zmq
except ImportError:
    print("run this in sdr_env:  conda activate sdr_env"); sys.exit(1)

M = 16
LO = 446105006.0
DUR = 4.0


def grab(endpoint, itemsize_bytes, dur):
    c = zmq.Context(); s = c.socket(zmq.SUB)
    s.connect(endpoint); s.setsockopt(zmq.SUBSCRIBE, b"")
    s.setsockopt(zmq.RCVTIMEO, 3000)
    buf = []; t0 = time.time()
    try:
        while time.time() - t0 < dur:
            buf.append(s.recv())
    except zmq.Again:
        pass
    s.close(); c.term()
    return b"".join(buf)


def db(x):
    return 20*np.log10(max(x, 1e-12))


print("=" * 66)
print(" HOLD PTT AND TALK NOW -- measuring for about %d seconds" % (DUR*3))
print("=" * 66)

verdicts = []

# ---------- STAGE 1 : RF from the FPGA -------------------------------------
raw = grab("tcp://127.0.0.1:5555", 8, DUR)
if len(raw) < 8*16:
    print("\nSTAGE 1  RF from FPGA .......... FAIL  no data on :5555")
    print("         -> rx_channelize is not running, or the Ethernet link is down")
    print("         -> check:  ethtool enp0s25 | grep Speed     (must be 1000Mb/s)")
    sys.exit(1)
x = np.frombuffer(raw, dtype='<c8')
n = (len(x)//M)*M
ch = x[:n].reshape(-1, M).T
rms = np.array([np.sqrt(np.mean(np.abs(ch[k])**2)) for k in range(M)])
hot = int(np.argmax(rms))
print(f"\nSTAGE 1  RF from FPGA .......... PASS  {len(x):,} items "
      f"({len(x)/DUR/1e3:.0f} k/s, expect ~400)")
print("         per-channel level (dBFS):")
for k in range(0, M, 4):
    row = "   ".join(f"ch{j:2d} {db(rms[j]):7.1f}" for j in range(k, min(k+4, M)))
    print("           " + row)
centre = LO + (hot if hot < 8 else hot-M)*12500.0
print(f"         LOUDEST = ch {hot}  ({centre/1e6:.6f} MHz)  {db(rms[hot]):.1f} dBFS")
spread = db(rms[hot]) - db(np.median(rms))
if spread < 3:
    print(f"         !! all channels within {spread:.1f} dB -> NO SIGNAL, only noise")
    print("         -> were you holding PTT?  is the antenna + 30 dB pad on B:RX2?")
    verdicts.append(("STAGE 1", "no signal", "hold PTT while running this"))
else:
    print(f"         signal is {spread:.1f} dB above the noise floor  -> RF OK")
    verdicts.append(("STAGE 1", "ok", f"use --ch {hot}"))

# ---------- STAGE 2 : decoded audio from DSD --------------------------------
raw2 = grab("tcp://127.0.0.1:5556", 4, DUR)
if len(raw2) < 400:
    print("\nSTAGE 2  decoded PCM .......... FAIL  no data on :5556")
    print("         -> dmr_decode_pub.py is not running")
    verdicts.append(("STAGE 2", "no data", "start dmr_decode_pub.py"))
else:
    a = np.frombuffer(raw2, dtype='<f4')
    r = np.sqrt(np.mean(a**2)); pk = np.abs(a).max()
    nz = np.count_nonzero(a)
    print(f"\nSTAGE 2  decoded PCM .......... {len(a):,} samples "
          f"({len(a)/DUR/1e3:.1f} k/s, expect ~48)")
    print(f"         RMS {r:.6f}   peak {pk:.6f}   non-zero {100*nz/len(a):.1f}%")
    if r < 1e-5:
        print("         !! ALL SILENCE -> DSD is NOT producing audio")
        print("         -> the decode is the fault, not the speakers")
        verdicts.append(("STAGE 2", "silent", "decode fault - DSD emits no PCM"))
    else:
        print("         -> DSD IS producing audio")
        verdicts.append(("STAGE 2", "ok", None))

# ---------- STAGE 3 : what PulseAudio is actually playing -------------------
try:
    sink = subprocess.run(["pactl", "get-default-sink"], capture_output=True,
                          text=True, timeout=5).stdout.strip()
    mon = sink + ".monitor"
    tf = tempfile.mktemp(suffix=".f32")
    subprocess.run(["parec", f"--device={mon}", "--rate=48000", "--channels=1",
                    "--format=float32le", tf], timeout=DUR+2)
except subprocess.TimeoutExpired:
    pass
except Exception as e:
    print(f"\nSTAGE 3  speaker output ....... could not test ({e})")
    tf = None

if tf and os.path.exists(tf) and os.path.getsize(tf) > 400:
    m = np.fromfile(tf, dtype='<f4')
    r3 = np.sqrt(np.mean(m**2))
    print(f"\nSTAGE 3  speaker output ....... {len(m):,} samples  RMS {r3:.6f}")
    if r3 < 1e-4:
        print("         !! NOTHING is reaching the speakers")
        print("         -> check:  pactl get-sink-mute @DEFAULT_SINK@   (must be 'no')")
        print("         -> check:  speaker-test -D pulse -c2 -t sine -f1000 -l1")
        verdicts.append(("STAGE 3", "silent", "audio output fault"))
    else:
        print("         -> AUDIO IS REACHING THE SPEAKERS")
        verdicts.append(("STAGE 3", "ok", None))
    os.remove(tf)
else:
    print("\nSTAGE 3  speaker output ....... could not capture the sink monitor")

# ---------- verdict ---------------------------------------------------------
print("\n" + "=" * 66)
bad = [v for v in verdicts if v[1] != "ok"]
if not bad:
    print(" ALL THREE STAGES PASS -- if you still hear nothing it is the")
    print(" physical volume / output jack, not the software.")
else:
    s, what, fix = bad[0]
    print(f" FIRST FAILURE: {s} ({what})")
    if fix: print(f" DO THIS: {fix}")
print("=" * 66)
