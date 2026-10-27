#!/usr/bin/python3
"""chan_gain_sweep.py -- measure what each v5 chain actually passes, per channel, while the USRP gain is stepped.

Read-only on the data: subscribes to the host's per-chain ZMQ data streams (16-channel interleaved fc32, silent
channels = exact zeros) and sends only 'gain all <dB>' commands to the control port. For every 0.5 s window and
chain it records, per channel, the fraction of non-zero samples (= the gate let it through) and the mean power
(dBFS). With a keyed carrier on ch0 it then reports, per gain, which OTHER channels open while ch0 is open and how far
below ch0 they are (dBc), and the carrier's exact offset inside ch0 (FFT of the ch0 samples).
Run with system python3 (numpy + pyzmq):  /usr/bin/python3 v5/tools/chan_gain_sweep.py --gains 0,10,20,30 --secs 25
"""
import argparse, json, time
import numpy as np
import zmq

ap = argparse.ArgumentParser()
ap.add_argument("--gains", default="0,10,20,30")
ap.add_argument("--secs", type=float, default=25.0, help="seconds per gain step")
ap.add_argument("--settle", type=float, default=2.0)
ap.add_argument("--rate", type=float, default=200e3, help="DDC rate (channel rate = 2*rate/16)")
ap.add_argument("--ctl", default="tcp://127.0.0.1:5560")
ap.add_argument("--chains", default="rx0:5555,rx2:5556")
ap.add_argument("--out", default="gain_sweep.jsonl")
ap.add_argument("--restore-gain", type=float, default=None)
o = ap.parse_args()
ctx = zmq.Context()

def cmd(s):
    r = ctx.socket(zmq.REQ); r.setsockopt(zmq.RCVTIMEO, 5000); r.setsockopt(zmq.LINGER, 0)
    r.connect(o.ctl); r.send_string(s)
    try: return r.recv_string()
    finally: r.close()

chains = [(c.split(":")[0], int(c.split(":")[1])) for c in o.chains.split(",")]
subs = {}
for name, port in chains:
    s = ctx.socket(zmq.SUB); s.setsockopt(zmq.SUBSCRIBE, b""); s.setsockopt(zmq.RCVHWM, 2000)
    s.connect("tcp://127.0.0.1:%d" % port); subs[name] = s
poll = zmq.Poller()
for s in subs.values(): poll.register(s, zmq.POLLIN)
fch = 2.0 * o.rate / 16.0
out = open(o.out, "w")

def collect(dur):
    """windows of 0.5 s: per chain power/open-fraction per channel; also the ch0 samples of 'open' windows"""
    t_end = time.time() + dur; wins = []; ch0 = {n: [] for n in subs}
    acc = {n: [] for n in subs}; tw = time.time()
    while time.time() < t_end:
        for sock, _ in poll.poll(100):
            name = [n for n, s in subs.items() if s is sock][0]
            while True:
                try: m = sock.recv(zmq.NOBLOCK)
                except zmq.Again: break
                x = np.frombuffer(m, np.complex64)
                acc[name].append(x[: len(x) // 16 * 16].reshape(-1, 16))
        if time.time() - tw >= 0.5:
            for n in subs:
                if not acc[n]: continue
                a = np.concatenate(acc[n]); acc[n] = []
                nz = (a != 0).mean(axis=0); p = (np.abs(a) ** 2).mean(axis=0)
                pdb = [float(10 * np.log10(v)) if v > 0 else None for v in p]
                w = {"t": round(time.time(), 2), "chain": n, "open": [round(float(f), 2) for f in nz], "dbfs": pdb}
                wins.append(w)
                if nz[0] > 0.9: ch0[n].append(a[:, 0])
            tw = time.time()
    return wins, ch0

def tone_offset(segs):
    if not segs: return None
    x = np.concatenate(segs[-4:]); x = x[x != 0]
    if len(x) < 4096: return None
    n = 1 << int(np.floor(np.log2(len(x)))); X = np.fft.fftshift(np.fft.fft(x[-n:] * np.hanning(n)))
    f = np.fft.fftshift(np.fft.fftfreq(n, 1.0 / fch)); k = int(np.argmax(np.abs(X)))
    return float(f[k]), float(fch / n)

summary = []
for g in [float(v) for v in o.gains.split(",")]:
    rep = cmd("gain all %g" % g); print("gain all %g -> %s" % (g, rep), flush=True)
    collect(o.settle)
    wins, ch0 = collect(o.secs)
    for w in wins: w["gain"] = g; out.write(json.dumps(w) + "\n")
    for n in subs:
        ws = [w for w in wins if w["chain"] == n]
        on = [w for w in ws if w["open"][0] > 0.9 and w["dbfs"][0] is not None]
        off = [w for w in ws if w["open"][0] < 0.1]
        others = {}
        for w in on:
            for k in range(1, 16):
                if w["open"][k] > 0.5 and w["dbfs"][k] is not None:
                    others.setdefault(k, []).append(w["dbfs"][k] - w["dbfs"][0])
        off_open = sorted({k for w in off for k in range(16) if w["open"][k] > 0.5})
        c0 = float(np.median([w["dbfs"][0] for w in on])) if on else None
        to = tone_offset(ch0[n])
        s = {"gain": g, "chain": n, "windows": len(ws), "ch0_open_windows": len(on), "ch0_dbfs_median": c0,
             "other_open_with_ch0": {k: [len(v), round(float(np.max(v)), 1)] for k, v in sorted(others.items())},
             "open_while_ch0_closed": off_open,
             "tone_hz_in_ch0": None if to is None else round(to[0], 1), "fft_res_hz": None if to is None else round(to[1], 2)}
        summary.append(s); print(json.dumps(s), flush=True)
if o.restore_gain is not None:
    print("restore: gain all %g -> %s" % (o.restore_gain, cmd("gain all %g" % o.restore_gain)), flush=True)
out.write(json.dumps({"summary": summary}) + "\n"); out.close()
