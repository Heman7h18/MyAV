#!/usr/bin/env python3
"""
auto_decode.py -- self-driving. No channel guess, no timing guess.

PHASE A  watch all 16 channels and WAIT until you press PTT.
         When one channel jumps clear of the noise, lock onto it.
PHASE B  run the decoder on THAT channel and count what actually happens:
           +DMR syncs        did DSD find DMR frame sync?
           VOICE bursts      were they voice (not data) bursts?
           vocoder calls     was processMbeFrame reached?   <-- audio needs >0
           audio copies      did synthesised audio reach GNU Radio?

Why those counters: dsd/src/dmr_voice.c:258-269 gates the vocoder on
  (a) mutecurrentslot == 0   -- VOICE sync, not DATA sync
  (b) state->firstframe != 1 -- the FIRST frame after every sync is discarded
so brief, repeatedly-lost sync produces sync lines but ZERO audio.

Just run it and key the walkie whenever you like.
"""
import subprocess, sys, time
import numpy as np
try:
    import zmq
except ImportError:
    print("run in sdr_env: conda activate sdr_env"); sys.exit(1)

M, LO = 16, 446105006.0
EP = "tcp://127.0.0.1:5555"
TRIG_DB = 12.0          # channel must exceed the median by this to count as PTT


def levels(sock, dur=0.6):
    buf = []
    t0 = time.time()
    try:
        while time.time() - t0 < dur:
            buf.append(sock.recv())
    except zmq.Again:
        return None
    if not buf:
        return None
    x = np.frombuffer(b"".join(buf), dtype='<c8')
    n = (len(x) // M) * M
    if n == 0:
        return None
    ch = x[:n].reshape(-1, M).T
    return np.array([np.sqrt(np.mean(np.abs(ch[k])**2)) for k in range(M)])


def db(v):
    return 20*np.log10(np.maximum(v, 1e-12))


c = zmq.Context(); s = c.socket(zmq.SUB)
s.connect(EP); s.setsockopt(zmq.SUBSCRIBE, b""); s.setsockopt(zmq.RCVTIMEO, 3000)

print("=" * 68)
print(" PHASE A -- waiting for you to press PTT.  Key the walkie any time.")
print("            (Ctrl+C to abort)")
print("=" * 68)

hot = None
while hot is None:
    L = levels(s)
    if L is None:
        print("  no data on :5555 -- is rx_channelize running?  is the link up?")
        time.sleep(2); continue
    d = db(L); med = np.median(d); k = int(np.argmax(d))
    spread = d[k] - med
    bar = "".join("#" if (d[j]-med) > TRIG_DB else ("+" if (d[j]-med) > 6 else ".")
                  for j in range(M))
    print(f"  [{bar}]  loudest ch{k:2d} {d[k]:6.1f} dBFS  {spread:5.1f} dB over noise", flush=True)
    if spread >= TRIG_DB:
        hot = k
s.close(); c.term()

centre = LO + (hot if hot < 8 else hot-M)*12500.0
print("\n" + "=" * 68)
print(f" PTT DETECTED on channelizer ch {hot}  ({centre/1e6:.6f} MHz)")
print(" PHASE B -- decoding both polarities, 14 s each. KEEP TALKING.")
print("=" * 68)

results = {}
for g in (3.93, -3.93):
    print(f"\n--- gain {g:+.2f} ---", flush=True)
    p = subprocess.run([sys.executable, "-u", "dmr_decode_pub.py",
                        "--ch", str(hot), "--gain", str(g)],
                       capture_output=True, text=True, timeout=40,
                       cwd="/home/avgarde/MyAV") if False else None
    # run with a timeout, capturing output
    try:
        p = subprocess.run(["timeout", "14", sys.executable, "-u",
                            "dmr_decode_pub.py", "--ch", str(hot), "--gain", str(g)],
                           capture_output=True, text=True, cwd="/home/avgarde/MyAV")
        out = (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        out = f"ERROR {e}"
    r = dict(sync=out.count("+DMR"),
             voice=len([l for l in out.split("\n") if "VOICE" in l and "means speech" not in l]),
             mbe=out.count("processMbeFrame called"),
             copy=out.count("[INSTR] copy"))
    results[g] = r
    print(f"    +DMR syncs    : {r['sync']}")
    print(f"    VOICE bursts  : {r['voice']}")
    print(f"    vocoder calls : {r['mbe']}   <-- audio needs > 0")
    print(f"    audio copies  : {r['copy']}")
    if "Address already in use" in out:
        print("    !! port 5556 busy -- another decoder is running; kill it first")

print("\n" + "=" * 68)
a, b = results[3.93], results[-3.93]
if a['mbe'] == 0 and b['mbe'] == 0:
    if a['sync'] == 0 and b['sync'] == 0:
        print(" NO SYNC IN EITHER POLARITY.")
        print(" -> DSD never found DMR frame sync, so this is upstream of polarity:")
        print("    symbol timing / signal quality, or you stopped talking.")
    else:
        print(f" SYNC HAPPENS ({a['sync']} / {b['sync']}) BUT VOCODER NEVER RUNS.")
        print(" -> sync is not being HELD. dmr_voice.c:262 discards the first")
        print("    frame after each acquisition, so brief syncs yield no audio.")
elif a['mbe'] >= b['mbe']:
    print(f" WINNER: gain +3.93  (normal polarity)  {a['mbe']} vocoder calls")
    print(f" -> python3 -u dmr_decode_pub.py --ch {hot} --gain 3.93")
else:
    print(f" WINNER: gain -3.93  (INVERTED polarity)  {b['mbe']} vocoder calls")
    print(f" -> python3 -u dmr_decode_pub.py --ch {hot} --gain -3.93")
print("=" * 68)
