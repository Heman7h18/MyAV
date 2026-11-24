#!/usr/bin/python3
# Controlled channel OPENINGS on a running rx_channelize_v6, by RX gain UP-steps through the host's control port
# (REP :5590, "gain <dB> <lane>", rx_channelize_v6.cpp:712-714). A +30 dB step lifts the noise in every channel far
# above the floor the detector learned at the low gain -> all 4 channels of the lane open at once (the worst onset);
# the detector then relearns its floor and the channels close; the step back down never opens a channel.
# Every command is logged with the PC time it was SENT and the reply. Also records the host's metadata PUB (:5591:
# E lines = deaths / restarts, T lines = starts) with PC time. Nothing else is changed; the host is never started
# or stopped by this tool. System python (pyzmq). usage:
#   onset_v6.py --lane 0 --cycles 20 --hi 30 --lo 0 --up 4 --down 4 --out <prefix>
# writes <prefix>.onsets.txt ("<unix time> <up|down> <lane> <dB> <reply>") and <prefix>.meta.txt
import argparse, threading, time
import zmq
a = argparse.ArgumentParser()
a.add_argument("--lane", type=int, required=True, help="-1 = every lane"); a.add_argument("--cycles", type=int, default=20)
a.add_argument("--hi", type=float, default=30); a.add_argument("--lo", type=float, default=0)
a.add_argument("--up", type=float, default=4.0); a.add_argument("--down", type=float, default=4.0)
a.add_argument("--settle", type=float, default=4.0); a.add_argument("--out", required=True)
a = a.parse_args()
ctx = zmq.Context(); stop = threading.Event()
def meta():
    s = ctx.socket(zmq.SUB); s.setsockopt(zmq.SUBSCRIBE, b""); s.setsockopt(zmq.RCVTIMEO, 200); s.connect("tcp://127.0.0.1:5591")
    with open(a.out + ".meta.txt", "w", buffering=1) as f:
        while not stop.is_set():
            try: m = s.recv()
            except zmq.Again: continue
            f.write(f"{time.time():.3f} {m.decode(errors='replace')}\n")
    s.close(0)
threading.Thread(target=meta, daemon=True).start()
L = f" {a.lane}" if a.lane >= 0 else ""
def req(cmd):
    s = ctx.socket(zmq.REQ); s.setsockopt(zmq.RCVTIMEO, 3000); s.setsockopt(zmq.LINGER, 0); s.connect("tcp://127.0.0.1:5590")
    t = time.time(); s.send_string(cmd)
    try: r = s.recv_string()
    except zmq.Again: r = "TIMEOUT"
    s.close(0); return t, r
with open(a.out + ".onsets.txt", "w", buffering=1) as f:
    t, r = req(f"gain {a.lo}{L}"); f.write(f"{t:.3f} start {a.lane} {a.lo} {r}\n")
    if not r.startswith("OK"): stop.set(); raise SystemExit(f"onset_v6: host refused '{r}'")
    time.sleep(a.settle)
    for i in range(a.cycles):
        t, r = req(f"gain {a.hi}{L}"); f.write(f"{t:.3f} up {a.lane} {a.hi} {r}\n"); print(f"onset {i + 1}/{a.cycles} {r}", flush=True)
        time.sleep(a.up)
        t, r = req(f"gain {a.lo}{L}"); f.write(f"{t:.3f} down {a.lane} {a.lo} {r}\n")
        time.sleep(a.down)
time.sleep(1.0); stop.set(); time.sleep(0.3)
