#!/usr/bin/env python3
"""TEST ONLY (MAIN_APP_V6, 2026-12-02): a stand-in for rx_channelize_v6 --mainapp, no USRP.

Same ports and formats as the real host (MyAV/v6/host/rx_channelize_v6.cpp):
  control REP <ctl>       status | stop | start | thr <dB> | gain <dB> [lane] | freq <Hz> [lane] | bw <S/s> [lane] |
                          mode df [<LO> <BW>] | mode mon | ant <list> | pwr <lane>      replies "OK..." / "ERR ..."
  status PUB <meta>       "S <lane> t=<s> running=1 ... seq_gaps=0 ... bw=<bw> ... mode=mon|df zdrop=0 lo_share=0|1 ant=.."
  IQ XPUB  <iq> + 4 lane + ch   raw fc32, ~2 ms per message, channelizer channel 0 only (what V6Radio reads)
Gating like the FPGA: each lane sends `on` seconds of a tone + noise, then `off` seconds of nothing at all.
A freq / bw / mode command waits --tune-ms (the real host: ~70-90 ms) before "OK", as the real one answers after its proof.
Every command is printed (stdout) so a test can check what MAIN_APP_V6 sent.
"""
import argparse
import threading
import time

import numpy as np
import zmq

ap = argparse.ArgumentParser()
ap.add_argument("--ctl", type=int, default=15590)
ap.add_argument("--meta", type=int, default=15591)
ap.add_argument("--iq", type=int, default=15600)
ap.add_argument("--on", type=float, default=0.3)
ap.add_argument("--off", type=float, default=0.4)
ap.add_argument("--burst", type=int, default=0, help="> 0: each on period sends ONE message of this many samples (a short gated burst)")
ap.add_argument("--tune-ms", type=float, default=80.0)
ap.add_argument("--secs", type=float, default=30.0)
a = ap.parse_args()

ctx = zmq.Context()
lock = threading.Lock()
state = {"mode": "mon", "thr": 9.0, "ant": "unknown", "bw": [1e6] * 4, "lo": [446e6] * 4, "running": [1] * 4, "lo_share": 0}
t0 = time.time()
stop = False
last_burst = {}


def control():
    s = ctx.socket(zmq.REP)
    s.bind("tcp://127.0.0.1:%d" % a.ctl)
    s.setsockopt(zmq.RCVTIMEO, 200)
    while not stop:
        try:
            m = s.recv().decode()
        except zmq.Again:
            continue
        w = m.split()
        r = "ERR commands"
        with lock:
            if not w:
                pass
            elif w[0] == "status":
                r = "OK " + " ".join("lane%d=run" % l for l in range(4))
            elif w[0] in ("start", "stop"):
                r = "OK started" if w[0] == "start" else "OK stopped"
            elif w[0] == "thr":
                state["thr"] = float(w[1]); r = "OK"
            elif w[0] == "gain":
                r = "OK"
            elif w[0] in ("freq", "bw"):
                if state["mode"] == "df" and len(w) > 2:
                    r = "ERR DF mode: one LO / bandwidth for every lane (mode mon first)"
                else:
                    lanes = [int(w[2])] if len(w) > 2 else range(4)
                    for l in lanes:
                        state["lo" if w[0] == "freq" else "bw"][l] = float(w[1])
                    r = "OK"
                    if w[0] == "freq" and len(w) > 2:      # --mainapp look info (2026-12-03): retune step times + the previous look
                        r += (" halt_ms=2.0 lo_ms=1.5 gain_ms=0.3 bw_ms=0.8 lock_ms=8.0 start_ms=60.0 total_ms=%.1f prev_s=0.3 "
                              "prev_fr=100,0,50,0 prev_db=-20.0,-,-45.5,-" % a.tune_ms)
            elif w[0] == "mode":
                state["mode"] = w[1]
                state["lo_share"] = 1 if w[1] == "df" else 0
                if w[1] == "df" and len(w) == 4:
                    state["lo"] = [float(w[2])] * 4; state["bw"] = [float(w[3])] * 4
                r = "OK mode " + w[1]
            elif w[0] == "pwr" and len(w) > 1:      # this look so far: ch0 + ch2 open (fixed test values)
                r = "OK s=0.300 fr=100,0,50,0 db=-20.0,-,-45.5,-"
            elif w[0] == "ant":
                state["ant"] = w[1] if len(w) > 1 else "none"; r = "OK ant=%s byte=00 frames=2 pair_ms=2.10" % state["ant"]
        print("CMD %.3f %s -> %s" % (time.time() - t0, m, r), flush=True)
        if w and w[0] in ("freq", "bw", "mode", "start"):
            time.sleep(a.tune_ms / 1e3)
        s.send(r.encode())


def meta():
    s = ctx.socket(zmq.PUB)
    s.bind("tcp://127.0.0.1:%d" % a.meta)
    while not stop:
        time.sleep(1.0)
        with lock:
            for l in range(4):
                s.send((("S %d t=%d running=%d pkts_s=0 words_s=0 gbps=0 mask=1 open=0,0,0,0 rejected=0 seq_gaps=0 uhd_ovf=0 uhd_late=0 "
                         "uhd_other=0 frag=0 host_drop=0 lo_mismatch=0 partial=0 fault=0 frame_count=0 rx_pkts=0 subs=1,0,0,0 rec_fail=0 "
                         "lo=%.0f bw=%.0f n=1 step=0 restarts=0 proof_fail=0 link=%d dt=1.000 mode=%s zdrop=0 lo_share=%d ant=%s")
                        % (l, int(time.time() - t0), state["running"][l], state["lo"][l], state["bw"][l], l % 2, state["mode"],
                           state["lo_share"], state["ant"])).encode())


def lane_iq(l):
    s = ctx.socket(zmq.XPUB)
    s.bind("tcp://127.0.0.1:%d" % (a.iq + 4 * l))
    s.setsockopt(zmq.SNDHWM, 64)
    rng = np.random.default_rng(l)
    ph = 0.0
    while not stop:
        with lock:
            fs = state["bw"][l] / 2.0                       # channelizer channel 0 rate
        n = max(256, int(fs * 0.002))
        on = ((time.time() - t0) % (a.on + a.off)) < a.on
        if a.burst > 0:                                      # short-burst mode: one message per on period, then silence
            per = int((time.time() - t0) / (a.on + a.off))
            if on and per != last_burst.get(l):
                last_burst[l] = per
                print("BURST %d %.3f %.6f" % (l, time.time() - t0, time.time()), flush=True)   # what was sent (tests count it): lane, t, epoch
                k = np.arange(a.burst)
                x = 0.3 * np.exp(1j * 2 * np.pi * 0.05 * k)
                try:
                    s.send(x.astype(np.complex64).tobytes(), zmq.DONTWAIT)
                except zmq.Again:
                    pass
            time.sleep(0.001)
            continue
        if on:
            k = np.arange(n)
            x = 0.3 * np.exp(1j * (ph + 2 * np.pi * 0.05 * k)) + 0.01 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
            ph = float((ph + 2 * np.pi * 0.05 * n) % (2 * np.pi))
            try:
                s.send(x.astype(np.complex64).tobytes(), zmq.DONTWAIT)
            except zmq.Again:
                pass
        time.sleep(n / fs)


th = [threading.Thread(target=control, daemon=True), threading.Thread(target=meta, daemon=True)]
th += [threading.Thread(target=lane_iq, args=(l,), daemon=True) for l in range(4)]
for t in th:
    t.start()
try:
    time.sleep(a.secs)
finally:
    stop = True
    time.sleep(0.5)
