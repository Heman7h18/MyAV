#!/usr/bin/env python3
"""Short gated bursts reach the core and the modules (2026-12-03; hardware: 400 lane 0 looks where the host saw channel 0 but
the core got nothing). The core's real code (mon_scheduler with V6Radio) against the stand-in host, which sends ONE short
message per on period on every lane (--burst): 1000 samples at the lane's channel 0 rate = 500 after V6Radio's / 2, less
than the core's 2 ms chunk on lanes 0 and 2 (2000 samples at 1 MS/s). Before the fix those lanes never had an ACTIVE look.
  A. bursts every 137 ms (shorter than any dwell: every look holds one): lanes 0 and 2 have ACTIVE looks of whole bursts,
     lane 2's module receives them, every entry holds whole bursts
  B. one burst every 2 s, silence in between (review 2026-12-03): each burst reaches lane 2's module within 250 ms, as its
     own entry of 500 samples, also when no further sample follows it
  C. lane 2 pinned on one band (no retunes, so nothing is dropped on purpose): the module receives exactly the bursts the
     host sent (none lost, none duplicated)
    python3 tests/v6/test_short_bursts.py
"""
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
CORE = os.path.join(APP, "cpp", "build", "mon_scheduler")
FAKE = os.path.join(APP, "cpp", "tests", "v6", "fake_rx_channelize_v6.py")
LANE_PORT_OFFSET = [0, 1, 3, 2]
RATES = ["--lane0-rate", "1e6", "--lane1-rate", "200000", "--lane2-rate", "1e6", "--lane3-rate", "1e6"]
fails = []


def check(ok, what):
    print("  [%s] %s" % ("PASS" if ok else "FAIL", what), flush=True)
    if not ok:
        fails.append(what)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def free_block(k, avoid=()):
    """k consecutive free TCP ports on 127.0.0.1 (the module buffers and the IQ ports are base + offset)"""
    import random
    for _ in range(200):
        base = random.randint(20000, 60000 - k)
        if any(p in avoid for p in range(base, base + k)):
            continue
        socks = []
        try:
            for p in range(base, base + k):
                t = socket.socket(); t.bind(("127.0.0.1", p)); socks.append(t)
            return base
        except OSError:
            continue
        finally:
            for t in socks:
                t.close()
    raise RuntimeError("no %d consecutive free ports" % k)


class Module:
    """MODH client on one lane buffer: every entry's arrival time and size."""
    def __init__(self, port):
        self.entries = []                                   # (epoch seconds, n samples)
        self.s = None
        threading.Thread(target=self.run, args=(port,), daemon=True).start()

    def recv(self, k):
        b = b""
        while len(b) < k:
            c = self.s.recv(k - len(b))
            if not c:
                raise EOFError
            b += c
        return b

    def run(self, port):
        for _ in range(100):
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=60)
                break
            except OSError:
                time.sleep(0.2)
        try:
            self.s.sendall(b"MODH" + b"burst_test".ljust(28, b"\0"))
            self.recv(20)                                   # StreamHello
            self.s.sendall(b"R" * 200)
            while True:
                if self.recv(4) != b"MONB":
                    return
                _, n = struct.unpack("<dI", self.recv(12))
                self.recv(n * 8)
                self.entries.append((time.time(), n))
                self.s.sendall(b"R")
        except (OSError, EOFError):
            return


def run(name, fake_args, core_args, secs):
    """the stand-in host + the core + a module on lane 2 for secs; returns (core log, fake log, module, epoch of the stop)"""
    tmp = tempfile.mkdtemp(prefix="burst_%s_" % name)
    base = free_block(4)                                    # module buffers: base + 0..3
    iq = free_block(16, range(base, base + 4))              # IQ: 4 lanes x 4 channels
    used = set(range(base, base + 4)) | set(range(iq, iq + 16))
    ctl, meta, feed = [free_block(1, used | {x}) for x in (0, 1, 2)]
    flog = os.path.join(tmp, "fake.log")
    fake = subprocess.Popen([sys.executable, FAKE, "--ctl", str(ctl), "--meta", str(meta), "--iq", str(iq), "--secs", str(secs + 30)]
                            + fake_args, stdout=open(flog, "w"), stderr=subprocess.STDOUT)
    time.sleep(1.0)
    log = os.path.join(tmp, "core.log")
    core = subprocess.Popen([CORE, "--v6-ctl", "tcp://127.0.0.1:%d" % ctl, "--v6-meta", "tcp://127.0.0.1:%d" % meta,
                             "--v6-iq-base", str(iq), "--module-port", str(base), "--feed-port", str(feed), "--results", tmp]
                            + RATES + core_args, stdout=open(log, "w"), stderr=subprocess.STDOUT)
    try:
        mod = Module(base + LANE_PORT_OFFSET[2])
        time.sleep(secs)
        t_stop = time.time()
        text = open(log, errors="replace").read()
        check(core.poll() is None and "fatal" not in text, "%s: core alive, no fatal" % name)
    finally:
        core.send_signal(signal.SIGINT)
        try:
            rc = core.wait(timeout=15)
        except subprocess.TimeoutExpired:
            core.kill(); rc = -9
        check(rc == 0, "%s: core exits cleanly on SIGINT (rc %s)" % (name, rc))
        fake.terminate()
        fake.wait(timeout=10)
    return open(log, errors="replace").read(), open(flog, errors="replace").read(), mod, t_stop


