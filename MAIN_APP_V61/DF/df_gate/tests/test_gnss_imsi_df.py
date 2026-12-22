#!/usr/bin/env python3
"""Offline end-to-end test: the GNSS and IMSI modules' DF requests through the REAL request programs, the gate and the DF scheduler
(DF plan 2026-12-21: both in the "other" group). No X310, nothing live: every port is a free test port.

    fake GNSS window (TCP server, JSON lines)  -> DF/build/gnss_df_req -\
    fake IMSI list_monitor (JSON alert lines)  -> DF/build/imsi_df_req  -+-> df_gate (offscreen, AUTOMATIC every 2 drone cycles)
    a drone request (df_send_request.py)       ------------------------/        -> DF scheduler (build/df_scheduler_test, test radio)
                                                                                    <-> fake AoA (P3, AZ / EL); fake core (drone cycles)
Checks:
  1. both programs connect to the gate; their requests arrive as GNSS (src 1) and IMSI (src 7), group "other", and WAIT.
  2. a GNSS update still above the threshold sends nothing more (one request per crossing); a repeated IMSI alert counts on its row.
  3. after 2 drone cycles ONE run: drone first, then GNSS, then IMSI (priority); the scheduler looks at the drone source 5 times in a
     row and at the GNSS and IMSI sources 2 times each.
  4. the AZ / EL come back: GNSS gets a JSON bearing on its angle port, imsi_df_req logs it, the drone requester prints it.
  5. everything exits cleanly.
    python3 DF/df_gate/tests/test_gnss_imsi_df.py
"""
import json, os, re, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
DF = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(DF, "python"))
import df_packets as dp  # noqa: E402

