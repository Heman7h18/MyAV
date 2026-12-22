"""End-to-end tests of the Freq Scheduler (build/df_scheduler_test, test-pattern radio).

Python plays the module(s), the AoA and the Dashboard UI over real TCP, and checks the
cycle flow the AoA module expects (AOA/original/SCHEDULER_INTEGRATION.md): CycleStart, scan period
(frames 1-3 over all frequencies), P3 per frequency, track period (each ID once), repeat. The "AoA" here is a test stand-in: the AZ/EL values it returns are chosen by
the test only to check they arrive unchanged at the module and the UI. They are not results.
"""
import json
import math
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import df_packets as dp  # noqa: E402

BIN = os.path.join(HERE, "..", "..", "build", "df_scheduler_test")

SCAN_SAMPLES, TRACK_SAMPLES = 4096, 1024
VEL = 27.5                                  # target velocity (m/s) the test module sends
BASE_CFG = {
    "module_port": 0, "aoa_port": 0, "sub_port": 0,   # 0 = any free port
    "bw_hz": 5e6, "gain_db": 30, "scan_cycles": 3, "threshold_db": 10, "ant_mask": "0xF",
    "scan_samples": SCAN_SAMPLES, "track_samples": TRACK_SAMPLES, "request_cycles": 1,
    "max_freqs": 4, "t_revisit_s": 0,
    "p3_timeout_s": 2, "p4_timeout_s": 1, "max_attempts": 3,
}


def pattern(n_ant, n):
    """Same formula as TestPatternRadio in tests/df_scheduler_test.cpp."""
    k = np.arange(n)
    rows = [(1 + 0.1 * a) * np.exp(1j * (2 * np.pi * (k % 100) / 100.0 + a * np.pi / 4)) for a in range(n_ant)]
    return np.array(rows, dtype=np.complex64)


