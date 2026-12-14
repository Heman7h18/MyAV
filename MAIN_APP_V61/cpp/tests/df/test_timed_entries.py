#!/usr/bin/env python3
"""Timed entries (2026-12-01, user: "Yes, add timestamps"): the drone's DJI DroneID decoder needs captures with the radio's own
time and proof that the samples are contiguous. A module that says hello with "MODT" gets "MONT" entries
(cf, n, t0_ns, flags); "MODH" modules are unchanged.

The core's own code on the test radio (mon_scheduler_testradio; its radio time is each stream's sample clock), lane 0 module-driven,
and every 2 s of stream time the test radio loses 1000 samples and reports an overflow with no samples, as UHD does:
  1. a MODH module still gets the old 16-byte MONB entries (unchanged)
  2. a MODT module gets MONT entries with ENTRY_TIME_VALID on lane 0 (no host decimation there)
  3. before the first gap, consecutive lane 0 entries on the held frequency are exactly back to back (t0 + n / rate = next t0)
  4. the injected gap: the next entry has ENTRY_RADIO_GAP and claims no time (the number of lost samples is not known on the X310, whose
     later packet stamps step at 2x); ~2 s later the core re-anchors (streams restart): the first entry after the restart has ENTRY_RADIO_GAP,
     and from then on the entries are timed again and exactly back to back
  5. lane 1's decimated entries (200 kS/s from 2 MS/s) claim no time (the filter delay is not tracked)
    python3 tests/df/test_timed_entries.py
"""
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
CORE = os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
VALID, GAP = 1, 2
fails = []


def check(ok, what):
    print(("  [PASS] " if ok else "  [FAIL] ") + what, flush=True)
    if not ok:
        fails.append(what)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Module:
    def __init__(self, port, name, timed):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.s.sendall((b"MODT" if timed else b"MODH") + name.encode().ljust(28, b"\0"))
        hello = self.recv(20)
        assert hello[:4] == b"MONS", hello
        self.rate = struct.unpack("<d", hello[12:20])[0]
        self.timed = timed
        self.entries, self.magics, self.lock = [], set(), threading.Lock()
        self.s.sendall(b"R" * 64)
        threading.Thread(target=self.pump, daemon=True).start()

    def recv(self, n):
        b = b""
        while len(b) < n:
            d = self.s.recv(n - len(b))
            if not d:
                raise EOFError
            b += d
        return b

    def pump(self):
        try:
            while True:
                magic = self.recv(4)
                if magic == b"MONT":
                    cf, n, t0, fl = struct.unpack("<dIqI", self.recv(24))
                elif magic == b"MONB":
                    cf, n = struct.unpack("<dI", self.recv(12))
                    t0, fl = None, None
                else:
                    return
                self.recv(n * 8)
                with self.lock:
                    self.magics.add(magic)
                    self.entries.append((cf, n, t0, fl))
                self.s.sendall(b"R")
        except (OSError, EOFError):
            return

    def hold(self, cf, ms=3000):
        self.s.sendall(b"H" + struct.pack("<dI", cf, ms))


def main():
    tmp = tempfile.mkdtemp(prefix="timed_")
    base, feedp = free_port(), free_port()
    log = os.path.join(tmp, "core.log")
    core = subprocess.Popen([CORE, "--test-source", "60,120", "--test-gap-every", "8", "--module-port", str(base),
                             "--feed-port", str(feedp), "--results", tmp, "--module-driven", "0"],
                            stdout=open(log, "w"), stderr=subprocess.STDOUT)
    text = lambda: open(log, errors="replace").read()
    try:
        for _ in range(100):
            if "[hb]" in text():
                break
            time.sleep(0.2)
        old = Module(base, "oldmodule", False)
        new = Module(base, "drone_timed", True)
        lane1 = Module(base + 1, "terr_timed", True)
        end = time.monotonic() + 24
        while time.monotonic() < end:
            new.hold(2401.0e6)
            time.sleep(0.5)
        with old.lock, new.lock, lane1.lock:
            eo, en, e2 = list(old.entries), list(new.entries), list(lane1.entries)
        check(eo and old.magics == {b"MONB"}, "MODH module: old MONB entries only (%d entries)" % len(eo))
        check(en and new.magics == {b"MONT"}, "MODT module: MONT entries (%d entries)" % len(en))
        held = [e for e in en if abs(e[0] - 2401.0e6) < 1]
        first_gap = next((i for i, e in enumerate(en) if e[3] & GAP), None)
        before = [e for i, e in enumerate(en) if (first_gap is None or i < first_gap) and abs(e[0] - 2401.0e6) < 1]
        check(len(before) >= 4 and all(e[3] & VALID for e in before), "lane 0 entries before the gap carry the radio time (%d)" % len(before))
        r = new.rate
        steps = [(b[2] - (a[2] + a[1] * 1e9 / r)) * r / 1e9 for a, b in zip(before, before[1:])]
        check(len(steps) >= 3 and all(abs(x) <= 0.5 for x in steps), "entries before the gap exactly back to back: %d pairs, worst %.2f samples"
              % (len(steps), max(abs(x) for x in steps) if steps else -1))
        check(first_gap is not None, "the injected overflow shows as ENTRY_RADIO_GAP on the next entry")
        check("[time] radio stream 2: overflow - its samples claim no radio time" in text(), "core log says why (lane 0 = test-radio stream 2)")
        ch1 = [e for e in en if abs(e[0] - 2401.0e6) < 1]
        i_gap = next((i for i, e in enumerate(ch1) if e[3] & GAP), None)
        untimed = [e for e in ch1[i_gap:] if not (e[3] & VALID)] if i_gap is not None else []
        check(len(untimed) >= 1, "after the overflow entries claim no time until the re-anchor (%d untimed entries)" % len(untimed))
        check("[time] re-anchoring the radio time after an overflow" in text() and "[time] radio time re-anchored" in text(), "core log: re-anchor ran and finished")
        gaps_after = [i for i, e in enumerate(ch1) if i_gap is not None and i > i_gap and (e[3] & GAP)]
        j = gaps_after[0] if gaps_after else None
        timed_after = [e for e in ch1[j:] if e[3] & VALID] if j is not None else []
        check(j is not None and len(timed_after) >= 5, "the first entry after the restart has ENTRY_RADIO_GAP, then entries are timed again (%d)" % len(timed_after))
        steps2 = [(b[2] - (a[2] + a[1] * 1e9 / r)) * r / 1e9 for a, b in zip(timed_after[1:], timed_after[2:]) if not (b[3] & GAP)]   # a flagged gap is a flagged gap
        check(len(steps2) >= 3 and all(abs(x) <= 0.5 for x in steps2), "timed again and exactly back to back after the re-anchor: %d pairs, worst %.2f samples"
              % (len(steps2), max(abs(x) for x in steps2) if steps2 else -1))
        check("[df] MONITORING PAUSED" not in text(), "the re-anchor did not look like a DF pause (no [df] lines)")
        dec = [e for e in e2 if e[1] <= 0.25 * lane1.rate + 1]          # 200 kS/s entries (ADS-B looks come at 2 MS/s, larger)
        check(dec and not any(e[3] & VALID for e in dec), "lane 1 decimated entries claim no time (%d of %d entries)" % (len(dec), len(e2)))
        check(core.poll() is None and "watchdog" not in text().lower(), "core alive")
    finally:
        core.terminate()
        try:
            rc = core.wait(timeout=15)
        except subprocess.TimeoutExpired:
            core.kill()
            rc = "killed"
        check(rc == 0, "core exits cleanly on SIGTERM (rc %s)" % rc)
        if fails:
            print(text()[-3000:])
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
