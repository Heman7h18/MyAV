#!/usr/bin/python3
"""onset_test.py -- controlled channel OPENINGS on a running v5 host, to measure what happens at the silence -> open
transition (UHD overflows, UDP socket-buffer drops, automatic restarts). Local only, 2026-10-28.

Why: at 40-50 MS/s per chain every UHD overflow on hardware (2026-10-28 17:56-18:06) landed exactly when a channel
first opened after silence (mask 0000 -> 0001). Waiting for a real signal is slow and random, so this tool makes
openings on demand: it steps the RX gain of every chain LOW -> HIGH through the host's control port (:5560). A +30 dB
step lifts the noise in every channel far above the floor the FPGA detector learned at the low gain, so channels open
at once (up to all 16 = the worst onset, and briefly the full-traffic case); the detector then learns the new floor and
the channels close again. Nothing else is changed; the host is never started or stopped by this tool.

It records every metadata line of the host (:5561: S status per chain per second, R restarts, E events, T starts) with
the PC's own time, then prints per onset: channels open, UHD overflows, automatic restarts, and -- with --net-csv from
v5/tools/net_traffic.py -- UDP socket-buffer drops and the peak cable rate around it.

Run (host already running, system Python):
    /usr/bin/python3 v5/tools/onset_test.py --cycles 8 --out v5/runs/onset_<name> --net-csv v5/runs/net_<name>.csv
Re-analyse a finished run:   /usr/bin/python3 v5/tools/onset_test.py --analyze v5/runs/onset_<name>.jsonl --net-csv ...
"""
import argparse, json, threading, time
import zmq


def popc(m):
    return bin(m).count("1")