SCHED = os.path.join(DF, "build", "df_scheduler_test")
GNSS_REQ = os.path.join(DF, "build", "gnss_df_req")
IMSI_REQ = os.path.join(DF, "build", "imsi_df_req")
GATE = os.path.join(DF, "df_gate", "build", "df_gate")
QT_PLUGINS = os.path.expanduser("~/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins")
TMP = tempfile.mkdtemp(prefix="gnss_imsi_df_")
# AZ / EL the fake AoA answers per band (MHz): only so the test can find them again. Not results.
ANSWER = {2437.0: (45.0, 15.0), 1575.42: (120.0, 35.0), 1842.6: (300.0, 8.0)}
fails, procs = [], []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)[:1500]), flush=True)
    if not cond: fails.append(name)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait(cond, timeout, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        if cond(): return True
        time.sleep(step)
    return cond()


def text(path): return open(path, errors="replace").read() if os.path.exists(path) else ""


class FakeCore(threading.Thread):        # drone cycles set by the test; df_active / df_cf follow the scheduler's status
    def __init__(s, port):
        super().__init__(daemon=True); s.cycles = 0; s.active = False; s.cf = 0.0
        s.srv = socket.create_server(("127.0.0.1", port))
    def run(s):
        c, _ = s.srv.accept()
        while True:
            st = {"type": "status", "df_active": s.active, "module_cycles": [s.cycles, 0, 0, 0]}
            if s.active and s.cf: st["df_cf"] = s.cf
            try: c.sendall((json.dumps(st) + "\n").encode())
            except OSError: return
            time.sleep(0.2)


class Mirror(threading.Thread):          # the DF scheduler's status port -> the fake core's df_active / df_cf
    def __init__(s, port, core):
        super().__init__(daemon=True); s.port, s.core = port, core
    def run(s):
        for line in socket.create_connection(("127.0.0.1", s.port)).makefile():
            st = json.loads(line)
            s.core.active = st["active"]
            s.core.cf = st["bands"][0]["cf"] if st["bands"] else 0.0


class FakeAoa(threading.Thread):         # one source per band; every P4 answered with ANSWER
    def __init__(s, port):
        super().__init__(daemon=True); s.sock = socket.create_connection(("127.0.0.1", port))
    def run(s):
        while (p := dp.recv_packet(s.sock)) is not None:
            b = p.body
            if p.hdr.type == dp.TYPE_P2 and b.cycle == 3:
                dp.send_packet(s.sock, dp.P3(b.cf_hz, [1]), req_id=p.hdr.req_id)
            elif p.hdr.type == dp.TYPE_P4 and b.az_deg != b.az_deg:
                b.az_deg, b.el_deg = ANSWER.get(round(b.cf_hz / 1e6, 3), (0.0, 0.0))
                b.iq = b.iq[:, :0]
                dp.send_packet(s.sock, b, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns)


class FakeGnss(threading.Thread):        # the GNSS window: requests port (it listens, gnss_df_req connects) + angle port
    def __init__(s, req_port, angle_port):
        super().__init__(daemon=True); s.req = socket.create_server(("127.0.0.1", req_port)); s.c = None
        s.ang = socket.create_server(("127.0.0.1", angle_port)); s.bearings = []
    def run(s):
        threading.Thread(target=s._angles, daemon=True).start()
        s.c, _ = s.req.accept()
    def _angles(s):
        c, _ = s.ang.accept()
        for line in c.makefile(): s.bearings.append(json.loads(line))
    def event(s, ev, level):
        s.c.sendall((json.dumps({"event": ev, "freqHz": 1575420000, "band": "L1", "levelDb": level, "type": "jamming", "kind": "cw",
                                 "confidence": 0.9}) + "\n").encode())


def gate_list():
    with socket.create_connection(("127.0.0.1", CTL)) as c:
        c.sendall(b"list\n"); b = b""
        while not b.endswith(b"\n"): b += c.recv(65536)
    return json.loads(b)


def rows(): return {round(r["cf_hz"] / 1e6, 3): r for r in gate_list()["requests"]}


for b in (SCHED, GNSS_REQ, IMSI_REQ, GATE):
    if not os.path.exists(b): sys.exit(f"build it first: {b}")

cfg = {"module_port": 0, "aoa_port": 0, "sub_port": 0, "status_port": 0, "bw_hz": 5e6, "gain_db": 30, "scan_cycles": 3,
       "threshold_db": 10, "ant_mask": "0xF", "scan_samples": 4096, "track_samples": 1024, "request_cycles": 0, "max_freqs": 3,
       "t_revisit_s": 1, "p3_timeout_s": 2, "p4_timeout_s": 1, "max_attempts": 3, "priority_groups": 1, "track_weight_drone": 5,
       "track_weight_other": 2, "gather_s": 0.5}
open(os.path.join(TMP, "sched.cfg"), "w").write("".join(f"{k} = {v}\n" for k, v in cfg.items()))
sched_log = os.path.join(TMP, "sched.log")
sched = subprocess.Popen([SCHED, "--config", os.path.join(TMP, "sched.cfg")], stdout=subprocess.PIPE, stderr=open(sched_log, "w"), text=True)
procs.append(sched)
ready = sched.stdout.readline().split()
assert ready and ready[0] == "READY", "scheduler did not start: " + text(sched_log)
MODULE_PORT, AOA_PORT, _, STATUS_PORT = map(int, ready[1:5])
CORE, LISTEN, CTL, GNSS_P, ANGLE_P, IMSI_P = (free_port() for _ in range(6))
core = FakeCore(CORE); core.start()
FakeAoa(AOA_PORT).start()
Mirror(STATUS_PORT, core).start()
gnss = FakeGnss(GNSS_P, ANGLE_P); gnss.start()

env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_PLUGIN_PATH=QT_PLUGINS)
pf = os.path.join(TMP, "df_priority.conf")
open(pf, "w").write("mode = auto\norder = drone,gnss,imsi\ncycles = 2\nno_cycle_s = 0\nstart_timeout_s = 15\nbatch = 3\n")
gate_log, gnss_log, imsi_log, drone_log = (os.path.join(TMP, n) for n in ("gate.log", "gnss_df_req.log", "imsi_df_req.log", "drone.log"))
gate = subprocess.Popen([GATE, "--listen", str(LISTEN), "--control", str(CTL), "--df", f"127.0.0.1:{MODULE_PORT}",
                         "--core", f"127.0.0.1:{CORE}", "--df-status", f"127.0.0.1:{STATUS_PORT}", "--prio-file", pf], env=env, stdout=open(gate_log, "w"), stderr=subprocess.STDOUT)
procs.append(gate)
time.sleep(1.0)
# the real request programs, as run_all.sh starts them (only the ports differ)
gnss_req = subprocess.Popen([GNSS_REQ, "--gnss", f"127.0.0.1:{GNSS_P}", "--angles", f"127.0.0.1:{ANGLE_P}", "--df", f"127.0.0.1:{LISTEN}",
                             "--level-db", "40"], stdout=open(gnss_log, "w"), stderr=subprocess.STDOUT)
imsi_req = subprocess.Popen([IMSI_REQ, "--listen", f"127.0.0.1:{IMSI_P}", "--df", f"127.0.0.1:{LISTEN}"],
                            stdout=open(imsi_log, "w"), stderr=subprocess.STDOUT)