class Sched:
    """Runs the scheduler test bench and collects its log."""

    def __init__(self, cfg_over=None, args=()):
        cfg = dict(BASE_CFG, **(cfg_over or {}))
        self.cfg_file = tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False)
        self.cfg_file.write("".join(f"{k} = {v}\n" for k, v in cfg.items()))
        self.cfg_file.close()
        self.p = subprocess.Popen([BIN, "--config", self.cfg_file.name, *args],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.lines, self.lock = [], threading.Lock()
        threading.Thread(target=self._pump, daemon=True).start()
        ready = self.p.stdout.readline().split()
        if not ready or ready[0] != "READY":
            raise RuntimeError("scheduler did not start: " + self.log())
        self.module_port, self.aoa_port, self.sub_port = map(int, ready[1:4])
        self.status_port = int(ready[4]) if len(ready) > 4 else -1   # DF plan 2026-12-21 (-1 = off)

    def _pump(self):
        for line in self.p.stderr:
            with self.lock:
                self.lines.append(line.rstrip())

    def log(self):
        with self.lock:
            return "\n".join(self.lines)

    def wait_log(self, pattern, timeout=5.0, count=1):
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                n = sum(1 for l in self.lines if re.search(pattern, l))
            if n >= count:
                return
            time.sleep(0.02)
        raise AssertionError(f"log never showed {pattern!r} x{count}\n--- log ---\n{self.log()}")

    def tunes(self, after=None):
        """CFs (MHz) the test radio was tuned to, in order; only after the first line matching `after`."""
        with self.lock:
            lines = list(self.lines)
        if after:
            i = next(k for k, l in enumerate(lines) if re.search(after, l))
            lines = lines[i + 1:]
        return [float(m.group(1)) for l in lines if (m := re.search(r"test radio: tune ([\d.]+) MHz", l))]

    def has_log(self, pattern):
        with self.lock:
            return any(re.search(pattern, l) for l in self.lines)

    def connect(self, port):
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        return s

    def close(self):
        if self.p.poll() is None:
            self.p.terminate()          # SIGTERM, then wait: clean stop
            try:
                self.p.wait(5)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.p.stdout.close()
        self.p.stderr.close()
        os.unlink(self.cfg_file.name)
        return self.p.returncode


def recv(sock, timeout=5.0):
    sock.settimeout(timeout)
    p = dp.recv_packet(sock)
    if p is None:
        raise AssertionError("connection closed")
    return p


def nothing_arrives(sock, wait=0.3):
    sock.settimeout(wait)
    try:
        data = sock.recv(1)
        return data == b""        # closed counts as nothing
    except socket.timeout:
        return True


F1, F2 = 2.437e9, 915e6      # two test frequencies


class E2E(unittest.TestCase):
    def setUp(self):
        self.s = None
        self.socks = []

    def tearDown(self):
        for so in self.socks:
            so.close()
        if self.s:
            rc = self.s.close()
            self.assertEqual(rc, 0, "scheduler did not exit cleanly on SIGTERM\n" + self.s.log())

    # ---------------------------------------------------------------- helpers
    def start(self, cfg=None, args=()):
        self.s = Sched(cfg, args)
        return self.s

    def conn(self, port):
        so = self.s.connect(port)
        self.socks.append(so)
        return so

    def request(self, cf=F1, src=dp.SRC_DRONE, vel=VEL, sock=None):
        m = sock or self.conn(self.s.module_port)
        dp.send_packet(m, dp.ModuleRequest(cf, src, vel))
        return m

    def assert_velocity(self, got, want, where):
        if math.isnan(want):
            self.assertTrue(math.isnan(got), f"{where}: velocity must stay null, got {got}")
        else:
            self.assertEqual(got, want, f"{where}: velocity must be the module's value")

    def cycle_start(self, aoa, no, cfs):
        """Guide rule 1: every cycle starts with CycleStart listing its frequencies."""
        p = recv(aoa)
        self.assertEqual(p.hdr.type, dp.TYPE_CYCLE_START, f"expected CycleStart, got {dp.TYPE_NAMES[p.hdr.type]}")
        self.assertEqual((p.body.cycle_no, p.body.cf_hz), (no, list(cfs)))

    def scan(self, aoa, slots):
        """Scan period. slots = [(req_id, cf, src, vel)] in cycle order. Guide rule 2/3: frame 1 of every
        frequency, then frame 2 of every frequency, then frame 3; exactly 3 per frequency."""
        last_t = -1
        for frame in (1, 2, 3):
            for req_id, cf, src, vel in slots:
                p = recv(aoa)
                self.assertEqual(p.hdr.type, dp.TYPE_P2, f"expected P2, got {dp.TYPE_NAMES[p.hdr.type]}")
                b = p.body
                self.assertEqual((p.hdr.req_id, b.cf_hz, b.src, b.cycle, b.ant_mask, b.n_ant),
                                 (req_id, cf, src, frame, 0xF, 4))
                self.assertEqual(b.n_samples, SCAN_SAMPLES)
                self.assertEqual(b.samp_rate_hz, 6.25e6)
                self.assert_velocity(b.velocity, vel, f"P2 frame {frame}")
                np.testing.assert_allclose(b.iq, pattern(4, SCAN_SAMPLES), atol=1e-5)
                self.assertGreater(p.hdr.time_ns, last_t)   # radio time moves forward
                last_t = p.hdr.time_ns

    def track_reply(self, aoa, req_id, cf, source, az, el, vel=VEL):
        """Steps 7-10: expect P4 with AZ/EL null for `source` on `cf`, answer with az/el."""
        p = recv(aoa)
        self.assertEqual(p.hdr.type, dp.TYPE_P4, f"expected P4, got {dp.TYPE_NAMES[p.hdr.type]}")
        b = p.body
        self.assertEqual((p.hdr.req_id, b.cf_hz, b.source_no), (req_id, cf, source))
        self.assertTrue(math.isnan(b.az_deg) and math.isnan(b.el_deg), "AZ/EL must be null")
        self.assert_velocity(b.velocity, vel, f"P4 S{source}")
        self.assertEqual((b.n_ant, b.n_samples), (4, TRACK_SAMPLES))
        np.testing.assert_allclose(b.iq, pattern(4, TRACK_SAMPLES), atol=1e-5)
        b.az_deg, b.el_deg = az, el
        b.iq = b.iq[:, :0]
        dp.send_packet(aoa, b, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns)
        return p

    def expect_result(self, sock, req_id, source, az, el):
        p = recv(sock)
        self.assertEqual(p.hdr.type, dp.TYPE_P4)
        self.assertEqual(p.hdr.req_id, req_id)
        self.assertEqual((p.body.source_no, p.body.az_deg, p.body.el_deg), (source, az, el))
        self.assertEqual(p.body.n_samples, 0, "modules/UI get the result without IQ")

    def one_cycle(self, aoa, mod, no=1, req_id=1, cf=F1, sources=(1,), vel=VEL):
        """A whole single-frequency cycle; every source answered with az = 10*S, el = 100 + S."""
        self.cycle_start(aoa, no, [cf])
        self.scan(aoa, [(req_id, cf, dp.SRC_DRONE, vel)])
        dp.send_packet(aoa, dp.P3(cf, list(sources)), req_id=req_id)
        for s in sources:
            self.track_reply(aoa, req_id, cf, s, 10.0 * s, 100.0 + s, vel)
            self.expect_result(mod, req_id, s, 10.0 * s, 100.0 + s)

    # ---------------------------------------------------------------- the cycle (guide sections 1, 6)
    def test_full_cycle_12_steps(self):
        self.start()
        aoa = self.conn(self.s.aoa_port)
        ui = self.conn(self.s.sub_port)
        self.s.wait_log(r"sub connected")
        mod = self.request()                                            # step 1
        self.cycle_start(aoa, 1, [F1])                                  # rule 1
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])                    # steps 2-4, rule 2
        dp.send_packet(aoa, dp.P3(F1, [3, 1, 3]), req_id=1)             # step 5
        self.s.wait_log(r"step 6: cycle 1 priority S3@.* > S1@")        # step 6, duplicates removed
        answers = {3: (10.5, 92.0), 1: (250.25, 140.0)}
        for src in (3, 1):                                              # rule 4: each ID once
            self.track_reply(aoa, 1, F1, src, *answers[src])            # steps 7-10
            self.expect_result(mod, 1, src, *answers[src])              # step 11
            self.expect_result(ui, 1, src, *answers[src])               # step 12
        self.s.wait_log(r"cycle 1 end: track period done")
        self.s.wait_log(r"req_id=1 finished: 1 cycle\(s\) done")
        self.assertTrue(nothing_arrives(aoa), "each ID only once, and no further cycle")
        self.assertEqual(self.s.tunes(), [F1 / 1e6], "one CF: tuned once, no retune for the same CF")
        if os.environ.get("DF_SHOW_LOG"):
            print("\n" + self.s.log())
        for step in range(1, 13):
            self.assertTrue(self.s.has_log(rf"step {step}:"), f"step {step} missing from the log")

    def test_cycles_repeat_fresh(self):
        """Guide rule 5: the next cycle starts fresh: CycleStart again, scan frames 1-3 again."""
        self.start({"request_cycles": 3})
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.one_cycle(aoa, mod, no=1, sources=(1, 2))
        self.one_cycle(aoa, mod, no=2, sources=(1,))
        self.one_cycle(aoa, mod, no=3, sources=(2,))
        self.s.wait_log(r"req_id=1 finished: 3 cycle\(s\) done")
        self.assertTrue(nothing_arrives(aoa))

    def test_two_frequencies_interleave(self):
        """Rule 2: frames interleave over the frequencies; track rank by rank (S1s first)."""
        self.start()
        m1 = self.request(F1, dp.SRC_DRONE)
        m2 = self.request(F2, dp.SRC_TERRESTRIAL, dp.NULL)
        self.s.wait_log(r"req_id=2 CF")
        aoa = self.conn(self.s.aoa_port)                     # both join the same cycle
        self.cycle_start(aoa, 1, [F1, F2])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL), (2, F2, dp.SRC_TERRESTRIAL, dp.NULL)])
        dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=1)
        dp.send_packet(aoa, dp.P3(F2, [1]), req_id=2)
        self.track_reply(aoa, 1, F1, 1, 11.0, 101.0)
        self.track_reply(aoa, 2, F2, 1, 21.0, 121.0, vel=dp.NULL)
        self.track_reply(aoa, 1, F1, 2, 12.0, 102.0)
        self.expect_result(m1, 1, 1, 11.0, 101.0)
        self.expect_result(m1, 1, 2, 12.0, 102.0)
        self.expect_result(m2, 2, 1, 21.0, 121.0)
        self.assertTrue(nothing_arrives(m2), "a module gets only its own frequency's results")
        self.s.wait_log(r"cycle 1 end: track period done")
        a, b = F1 / 1e6, F2 / 1e6
        self.assertEqual(self.s.tunes(), [a, b, a, b, a, b] + [a, b, a],
                         "radio tuned frame by frame over both CFs, then S1@F1, S1@F2, S2@F1")

    def test_same_cf_shares_one_slot(self):
        """Rule 6 / AoA keys by frequency: two requests for one CF = one frequency in the cycle."""
        self.start()
        m1 = self.request(F1, dp.SRC_DRONE)
        m2 = self.request(F1, dp.SRC_TERRESTRIAL)
        self.s.wait_log(r"req_id=2 CF")
        aoa = self.conn(self.s.aoa_port)
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])         # exactly 3 P2 for that CF
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        self.track_reply(aoa, 1, F1, 1, 33.0, 133.0)
        self.expect_result(m1, 1, 1, 33.0, 133.0)
        self.expect_result(m2, 2, 1, 33.0, 133.0)            # with its own req_id

    def test_max_freqs_waits_for_a_later_cycle(self):
        self.start({"max_freqs": 1})
        m1 = self.request(F1)
        m2 = self.request(F2)
        self.s.wait_log(r"req_id=2 CF")
        aoa = self.conn(self.s.aoa_port)
        self.one_cycle(aoa, m1, no=1, req_id=1, cf=F1)
        self.one_cycle(aoa, m2, no=2, req_id=2, cf=F2)

    def test_t_revisit_spacing(self):
        """Rule 3: frames start at least t_revisit_s apart."""
        self.start({"t_revisit_s": 0.4})
        aoa = self.conn(self.s.aoa_port)
        self.request()
        self.cycle_start(aoa, 1, [F1])
        t = []
        for _ in range(3):
            recv(aoa)
            t.append(time.monotonic())
        self.assertGreater(t[1] - t[0], 0.3)
        self.assertGreater(t[2] - t[1], 0.3)

    def test_waits_for_aoa(self):
        self.start()
        self.request()
        self.s.wait_log(r"step 1: module request req_id=1")
        time.sleep(0.3)
        self.assertFalse(self.s.has_log(r"cycle 1 start"), "must not scan without an AoA")
        aoa = self.conn(self.s.aoa_port)
        self.cycle_start(aoa, 1, [F1])

    # ---------------------------------------------------------------- AoA answers
    def test_p3_timeout_skips_that_frequency(self):
        self.start()
        m1 = self.request(F1)
        self.request(F2)
        self.s.wait_log(r"req_id=2 CF")
        aoa = self.conn(self.s.aoa_port)
        self.cycle_start(aoa, 1, [F1, F2])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL), (2, F2, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)        # no P3 for F2
        self.s.wait_log(r"req_id=2 no P3 from AoA within", timeout=4)
        self.track_reply(aoa, 1, F1, 1, 5.0, 95.0)
        self.expect_result(m1, 1, 1, 5.0, 95.0)
        self.s.wait_log(r"cycle 1 end: track period done")

    def test_p4_timeout_skips_source(self):
        self.start()
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=1)
        p = recv(aoa)
        self.assertEqual(p.body.source_no, 1)                # AoA never answers S1
        self.s.wait_log(r"no P4 for S1 within", timeout=3)
        self.track_reply(aoa, 1, F1, 2, 7.0, 98.0)
        self.expect_result(mod, 1, 2, 7.0, 98.0)
        self.s.wait_log(r"cycle 1 end: track period done")

    def test_no_sources(self):
        self.start()
        aoa = self.conn(self.s.aoa_port)
        self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, []), req_id=1)
        self.s.wait_log(r"cycle 1 end: AoA found no sources")
        self.s.wait_log(r"req_id=1 finished: 1 cycle\(s\) done")
        self.assertTrue(nothing_arrives(aoa))

    def test_unexpected_answers_ignored(self):
        self.start()
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        recv(aoa)                                            # frame 1 only
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)        # before frame 3: not expected
        self.s.wait_log(r"P3 req_id=1 not expected now")
        recv(aoa), recv(aoa)                                 # frames 2, 3
        dp.send_packet(aoa, dp.P3(F1, [9]), req_id=99)       # wrong req_id
        self.s.wait_log(r"P3 req_id=99 not expected now")
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        p = recv(aoa)
        dp.send_packet(aoa, dp.P4(source_no=4, ant_mask=0, az_deg=5.0, el_deg=5.0), req_id=1)   # wrong source
        self.s.wait_log(r"P4 req_id=1 S4 not expected now")
        b = p.body
        b.az_deg, b.el_deg, b.iq = 1.0, 91.0, b.iq[:, :0]
        dp.send_packet(aoa, b, req_id=1)
        self.expect_result(mod, 1, 1, 1.0, 91.0)

    # ---------------------------------------------------------------- failures
    def test_aoa_disconnect_restarts_fresh_cycle(self):
        self.start()
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.assertEqual(recv(aoa).body.cycle, 1)
        aoa.close()
        self.socks.remove(aoa)
        self.s.wait_log(r"cycle 1 end: stopped: AoA disconnected")
        aoa2 = self.conn(self.s.aoa_port)
        self.one_cycle(aoa2, mod, no=2)                      # fresh: CycleStart, frames from 1

    def test_request_dropped_after_max_attempts(self):
        self.start({"max_attempts": 2})
        self.request()
        for no in (1, 2):
            aoa = self.conn(self.s.aoa_port)
            self.cycle_start(aoa, no, [F1])
            aoa.close()
            self.socks.remove(aoa)
            self.s.wait_log(rf"cycle {no} end: stopped: AoA disconnected")
        self.s.wait_log(r"req_id=1 finished: dropped after 2 stopped cycles in a row")

    def test_second_aoa_refused(self):
        self.start()
        self.conn(self.s.aoa_port)
        self.s.wait_log(r"AoA connected")
        second = self.conn(self.s.aoa_port)
        self.s.wait_log(r"AoA connection from .* refused")
        self.assertEqual(second.recv(1), b"")

    def test_module_disconnect_skips_its_frequency(self):
        self.start({"scan_samples": 1 << 18})                # 42 ms captures: the disconnect lands mid-capture
        m1 = self.request(F1)
        m2 = self.request(F2)
        self.s.wait_log(r"req_id=2 CF")
        aoa = self.conn(self.s.aoa_port)
        self.cycle_start(aoa, 1, [F1, F2])
        recv(aoa)                                            # F1 frame 1
        m1.close()
        self.socks.remove(m1)
        self.s.wait_log(r"req_id=1 finished: module disconnected")
        seen = []
        while len([x for x in seen if x[0] == 2]) < 3:       # F2 still gets its 3 frames
            p = recv(aoa)
            seen.append((p.hdr.req_id, p.body.cycle))
        self.assertTrue(all(r == 2 for r, _ in seen[1:]), f"F1 must be skipped after its module left: {seen}")
        late = [f for f in self.s.tunes(after=r"req_id=1 finished: module disconnected") if f == F1 / 1e6]
        self.assertLessEqual(len(late), 1, "the radio must stop visiting F1 (at most one capture already in flight)")
        dp.send_packet(aoa, dp.P3(F2, [1]), req_id=2)
        self.track_reply(aoa, 2, F2, 1, 1.0, 90.0)
        self.expect_result(m2, 2, 1, 1.0, 90.0)

    def test_bad_requests_rejected(self):
        self.start()
        self.conn(self.s.aoa_port)
        self.request(0.0)
        self.request(7e9)
        self.request(float("nan"))
        self.request(vel=float("inf"))
        self.request(vel=float("-inf"))
        self.s.wait_log(r"rejected: bad CF", count=2)
        self.s.wait_log(r"rejected: bad velocity", count=2)
        self.s.wait_log(r"rejected: radio cannot tune to 7000.000000 MHz")
        time.sleep(0.2)
        self.assertFalse(self.s.has_log(r"cycle 1 start"))

    def test_garbage_closes_only_that_connection(self):
        self.start()
        aoa = self.conn(self.s.aoa_port)
        bad = self.conn(self.s.module_port)
        bad.sendall(b"HELLO THIS IS NOT A DF PACKET" + bytes(10))
        self.s.wait_log(r"module conn \d+ .* closed: bad packet: bad magic")
        dp.send_packet(self.conn(self.s.module_port), dp.P1(1e9, 1e6, 1, 1, 1))   # wrong type
        self.s.wait_log(r"modules may only send a module request")
        self.request()
        self.cycle_start(aoa, 1, [F1])

    def test_radio_error_stops_cycle_then_fresh_cycle(self):
        self.start(args=("--fail-capture", "2"))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.assertEqual(recv(aoa).body.cycle, 1)
        self.s.wait_log(r"cycle 1 end: radio error: test: capture failure requested")
        self.one_cycle(aoa, mod, no=2)

    def test_real_size_capture(self):
        """4 antennas x 1M samples per frame (33.6 MB P2): exercises partial TCP writes."""
        n = 1 << 20
        self.start({"scan_samples": n})
        aoa = self.conn(self.s.aoa_port)
        self.request()
        self.cycle_start(aoa, 1, [F1])
        want = pattern(4, n)
        for frame in (1, 2, 3):
            p = recv(aoa, timeout=20)
            self.assertEqual((p.hdr.req_id, p.body.cycle, p.body.n_samples), (1, frame, n))
            np.testing.assert_allclose(p.body.iq, want, atol=1e-5)

    def test_stuck_aoa_is_dropped(self):
        """An AoA that stops reading is disconnected instead of growing memory without limit."""
        n = 1 << 20
        self.start({"scan_samples": n, "max_out_bytes": 50e6})
        aoa = self.conn(self.s.aoa_port)
        aoa.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        self.request()                                  # AoA never reads
        self.s.wait_log(r"AoA conn \d+ .* closed: not reading its data", timeout=20)
        self.s.wait_log(r"cycle 1 end: stopped: AoA disconnected")

    def test_bad_config_refused(self):
        for text, msg in (("gain_db = loud\n", "bad number for gain_db"),
                          ("track_rounds = 10\n", "track_rounds was replaced by track_repeats"),
                          ("track_repeats = 0\nrequest_cycles = 0\n", "needs request_max_s > 0"),
                          ("t_track_s = -1\n", "t_track_s must be >= 0"),
                          ("scan_cycles = 2\n", "scan_cycles must be 3")):
            with tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False) as f:
                f.write(text)
            r = subprocess.run([BIN, "--config", f.name], capture_output=True, text=True, timeout=5)
            os.unlink(f.name)
            self.assertEqual(r.returncode, 2, text)
            self.assertIn(msg, r.stderr)


    # ---------------------------------------------------------------- the user's DF plan (2026-11-30)
    def answer_round(self, aoa, mod, req_id, cf, sources, round_no):
        """One track round: every source once; az = 10*S + round, el = 100 + S (test values, checked unchanged)."""
        for s in sources:
            az, el = 10.0 * s + round_no, 100.0 + s
            self.track_reply(aoa, req_id, cf, s, az, el)
            self.expect_result(mod, req_id, s, az, el)

    def test_plan_scan_once_then_tracking_repeats(self):
        """Plan: the scanning period runs ONCE (3 frames), then the tracking period repeats for the chosen sources;
        after track_repeats rounds a new scan starts (CycleStart, frames 1-3 again)."""
        self.start({"track_repeats": 3, "request_cycles": 2})
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        for cycle in (1, 2):
            self.cycle_start(aoa, cycle, [F1])
            self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
            dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=1)
            for rnd in range(3):                       # no P2 between the rounds: only P4
                self.answer_round(aoa, mod, 1, F1, (1, 2), rnd)
            self.s.wait_log(rf"cycle {cycle} end: track period done \(3 round\(s\)\): rescan")
        self.s.wait_log(r"req_id=1 finished: 2 cycle\(s\) done")
        self.assertTrue(nothing_arrives(aoa))
        self.assertEqual(self.s.tunes(), [F1 / 1e6], "same CF: tuned once for scans and all track rounds")

    def test_plan_track_round_spacing(self):
        """t_track_s: track rounds start at least this far apart."""
        self.start({"track_repeats": 3, "t_track_s": 0.4})
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        t = []
        for rnd in range(3):
            p = self.track_reply(aoa, 1, F1, 1, 10.0 + rnd, 101.0)
            t.append(time.time())
            self.expect_result(mod, 1, 1, 10.0 + rnd, 101.0)
        self.assertGreaterEqual(t[1] - t[0], 0.35)
        self.assertGreaterEqual(t[2] - t[1], 0.35)
        self.s.wait_log(r"cycle 1 end: track period done \(3 round\(s\)\): rescan")

    def test_plan_new_request_starts_new_scan(self):
        """Plan: a new module request ends the tracking (after the item in flight) and starts a new scanning period
        that includes the new CF."""
        self.start({"track_repeats": 0, "request_cycles": 0, "request_max_s": 60, "t_track_s": 0.3})
        aoa = self.conn(self.s.aoa_port)
        m1 = self.request(F1, dp.SRC_TERRESTRIAL)
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_TERRESTRIAL, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for rnd in range(2):                              # tracking repeats while nothing new arrives
            self.track_reply(aoa, 1, F1, 1, 10.0 + rnd, 101.0)
            self.expect_result(m1, 1, 1, 10.0 + rnd, 101.0)
        m2 = self.request(F2, dp.SRC_TERRESTRIAL)
        self.s.wait_log(r"cycle 1 end: track period done \(\d+ round\(s\)\): a new module request starts a new scanning period")
        p = recv(aoa)                                     # (a P4 may still have been in flight: answer it)
        if p.hdr.type == dp.TYPE_P4:
            b = p.body
            b.az_deg, b.el_deg, b.iq = 12.0, 101.0, b.iq[:, :0]
            dp.send_packet(aoa, b, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns)
            p = recv(aoa)
        self.assertEqual(p.hdr.type, dp.TYPE_CYCLE_START)
        self.assertEqual((p.body.cycle_no, p.body.cf_hz), (2, [F1, F2]))
        self.scan(aoa, [(1, F1, dp.SRC_TERRESTRIAL, VEL), (2, F2, dp.SRC_TERRESTRIAL, VEL)])
        m1.close(); m2.close()

    def test_plan_request_max_s(self):
        """request_max_s ends a request (at the end of a round), so DF can not keep the radio forever."""
        self.start({"track_repeats": 0, "request_cycles": 0, "request_max_s": 0.8, "t_track_s": 0.2})
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        rnd = 0
        while not self.s.has_log(r"request_max_s reached"):
            self.track_reply(aoa, 1, F1, 1, 10.0 + rnd, 101.0)
            self.expect_result(mod, 1, 1, 10.0 + rnd, 101.0)
            rnd += 1
            self.assertLess(rnd, 20, "request_max_s never ended the request")
            time.sleep(0.05)
        self.s.wait_log(r"req_id=1 finished: request_max_s reached")
        self.assertGreaterEqual(rnd, 2, "tracking repeated before the limit")
        self.assertTrue(nothing_arrives(aoa, 0.6))


    # ---------------------------------------------------------------- user 2026-11-30: lost -> rescan; no source -> end
    RULES = {"track_repeats": 0, "request_cycles": 0, "request_max_s": 60, "t_track_s": 0, "lost_after": 3,
             "end_on_no_source": 1}

    def test_rules_keep_tracking_no_periodic_rescan(self):
        """No rescan while the source keeps being found (12 rounds, only P4, no CycleStart/P2)."""
        self.start(self.RULES)
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for rnd in range(12):
            self.answer_round(aoa, mod, 1, F1, (1,), rnd)
        self.assertFalse(self.s.has_log(r"cycle 1 end"), "tracking must go on while the source is found")
        mod.close()
        self.s.wait_log(r"req_id=1 finished: module disconnected")

    def test_rules_lost_source_scans_again(self):
        """3 'not found' (AZ/EL null) in a row -> lost -> a new scanning period; 2 misses then a hit do not count."""
        self.start(self.RULES)
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        nan = float("nan")
        seq = [10.0, nan, nan, 11.0, nan, nan, nan]          # the 2 misses are reset by the hit; then 3 in a row
        for az in seq:
            self.track_reply(aoa, 1, F1, 1, az, nan if math.isnan(az) else 101.0)
            p = recv(mod)
            self.assertEqual(p.hdr.type, dp.TYPE_P4)
        self.s.wait_log(r"cycle 1 end: track period done \(7 round\(s\)\): S1@.* lost \(3 'not found' in a row\): new scanning period")
        self.cycle_start(aoa, 2, [F1])                        # scanned again
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])

    def test_rules_no_source_ends_request(self):
        """A scan without sources ends that request: back to monitoring (DF idle) - not scanned again.
        With two frequencies only the one without sources ends; the other is tracked."""
        self.start(self.RULES)
        m1 = self.request(F1, dp.SRC_TERRESTRIAL)              # both requests first, then the AoA: one cycle with both
        m2 = self.request(F2, dp.SRC_TERRESTRIAL)
        self.s.wait_log(r"req_id=2 .*joins the next cycle")
        aoa = self.conn(self.s.aoa_port)
        self.cycle_start(aoa, 1, [F1, F2])
        self.scan(aoa, [(1, F1, dp.SRC_TERRESTRIAL, VEL), (2, F2, dp.SRC_TERRESTRIAL, VEL)])
        dp.send_packet(aoa, dp.P3(F1, []), req_id=1)            # F1: nothing
        dp.send_packet(aoa, dp.P3(F2, [1]), req_id=2)           # F2: S1
        self.s.wait_log(r"req_id=1 finished: the scan found no source on")
        self.track_reply(aoa, 2, F2, 1, 20.0, 102.0)
        self.expect_result(m2, 2, 1, 20.0, 102.0)
        m2.close()
        self.s.wait_log(r"req_id=2 finished: module disconnected")
        self.s.wait_log(r"DF idle")
        self.assertTrue(nothing_arrives(aoa, 0.5), "no further scan after a scan without sources")


    def test_rules_signal_check_transmitter_off(self):
        """Signal check: the 'transmitter' goes off after the first track look (test radio --quiet-after 4: 3 scan frames
        + 1 track look loud). The quiet looks are NOT sent to the AoA and count as not found -> after 3: lost -> a new
        scan -> no source -> the request ends (DF idle)."""
        self.start(dict(self.RULES, lost_drop_db=10), args=("--quiet-after", "4"))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        self.track_reply(aoa, 1, F1, 1, 33.0, 101.0)                 # loud: a real answer
        self.expect_result(mod, 1, 1, 33.0, 101.0)
        self.s.wait_log(r"S1: NO SIGNAL in the track look .*counted as not found \(3 of 3 in a row\)")
        self.s.wait_log(r"cycle 1 end: track period done \(4 round\(s\)\): S1@.* lost \(3 'not found' in a row\)")
        p = recv(aoa)                                                 # no P4 for the quiet looks: next is the new scan
        self.assertEqual(p.hdr.type, dp.TYPE_CYCLE_START)
        for _ in range(3):
            self.assertEqual(recv(aoa).hdr.type, dp.TYPE_P2)
        dp.send_packet(aoa, dp.P3(F1, []), req_id=1)
        self.s.wait_log(r"req_id=1 finished: the scan found no source")
        self.s.wait_log(r"DF idle")
        self.assertTrue(nothing_arrives(mod, 0.3), "no angle made from noise reached the module")


    # ---------------------------------------------------------------- stage 2: the requested channel only (2026-11-30)
    CH = dict(RULES, channel_bw_terrestrial=12500, min_snr_db=10, scan_samples=4096, track_samples=4096)
    FS = 6.25e6                                        # the test radio runs bw_hz * 1.25
    IN_HZ = 2 * FS / 4096                              # 3051.76 Hz: exactly bin 2 (inside +-6.25 kHz)
    OUT_HZ = 64 * FS / 4096                            # 97.66 kHz: exactly bin 64 (outside)

    def test_channel_filter_keeps_only_the_channel(self):
        """A strong signal outside the channel (3x) is removed before the AoA; the channel's signal arrives unchanged."""
        self.start(self.CH, args=("--tones", "%r:1,%r:3" % (self.IN_HZ, self.OUT_HZ)))
        aoa = self.conn(self.s.aoa_port)
        self.request(F1, dp.SRC_TERRESTRIAL)
        p = recv(aoa)
        self.assertEqual(p.hdr.type, dp.TYPE_CYCLE_START)
        p = recv(aoa)
        self.assertEqual(p.hdr.type, dp.TYPE_P2)
        X = np.fft.fft(p.body.iq, axis=1)
        pw = (np.abs(X) ** 2).sum(axis=0)
        self.assertGreater(pw[2] / pw[64], 1e6, "the out-of-channel tone must be gone")
        k = np.arange(4096)
        want = np.exp(1j * (2 * np.pi * 2 * k / 4096)) * np.exp(1j * np.arange(4)[:, None] * np.pi / 4)
        np.testing.assert_allclose(p.body.iq, want, atol=0.02)   # the channel signal (antenna phases kept), noise in +-6 kHz only
        self.s.wait_log(r"channel 2437\.000000 MHz \+-6\.25 kHz: SNR [4-9][0-9]\.[0-9] dB, signal at \+3052 Hz; strongest in the "
                        r"6\.2 MHz capture: \+97\.7 kHz")

    def test_channel_no_signal_in_scan_ends_request(self):
        """Only an out-of-channel signal: the scan has no channel signal -> even if the AoA reports a source the request
        ends (back to monitoring) and nothing is tracked."""
        self.start(self.CH, args=("--tones", "%r:3" % self.OUT_HZ))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request(F1, dp.SRC_TERRESTRIAL)
        self.assertEqual(recv(aoa).hdr.type, dp.TYPE_CYCLE_START)
        for _ in range(3):
            self.assertEqual(recv(aoa).hdr.type, dp.TYPE_P2)
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)             # the AoA "finds" something (the other signal)
        self.s.wait_log(r"no signal in the channel during the scan .*the AoA's 1 source\(s\) are not the requested radio")
        self.s.wait_log(r"req_id=1 finished: the scan found no source")
        self.s.wait_log(r"DF idle")
        self.assertTrue(nothing_arrives(aoa, 0.5), "nothing tracked")
        self.assertTrue(nothing_arrives(mod, 0.2), "no angle to the module")

    def test_channel_radio_off_while_tracking(self):
        """The radio goes off after the first track look (--quiet-after 4): channel NO SIGNAL x3 -> lost -> new scan ->
        no channel signal -> the request ends. No angle from noise reaches the module."""
        self.start(self.CH, args=("--tones", "%r:1" % self.IN_HZ, "--quiet-after", "4"))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request(F1, dp.SRC_TERRESTRIAL)
        self.assertEqual(recv(aoa).hdr.type, dp.TYPE_CYCLE_START)
        for _ in range(3):
            self.assertEqual(recv(aoa).hdr.type, dp.TYPE_P2)
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        p = recv(aoa)
        self.assertEqual(p.hdr.type, dp.TYPE_P4)
        b = p.body
        b.az_deg, b.el_deg, b.iq = 45.0, 100.0, b.iq[:, :0]
        dp.send_packet(aoa, b, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns)
        self.expect_result(mod, 1, 1, 45.0, 100.0)
        self.s.wait_log(r"NO SIGNAL in the channel \(SNR .* < 10\.0 dB\).*\(3 of 3 in a row\)")
        self.s.wait_log(r"lost \(3 'not found' in a row\): new scanning period")
        self.assertEqual(recv(aoa).hdr.type, dp.TYPE_CYCLE_START)
        for _ in range(3):
            self.assertEqual(recv(aoa).hdr.type, dp.TYPE_P2)
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        self.s.wait_log(r"req_id=1 finished: the scan found no source")
        self.assertTrue(nothing_arrives(mod, 0.3))


    # ---------------------------------------------------------------- user 2026-11-30: "after 10 cycles back to monitoring"
    def test_answers_ten_then_monitoring(self):
        """request_track_answers = 10: scan once, 10 track answers, then the request ends and DF is idle (monitoring)."""
        self.start(dict(self.RULES, request_track_answers=10))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for rnd in range(10):
            self.answer_round(aoa, mod, 1, F1, (1,), rnd)
        self.s.wait_log(r"cycle 1 end: track period done \(10 round\(s\)\): 10 track answers delivered")
        self.s.wait_log(r"req_id=1 finished: 10 track answers delivered: back to monitoring")
        self.s.wait_log(r"DF idle")
        self.assertTrue(nothing_arrives(aoa, 0.5), "no 11th track look")

    def test_answers_misses_do_not_count(self):
        """Misses do not count; a lost source scans again and the count goes on (2 + lost + 2 = 4)."""
        self.start(dict(self.RULES, request_track_answers=4))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        nan = float("nan")
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for az in (10.0, 11.0, nan, nan, nan):
            self.track_reply(aoa, 1, F1, 1, az, nan if math.isnan(az) else 101.0)
            recv(mod)
        self.s.wait_log(r"cycle 1 end: .*lost \(3 'not found' in a row\): new scanning period")
        self.cycle_start(aoa, 2, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for rnd in range(2):
            self.answer_round(aoa, mod, 1, F1, (1,), rnd)
        self.s.wait_log(r"req_id=1 finished: 4 track answers delivered")
        self.assertTrue(nothing_arrives(aoa, 0.5))


    # ---------------------------------------------------------------- user 2026-11-30: "don't rescan, back to monitoring"
    def test_lost_no_rescan_back_to_monitoring(self):
        """lost_rescan = 0: 3 'not found' in a row -> the request ends, DF idle, NO new scan."""
        self.start(dict(self.RULES, lost_rescan=0, request_track_answers=10))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request()
        nan = float("nan")
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for az in (10.0, nan, nan, nan):
            self.track_reply(aoa, 1, F1, 1, az, nan if math.isnan(az) else 101.0)
            recv(mod)
        self.s.wait_log(r"S1@.* lost \(3 'not found' in a row\): no longer tracked \(no rescan\)")
        self.s.wait_log(r"req_id=1 finished: source lost on .*back to monitoring")
        self.s.wait_log(r"cycle 1 end: track period done \(4 round\(s\)\): every source lost: back to monitoring")
        self.s.wait_log(r"DF idle")
        self.assertTrue(nothing_arrives(aoa, 0.6), "no rescan (no CycleStart / P2)")

    def test_lost_no_rescan_other_frequency_keeps_tracking(self):
        """Two frequencies: F1's source lost -> F1's request ends; F2 goes on being tracked, no rescan."""
        self.start(dict(self.RULES, lost_rescan=0))
        m1 = self.request(F1, dp.SRC_TERRESTRIAL)
        m2 = self.request(F2, dp.SRC_TERRESTRIAL)
        self.s.wait_log(r"req_id=2 .*joins the next cycle")
        aoa = self.conn(self.s.aoa_port)
        nan = float("nan")
        self.cycle_start(aoa, 1, [F1, F2])
        self.scan(aoa, [(1, F1, dp.SRC_TERRESTRIAL, VEL), (2, F2, dp.SRC_TERRESTRIAL, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        dp.send_packet(aoa, dp.P3(F2, [1]), req_id=2)
        for rnd in range(3):                                       # F1 not found 3 times, F2 found
            self.track_reply(aoa, 1, F1, 1, nan, nan); recv(m1)
            self.track_reply(aoa, 2, F2, 1, 20.0 + rnd, 102.0); self.expect_result(m2, 2, 1, 20.0 + rnd, 102.0)
        self.s.wait_log(r"req_id=1 finished: source lost on")
        for rnd in range(2):                                       # only F2 now, same cycle (no CycleStart in between)
            p = self.track_reply(aoa, 2, F2, 1, 30.0 + rnd, 102.0)
            self.expect_result(m2, 2, 1, 30.0 + rnd, 102.0)
        self.assertFalse(self.s.has_log(r"cycle 1 end"), "F2 keeps being tracked in the same cycle")


    # ---------------------------------------------------------------- DF plan 2026-12-21: priority setup, batch, status port
    PLAN = {"priority_groups": 1, "track_weight_drone": 5, "track_weight_other": 2}

    def test_plan_priority_drone_x5_other_x2(self):
        """Default priority: the drone band's sources first, 5 looks each in a row, then the other band's (IMSI) 2 looks each:
        S1 x5, S2 x5, S4 x2 - whatever order the requests came in. Both requests join ONE cycle (gather_s)."""
        self.start(dict(self.PLAN, gather_s=0.5, track_repeats=1, request_cycles=1))
        aoa = self.conn(self.s.aoa_port)
        m_imsi = self.request(F2, dp.SRC_IMSI)                        # the other group first ...
        self.s.wait_log(r"req_id=1 .*joins the next cycle")
        m_drone = self.request(F1, dp.SRC_DRONE)                      # ... the drone 0.1 s later: still the same cycle
        self.cycle_start(aoa, 1, [F2, F1])
        self.assertTrue(self.s.has_log(r"gathering requests for 0.50 s"))
        self.scan(aoa, [(1, F2, dp.SRC_IMSI, VEL), (2, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F2, [4]), req_id=1)
        dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=2)
        self.s.wait_log(r"step 6: cycle 1 priority S1@2437.* x5 > S2@2437.* x5 > S4@915.* x2")
        for req_id, cf, mod, source, n in ((2, F1, m_drone, 1, 5), (2, F1, m_drone, 2, 5), (1, F2, m_imsi, 4, 2)):
            for k in range(n):
                self.track_reply(aoa, req_id, cf, source, 10.0 * source + k, 100.0 + k)
                self.expect_result(mod, req_id, source, 10.0 * source + k, 100.0 + k)
        self.s.wait_log(r"cycle 1 end: track period done")
        self.assertTrue(nothing_arrives(aoa), "one round: 5 + 5 + 2 looks, then the cycle ends")

    def test_plan_priority_only_drones(self):
        """No other source: only the drone sources, 5 looks each, repeat (rounds)."""
        self.start(dict(self.PLAN, track_repeats=2, request_cycles=1))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request(F1, dp.SRC_DRONE)
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=1)
        for rnd in range(2):
            for source in (1, 2):
                for k in range(5):
                    self.track_reply(aoa, 1, F1, source, 1.0 + k, 90.0)
                    self.expect_result(mod, 1, source, 1.0 + k, 90.0)
        self.s.wait_log(r"cycle 1 end: track period done \(2 round\(s\)\): rescan")

    def test_plan_lost_source_stops_its_looks(self):
        """A source 'not found' lost_after times in a row stops its looks for that round: S1 gets 3 looks, not 5, then S2."""
        self.start(dict(self.PLAN, lost_after=3, track_repeats=1, request_cycles=1))
        aoa = self.conn(self.s.aoa_port)
        mod = self.request(F1, dp.SRC_DRONE)
        nan = float("nan")
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=1)
        for _ in range(3):
            self.track_reply(aoa, 1, F1, 1, nan, nan)
            recv(mod)
        for k in range(5):                                              # straight to S2 after the third miss
            self.track_reply(aoa, 1, F1, 2, 20.0 + k, 95.0)
            self.expect_result(mod, 1, 2, 20.0 + k, 95.0)
        self.s.wait_log(r"cycle 1 end: track period done")

    def test_plan_request_during_scan_joins_after_first_round(self):
        """A request that arrives during the scan period starts a new scanning period after the first track round (it used to wait
        until the whole track period ended, which with track_repeats = 0 can be never)."""
        self.start({"track_repeats": 0, "request_cycles": 0, "request_max_s": 60, "t_revisit_s": 0.5})
        aoa = self.conn(self.s.aoa_port)
        m1 = self.request(F1, dp.SRC_DRONE)
        self.cycle_start(aoa, 1, [F1])
        self.assertEqual(recv(aoa).body.cycle, 1)                       # frame 1 ...
        m2 = self.request(F2, dp.SRC_IMSI)                              # ... and a new request during the scan period
        self.s.wait_log(r"req_id=2 .*joins the next cycle")
        for frame in (2, 3):
            self.assertEqual(recv(aoa).body.cycle, frame)
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        self.s.wait_log(r"a request arrived during the scan period: new scanning period after this round")
        self.track_reply(aoa, 1, F1, 1, 33.0, 101.0)
        self.expect_result(m1, 1, 1, 33.0, 101.0)
        self.s.wait_log(r"cycle 1 end: track period done \(1 round\(s\)\): a new module request starts a new scanning period")
        self.cycle_start(aoa, 2, [F1, F2])

    def test_plan_refused_request_closes_connection(self):
        """A refused request closes its connection, so df_gate sees the refusal at once (no packet change)."""
        self.start()
        self.conn(self.s.aoa_port)
        m = self.request(7e9)
        self.s.wait_log(r"rejected: radio cannot tune to 7000.000000 MHz")
        m.settimeout(3)
        self.assertEqual(m.recv(1), b"", "the scheduler closes the connection of a refused request")
        self.s.wait_log(r"closed: request refused \(radio cannot tune there\)")

    def test_plan_status_port(self):
        """status_port: JSON lines for the DF console - idle, then scan frames, P3, the track plan with weight / looks / AZ-EL, idle again."""
        self.start(dict(self.PLAN, status_port=0, track_repeats=1, request_cycles=1))
        self.assertGreater(self.s.status_port, 0)
        st = self.conn(self.s.status_port).makefile("r")
        def wait_status(pred, what, timeout=5.0):
            end = time.time() + timeout
            while time.time() < end:
                o = json.loads(st.readline())
                self.assertEqual(o["type"], "df_status")
                if pred(o):
                    return o
            raise AssertionError("status never showed " + what)
        first = wait_status(lambda o: True, "a first line")
        self.assertEqual((first["phase"], first["active"], first["requests"]), ("idle", False, []))
        mod = self.request(F1, dp.SRC_DRONE)
        o = wait_status(lambda o: o["phase"] == "waiting_aoa", "waiting for the AoA")
        self.assertEqual(o["requests"][0]["group"], "drone")
        aoa = self.conn(self.s.aoa_port)
        self.cycle_start(aoa, 1, [F1])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1]), req_id=1)
        for k in range(2):
            self.track_reply(aoa, 1, F1, 1, 40.0 + k, 99.0)
            self.expect_result(mod, 1, 1, 40.0 + k, 99.0)
        o = wait_status(lambda o: o["phase"] == "track" and o["track"] and o["track"][0]["answers"] == 2, "two answers")
        t = o["track"][0]
        self.assertEqual((t["source"], t["group"], t["weight"], t["az"], t["el"]), (1, "drone", 5, 41.0, 99.0))
        self.assertEqual((o["bands"][0]["state"], o["bands"][0]["sources"], o["current"], o["rep"]), ("p3", [1], 0, 2))
        self.assertTrue(o["active"] and o["aoa"])
        for k in range(2, 5):
            self.track_reply(aoa, 1, F1, 1, 40.0 + k, 99.0)
            self.expect_result(mod, 1, 1, 40.0 + k, 99.0)
        o = wait_status(lambda o: o["phase"] == "idle" and not o["active"], "idle after the request")
        self.assertEqual(o["requests"], [])

    def test_plan_settings_on_status_port(self):
        """The DF console's settings, through the gate, on the status port: 'weights D O' and 'order S,S,...' change step 6 live
        (IMSI first, then the drone; drone 3 looks, other 1), each answered with a df_ack; a bad value is refused, nothing changes."""
        self.start(dict(self.PLAN, status_port=0, gather_s=0.5, track_repeats=1, request_cycles=1))
        sock = self.conn(self.s.status_port)
        st = sock.makefile("r")
        def line(pred, what, timeout=5.0):
            end = time.time() + timeout
            while time.time() < end:
                o = json.loads(st.readline())
                if pred(o):
                    return o
            raise AssertionError("never saw " + what)
        for cmd, ok in (("weights 0 5", False), ("order 4,x", False), ("frobnicate", False), ("weights 3 1", True), ("order 7,4", True)):
            sock.sendall((cmd + "\n").encode())
            a = line(lambda o: o["type"] == "df_ack", "the answer to " + cmd)
            self.assertEqual((a["cmd"], a["ok"]), (cmd, ok), a)
        o = line(lambda o: o["type"] == "df_status" and o["order"] == [7, 4], "the new order in the status")
        self.assertEqual(o["weights"], {"drone": 3, "other": 1})
        self.assertTrue(self.s.has_log(r"settings \(conn \d+, .*\): track order IMSI > DRONE"))
        aoa = self.conn(self.s.aoa_port)
        m_drone = self.request(F1, dp.SRC_DRONE)
        self.s.wait_log(r"req_id=1 .*joins the next cycle")
        m_imsi = self.request(F2, dp.SRC_IMSI)
        self.cycle_start(aoa, 1, [F1, F2])
        self.scan(aoa, [(1, F1, dp.SRC_DRONE, VEL), (2, F2, dp.SRC_IMSI, VEL)])
        dp.send_packet(aoa, dp.P3(F1, [1, 2]), req_id=1)
        dp.send_packet(aoa, dp.P3(F2, [4]), req_id=2)
        self.s.wait_log(r"step 6: cycle 1 priority S4@915.* > S1@2437.* x3 > S2@2437.* x3 \(source order IMSI > DRONE\)")
        for req_id, cf, mod, source, n in ((2, F2, m_imsi, 4, 1), (1, F1, m_drone, 1, 3), (1, F1, m_drone, 2, 3)):
            for k in range(n):
                self.track_reply(aoa, req_id, cf, source, 10.0 * source + k, 100.0 + k)
                self.expect_result(mod, req_id, source, 10.0 * source + k, 100.0 + k)
        self.s.wait_log(r"cycle 1 end: track period done")
        self.assertTrue(nothing_arrives(aoa), "one round: 1 + 3 + 3 looks, then the cycle ends")


if __name__ == "__main__":
    unittest.main()