def run(a):
    ctx = zmq.Context()
    events, lock, stop = [], threading.Lock(), threading.Event()

    def meta():
        s = ctx.socket(zmq.SUB); s.setsockopt(zmq.RCVTIMEO, 200); s.setsockopt_string(zmq.SUBSCRIBE, "")
        s.connect("tcp://127.0.0.1:%d" % a.meta)
        while not stop.is_set():
            try:
                line = s.recv_string()
            except zmq.error.Again:
                continue
            if line[:1] in "SRETCG":
                with lock:
                    events.append({"t": time.time(), "meta": line})
        s.close()

    th = threading.Thread(target=meta, daemon=True); th.start()

    def cmd(c):
        r = ctx.socket(zmq.REQ); r.setsockopt(zmq.RCVTIMEO, 5000); r.setsockopt(zmq.LINGER, 0)
        r.connect("tcp://127.0.0.1:%d" % a.ctl)
        t0 = time.time()
        full = "%s until=%d" % (c, int((t0 + 4.0) * 1000))
        try:
            r.send_string(full); rep = r.recv_string()
        except zmq.error.Again:
            rep = "TIMEOUT (no reply in 5 s)"
        r.close()
        try:
            load = float(open("/proc/loadavg").read().split()[0])
        except (OSError, ValueError):
            load = -1.0
        with lock:
            events.append({"t": t0, "cmd": c, "reply": rep, "dt_ms": (time.time() - t0) * 1e3, "load1": load})
        print("  %s  %-16s -> %s" % (time.strftime("%H:%M:%S", time.localtime(t0)), c, rep[:110]), flush=True)
        return rep

    print("onset test: gain %.1f dB (%.0f s) <-> %.1f dB (%.0f s), %d cycles; settle %.0f s first" %
          (a.low, a.low_s, a.high, a.high_s, a.cycles, a.settle))
    cmd("gain all %.1f" % a.low); time.sleep(a.settle)
    for k in range(a.cycles):
        cmd("gain all %.1f" % a.high); time.sleep(a.high_s)
        cmd("gain all %.1f" % a.low); time.sleep(a.low_s)
    time.sleep(2.0); stop.set(); th.join(1.0)
    with open(a.out + ".jsonl", "w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    print("wrote %s.jsonl (%d events)" % (a.out, len(events)))
    analyze(a.out + ".jsonl", a.net_csv, a.window)


def kv(line):
    d = {}
    for tok in line.split()[1:]:
        if "=" in tok:
            k, v = tok.split("=", 1); d[k] = v
    return d


def analyze(path, net_csv, window, quiet=False):
    """prints the per-step tables and whole-run totals (unless quiet); returns (totals dict, list of per-onset dicts).
    An opening counts as clean only if, in its window, there was no UHD overflow, no automatic restart, no UDP
    socket-buffer drop, no NIC / DMA drop (net_traffic CSV) and no new late frame / re-base / hard error (S lines)."""
    out = (lambda *x: None) if quiet else print
    ev = [json.loads(l) for l in open(path)]
    gains = [(e["t"], float(e["cmd"].split()[2]), e.get("load1", -1)) for e in ev if e.get("cmd", "").startswith("gain all")]
    steps = []                                                     # (t, up?, load) for every gain change
    for (t, g, ld), (_, g0, _) in zip(gains[1:], gains[:-1]):
        if g != g0:
            steps.append((t, g > g0, ld))
    S = [(e["t"], int(e["meta"].split()[1]), kv(e["meta"])) for e in ev if "meta" in e and e["meta"].startswith("S ")]
    R = [(e["t"], kv(e["meta"])) for e in ev if "meta" in e and e["meta"].startswith("R ")]
    net = []
    if net_csv:
        for l in open(net_csv).read().splitlines()[1:]:
            p = l.split(",")
            net.append((float(p[0]), float(p[1]), float(p[2]), int(p[5] or 0), int(p[6]) if p[6] else 0, int(p[7] or 0)))
    chains = sorted({c for _, c, _ in S})

    def cnt(d, k):
        try:
            return int(d.get(k, "0"))
        except ValueError:
            return 0

    def delta(c, k, w0, w1):                                       # change of an S counter of chain c over [w0, w1]
        before = [d for t, cc, d in S if cc == c and t < w0]
        inside = [d for t, cc, d in S if cc == c and w0 <= t <= w1]
        if not inside:
            return 0
        base = cnt(before[-1], k) if before else cnt(inside[0], k)
        return max(cnt(d, k) for d in inside) - base

    def win_stats(t0):
        w0, w1 = t0 - 1.0, t0 + window
        opens = [max([popc(int(d.get("mask", "0"), 16)) for t, cc, d in S if cc == c and w0 <= t <= w1] + [0]) for c in chains]
        ovf = [delta(c, "uhd_ovf", w0, w1) for c in chains]
        bad_s = sum(delta(c, k, w0, w1) for c in chains for k in ("late", "resync", "hard_err"))
        rs = [d for t, d in R if w0 <= t <= w1 and d.get("why", "").startswith("auto")]
        nn = [x for x in net if w0 <= x[0] <= w1]
        udp, nic, dma = sum(x[5] for x in nn), sum(x[3] for x in nn), sum(x[4] for x in nn)
        pk_b, pk_p = max([x[1] for x in nn] + [0]), max([x[2] for x in nn] + [0])
        clean = sum(ovf) == 0 and not rs and udp == 0 and nic == 0 and dma == 0 and bad_s == 0
        return {"opens": opens, "ovf": ovf, "restarts": len(rs), "udp": udp, "nic": nic, "dma": dma, "s_err": bad_s,
                "peak_bps": pk_b, "peak_pps": pk_p, "clean": clean}

    rows, downs = [], []
    for t0, up, ld in steps:
        r = win_stats(t0); r["t0"] = t0; r["load1"] = ld; r["open"] = r["opens"]
        (rows if up else downs).append(r)
    hdr = "  %-8s %5s | %-16s | %-9s | %-8s | %s" % ("t0", "load", "max open (1 s)", "UHD ovf", "restarts",
                                                   "udp / nic / dma drops, S errors | peak Gb/s, pkt/s")
    for name, lst in (("gain step UP (the forced openings)", rows), ("gain step DOWN", downs)):
        out("\n%s, window t0-1 s .. t0+%.0f s:" % (name, window)); out(hdr)
        for r in lst:
            out("  %-8s %5.1f | %-16s | %-9s | %-8d | %d / %d / %d, %d | %.3f, %.0f%s" % (
                time.strftime("%H:%M:%S", time.localtime(r["t0"])), r["load1"],
                " ".join("rx%d:%2d" % (c, n) for c, n in zip(chains, r["opens"])), " ".join("+%d" % x for x in r["ovf"]),
                r["restarts"], r["udp"], r["nic"], r["dma"], r["s_err"], r["peak_bps"] / 1e9, r["peak_pps"],
                "" if r["clean"] else "   <-- not clean"))
    # whole run: first and last S counters, every R line, every net row
    def run_delta(c, k):
        ds = [d for t, cc, d in S if cc == c]
        return (cnt(ds[-1], k) - cnt(ds[0], k)) if ds else 0
    whole = {"ovf": sum(run_delta(c, "uhd_ovf") for c in chains), "late": sum(run_delta(c, "late") for c in chains),
             "resync": sum(run_delta(c, "resync") for c in chains),
             "auto_restarts": sum(1 for _, d in R if d.get("why", "").startswith("auto")),
             "udp": sum(x[5] for x in net), "nic": sum(x[3] for x in net), "dma": sum(x[4] for x in net),
             "secs": (net[-1][0] - net[0][0]) if net else 0.0,
             "load_max": max([ld for _, _, ld in steps] + [-1]), "load_min": min([ld for _, _, ld in steps] + [99])}
    tot = {"onsets": len(rows), "clean": sum(r["clean"] for r in rows), "ovf": sum(sum(r["ovf"]) for r in rows),
           "restarts": sum(r["restarts"] for r in rows), "udp": sum(r["udp"] for r in rows),
           "nic": sum(r["nic"] for r in rows), "dma": sum(r["dma"] for r in rows),
           "downs": len(downs), "downs_clean": sum(r["clean"] for r in downs), "whole": whole}
    cmds = [e for e in ev if "cmd" in e]
    bad = [e for e in cmds if not e["reply"].startswith("OK")]
    out("\nsummary: %d forced openings, %d clean; %d step-downs, %d clean. Openings: UHD overflows %d, automatic restarts %d, "
        "drops udp %d / nic %d / dma %d. Commands %d, refused/failed %d, slowest reply %.0f ms." %
        (tot["onsets"], tot["clean"], tot["downs"], tot["downs_clean"], tot["ovf"], tot["restarts"], tot["udp"], tot["nic"],
         tot["dma"], len(cmds), len(bad), max([e["dt_ms"] for e in cmds] + [0])))
    out("whole run (monitor %.0f s): UHD overflows %d, late frames %d, re-bases %d, automatic restarts %d, drops udp %d / nic %d / dma %d; "
        "load average at the steps %.1f..%.1f" % (whole["secs"], whole["ovf"], whole["late"], whole["resync"], whole["auto_restarts"],
                                                  whole["udp"], whole["nic"], whole["dma"], whole["load_min"], whole["load_max"]))
    return tot, rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ctl", type=int, default=5560); ap.add_argument("--meta", type=int, default=5561)
    ap.add_argument("--low", type=float, default=0.0); ap.add_argument("--high", type=float, default=30.0)
    ap.add_argument("--low-s", type=float, default=6.0, help="seconds at the low gain (detector re-learns the floor)")
    ap.add_argument("--high-s", type=float, default=4.0, help="seconds at the high gain")
    ap.add_argument("--settle", type=float, default=8.0); ap.add_argument("--cycles", type=int, default=8)
    ap.add_argument("--window", type=float, default=3.0, help="seconds after each step counted for that onset")
    ap.add_argument("--out", default="onset"); ap.add_argument("--net-csv", default="")
    ap.add_argument("--analyze", default="", help="analyse an existing .jsonl instead of running")
    a = ap.parse_args()
    if a.analyze:
        analyze(a.analyze, a.net_csv, a.window)
    else:
        if not 0 <= a.low <= 31.5 or not 0 <= a.high <= 31.5:
            raise SystemExit("gains must be 0..31.5 dB")
        run(a)