def bursts(fake_text, lane):
    return [float(t) for t in re.findall(r"^BURST %d \S+ (\S+)" % lane, fake_text, re.M)]


def main():
    print("== A: a burst every 137 ms")
    text, ftext, mod, _ = run("A", ["--burst", "1000", "--on", "0.02", "--off", "0.117"], [], 20)
    for lane in (0, 2):
        got = [int(x) for x in re.findall(r"^\[ACTIVE\] lane %d .*core got (\d+)" % lane, text, re.M)]
        check(len(got) >= 5, "A: lane %d ACTIVE looks with short bursts (%d)" % (lane, len(got)))
        check(bool(got) and all(g % 500 == 0 and 500 <= g <= 2000 for g in got),
              "A: lane %d core got whole bursts of 500 samples per ACTIVE look, 1-4 per look (%s)" % (lane, got[:8]))
    sizes = [n for _, n in mod.entries]
    check(len(sizes) > 0, "A: lane 2's module received the bursts (%d entries, %d samples)" % (len(sizes), sum(sizes)))
    check(all(n % 500 == 0 for n in sizes), "A: every lane 2 entry holds whole bursts (sizes %s)" % sorted(set(sizes)))

    print("== B: one burst every 2 s, silence in between")
    text, ftext, mod, t_stop = run("B", ["--burst", "1000", "--on", "0.02", "--off", "1.98"], [], 24)
    t0 = mod.entries[0][0] - 0.3 if mod.entries else 1e18
    sent = [t for t in bursts(ftext, 2) if t0 <= t <= t_stop - 1.0]
    lat = []
    for t in sent:
        e = [te for te, n in mod.entries if t <= te <= t + 1.0]
        lat.append(round(e[0] - t, 3) if e else None)
    hit = [x for x in lat if x is not None]
    # a burst that falls into one of lane 2's retunes is dropped on purpose (old or new LO unknown): most must arrive, and
    # every one that arrives does so within 250 ms, as its own 500-sample entry
    check(len(sent) >= 6 and len(hit) >= len(lat) - 2, "B: bursts reached the module, at most 2 lost to retunes (%d of %d)" % (len(hit), len(lat)))
    check(bool(hit) and max(hit) <= 0.2, "B: each delivered burst reached the module within 200 ms of being sent (s: %s)" % hit)
    check(bool(mod.entries) and all(n == 500 for _, n in mod.entries),
          "B: each burst is its own entry of 500 samples (sizes %s)" % sorted(set(n for _, n in mod.entries)))

    print("== C: lane 2 pinned (no retunes), a burst every 0.5 s")
    text, ftext, mod, t_stop = run("C", ["--burst", "1000", "--on", "0.02", "--off", "0.48"], ["--pin", "2=S 2700-3100"], 16)
    t0 = mod.entries[0][0] - 0.3 if mod.entries else 1e18
    sent = [t for t in bursts(ftext, 2) if t0 <= t <= t_stop - 1.0]
    check(len(sent) >= 20, "C: the host sent %d bursts on lane 2 in the window" % len(sent))
    # exact: every burst sent in the window has an entry within 300 ms, and the entries between the first and the last of
    # those bursts (+300 ms) are exactly as many samples as the bursts sent (none lost, none duplicated)
    matched = sum(1 for t in sent if any(t <= te <= t + 0.2 for te, _ in mod.entries))
    got = sum(n for te, n in mod.entries if sent and sent[0] <= te <= sent[-1] + 0.2)
    check(matched == len(sent), "C: every burst sent reached the module within 200 ms (%d of %d)" % (matched, len(sent)))
    check(got == 500 * len(sent), "C: the module got exactly the samples sent, none lost or duplicated (got %d, sent %d x 500)" % (got, len(sent)))
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