procs += [gnss_req, imsi_req]
try:
    check("1 gnss_df_req and imsi_df_req connect to the gate",
          wait(lambda: text(gnss_log).count("connected to DF gate") and text(imsi_log).count("connected to DF gate")
               and gnss.c is not None, 10), (text(gnss_log), text(imsi_log)))
    gnss.event("start", 45.0)                                       # jamming on L1 above 40 dB: one request
    lm = socket.create_connection(("127.0.0.1", IMSI_P))            # the IMSI module's list_monitor
    lm.sendall(b'{"source":7,"center_freq_hz":1842600000}\n')
    drone = subprocess.Popen([sys.executable, "-u", os.path.join(DF, "python", "tools", "df_send_request.py"), "--cf", "2437e6",
                              "--src", "DRONE", "--port", str(LISTEN)], stdout=open(drone_log, "w"), stderr=subprocess.STDOUT)
    procs.append(drone)
    wait(lambda: len(gate_list()["requests"]) == 3, 6)
    r = rows()
    check("1 GNSS request: src 1, group other, WAITING", r.get(1575.42, {}).get("src") == 1 and r[1575.42]["group"] == "other"
          and r[1575.42]["state"] == "WAITING", r)
    check("1 IMSI request: src 7, group other, WAITING", r.get(1842.6, {}).get("src") == 7 and r[1842.6]["group"] == "other"
          and r[1842.6]["state"] == "WAITING", r)
    check("1 the drone request: group drone, WAITING", r.get(2437.0, {}).get("group") == "drone" and r[2437.0]["state"] == "WAITING", r)

    gnss.event("update", 47.0)                                      # still above: no second request
    lm.sendall(b'{"source":7,"center_freq_hz":1842600000}\n')       # the next scan's alert: counts on the row
    time.sleep(1.0)
    r = rows()
    check("2 GNSS still above the threshold: no second request (one per crossing)", len(r) == 3 and r[1575.42]["requests"] == 1
          and text(gnss_log).count("-> DF request #") == 1, (r, text(gnss_log)))
    check("2 a repeated IMSI alert counts on its row", r[1842.6]["requests"] == 2 and text(imsi_log).count("-> DF request #") == 2, r)

    core.cycles = 1; time.sleep(0.6); core.cycles = 2
    check("3 2nd drone cycle: one run with all three bands",
          wait(lambda: all(x["state"] == "DF RUNNING" for x in rows().values()), 5), rows())
    glog = text(gate_log)
    m = re.search(r"AUTO: check \(after 2 drone cycles\): DF run with 3 request\(s\): (.*) \[run 1\]", glog)
    order = re.findall(r"(DRONE|gnss|IMSI) [\d.]+ MHz", m.group(1)) if m else []
    check("3 released in priority order: drone, GNSS, IMSI", order == ["DRONE", "gnss", "IMSI"], glog[-1200:])
    check("3 the scheduler tracks the drone source 5x, GNSS 2x and IMSI 2x, in the gate's order",
          wait(lambda: re.search(r"priority S1@2437\.000000 MHz x5 > S1@1575\.420000 MHz x2 > S1@1842\.600000 MHz x2 "
                                 r"\(source order DRONE > gnss > IMSI\)", text(sched_log)), 8),
          [l for l in text(sched_log).splitlines() if "step 6" in l])
    check("4 GNSS gets its bearing on the angle port (JSON, band L1)",
          wait(lambda: any(b.get("band") == "L1" and b.get("azDeg") == 120.0 for b in gnss.bearings), 8), (gnss.bearings, text(gnss_log)[-800:]))
    check("4 imsi_df_req receives its bearing", wait(lambda: "bearing 1842.6000 MHz: AZ 300.0 EL 8.0" in text(imsi_log), 8), text(imsi_log)[-800:])
    check("4 the drone requester receives its bearing", wait(lambda: "S1: AZ 45.00 deg" in text(drone_log), 8), text(drone_log)[-600:])
    lm.close()
finally:
    for p in reversed(procs): p.terminate()
    for p in procs:
        try: p.wait(10)
        except subprocess.TimeoutExpired: p.kill(); p.wait()
check("5 gate, scheduler, gnss_df_req and imsi_df_req exit cleanly",
      all(p.returncode == 0 for p in (gate, sched, gnss_req, imsi_req)), [p.returncode for p in (gate, sched, gnss_req, imsi_req)])
print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}  (logs: {TMP})")
sys.exit(1 if fails else 0)
