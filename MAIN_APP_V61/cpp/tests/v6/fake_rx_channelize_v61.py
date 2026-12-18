#!/usr/bin/env python3
"""TEST ONLY (MAIN_APP_V61, 2026-12-14; from fake_rx_channelize_v6.py): a stand-in for the v6.1 rx_channelize_v6 --mainapp
(MyAV/v61/host) on the v6.1 image, no USRP. Adds to the v6 stand-in:
  info          -> "OK ... image=v6.1"
  mode <lane> chan|raw   live switch (raw refused in DF); "mode df" puts every lane back on the channelizer
  indexed IQ XPUB <iq> + 16 + 4 lane (channel 0): 24-byte header {"V6IX", 1, kind, first, run, n} + n fc32, contiguous in
     index. MON: kind 0 = channelizer frames at bw / 2 (gated on / off: the frame index runs on while closed), kind 1 = raw
     samples at bw (continuous). DF: every lane on ONE frame clock; lane l opens at frame DF_OPEN[l] (different per lane)
     with 50 zero frames first; signal = a chirp of the frame index times exp(j 30 l deg) -> a correct line-up by index
     gives coherence 1 and phases -60 / -30 / +30 deg vs lane 2; any one-frame slip breaks the coherence.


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
ap.add_argument("--slip", type=int, default=0, help="negative control: lane 1's DF index header is this many frames off")
ap.add_argument("--df-restart-s", type=float, default=0, help="> 0: this long after each 'mode df' every lane restarts (run + 1, index from 0) and lane 3 stays closed")
ap.add_argument("--v2", action="store_true", help="2026-12-17: indexed header version 2 (40 bytes): raw messages carry the radio time X0(run) + (index - 16) x 1e9 / rate")
ap.add_argument("--raw-gap-every", type=int, default=0, help="> 0: every K-th raw message first skips 1000 indexes (a discarded raw packet)")
ap.add_argument("--raw-start", default="", help="lanes raw from the start (as rx_channelize_v6 --mon-raw-lanes), e.g. 0")
ap.add_argument("--zero-gaps", action="store_true", help="DF: lane 1's channel 0 is closed (host zeros) for 3000 of every 20000 frames")
a = ap.parse_args()

ctx = zmq.Context()
lock = threading.Lock()
DF_OPEN = [0, 997, 1503, 271]
def X0(run):                                                  # radio time (ns) of x[0] of a run (raw index 16), v2 only
    return run * 7000000000 + 123456


state = {"restarted": False, "raw": [0] * 4, "run": [1] * 4, "df_t0": 0.0, "mode": "mon", "thr": 9.0, "ant": "unknown", "bw": [1e6] * 4, "lo": [446e6] * 4, "running": [1] * 4, "lo_share": 0}
for _l in a.raw_start.split(","):
    if _l.strip():
        state["raw"][int(_l)] = 1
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
                        if a.v2 and len(w) > 2:            # the real host re-arms the lane at every retune: new run, index from 0
                            state["run"][l] += 1
                    r = "OK"
                    if w[0] == "freq" and len(w) > 2:      # --mainapp look info (2026-12-03): retune step times + the previous look
                        r += (" halt_ms=2.0 lo_ms=1.5 gain_ms=0.3 bw_ms=0.8 lock_ms=8.0 start_ms=60.0 total_ms=%.1f prev_s=0.3 "
                              "prev_fr=100,0,50,0 prev_db=-20.0,-,-45.5,-" % a.tune_ms)
            elif w[0] == "info":
                r = "OK fpga=36.0 v6_version=5636000400000002 lanes=0,1,2,3 raw=- mode=%s fcap=347 image=v6.1" % state["mode"]
            elif w[0] == "mode" and len(w) > 2 and w[1].isdigit():
                l = int(w[1])
                if w[2] not in ("chan", "raw"):
                    r = "ERR mode <lane> chan|raw"
                elif w[2] == "raw" and state["mode"] == "df":
                    r = "ERR mode <lane> raw: DF is channelizer only (mode mon first)"
                else:
                    state["raw"][l] = 1 if w[2] == "raw" else 0
                    r = "OK lane=%d path=%s requested=%d active=%s refused=0" % (l, w[2], state["raw"][l], w[2])
            elif w[0] == "mode":
                state["mode"] = w[1]
                if w[1] == "df":
                    state["raw"] = [0] * 4; state["df_t0"] = time.time(); state["restarted"] = False
                for l in range(4):
                    state["run"][l] += 1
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
def lane_ix(l):
    s = ctx.socket(zmq.XPUB)
    s.bind("tcp://127.0.0.1:%d" % (a.iq + 16 + 4 * l))
    s.setsockopt(zmq.SNDHWM, 64)
    rng = np.random.default_rng(100 + l)
    nxt = {}                                                  # (run, kind) -> next index
    msgs = 0
    while not stop:
        with lock:
            if a.df_restart_s > 0 and state["mode"] == "df" and not state["restarted"] and time.time() - state["df_t0"] > a.df_restart_s:
                state["restarted"] = True; state["df_t0"] = time.time()          # a DF group restart: every lane re-armed
                for q in range(4):
                    state["run"][q] += 1
            mode, raw, run, bw, t_df = state["mode"], state["raw"][l], state["run"][l], state["bw"][l], state["df_t0"]
            closed = state["restarted"] and l == 3
        kind = raw if mode == "mon" else 0
        fs = bw if kind else bw / 2.0
        n = max(256, int(fs * 0.002))
        if mode == "df":                                       # one frame clock for every lane, lane l opens at DF_OPEN[l]
            i0 = nxt.get((run, 0), int((time.time() - t_df) * fs))
            if i0 + n <= DF_OPEN[l]:
                nxt[(run, 0)] = i0 + n; time.sleep(n / fs); continue
            i0 = max(i0, DF_OPEN[l])
            if closed:                                         # lane 3 after the restart: its detector never opens
                nxt[(run, 0)] = i0 + n; time.sleep(n / fs); continue
            i = np.arange(i0, i0 + n, dtype=np.float64)
            x = 0.3 * np.exp(1j * (np.pi * 1e-6 * i * i + np.deg2rad(30 * l)))
            x[i < DF_OPEN[l] + 50] = 0
            if a.zero_gaps and l == 1:
                x[(i % 20000) < 3000] = 0                          # closed channel 0 inside the stream (another channel open)
        else:
            i0 = nxt.get((run, kind), 0)
            on = kind == 1 or ((time.time() - t0) % (a.on + a.off)) < a.on
            if not on:                                         # closed: nothing sent, the frame index runs on
                nxt[(run, kind)] = i0 + n; time.sleep(n / fs); continue
            k = np.arange(n)
            x = 0.3 * np.exp(1j * 2 * np.pi * (0.05 if kind == 0 else 0.11) * k) + 0.01 * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
        if kind == 1 and mode == "mon":
            msgs += 1
            if a.raw_gap_every > 0 and msgs % a.raw_gap_every == 0:
                i0 += 1000                                     # a discarded raw packet: the index jumps
        nxt[(run, kind)] = i0 + n
        hi = i0 + (a.slip if (mode == "df" and l == 1) else 0)
        if a.v2:
            tv = 1 if (kind == 1 and mode == "mon") else 0
            t = X0(run) + (i0 - 16) * int(round(1e9 / fs)) if tv else 0
            hdr = np.array([0x58493656, 2, kind, hi & 0xFFFFFFFF, run, n, tv, 0], dtype="<u4").tobytes() + np.array([t], dtype="<i8").tobytes()
        else:
            hdr = np.array([0x58493656, 1, kind, hi & 0xFFFFFFFF, run, n], dtype="<u4").tobytes()
        try:
            s.send(hdr + x.astype(np.complex64).tobytes(), zmq.DONTWAIT)
        except zmq.Again:
            pass
        time.sleep(n / fs)


th += [threading.Thread(target=lane_iq, args=(l,), daemon=True) for l in range(4)]
th += [threading.Thread(target=lane_ix, args=(l,), daemon=True) for l in range(4)]
for t in th:
    t.start()
try:
    time.sleep(a.secs)
finally:
    stop = True
    time.sleep(0.5)
