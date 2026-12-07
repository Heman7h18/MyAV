"""tools/df_auto_trigger.py with a FAKE core feed and a FAKE DF port (no radio): which monitoring looks send a DF request.

  * an ACTIVE Wi-Fi 5 GHz look on lane 0 -> one module request with that band's CF
  * not ACTIVE, another lane, a non-Wi-Fi band, Wi-Fi 2.4 GHz (outside the 3-6 GHz array) -> nothing
  * the same CF again within --cooldown, any CF within --gap -> nothing; after the gap -> the next one
  * while the core says df_active -> nothing
  * --once: exits after its request has run (df_active true then false)
"""
import json
import os
import socket
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import df_packets as dp  # noqa: E402

TOOL = os.path.join(HERE, "..", "tools", "df_auto_trigger.py")


def look(band, cf, active=True, lane=0):
    return {"type": "look", "lane": lane, "band": band, "cf": cf, "active": active, "peak": -60.0, "floor": -73.0}


class Trigger(unittest.TestCase):
    def setUp(self):
        self.fsrv, self.dsrv = socket.socket(), socket.socket()
        for s in (self.fsrv, self.dsrv):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            s.settimeout(5)
        self.p = None

    def start(self, *extra):
        self.p = subprocess.Popen([sys.executable, TOOL, "--feed", "127.0.0.1:%d" % self.fsrv.getsockname()[1],
                                   "--df", "127.0.0.1:%d" % self.dsrv.getsockname()[1], *extra],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.feed, _ = self.fsrv.accept()
        self.df, _ = self.dsrv.accept()
        self.df.settimeout(0.3)
        self.framer = dp.Framer()

    def send(self, *msgs):
        for m in msgs:
            self.feed.sendall((json.dumps(m) + "\n").encode())

    def requests(self, wait=0.6):
        end, out = time.time() + wait, []
        while time.time() < end:
            try:
                d = self.df.recv(65536)
            except socket.timeout:
                continue
            if not d:
                break
            self.framer.push(d)
            for p in self.framer:
                self.assertIsInstance(p.body, dp.ModuleRequest)
                out.append(p.body.cf_hz)
        return out

    def tearDown(self):
        if self.p and self.p.poll() is None:
            self.p.terminate()
            self.p.wait(5)
        if self.p:
            self.p.stdout.close()
        for s in ("feed", "df"):
            if hasattr(self, s):
                getattr(self, s).close()
        self.fsrv.close()
        self.dsrv.close()

    def test_wifi5_active_look_sends_one_request(self):
        self.start("--gap", "0.5", "--cooldown", "5")
        self.send(look("WiFi5 ch44 5221.5", 5221.5e6))
        self.assertEqual(self.requests(), [5221.5e6])

    def test_what_does_not_trigger(self):
        self.start("--gap", "0", "--cooldown", "0")
        self.send(look("WiFi5 ch44 5221.5", 5221.5e6, active=False),       # not ACTIVE
                  look("WiFi5 ch44 5221.5", 5221.5e6, lane=3),              # another lane
                  look("LoRa 865-928", 896.5e6),                             # not Wi-Fi
                  look("Wi-Fi 2.4 2412-2472", 2442e6),                       # outside the 3-6 GHz array
                  look("WiFi2.4 ch6 2438.5", 2438.5e6))
        self.assertEqual(self.requests(), [])

    def test_cooldown_and_gap(self):
        self.start("--gap", "1.0", "--cooldown", "10")
        self.send(look("WiFi5 ch44 5221.5", 5221.5e6), look("WiFi5 ch44 5221.5", 5221.5e6),
                  look("Wi-Fi 5.8 5745-5825", 5785e6))                       # within the gap
        self.assertEqual(self.requests(), [5221.5e6])
        time.sleep(1.1)
        self.send(look("WiFi5 ch44 5221.5", 5221.5e6),                       # same CF: cooldown
                  look("Wi-Fi 5.8 5745-5825", 5785e6))                       # gap over: requested
        self.assertEqual(self.requests(), [5785e6])

    def test_not_while_df_has_the_radio(self):
        self.start("--gap", "0", "--cooldown", "0")
        self.send({"type": "status", "df_active": True, "df_cf": 5221.5e6}, look("WiFi5 ch48 5241.5", 5241.5e6))
        self.assertEqual(self.requests(), [])
        self.send({"type": "status", "df_active": False}, look("WiFi5 ch48 5241.5", 5241.5e6))
        self.assertEqual(self.requests(), [5241.5e6])

    def test_once(self):
        self.start("--once", "--gap", "0", "--cooldown", "0")
        self.send(look("WiFi5 ch149 5746.5", 5746.5e6), look("WiFi5 ch153 5766.5", 5766.5e6))
        self.assertEqual(self.requests(), [5746.5e6], "--once: one request only")
        self.send({"type": "status", "df_active": True, "df_cf": 5746.5e6}, {"type": "status", "df_active": False})
        self.assertEqual(self.p.wait(5), 0)
        out = self.p.stdout.read()
        self.assertIn("DF has the radio", out)
        self.assertIn("monitoring resumed", out)


if __name__ == "__main__":
    unittest.main()
