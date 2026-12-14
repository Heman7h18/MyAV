"""The real programs (build/df_scheduler, build/df_radio_check) without an X310.

The radio address is 127.0.0.1 (type=x300), where no X310 can be, so these tests never
touch a real radio even when one is connected. They check the programs refuse cleanly
and quickly, use UHD 3.15, and open no DF port without a radio.
"""
import os
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCHED = os.path.join(ROOT, "build", "df_scheduler")
CHECK = os.path.join(ROOT, "build", "df_radio_check")


def cfg_file(extra=""):
    f = tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False)
    f.write("module_port = 0\naoa_port = 0\nsub_port = 0\n"
            "radio_args = type=x300,addr=127.0.0.1\n" + extra)
    f.close()
    return f.name


class NoHardware(unittest.TestCase):
    def run_prog(self, args, timeout=30):
        t = time.time()
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r, time.time() - t

    def test_scheduler_refuses_without_x310(self):
        cfg = cfg_file()
        try:
            r, dt = self.run_prog([SCHED, "--config", cfg])
        finally:
            os.unlink(cfg)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("X310 not available", r.stderr)
        self.assertIn("UHD_3.15", r.stderr + r.stdout, "must run on UHD 3.15, not the system UHD")
        self.assertNotIn("Freq Scheduler up", r.stderr, "no port may open without a radio")
        self.assertLess(dt, 15)

    def test_default_ports_stay_closed(self):
        with tempfile.NamedTemporaryFile("w", suffix=".cfg", delete=False) as f:
            f.write("radio_args = type=x300,addr=127.0.0.1\n")   # default ports 5801-5803
            cfg = f.name
        try:
            self.run_prog([SCHED, "--config", cfg])
        finally:
            os.unlink(cfg)
        for port in (5801, 5802, 5803):
            with socket.socket() as s:
                self.assertNotEqual(s.connect_ex(("127.0.0.1", port)), 0, f"port {port} open")

    def test_scheduler_bad_config(self):
        cfg = cfg_file("max_samp_rate_hz = fast\n")
        try:
            r, _ = self.run_prog([SCHED, "--config", cfg])
        finally:
            os.unlink(cfg)
        self.assertEqual(r.returncode, 2)
        self.assertIn("bad number for max_samp_rate_hz", r.stderr)

    def test_radio_check_usage(self):
        r, _ = self.run_prog([CHECK, "--cf", "2.437e9", "--n", "1000"])   # not a power of 2
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage", r.stderr)

    def test_radio_check_refuses_without_x310(self):
        cfg = cfg_file()
        try:
            r, dt = self.run_prog([CHECK, "--cf", "2.437e9", "--config", cfg])
        finally:
            os.unlink(cfg)
        self.assertEqual(r.returncode, 1)
        self.assertIn("X310 not available", r.stderr)
        self.assertLess(dt, 15)


if __name__ == "__main__":
    unittest.main()
