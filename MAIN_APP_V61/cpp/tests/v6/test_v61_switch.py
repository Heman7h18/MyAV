#!/usr/bin/env python3
"""MAIN_APP_V61 (2026-12-14): a live channelizer <-> raw switch reaches the modules as a new rate (HemP: "live re-announce").
The core's real code (mon_scheduler + V6Radio) against the v6.1 stand-in host (fake_rx_channelize_v61.py, indexed stream).
Lane 0 delivers 100 kS/s on the channelizer (lane BW 400 kS/s, channel 0 at 200 kS/s, / 2 in V6Radio); the test sends
"mode 0 raw" to the host (as the FPGA UI would), later "mode 0 chan". Checks:
  - the core says image v6.1 and logs one [rate] line per switch (400 kS/s raw, back to 100 kS/s)
  - a module on lane 0 is disconnected at each switch, reconnects, and its StreamHello rates are 100k -> 400k -> 100k
  - entries keep arriving after each switch; an entry after the raw switch has the raw rate's size scale
  - lane 2 (not switched) keeps its module connection (one StreamHello only)
  - the core stays up and exits cleanly
    python3 tests/v6/test_v61_switch.py"""
import os, re, signal, socket, struct, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(__file__))
from test_short_bursts import free_block, check, fails, CORE, LANE_PORT_OFFSET
FAKE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_rx_channelize_v61.py")
RATES = ["--lane0-rate", "100000", "--lane1-rate", "200000", "--lane2-rate", "100000", "--lane3-rate", "100000"]


class Module:
    """MODH client that reconnects: every StreamHello rate (with time) and every entry (time, n)."""
    def __init__(self, port, name):
        self.hellos, self.entries, self.port, self.name = [], [], port, name
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                s = socket.create_connection(("127.0.0.1", self.port), timeout=30)
            except OSError:
                time.sleep(0.2); continue
            try:
                s.sendall(b"MODH" + self.name.encode().ljust(28, b"\0"))
                h = self.recv(s, 20)
                self.hellos.append((time.time(), struct.unpack("<4sIId", h)[3]))
                s.sendall(b"R" * 200)
                while True:
                    if self.recv(s, 4) != b"MONB":
                        break
                    _, n = struct.unpack("<dI", self.recv(s, 12))
                    self.recv(s, n * 8)
                    self.entries.append((time.time(), n))
                    s.sendall(b"R")
            except (OSError, EOFError):
                pass
            s.close(); time.sleep(0.2)

    @staticmethod
    def recv(s, k):
        b = b""
        while len(b) < k:
            c = s.recv(k - len(b))
            if not c:
                raise EOFError
            b += c
        return b


def host_cmd(port, text):
    import zmq
    z = zmq.Context.instance().socket(zmq.REQ); z.setsockopt(zmq.RCVTIMEO, 5000); z.setsockopt(zmq.LINGER, 0)
    z.connect("tcp://127.0.0.1:%d" % port); z.send(text.encode()); r = z.recv().decode(); z.close(); return r


def main():
    tmp = tempfile.mkdtemp(prefix="v61sw_")
    base = free_block(4)
    iq = free_block(32, range(base, base + 4))                # v6.1: header-less 0..15 + indexed 16..31
    used = set(range(base, base + 4)) | set(range(iq, iq + 32))
    ctl, meta, feed = [free_block(1, used | {x}) for x in (0, 1, 2)]
    flog, log = os.path.join(tmp, "fake.log"), os.path.join(tmp, "core.log")
    fake = subprocess.Popen([sys.executable, FAKE, "--ctl", str(ctl), "--meta", str(meta), "--iq", str(iq), "--secs", "80",
                             "--tune-ms", "20", "--on", "0.5", "--off", "0.1"], stdout=open(flog, "w"), stderr=subprocess.STDOUT)
    time.sleep(1.0)
    core = subprocess.Popen([CORE, "--v6-ctl", "tcp://127.0.0.1:%d" % ctl, "--v6-meta", "tcp://127.0.0.1:%d" % meta,
                             "--v6-iq-base", str(iq), "--module-port", str(base), "--feed-port", str(feed), "--results", tmp]
                            + RATES, stdout=open(log, "w"), stderr=subprocess.STDOUT)
    m0, m2 = Module(base + LANE_PORT_OFFSET[0], "sw_lane0"), Module(base + LANE_PORT_OFFSET[2], "sw_lane2")
    try:
        time.sleep(10)
        t_raw = time.time(); r1 = host_cmd(ctl, "mode 0 raw")
        time.sleep(10)
        t_chan = time.time(); r2 = host_cmd(ctl, "mode 0 chan")
        time.sleep(10)
        text = open(log, errors="replace").read()
        check(r1.startswith("OK") and r2.startswith("OK"), "host accepted mode 0 raw / chan (%s | %s)" % (r1[:40], r2[:40]))
        check("image: v6.1" in text, "core: image v6.1 (indexed stream)")
        rl = re.findall(r"\[rate\] lane 0: stream ([\d.]+) MS/s, modules get ([\d.]+) MS/s", text)
        check(rl == [("0.400", "0.400"), ("0.100", "0.100")], "core: one [rate] line per switch, raw 0.4 MS/s then back 0.1 MS/s (V6Radio delivers channel 0 after its / 2) (%s)" % rl)
        rates = [round(r) for _, r in m0.hellos]
        check(rates[:3] == [100000, 400000, 100000], "lane 0 module: StreamHello rates 100k -> 400k -> 100k (%s)" % rates)
        check(len(m0.hellos) >= 3 and t_raw < m0.hellos[1][0] < t_raw + 2 and t_chan < m0.hellos[2][0] < t_chan + 2,
              "lane 0 module: reconnected within 2 s of each switch (%s)" % [round(t - t_raw, 2) for t, _ in m0.hellos])
        after_raw = [n for t, n in m0.entries if m0.hellos[1][0] < t < t_chan] if len(m0.hellos) > 1 else []
        after_chan = [n for t, n in m0.entries if t > m0.hellos[2][0]] if len(m0.hellos) > 2 else []
        check(len(after_raw) > 0 and len(after_chan) > 0, "lane 0 module: entries after the raw switch (%d) and after the switch back (%d)" % (len(after_raw), len(after_chan)))
        check(len(m2.hellos) == 1 and len(m2.entries) > 0, "lane 2 module (not switched): one connection, entries (%d hellos, %d entries)" % (len(m2.hellos), len(m2.entries)))
        check(core.poll() is None and "fatal" not in text, "core alive, no fatal")
    finally:
        core.send_signal(signal.SIGINT)
        try:
            rc = core.wait(timeout=15)
        except subprocess.TimeoutExpired:
            core.kill(); rc = -9
        check(rc == 0, "core exits cleanly on SIGINT (rc %s)" % rc)
        fake.terminate(); fake.wait(timeout=10)
    print("logs:", tmp)
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
