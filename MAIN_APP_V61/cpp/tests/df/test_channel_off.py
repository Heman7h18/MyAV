#!/usr/bin/env python3
"""Lane OFF (2026-12-01, user: "CH4 should be completely off"; CH4 = lane 2 since the FPGA naming, docs/NAMING.md): --off L = the radio
opens and reads NO monitoring stream for that lane (a --disable lane still streamed 1 MS/s). The core's own code on the test radio (lane 2 --off):
  1. core log: lane 2 OFF, and the radio's streams are the other three only
  2. status (lane order): off [F,F,T,F], disabled [F,F,T,F]
  3. the other lanes still deliver entries to their modules (lanes 0, 1, 3)
  4. lane 2 delivers nothing to its module (a client connected there gets no entry)
  5. ENABLE 2 is refused (needs the settings + a restart), DISABLE/ENABLE of lane 0 still works
  6. --off on all four lanes is refused at start
    python3 tests/df/test_channel_off.py
"""
import json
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
LANE_PORT_OFFSET = [0, 1, 3, 2]    # module buffer port = base + this (lane 0 5301, 1 5302, 2 5304, 3 5303: protocol.hpp)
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


class Client:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.s.sendall(b"MODH" + b"offtest".ljust(28, b"\0"))
        h = b""
        while len(h) < 20:
            h += self.s.recv(20 - len(h))
        self.n = 0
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
                if self.recv(4) != b"MONB":
                    return
                _, n = struct.unpack("<dI", self.recv(12))
                self.recv(n * 8)
                self.n += 1
                self.s.sendall(b"R")
        except (OSError, EOFError):
            return


def main():
    tmp = tempfile.mkdtemp(prefix="choff_")
    base, feedp = free_port(), free_port()
    log = os.path.join(tmp, "core.log")
    text = lambda: open(log, errors="replace").read()
    # 6. all four off: refused
    bad = subprocess.run([CORE, "--module-port", str(free_port()), "--feed-port", str(free_port()), "--results", tmp,
                          "--off", "0", "--off", "1", "--off", "2", "--off", "3"], capture_output=True, text=True, timeout=30)
    check(bad.returncode == 2 and "at least one lane must stay on" in bad.stderr, "--off on all four lanes is refused (rc %d)" % bad.returncode)
    core = subprocess.Popen([CORE, "--module-port", str(base), "--feed-port", str(feedp), "--results", tmp, "--off", "2"],
                            stdout=open(log, "w"), stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if "[hb]" in text():
                break
            time.sleep(0.2)
        check("lane 2 OFF (--off)" in text(), "core: lane 2 OFF at the start")
        check("module buffer on 127.0.0.1:%d" % (base + LANE_PORT_OFFSET[2]) in text(), "lane 2's module port still listens (a module may connect and wait)")
        clients = [Client(base + LANE_PORT_OFFSET[l]) for l in range(4)]      # clients[l] = lane l
        feed = socket.create_connection(("127.0.0.1", feedp), timeout=5)
        status, b, t = None, b"", time.time()
        while time.time() - t < 8 and status is None:
            b += feed.recv(1 << 20)
            *lines, b = b.split(b"\n")
            for l in lines:
                try:
                    o = json.loads(l)
                except ValueError:
                    continue
                if o.get("type") == "status":
                    status = o
        check(status and status.get("off") == [False, False, True, False], "status off = %s" % (status or {}).get("off"))
        check(status and status.get("disabled") == [False, False, True, False], "status disabled = %s" % (status or {}).get("disabled"))
        feed.sendall(b"ENABLE 2\n")
        time.sleep(3)
        check([c.n > 0 for c in clients] == [True, True, False, True], "entries per lane: %s (lane 2 must be 0)" % [c.n for c in clients])
        check("lane 2 is OFF (no radio stream): ENABLE refused" in text(), "ENABLE 2 refused (log)")
        feed.sendall(b"DISABLE 0\n")
        time.sleep(1)
        n1 = clients[0].n
        time.sleep(2)
        check(clients[0].n - n1 <= 2, "DISABLE 0 still works (lane 0 entries +%d in 2 s)" % (clients[0].n - n1))
        feed.sendall(b"ENABLE 0\n")
        time.sleep(1)
        n1 = clients[0].n
        time.sleep(2)
        check(clients[0].n - n1 > 2, "ENABLE 0 works (lane 0 entries +%d in 2 s)" % (clients[0].n - n1))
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
            print(text()[-2500:])
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
