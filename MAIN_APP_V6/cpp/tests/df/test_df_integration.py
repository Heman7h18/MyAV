"""DF + AoA inside the main application, without hardware.

Runs mon_scheduler's own code on the TEST RADIO (build/tests/mon_scheduler_testradio: monitoring = noise, DF = SIMULATED
sources at known angles made with the AoA team's steering model), with the DF Freq Scheduler inside (--df), the AoA bridge
(AOA/aoa_bridge) on its AoA port, the dashboard feed, and a module asking for DF. Checks (user decisions 2026-11-25:
DF inside the core, monitoring STOPS during DF):
  * monitoring runs before DF; while DF is active NO monitoring look is published and the feed status says df_active
  * the radio sees: streams stop -> df_enter -> df_tune -> df_capture ... -> df_exit -> streams start (strict test radio:
    any wrong order prints "test radio: ERROR")
  * the module gets AZ/EL close to the simulated angles (through the whole chain)
  * monitoring resumes afterwards; the watchdog heartbeat stays fresh during a long DF pause; clean SIGTERM stop
Nothing here is RF; the angles only prove the plumbing, the conversions and the switch order.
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

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(os.path.join(HERE, "..", "..", ".."))           # MAIN_APP
sys.path.insert(0, os.path.join(APP, "DF", "python"))
import df_packets as dp  # noqa: E402

CORE = os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
DASH = os.path.join(APP, "cpp", "build", "mon_dashboard")
BRIDGE = os.path.join(APP, "AOA", "aoa_bridge", "build", "aoa_bridge")
DF_CFG = os.path.join(APP, "DF", "config", "df_scheduler.cfg")
F = 4.1e9                       # inside the AoA array's 3-6 GHz
TOL = 3.0                       # deg


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def ang_dist(az1, el1, az2, el2):
    a1, e1, a2, e2 = map(math.radians, (az1, el1, az2, el2))
    c = math.sin(e1) * math.sin(e2) * math.cos(a1 - a2) + math.cos(e1) * math.cos(e2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


class Proc:
    """A child process; stdout and stderr lines are collected with the time they arrived."""

    def __init__(self, args):
        self.p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.lines, self.lock = [], threading.Lock()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self.p.stdout:
            with self.lock:
                self.lines.append((time.monotonic(), line.rstrip()))

    def log(self):
        with self.lock:
            return "\n".join(l for _, l in self.lines)

    def find(self, pattern):
        with self.lock:
            return [(t, l) for t, l in self.lines if re.search(pattern, l)]

    def wait(self, pattern, timeout=15.0, count=1):
        end = time.time() + timeout
        while time.time() < end:
            hits = self.find(pattern)
            if len(hits) >= count:
                return hits
            if self.p.poll() is not None:
                break
            time.sleep(0.02)
        raise AssertionError(f"never saw {pattern!r} x{count}\n--- log ---\n{self.log()[-6000:]}")

    def stop(self):
        if self.p.poll() is None:
            self.p.terminate()                  # SIGTERM, then wait: the clean stop
            try:
                self.p.wait(15)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.p.stdout.close()
        return self.p.returncode


class Feed:
    """The dashboard feed (JSON lines): collects look and status messages with their arrival time."""

    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.looks, self.status, self.lock = [], [], threading.Lock()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        buf = b""
        try:
            while True:
                d = self.s.recv(65536)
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
                            self.looks.append(time.monotonic())
                        elif o.get("type") == "status":
                            self.status.append((time.monotonic(), o.get("df_active")))
        except OSError:
            return

    def looks_between(self, t0, t1):
        with self.lock:
            return sum(1 for t in self.looks if t0 <= t <= t1)

    def close(self):
        self.s.close()


class DfIntegration(unittest.TestCase):
    def setUp(self):
        self.procs, self.socks = [], []
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        for s in self.socks:
            try:
                s.close()
            except OSError:
                pass
        for p in reversed(self.procs):
            rc = p.stop()
            self.assertEqual(rc, 0, "a program did not exit cleanly on SIGTERM\n" + p.log()[-4000:])
        self.tmp.cleanup()

    def start_core(self, df_over="", sources=("60,120",), extra=()):
        cfg = os.path.join(self.tmp.name, "df.cfg")
        with open(DF_CFG) as f:
            text = f.read()
        over = {"module_port": "0", "aoa_port": "0", "sub_port": "0", "scan_samples": "8192", "track_samples": "8192",
                "p3_timeout_s": "5", "p4_timeout_s": "5"}
        for line in df_over.splitlines():
            if "=" in line:
                k, v = (x.strip() for x in line.split("=", 1))
                over[k] = v
        out = []
        for line in text.splitlines():
            k = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
            out.append(f"{k} = {over.pop(k)}" if k in over else line)
        out += [f"{k} = {v}" for k, v in over.items()]
        with open(cfg, "w") as f:
            f.write("\n".join(out) + "\n")
        self.module_base, self.feed_port = free_port(), free_port()
        args = [CORE]
        for s in sources:
            args += ["--test-source", s]
        args += ["--module-port", str(self.module_base), "--feed-port", str(self.feed_port),
                 "--results", self.tmp.name, "--df", cfg, *extra]
        core = Proc(args)
        self.procs.append(core)
        line = core.wait(r"DF Freq Scheduler running inside")[0][1]
        m = re.search(r"modules (\d+), AoA (\d+), sub (\d+)", line)
        self.df_module, self.df_aoa, self.df_sub = map(int, m.groups())
        return core

    def start_bridge(self, extra=""):
        cfg = os.path.join(self.tmp.name, "aoa.cfg")
        with open(cfg, "w") as f:
            f.write(f"host = 127.0.0.1\nport = {self.df_aoa}\nreconnect_s = 0.2\ncal_port = 0\n{extra}")
        b = Proc([BRIDGE, "--config", cfg])
        self.procs.append(b)
        b.wait(r"connected to the scheduler")
        return b

    def connect(self, port):
        s = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.socks.append(s)
        return s

    def results(self, sock, n, timeout=20):
        out = []
        sock.settimeout(timeout)
        while len(out) < n:
            p = dp.recv_packet(sock)
            self.assertIsNotNone(p, "DF connection closed")
            self.assertEqual(p.hdr.type, dp.TYPE_P4)
            out.append(p)
        return out

    # ------------------------------------------------------------------ tests
    def test_over_the_air_calibration_tool(self):
        """The operator tool end to end (2026-11-26): the core's test radio adds SIMULATED receive-path phases to the DF lanes;
        the bridge requires a calibration; tools/aoa_calibrate.py (transmitter at the simulated source's direction) makes the
        core do DF on that CF, the bridge recovers the phases, and the rest of the request gives the right AZ/EL to the tool."""
        offs = (0.0, 47.0, -128.0, 163.0)
        self.start_core("request_cycles = 8", extra=("--test-phase-offsets", ",".join(map(str, offs))))
        cal_port = free_port()
        bridge = self.start_bridge(f"cal_port = {cal_port}\nrequire_calibration = 1\ncal_save_dir = {self.tmp.name}\n")
        bridge.wait(r"calibration control port")
        tool = os.path.join(APP, "AOA", "aoa_bridge", "tools", "aoa_calibrate.py")
        r = subprocess.run([sys.executable, tool, "--az", "60", "--el", "120", "--cf", "4.1e9", "--bridge", f"127.0.0.1:{cal_port}",
                            "--df", f"127.0.0.1:{self.df_module}", "--timeout", "60"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr + bridge.log()[-3000:])
        res = [l for l in r.stdout.splitlines() if l.startswith("RESULT")]
        self.assertEqual(len(res), 1, r.stdout)
        got = [float(x) for x in res[0].split("phases_deg=")[1].split()[0].split(",")]
        for k in range(4):
            self.assertLess(abs((got[k] - offs[k] + 180) % 360 - 180), 2.0, f"lane {k}: {got[k]} vs {offs[k]}\n" + r.stdout)
        angles = re.findall(r"S\d+: AZ ([\d.]+) EL ([\d.]+)", r.stdout)
        self.assertTrue(angles, "no AZ/EL after the calibration\n" + r.stdout + bridge.log()[-3000:])
        for az, el in angles:
            self.assertLess(ang_dist(float(az), float(el), 60.0, 120.0), TOL, r.stdout)

    def test_angle_accuracy_tool(self):
        """tools/df_accuracy.py through the core (test radio, simulated source at az 60 el 120 with SIMULATED lane phases):
        uncalibrated -> only null answers -> FAIL; after aoa_calibrate.py -> PASS against the true direction; the same answers
        against a wrong 'true' direction -> FAIL. Results go to the CSV files."""
        self.start_core("request_cycles = 6", extra=("--test-phase-offsets", "0,47,-128,163"))
        cal_port = free_port()
        bridge = self.start_bridge(f"cal_port = {cal_port}\nrequire_calibration = 1\ncal_save_dir = {self.tmp.name}\n")
        bridge.wait(r"calibration control port")
        tools = os.path.join(APP, "AOA", "aoa_bridge", "tools")
        out = os.path.join(self.tmp.name, "acc")

        def acc(az, el):
            return subprocess.run([sys.executable, os.path.join(tools, "df_accuracy.py"), "--az", str(az), "--el", str(el), "--cf",
                                   "4.1e9", "--requests", "1", "--idle", "3", "--df", f"127.0.0.1:{self.df_module}", "--out", out,
                                   "--label", "test radio"], capture_output=True, text=True, timeout=120)

        r = acc(60, 120)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("not calibrated here", r.stdout)                # uncalibrated: empty P3 -> no track requests at all
        c = subprocess.run([sys.executable, os.path.join(tools, "aoa_calibrate.py"), "--az", "60", "--el", "120", "--cf", "4.1e9",
                            "--bridge", f"127.0.0.1:{cal_port}", "--df", f"127.0.0.1:{self.df_module}", "--timeout", "60"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(c.returncode, 0, c.stdout)
        time.sleep(2.0)                                         # the calibration request's last cycles end
        r = acc(60, 120)
        self.assertEqual(r.returncode, 0, r.stdout + bridge.log()[-3000:])
        self.assertIn("PASS", r.stdout)
        r = acc(150, 120)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("FAIL", r.stdout)
        with open(os.path.join(out, "df_accuracy_summary.csv")) as f:
            self.assertEqual(len(f.read().strip().splitlines()), 4, "header + 3 runs")

    def test_df_in_main_application(self):
        core = self.start_core("request_cycles = 2")
        feed = Feed(self.feed_port)
        self.socks.append(feed.s)
        core.wait(r'\[ACTIVE\]|\[setup\]')                     # monitoring is up
        time.sleep(1.5)
        t_before = time.monotonic()
        self.assertGreater(feed.looks_between(0, t_before), 0, "monitoring looks before DF")
        bridge = self.start_bridge()
        mod = self.connect(self.df_module)
        dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, 15.0))
        res = self.results(mod, 2)                             # 1 source x 2 cycles
        for p in res:
            b = p.body
            self.assertEqual((p.hdr.req_id, b.cf_hz, b.source_no, b.velocity, b.n_samples), (1, F, 1, 15.0, 0))
            d = ang_dist(b.az_deg, b.el_deg, 60.0, 120.0)
            self.assertLess(d, TOL, f"AZ/EL {b.az_deg:.1f}/{b.el_deg:.1f} vs simulated 60/120\n" + core.log()[-4000:])
        core.wait(r"MONITORING RESUMED")
        (t_pause, _), = core.find(r"MONITORING PAUSED")
        (t_resume, _), = core.find(r"MONITORING RESUMED")
        self.assertEqual(feed.looks_between(t_pause + 0.3, t_resume - 0.05), 0, "no monitoring look while DF has the radio")
        time.sleep(2.0)
        self.assertGreater(feed.looks_between(t_resume + 0.2, time.monotonic()), 0, "monitoring resumes after DF")
        # the radio saw the right order, exactly once each way
        ev = [l for _, l in core.find(r"^test radio: (stop|start|df_enter|df_tune|df_capture|df_exit)")]
        i_pause = max(i for i, l in enumerate(ev) if "stop (" in l and i < next(k for k, x in enumerate(ev) if "df_enter" in x))
        seq = [re.sub(r"^test radio: (\w+).*", r"\1", l) for l in ev[i_pause:]]
        self.assertEqual(seq[:3], ["stop", "df_enter", "df_tune"], seq)
        self.assertEqual(seq[-2:], ["df_exit", "start"], seq)
        self.assertEqual(seq.count("df_enter"), 1)
        self.assertEqual(seq.count("df_capture"), 2 * (3 + 1), "2 cycles x (3 scan frames + 1 track)")
        self.assertEqual(core.find(r"test radio: ERROR"), [], "the core never broke the switch order")
        self.assertIn("P3 req_id=1 -> scheduler", bridge.log())
        feed.close()

    def test_watchdog_heartbeat_stays_fresh_during_long_df(self):
        core = self.start_core("request_cycles = 0")          # until the module leaves
        feed = Feed(self.feed_port)
        self.socks.append(feed.s)
        self.start_bridge()
        mod = self.connect(self.df_module)
        dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, dp.NULL))
        core.wait(r"MONITORING PAUSED")
        hb = core.wait(r"\[hb\] alive.*monitoring paused: DF active", timeout=15, count=2)
        (t_pause, _), = core.find(r"MONITORING PAUSED")
        self.assertTrue(any(v is True for t, v in feed.status if t > t_pause), "the dashboard feed reports df_active")
        self.assertEqual(feed.looks_between(t_pause + 0.3, time.monotonic()), 0, "no monitoring look during DF")
        for _, l in hb:
            age = float(re.search(r"oldest=lane \d ([\d.]+)s", l).group(1))
            self.assertLess(age, 2.0, f"a paused core must not look wedged to the watchdog: {l}")
        mod.close()
        self.socks.remove(mod)
        core.wait(r"MONITORING RESUMED")
        self.assertEqual(core.find(r"test radio: ERROR"), [])

    def test_no_aoa_no_pause(self):
        """DF can only run with an AoA: a request without one must not stop monitoring."""
        core = self.start_core()
        mod = self.connect(self.df_module)
        dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, dp.NULL))
        core.wait(r"step 1: module request req_id=1")
        time.sleep(1.5)
        self.assertEqual(core.find(r"MONITORING PAUSED"), [])
        self.assertEqual(core.find(r"test radio: df_enter"), [])

    def test_aoa_lost_gives_radio_back(self):
        core = self.start_core("request_cycles = 0")
        bridge = self.start_bridge()
        mod = self.connect(self.df_module)
        dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, dp.NULL))
        self.results(mod, 1)
        self.assertEqual(bridge.stop(), 0)
        self.procs.remove(bridge)
        core.wait(r"MONITORING RESUMED")
        self.assertEqual(core.find(r"test radio: ERROR"), [])

    def test_radio_error_in_df(self):
        """A failed DF capture ends that DF cycle; the next cycle starts fresh; the radio order stays right."""
        core = self.start_core("request_cycles = 1", extra=("--test-df-fail-capture", "2"))
        self.start_bridge()
        mod = self.connect(self.df_module)
        dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, dp.NULL))
        core.wait(r"cycle 1 end: radio error")
        p, = self.results(mod, 1)
        self.assertLess(ang_dist(p.body.az_deg, p.body.el_deg, 60.0, 120.0), TOL)
        core.wait(r"MONITORING RESUMED")
        self.assertEqual(core.find(r"test radio: ERROR"), [])

    def test_same_cf_again_after_monitoring(self):
        """After a monitoring interval the LOs are elsewhere; the DF scheduler does not retune an unchanged CF, so the link
        must tune again by itself before capturing."""
        core = self.start_core("request_cycles = 1")
        self.start_bridge()
        mod = self.connect(self.df_module)
        for n in (1, 2):
            dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, dp.NULL))
            p, = self.results(mod, 1)
            self.assertLess(ang_dist(p.body.az_deg, p.body.el_deg, 60.0, 120.0), TOL)
            core.wait(r"MONITORING RESUMED", count=n)
            time.sleep(0.5)
        self.assertEqual(len(core.find(r"test radio: df_enter")), 2)
        self.assertEqual(len(core.find(r"test radio: df_tune")), 2, "one DF tune per DF period")
        self.assertEqual(core.find(r"test radio: ERROR"), [])

    def test_dashboard_operator_request(self):
        """The real mon_dashboard (offscreen): its DF panel sends an operator request (the Request DF button's code), shows
        the results from the sub port and the paused state; when it closes, the request ends and monitoring resumes."""
        core = self.start_core("request_cycles = 0")
        self.start_bridge()
        shot = os.path.join(self.tmp.name, "dash.png")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        r = subprocess.run([DASH, "--port", str(self.feed_port), "--df-sub-port", str(self.df_sub),
                            "--df-module-port", str(self.df_module), "--df-request", "4100", "--df-velocity", "12.5",
                            "--screenshot", shot, "--wait", "6000"], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.getsize(shot) > 10000, "screenshot written")
        if os.environ.get("DF_KEEP_SHOT"):
            import shutil
            shutil.copy(shot, os.environ["DF_KEEP_SHOT"])
        core.wait(r"step 1: module request req_id=1 CF 4100.000000 MHz velocity 12.50 m/s from scheduler")
        core.wait(r"step 12: cycle \d+ req_id=1 P4 S1 -> sub \(1 listener\)")    # the dashboard was listening
        core.wait(r"req_id=1 finished: module disconnected")                      # closing the dashboard ends it
        core.wait(r"MONITORING RESUMED")
        self.assertEqual(core.find(r"test radio: ERROR"), [])

    def test_sigterm_during_df(self):
        core = self.start_core("request_cycles = 0")
        self.start_bridge()
        mod = self.connect(self.df_module)
        dp.send_packet(mod, dp.ModuleRequest(F, dp.SRC_DRONE, dp.NULL))
        core.wait(r"MONITORING PAUSED")
        self.assertEqual(core.stop(), 0)
        self.procs.remove(core)
        log = core.log()
        self.assertIn("df_exit", log, "the radio is given back to monitoring before the core stops")
        self.assertNotIn("test radio: ERROR", log)

    def test_lane_disable_enable(self):
        """DISABLE l / ENABLE l on the feed connection (the dashboard's control path, lane 0..3): the lane stops being scanned, the others keep
        scanning, the status line reports it, and ENABLE brings it back."""
        core = self.start_core("request_cycles = 0")
        sock = socket.create_connection(("127.0.0.1", self.feed_port), timeout=5)
        self.socks.append(sock)
        seen = {"looks": [], "dis": []}
        lock = threading.Lock()

        def pump():
            buf = b""
            try:
                while True:
                    d = sock.recv(65536)
                    if not d:
                        return
                    buf += d
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        try:
                            o = json.loads(line)
                        except ValueError:
                            continue
                        with lock:
                            if o.get("type") == "look":
                                seen["looks"].append((time.monotonic(), o.get("lane")))
                            elif o.get("type") == "status":
                                seen["dis"].append((time.monotonic(), o.get("disabled")))
            except OSError:
                return
        threading.Thread(target=pump, daemon=True).start()

        def looks(lane, t0, t1):
            with lock:
                return sum(1 for t, c in seen["looks"] if c == lane and t0 <= t <= t1)

        def wait_look(lane, since, timeout):
            end = time.monotonic() + timeout
            while time.monotonic() < end:
                if looks(lane, since, time.monotonic()) > 0:
                    return True
                time.sleep(0.2)
            return False

        t0 = time.monotonic()
        for c in (0, 1, 2, 3):                           # lane 1's looks are 1 s - 10 s long
            self.assertTrue(wait_look(c, t0, 25), "lane %d scans before DISABLE" % c)
        sock.sendall(b"DISABLE 1\n")
        core.wait(r"lane 1 DISABLED")
        time.sleep(1.0)                                  # the look in progress is cut short
        t = time.monotonic()
        time.sleep(14)                                   # longer than any lane 1 look
        t2 = time.monotonic()
        during = {c: looks(c, t, t2) for c in (0, 1, 2, 3)}
        self.assertEqual(during[1], 0, "lane 1 is not scanned while disabled: %s" % during)
        for c in (0, 2, 3):
            self.assertGreater(during[c], 0, "lane %d keeps scanning: %s" % (c, during))
        with lock:
            last = [d for _, d in seen["dis"]][-1]
        self.assertEqual(last, [False, True, False, False], "status reports the disabled lane (lane order)")
        t3 = time.monotonic()
        sock.sendall(b"ENABLE 1\n")
        core.wait(r"lane 1 ENABLED")
        self.assertTrue(wait_look(1, t3, 25), "lane 1 scans again after ENABLE")
        with lock:
            last = [d for _, d in seen["dis"]][-1]
        self.assertEqual(last, [False, False, False, False])
        self.assertNotIn("watchdog", core.log().lower(), "a disabled lane does not trip the liveness watchdog")


if __name__ == "__main__":
    unittest.main()
