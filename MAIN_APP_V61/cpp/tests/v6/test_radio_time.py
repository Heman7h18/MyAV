#!/usr/bin/env python3
"""MAIN_APP_V61 (2026-12-17, HemP: "integrate radio time now"; stale data of the drone's holds). The core's real code (mon_scheduler +
V6Radio + module server) against the v6.1 stand-in host with indexed header v2 (fake_rx_channelize_v61.py --v2): lane 0 raw at
400 kS/s (2500 ns per sample), module-driven, 40 ms entries; the host stamps raw messages with X0(run) + (index - 16) x 2500 ns and
skips 1000 indexes every 40 raw messages (a discarded raw packet). A timed module ("MODT") on lane 0 does what the drone does:
hold A, read, release ('U'), hold B, read. Checks:
  A. every entry at the held CF carries ENTRY_TIME_VALID, and its time is the host's (X0 offset, whole samples)
  B. inside a look, consecutive entries are exactly n x 2500 ns apart; at an index gap the entry carries ENTRY_RADIO_GAP and the time
     jumps by exactly the 1000 skipped samples
  C. after the release the lane is parked: no entry arrives from 0.2 s after the 'U' until the next hold
  D. hold B (another CF, a new run): entries at B with radio time of the new run
  E. a v1 host (no --v2): entries still flow, without ENTRY_TIME_VALID (backward compatible)
  F. the core stays up, no fatal, clean exit
    python3 tests/v6/test_radio_time.py"""
import os, signal, socket, struct, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(__file__))
from test_short_bursts import free_block, check, fails, CORE, LANE_PORT_OFFSET
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_rx_channelize_v61.py")
NS = 2500                                                     # ns per sample at 400 kS/s
A_HZ, B_HZ = 446.1e6, 450.0e6
TIME_VALID, RADIO_GAP = 1, 2


class TimedModule:
    """MODT client: entries (arrival, cf, n, t0, flags); the test sends holds / releases on the same socket."""
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=30)
        self.s.sendall(b"MODT" + b"rt_test".ljust(28, b"\0"))
        self.rate = struct.unpack("<4sIId", self.recv(20))[3]
        self.entries, self.lock = [], threading.Lock()
        self.s.sendall(b"R" * 8)
        threading.Thread(target=self.run, daemon=True).start()

    def recv(self, k):
        b = b""
        while len(b) < k:
            c = self.s.recv(k - len(b))
            if not c:
                raise EOFError
            b += c
        return b

    def run(self):
        try:
            while True:
                m, cf, n, t0, fl = struct.unpack("<4sdIqI", self.recv(28))
                if m != b"MONT":
                    break
                self.recv(n * 8)
                with self.lock:
                    self.entries.append((time.time(), cf, n, t0, fl))
                self.s.sendall(b"R")
        except (OSError, EOFError):
            pass

    def hold(self, cf, ms):
        self.s.sendall(b"H" + struct.pack("<dI", cf, ms))

    def release(self):
        self.s.sendall(b"U")


def start(tmp, v2, tag):
    base = free_block(4)
    iq = free_block(32, range(base, base + 4))
    used = set(range(base, base + 4)) | set(range(iq, iq + 32))
    ctl, meta, feed = [free_block(1, used | {x}) for x in (0, 1, 2)]
    flog, log = os.path.join(tmp, "fake_%s.log" % tag), os.path.join(tmp, "core_%s.log" % tag)
    fa = [sys.executable, FAKE, "--ctl", str(ctl), "--meta", str(meta), "--iq", str(iq), "--secs", "60", "--tune-ms", "20",
          "--raw-start", "0", "--raw-gap-every", "40"] + (["--v2"] if v2 else [])
    fake = subprocess.Popen(fa, stdout=open(flog, "w"), stderr=subprocess.STDOUT)
    time.sleep(1.0)
    core = subprocess.Popen([CORE, "--v6-ctl", "tcp://127.0.0.1:%d" % ctl, "--v6-meta", "tcp://127.0.0.1:%d" % meta,
                             "--v6-iq-base", str(iq), "--module-port", str(base), "--feed-port", str(feed), "--results", tmp,
                             "--lane0-rate", "400000", "--lane1-rate", "200000", "--lane2-rate", "100000", "--lane3-rate", "100000",
                             "--v6-mon-raw-lanes", "0", "--module-driven", "0", "--entry-ms", "0:40", "--module-idle-s", "10"],
                            stdout=open(log, "w"), stderr=subprocess.STDOUT)
    return fake, core, base, log


