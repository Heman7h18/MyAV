#!/usr/bin/env python3
"""TEST ONLY: a stand-in for rx_channelize_v6 --mainapp (no USRP) for the FPGA UI tests (2026-12-07).

Same ports and line formats as MyAV/v6/host/rx_channelize_v6.cpp:
  control REP  :5590  status | start | stop | thr | gain <dB> [lane] | freq <Hz> [lane] | bw <S/s> [lane] | mode df [LO BW] | mode mon |
                      ant <list> | pwr <lane> | info | regs <lane>
  status  PUB  :5591  S lines every second, T + G lines after every start, E lines for events
  IQ      XPUB :5600 + 4 lane + ch   fc32; a raw lane (--raw) sends continuously on ch0 only, a channelized lane sends a tone
                      on ch0 + noise bursts on ch1 (gated like the FPGA)
Every command is printed on stdout ("CMD <text> -> <reply>") so a test can check what the UI sent.
"""
import argparse
import threading
import time

import numpy as np
import zmq

ap = argparse.ArgumentParser()
ap.add_argument("--ctl", type=int, default=5590)
ap.add_argument("--meta", type=int, default=5591)
ap.add_argument("--iq", type=int, default=5600)
ap.add_argument("--raw", default="3", help="raw (bypassed) lanes, e.g. 3 or 2,3 or '' ")
ap.add_argument("--secs", type=float, default=600)
a = ap.parse_args()
RAW = {int(x) for x in a.raw.split(",") if x.strip()}

ctx = zmq.Context()
lock = threading.Lock()
BW0 = [80e6, 0.8e6, 4e6, 20e6]
st = {"mode": "mon", "thr": 9.0, "ant": "unknown", "bw": list(BW0), "lo": [2412e6, 451e6, 5650e6, 875.3e6],
      "gain": [55.0, 10.0, 25.0, 45.0], "running": [1, 1, 1, 1], "lo_share": 0, "T": 1000000, "starts": 0}
events = []
t0 = time.time()


