#!/usr/bin/env python3
"""Module-driven lane (2026-12-01, user: "if the modules mention scheduling, follow that only for monitoring"; for the drone:
"don't apply any scheduling of ours ... keep it in its coordinated mode").

The core's own code on the test radio (mon_scheduler_testradio) with lane 0 --module-driven and a short idle time, and a fake module
that speaks the real buffer protocol (MODH / MONS / 'R' credits / 'H' holds / MONB entries):
  1. a hold on a frequency that is NOT a lane 0 plan band (2401.0 MHz, a DroneID visit) is accepted: the module's entries carry it,
     the feed's lane 0 looks are there, the status says lane 0 follows its module
  2. a new frequency (5758.0 MHz) takes over quickly (the look in progress is cut short)
  3. a frequency the TwinRX cannot tune (7 GHz) is refused
  4. lane 3 (not module-driven) still refuses a frequency that is not one of its bands
  5. the module stops asking -> after the idle time lane 0 is back on the core plan (plan bands in the feed)
    python3 tests/df/test_module_driven.py
"""
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
CORE = os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
IDLE_S = 3.0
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
    """A buffer client: hello, credits, holds; records the CF of every entry with its arrival time."""

    def __init__(self, port, name):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.s.sendall(b"MODH" + name.encode().ljust(28, b"\0"))
        hello = self.recv(20)
        assert hello[:4] == b"MONS", hello
        self.rate = struct.unpack("<d", hello[12:20])[0]
        self.entries, self.lock, self.stop = [], threading.Lock(), False
        self.s.sendall(b"R" * 16)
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
            while not self.stop:
                h = self.recv(16)
                if h[:4] != b"MONB":
                    return
                cf, n = struct.unpack("<dI", h[4:16])
                self.recv(n * 8)
                with self.lock:
                    self.entries.append((time.monotonic(), cf))
                self.s.sendall(b"R")
        except (OSError, EOFError):
            return

    def hold(self, cf, ms=3000):
        self.s.sendall(b"H" + struct.pack("<dI", cf, ms))

    def cfs_since(self, t):
        with self.lock:
            return [cf for ts, cf in self.entries if ts >= t]


class Feed:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.looks, self.status, self.lock = [], None, threading.Lock()
        threading.Thread(target=self.pump, daemon=True).start()

    def pump(self):
        buf = b""
        try:
            while True:
                d = self.s.recv(1 << 20)
                if not d:
                    return
                buf += d
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    with self.lock:
                        if o.get("type") == "look":
                            self.looks.append((time.monotonic(), o["lane"], o["band"], o["cf"]))
                        elif o.get("type") == "status":
                            self.status = o
        except OSError:
            return

    def lane_looks_since(self, lane, t):
        with self.lock:
            return [(b, cf) for ts, c, b, cf in self.looks if c == lane and ts >= t]