def stop(fake, core, what):
    core.send_signal(signal.SIGINT)
    try:
        rc = core.wait(timeout=15)
    except subprocess.TimeoutExpired:
        core.kill(); rc = -9
    check(rc == 0, "%s: core exits cleanly on SIGINT (rc %s)" % (what, rc))
    fake.terminate(); fake.wait(timeout=10)


def look(m, cf, secs):
    """hold cf for secs (renewed each 0.5 s, as the drone does), then release; returns (t_hold, t_release)"""
    t_hold = time.time()
    end = t_hold + secs
    while time.time() < end:
        m.hold(cf, int(secs * 1000) + 300)
        time.sleep(min(0.5, max(0.0, end - time.time())))
    m.release()
    return t_hold, time.time()


def contiguity(es):
    """(steps exact, gaps with exact 1000-sample jumps, other) over consecutive entries of one look"""
    exact = gap_ok = bad = 0
    for (_, _, n0, t0, _), (_, _, _, t1, f1) in zip(es, es[1:]):
        d = t1 - t0
        if f1 & RADIO_GAP:
            if d == (n0 + 1000) * NS: gap_ok += 1
            else: bad += 1
        elif d == n0 * NS: exact += 1
        else: bad += 1
    return exact, gap_ok, bad


def main():
    tmp = tempfile.mkdtemp(prefix="radiotime_")
    # ---- v2 host
    fake, core, base, log = start(tmp, True, "v2")
    try:
        time.sleep(3.0)
        m = TimedModule(base + LANE_PORT_OFFSET[0])
        check(round(m.rate) == 400000, "lane 0 module: StreamHello rate 400 kS/s (raw) (%s)" % m.rate)
        ta, ra = look(m, A_HZ, 3.0)
        time.sleep(1.5)                                       # parked: nothing should arrive
        tb, rb = look(m, B_HZ, 3.0)
        time.sleep(0.5)
        with m.lock:
            es = list(m.entries)
        a = [e for e in es if abs(e[1] - A_HZ) < 1 and ta <= e[0] <= ra + 0.2]
        b = [e for e in es if abs(e[1] - B_HZ) < 1 and tb <= e[0] <= rb + 0.2]
        check(len(a) > 30 and len(b) > 30, "entries at A (%d) and at B (%d)" % (len(a), len(b)))
        check(all(e[4] & TIME_VALID for e in a + b), "A: every entry at the held CF has ENTRY_TIME_VALID (%d of %d)"
              % (sum(1 for e in a + b if e[4] & TIME_VALID), len(a + b)))
        check(all(e[3] > 0 and (e[3] - 123456) % NS == 0 for e in a + b), "A: entry times are the host's radio time (X0 + whole samples)")
        ex, gp, bad = contiguity(a)
        ex2, gp2, bad2 = contiguity(b)
        check(bad == 0 and bad2 == 0 and ex + ex2 > 50, "B: consecutive entries exactly n x 2500 ns apart (%d + %d steps, %d bad)" % (ex, ex2, bad + bad2))
        check(gp + gp2 >= 2, "B: index gaps reported as ENTRY_RADIO_GAP with the time jumping by exactly 1000 samples (%d)" % (gp + gp2))
        parked = [e for e in es if ra + 0.2 < e[0] < tb]
        check(len(parked) == 0, "C: no entry while parked after the release (%d entries between 'U' + 0.2 s and the next hold)" % len(parked))
        runs = {(e[3] - 123456) // 7000000000 for e in a}, {(e[3] - 123456) // 7000000000 for e in b}
        check(len(runs[1]) == 1 and runs[1] != runs[0] and max(runs[0]) < min(runs[1]), "D: B's entries are one new run, after A's (%s -> %s)" % runs)
        text = open(log, errors="replace").read()
        check(core.poll() is None and "fatal" not in text, "F: core alive, no fatal (v2)")
    finally:
        stop(fake, core, "v2")
    # ---- v1 host: backward compatible
    fake, core, base, log = start(tmp, False, "v1")
    try:
        time.sleep(3.0)
        m = TimedModule(base + LANE_PORT_OFFSET[0])
        ta, ra = look(m, A_HZ, 2.0)
        with m.lock:
            es = [e for e in m.entries if abs(e[1] - A_HZ) < 1]
        check(len(es) > 20 and not any(e[4] & TIME_VALID for e in es), "E: v1 host: entries flow (%d), none claims a radio time" % len(es))
    finally:
        stop(fake, core, "v1")
    print("logs:", tmp)
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