def plan(l):
    bw = st["bw"][l]
    n = max(1, int(100e6 // bw)) if l not in RAW else max(4, round(100e6 / bw))
    ddc = 100e6 / n
    r = 1.0 if l in RAW else bw / ddc
    step = 0 if r >= 1.0 else int(round((1 / r - 1) * 2 ** 32))
    return n, step, (ddc if l in RAW else bw)


def proof(why, lanes):
    st["T"] += 3000000
    st["starts"] += 1
    for l in lanes:
        if l in RAW:
            events.append("G start why=%s lanes=%x raw=1 rate=%.0f lo=%.0f proof=PASS (raw lane: DDC -> host, no channelizer)"
                          % (why, 1 << l, plan(l)[2], st["lo"][l]))
            continue
        n, step, _ = plan(l)
        events.append("T %d why=%s T=%d vita_first=%d t_first=%d t_rel=%d sync=000000000081000e sync2=0000000011540046 fault=0 "
                      "n=%d step=%08x lo_half=%d gmask=%x bad=-" % (l, why, st["T"], st["T"], 254097372623 + l, 254097372632, n, step,
                                                                     int(st["lo"][l] / 2), 1 << l))
    ch = [l for l in lanes if l not in RAW]
    if ch:
        gm = sum(1 << l for l in ch)
        events.append("G start why=%s lanes=%x T=%d cmd_slack_ms=29.79 proof=PASS" % (why, gm, st["T"]))


def control():
    s = ctx.socket(zmq.REP)
    s.bind("tcp://127.0.0.1:%d" % a.ctl)
    s.setsockopt(zmq.RCVTIMEO, 200)
    while True:
        try:
            m = s.recv().decode()
        except zmq.Again:
            continue
        w = m.split()
        r = "ERR commands: status | stop | start | thr <dB> | gain <dB> [lane] | freq <Hz> [lane] | bw <S/s> [lane] | mode df [<LO Hz> <BW S/s>] | mon | info | regs <lane>"
        slow = 0.0
        with lock:
            lane = int(w[2]) if len(w) > 2 and w[2].lstrip("-").isdigit() else -1
            if not w:
                pass
            elif w[0] == "status":
                r = "OK " + " ".join("lane%d=%s" % (l, "run" if st["running"][l] else "stop") for l in range(4))
            elif w[0] == "start":
                st["running"] = [1] * 4; proof("cmd_start", range(4)); r = "OK started"; slow = 0.3
            elif w[0] == "stop":
                st["running"] = [0] * 4; r = "OK stopped"
            elif w[0] == "thr":
                st["thr"] = float(w[1]); r = "OK"
            elif w[0] == "gain":
                for l in ([lane] if lane >= 0 else range(4)):
                    st["gain"][l] = float(w[1])
                r = "OK"
            elif w[0] in ("freq", "bw"):
                if st["mode"] == "df" and lane >= 0 and lane not in RAW:
                    r = "ERR DF mode: one LO / bandwidth for every lane (mode mon first)"
                else:
                    for l in ([lane] if lane >= 0 else range(4)):
                        st["lo" if w[0] == "freq" else "bw"][l] = float(w[1])
                    proof(w[0], [lane] if lane >= 0 else range(4))
                    r = "OK" + (" halt_ms=2.0 lo_ms=1.5 gain_ms=0.3 bw_ms=0.8 lock_ms=7.5 start_ms=57.0 total_ms=75.0" if w[0] == "freq" else "")
                    slow = 0.08
            elif w[0] == "mode" and len(w) > 1:
                if w[1] == "df" and RAW:
                    pass                                   # the real host keeps raw lanes out of DF; the UI must refuse first
                st["mode"] = w[1]; st["lo_share"] = 1 if w[1] == "df" else 0
                if w[1] == "df" and len(w) >= 4:
                    for l in range(4):
                        if l not in RAW:
                            st["lo"][l] = float(w[2]); st["bw"][l] = float(w[3])
                proof("mode", range(4)); r = "OK mode " + w[1]; slow = 0.2
            elif w[0] == "ant":
                st["ant"] = w[1] if len(w) > 1 else "none"
                r = "OK ant=%s byte=%02x frames=2 pair_ms=2.10 clock=ok" % (st["ant"], 0)
            elif w[0] == "pwr":
                r = "OK s=0.300 fr=100,40,0,0 db=-31.0,-52.5,-,-"
            elif w[0] == "info":
                r = ("OK fpga=36.0 fpga_hash=b3fc398a v6_version=5636000400000001 noc_id=56364348414E3434 blocks=DDC_0..3,pfbquad_0..3 "
                     "radio_rate=100000000 tick_m=2 lanes=0,1,2,3 raw=%s addr=192.168.40.2 addr2=192.168.30.2 oversub=0 link_pct=90 "
                     "mainapp=1 mode=%s fcap=349 win_half=818" % (",".join(map(str, sorted(RAW))) or "-", st["mode"]))
            elif w[0] == "regs" and len(w) > 1:
                l = int(w[1])
                n, step, _ = plan(l)
                if l in RAW:
                    r = "OK lane=%d raw=1 ddc_rate=%.0f n=%d lo=%.0f (pfbquad_%d not in the path)" % (l, 100e6 / n, n, st["lo"][l], l)
                else:
                    r = ("OK lane=%d raw=0 RB_SYNC=000000000081000e RB_SYNC2=0000000011540046 RB_FAULT=0000000000000000 "
                         "RB_FRAME_COUNT=%016x RB_STATUS=0000000000000001 RB_RS=0000000000002020 RB_TW_SUM=00000000deadbeef "
                         "RB_T_USED=%016x RB_VITA_FIRST=%016x RB_T_FIRST=0000003b297e8acf RB_T_REL=0000003b297e8ad8 "
                         "RB_USED=%016x RB_USED2=%016x SR_THRESH_T=%d SR_ANT=%d SR_LO_HALF=%d SR_RS_STEP=%08x SR_N_TICK=%d "
                         "SR_FCAP=349 SR_WIN_HALF=818 fault0=0000000000000000"
                         % (l, int((time.time() - t0) * 1e5), st["T"], st["T"], (l << 32) | int(st["lo"][l] / 2), (n * 2 << 32) | step,
                            round(10 ** (st["thr"] / 10) * 256), l, int(st["lo"][l] / 2), step, n * 2))
        print("CMD %.3f %s -> %s" % (time.time() - t0, m, r), flush=True)
        time.sleep(slow)
        s.send(r.encode())


def meta():
    s = ctx.socket(zmq.PUB)
    s.bind("tcp://127.0.0.1:%d" % a.meta)
    tick = 0
    while True:
        time.sleep(1.0)
        tick += 1
        with lock:
            for e in events:
                s.send(e.encode())
            events.clear()
            for l in range(4):
                n, step, rate = plan(l)
                run = st["running"][l]
                if l in RAW:
                    op = [100.0, 0, 0, 0]; words = rate if run else 0
                else:
                    op = [100.0 if l in (0, 2) else 0.0, 35.0 + 20 * np.sin(tick / 4) if l == 0 else 0.0, 0.0, 0.0]
                    words = sum(op) / 100 * st["bw"][l] / 2 if run else 0
                op = [x if run else 0 for x in op]
                gbps = words * 4 * 8 / 1e9 * 1.06
                s.send(("S %d t=%d running=%d pkts_s=%d words_s=%d gbps=%.3f mask=%x open=%.1f,%.1f,%.1f,%.1f rejected=0 seq_gaps=0 "
                        "uhd_ovf=0 uhd_late=0 uhd_other=0 frag=0 host_drop=0 lo_mismatch=0 partial=0 fault=0 frame_count=%d rx_pkts=0 "
                        "subs=1,0,0,0 rec_fail=0 lo=%.0f bw=%.0f n=%d step=%08x restarts=0 proof_fail=0 link=%d dt=1.000 mode=%s zdrop=0 "
                        "lo_share=%d ant=%s gain=%.1f%s" % (l, tick, run, words / 364, words, gbps, sum(1 << c for c in range(4) if op[c] > 0),
                                                  op[0], op[1], op[2], op[3], tick * 1000, st["lo"][l], rate, n, step, l % 2,
                                                  st["mode"], st["lo_share"], st["ant"], st["gain"][l], " raw=1" if l in RAW else "")).encode())


def iq(l, c):
    s = ctx.socket(zmq.XPUB)
    s.bind("tcp://127.0.0.1:%d" % (a.iq + 4 * l + c))
    s.setsockopt(zmq.SNDHWM, 16)
    rng = np.random.default_rng(10 * l + c)
    ph = 0.0
    while True:
        with lock:
            run = st["running"][l]
            fs = (plan(l)[2] if l in RAW else st["bw"][l] / 2)
            g = st["gain"][l]
        if l in RAW and c != 0:
            time.sleep(0.2); continue
        n = 8192
        amp = 10 ** ((g - 70) / 20)
        on = run and (l in RAW or c == 0 or (c == 1 and (time.time() % 2) < 1.0))
        if on:
            k = np.arange(n)
            f = 0.07 if c == 0 else -0.2
            x = amp * np.exp(1j * (ph + 2 * np.pi * f * k)) + 0.02 * amp * (rng.standard_normal(n) + 1j * rng.standard_normal(n))
            ph = float((ph + 2 * np.pi * f * n) % (2 * np.pi))
            try:
                s.send(x.astype(np.complex64).tobytes(), zmq.DONTWAIT)
            except zmq.Again:
                pass
        time.sleep(max(0.01, min(0.05, n / max(fs, 1))))


for f in [control, meta]:
    threading.Thread(target=f, daemon=True).start()
for l in range(4):
    for c in range(4):
        threading.Thread(target=iq, args=(l, c), daemon=True).start()
with lock:
    proof("start", range(4))
time.sleep(a.secs)