def main():
    tmp = tempfile.mkdtemp(prefix="moddrv_")
    base, feedp = free_port(), free_port()
    log = os.path.join(tmp, "core.log")
    core = subprocess.Popen([CORE, "--test-source", "60,120", "--module-port", str(base), "--feed-port", str(feedp), "--results", tmp,
                             "--module-driven", "0", "--module-idle-s", str(IDLE_S)], stdout=open(log, "w"), stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if "MODULE-DRIVEN" in open(log).read() and "[hb]" in open(log).read():
                break
            time.sleep(0.2)
        text = lambda: open(log, errors="replace").read()
        check("lane 0 MODULE-DRIVEN" in text(), "core: lane 0 module-driven at the start")
        feed = Feed(feedp)
        time.sleep(2)
        t0 = time.monotonic()
        plan_before = feed.lane_looks_since(0, 0)
        check(len(plan_before) > 0 and all(not b.startswith("module") for b, _ in plan_before),
              "before any request lane 0 runs the core plan (%d plan looks)" % len(plan_before))

        mod = Module(base, "fakedrone")
        cell = Module(base + 2, "fakecell")              # lane 3 = base + 2 (protocol.hpp lane_port_offset)
        # 1. a non-plan frequency
        t1 = time.monotonic()
        for _ in range(8):
            mod.hold(2401.0e6)
            time.sleep(0.5)
        e1 = mod.cfs_since(t1 + 1.0)
        check(e1 and all(abs(cf - 2401.0e6) < 1 for cf in e1), "entries at 2401.0 MHz (not a plan band): %d entries, CFs %s" % (len(e1), sorted(set(e1))))
        l1 = feed.lane_looks_since(0, t1 + 1.0)
        check(l1 and all(b == "module 2401.0000 MHz" for b, _ in l1), "feed: lane 0 looks are the module's frequency (%d looks)" % len(l1))
        check(feed.status and feed.status.get("following_module", [None])[0] is True and feed.status["module_driven"][0] is True,
              "status: lane 0 module_driven and following_module")
        check("[module] lane 0 follows the schedule of 'fakedrone'" in text(), "core log: lane 0 follows the module")
        # 2. retarget
        t2 = time.monotonic()
        mod.hold(5758.0e6)
        switched = None
        while time.monotonic() - t2 < 3:
            if any(abs(cf - 5758.0e6) < 1 for cf in mod.cfs_since(t2)):
                switched = time.monotonic() - t2
                break
            time.sleep(0.02)
        check(switched is not None and switched < 0.8, "new frequency 5758.0 MHz delivered within %.2f s" % (switched or -1))
        for _ in range(3):
            mod.hold(5758.0e6)
            t_last = time.monotonic()                   # the last ACCEPTED request (7 GHz below is refused and does not count)
            time.sleep(0.5)
        # 3. out of range
        mod.hold(7.0e9)
        time.sleep(0.5)
        check("asked for 7000.0000 MHz / 3000 ms: outside 10 MHz - 6 GHz (TwinRX) - refused" in text(), "7 GHz refused")
        # 4. lane 3 is not module-driven
        cell.hold(2401.0e6)
        time.sleep(0.5)
        check(re.search(r"\[hold\] lane 3: 'fakecell' asked for 2401\.0000 MHz .*no band of this lane there - refused", text()) is not None,
              "lane 3 (not module-driven) still refuses a frequency that is not its band")
        # 5. idle -> plan
        t5 = t_last
        deadline = t5 + IDLE_S + 6
        back = None
        while time.monotonic() < deadline:
            if "[module] lane 0: no request from the module" in text():
                back = time.monotonic() - t5
                break
            time.sleep(0.1)
        check(back is not None and IDLE_S <= back <= IDLE_S + 1.0, "back to the core plan %.1f s after the last accepted request (idle %.0f s)" % (back or -1, IDLE_S))
        time.sleep(3)
        l5 = feed.lane_looks_since(0, time.monotonic() - 2.5)
        check(l5 and all(not b.startswith("module") for b, _ in l5), "lane 0 feed shows plan bands again (%d looks)" % len(l5))
        check(feed.status["following_module"][0] is False, "status: lane 0 no longer following")
        # and it follows again at the next request
        t6 = time.monotonic()
        for _ in range(3):
            mod.hold(2416.0e6)
            time.sleep(0.5)
        check(any(abs(cf - 2416.0e6) < 1 for cf in mod.cfs_since(t6)), "follows the module again at its next request (2416.0 MHz)")
        check("watchdog" not in text().lower() and core.poll() is None, "core alive, no watchdog")
    finally:
        core.terminate()
        try:
            rc = core.wait(timeout=15)
        except subprocess.TimeoutExpired:
            core.kill()
            rc = "killed"
        check(rc == 0, "core exits cleanly on SIGTERM (rc %s)" % rc)
        if fails:
            print(open(log, errors="replace").read()[-3000:])
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
