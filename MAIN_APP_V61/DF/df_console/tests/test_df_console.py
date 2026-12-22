#!/usr/bin/env python3
"""Offline end-to-end test of the DF console (DF plan 2026-12-21). No X310, nothing live: every port is a free test port.

    module requests (df_send_request.py) -> df_gate (offscreen) -> DF scheduler (build/df_scheduler_test, test radio, status port on)
                                              ^ fake core: drone cycles,                 <-> fake AoA: P3 per band, AZ / EL per source
                                                df_active / df_cf mirrored from the scheduler's status
    df_console (offscreen, --script) reads the gate's control port and the scheduler's status port, and presses its own buttons.

What is checked (from what the console's window shows, dumped by its script, against what the programs sent):
  1. header: gate / core / DF scheduler / AoA connected; MONITORING; Automatic, "Drone cycle 0 of 2"; the queue with groups, REFUSED.
  2. after 2 drone cycles the gate releases ONE run of 3 bands (drone first); the console shows DF RUNNING, the scheduler's phase, the
     track plan with drone sources 5 looks per round and GNSS 2, the AZ / EL the AoA answered, and the modules get their P4s.
  3. STOP DF (console button): the run is STOPPED, back to MONITORING, Automatic stays.
  4. Manual, Custom, group other, band 1842.6 MHz (console controls) reach the gate (its list answer) and are shown.
  5. Approve (console button) in Manual: the IMSI band runs (pinned), 2 looks per round, its AZ / EL shown.
  6. Back to MON: the run ENDED, Manual.
  7. Order and looks from the console: IMSI Up twice (IMSI > DRONE > GNSS), looks drone 3 / other 1: the gate saves them, passes them
     to the real DF scheduler (its log and its status), the console shows "DF scheduler uses: ..."; then Automatic: the next run takes
     its bands in that order and the scheduler tracks IMSI first, 1 look, then the drone sources 3 looks.
Screenshots of steps 2, 5 and 7: DF_CONSOLE_SHOTS=DIR (default: the test's temp dir).
    python3 DF/df_console/tests/test_df_console.py
"""
import json, os, socket, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__))
DF = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(DF, "python"))
import df_packets as dp  # noqa: E402

SCHED = os.path.join(DF, "build", "df_scheduler_test")
GATE = os.path.join(DF, "df_gate", "build", "df_gate")
CONSOLE = os.path.join(DF, "df_console", "build", "df_console")
QT_PLUGINS = os.path.expanduser("~/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins")
TMP = tempfile.mkdtemp(prefix="df_console_test_")
SHOTS = os.environ.get("DF_CONSOLE_SHOTS", TMP)
# AZ / EL the fake AoA answers, per (band MHz, source): only so the test can find them again on the screen. Not results.
ANSWER = {(2437.0, 1): (45.0, 15.0), (2437.0, 2): (200.0, 20.0), (5785.0, 1): (90.0, 12.0), (1575.42, 1): (120.0, 35.0),
          (1842.6, 1): (300.0, 8.0)}
SOURCES = {2437.0: [1, 2], 5785.0: [1], 1575.42: [1], 1842.6: [1]}
fails, procs = [], []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)[:1500]), flush=True)
    if not cond:
        fails.append(name)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class FakeCore(threading.Thread):
    """The core's status feed: drone cycles (module_cycles[0]) set by the test; df_active / df_cf as the DF scheduler reports."""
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


class Mirror(threading.Thread):
    """Reads the DF scheduler's status port (as the console does) and sets the fake core's df_active / df_cf from it."""
    def __init__(s, port, core):
        super().__init__(daemon=True); s.port, s.core, s.last = port, core, {}
    def run(s):
        c = socket.create_connection(("127.0.0.1", s.port)); f = c.makefile()
        for line in f:
            st = json.loads(line); s.last = st
            s.core.active = st["active"]
            s.core.cf = st["bands"][0]["cf"] if st["bands"] else 0.0


class FakeAoa(threading.Thread):
    """P3 after frame 3 of each band (sources from SOURCES); every P4 answered with ANSWER's AZ / EL."""
    def __init__(s, port):
        super().__init__(daemon=True); s.sock = socket.create_connection(("127.0.0.1", port)); s.p4 = 0
    def run(s):
        while (p := dp.recv_packet(s.sock)) is not None:
            b = p.body
            if p.hdr.type == dp.TYPE_P2 and b.cycle == 3:
                mhz = round(b.cf_hz / 1e6, 3)
                dp.send_packet(s.sock, dp.P3(b.cf_hz, SOURCES.get(mhz, [])), req_id=p.hdr.req_id)
            elif p.hdr.type == dp.TYPE_P4 and b.az_deg != b.az_deg:          # AZ null: the scheduler asks
                az, el = ANSWER.get((round(b.cf_hz / 1e6, 3), b.source_no), (0.0, 0.0))
                b.az_deg, b.el_deg = az, el
                b.iq = b.iq[:, :0]
                dp.send_packet(s.sock, b, p.hdr.req_id, p.hdr.seq, p.hdr.time_ns)
                s.p4 += 1


def ctl(cmd):
    with socket.create_connection(("127.0.0.1", CTL)) as c:
        c.sendall((cmd + "\n").encode()); b = b""
        while not b.endswith(b"\n"): b += c.recv(65536)
    return json.loads(b)


def request(src, mhz):
    out = open(os.path.join(TMP, f"module_{src}_{mhz}_{len(procs)}.log"), "w")   # a band asked again gets a log of its own
    p = subprocess.Popen([sys.executable, "-u", os.path.join(DF, "python", "tools", "df_send_request.py"), "--cf", str(mhz * 1e6),
                          "--src", src, "--port", str(LISTEN)], stdout=out, stderr=subprocess.STDOUT)
    procs.append(p); time.sleep(0.3); return out.name


def load(name):
    with open(os.path.join(TMP, name)) as f: return json.load(f)


def row(d, rid):                    # queue row of request #rid: [#, band, from, group, state, requests, run, az/el]
    return next((r for r in d["queue"] if r[0] == str(rid)), None)


for b in (SCHED, GATE, CONSOLE):
    if not os.path.exists(b): sys.exit(f"build it first: {b}")

# ---- the DF scheduler (test radio), the DF plan priority setup, status port on
cfg = {"module_port": 0, "aoa_port": 0, "sub_port": 0, "status_port": 0, "bw_hz": 5e6, "gain_db": 30, "scan_cycles": 3,
       "threshold_db": 10, "ant_mask": "0xF", "scan_samples": 4096, "track_samples": 1024, "request_cycles": 0, "max_freqs": 3,
       "t_revisit_s": 1, "p3_timeout_s": 2, "p4_timeout_s": 1, "max_attempts": 3, "priority_groups": 1, "track_weight_drone": 5,
       "track_weight_other": 2, "gather_s": 0.5}
open(os.path.join(TMP, "sched.cfg"), "w").write("".join(f"{k} = {v}\n" for k, v in cfg.items()))
sched = subprocess.Popen([SCHED, "--config", os.path.join(TMP, "sched.cfg")], stdout=subprocess.PIPE,
                         stderr=open(os.path.join(TMP, "sched.log"), "w"), text=True)
ready = sched.stdout.readline().split()
assert ready and ready[0] == "READY", "scheduler did not start: " + open(os.path.join(TMP, "sched.log")).read()
MODULE_PORT, AOA_PORT, SUB_PORT, STATUS_PORT = map(int, ready[1:5])
CORE, LISTEN, CTL = free_port(), free_port(), free_port()
core = FakeCore(CORE); core.start()
aoa = FakeAoa(AOA_PORT); aoa.start()
Mirror(STATUS_PORT, core).start()

env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_PLUGIN_PATH=QT_PLUGINS)
pf = os.path.join(TMP, "df_priority.conf")
open(pf, "w").write("mode = auto\norder = drone,gnss,imsi\ncycles = 2\nno_cycle_s = 0\nstart_timeout_s = 15\nbatch = 3\n")
gate = subprocess.Popen([GATE, "--listen", str(LISTEN), "--control", str(CTL), "--df", f"127.0.0.1:{MODULE_PORT}",
                         "--core", f"127.0.0.1:{CORE}", "--df-status", f"127.0.0.1:{STATUS_PORT}", "--prio-file", pf], env=env,
                        stdout=open(os.path.join(TMP, "gate.log"), "w"), stderr=subprocess.STDOUT)
time.sleep(1.0)

def gate_rows():
    with socket.create_connection(("127.0.0.1", CTL)) as c:
        c.sendall(b"list\n"); b = b""
        while not b.endswith(b"\n"): b += c.recv(65536)
    return json.loads(b)["requests"]


# the first requests reach the gate BEFORE the console starts (its first dump must not race a slow requester start)
request("terrestrial", 446.1)                       # #1 refused
m_drone = request("DRONE", 2437.0)                  # #2
request("gnss", 1575.42)                            # #3
m_imsi = request("IMSI", 1842.6)                    # #4
request("DRONE", 5785.0)                            # #5
t_end = time.time() + 15
while len(gate_rows()) < 5 and time.time() < t_end: time.sleep(0.1)
assert len(gate_rows()) == 5, "the 5 requests did not reach the gate: " + open(os.path.join(TMP, "gate.log")).read()[-1500:]

# ---- the console's own script: dumps of what it shows, its buttons, screenshots (times after its start)
script = f"""
3200 dump d1.json
8000 dump d2.json
8100 shot {SHOTS}/df_console_auto_run.png
9000 stop
11000 dump d3.json
12000 manual
12500 custom
13000 group other
13500 bands 1842.6
15000 dump d4.json
15500 approve 4
20000 dump d5.json
20100 shot {SHOTS}/df_console_manual_approve.png
21000 tomon
23000 dump d6.json
23500 up IMSI
24000 up IMSI
24500 looks 3 1
26500 dump d7.json
26600 shot {SHOTS}/df_console_order_looks.png
27000 default
27200 auto
33000 dump d8.json
33100 shot {SHOTS}/df_console_new_order_run.png
33500 quit
""".replace("dump ", f"dump {TMP}/")
open(os.path.join(TMP, "console.script"), "w").write(script)
T0 = time.time()
console = subprocess.Popen([CONSOLE, "--gate", f"127.0.0.1:{CTL}", "--status", f"127.0.0.1:{STATUS_PORT}", "--sub", f"127.0.0.1:{SUB_PORT}", "--script",
                            os.path.join(TMP, "console.script")], env=env,
                           stdout=open(os.path.join(TMP, "console.log"), "w"), stderr=subprocess.STDOUT)


def at(t):
    time.sleep(max(0.0, T0 + t - time.time()))


try:
    at(3.5); core.cycles = 1
    at(4.2); core.cycles = 2                        # the 2nd drone cycle: the gate's check
    at(25.0)                                        # step 7: new requests for the run in the new order (the old rows ended)
    request("DRONE", 2437.0); request("gnss", 1575.42); request("IMSI", 1842.6)
    while len(gate_rows()) < 8 and time.time() < T0 + 27.0: time.sleep(0.1)
    at(28.0); core.cycles = 3
    at(28.6); core.cycles = 4                       # 2 drone cycles after Automatic: the check
    console.wait(40)
finally:
    for p in procs: p.terminate()
    for p in (gate, sched): p.terminate()
    for p in (gate, sched): p.wait(5)
    if console.poll() is None: console.kill()

# ---- 1. before the run
d = load("d1.json")
check("1 header: gate, core, DF scheduler and AoA connected", d["gate"] == "Gate: connected" and d["core"] == "Core: connected"
      and d["sched"] == "DF scheduler: connected" and d["aoa"] == "AoA: connected", d)
check("1 MONITORING, Automatic every 2 drone cycles, 'Drone cycle 0 of 2.'", d["badge"] == "MONITORING" and d["auto"]
      and d["cycles"] == 2 and d["cycle_text"].startswith("Drone cycle 0 of 2."), d)
check("1 queue: 5 rows; terrestrial REFUSED; drone rows group drone, GNSS / IMSI group other, all WAITING",
      len(d["queue"]) == 5 and row(d, 1)[4].startswith("REFUSED") and row(d, 2)[3] == "drone" and row(d, 5)[3] == "drone"
      and row(d, 3)[3] == "other" and row(d, 4)[3] == "other" and all(row(d, i)[4] == "WAITING" for i in (2, 3, 4, 5)), d["queue"])
check("1 the reason of a refusal is the State cell's tooltip", d["why"].get("1") == "source not allowed", d["why"])
check("1 the order list (DRONE, GNSS, IMSI) and the looks (5, 2) as in the gate", d["order"] == ["1. DRONE", "2. GNSS", "3. IMSI"]
      and (d["looks_drone"], d["looks_other"]) == (5, 2), (d["order"], d["looks_drone"], d["looks_other"]))
check("1 ... and the DF scheduler uses them (from the gate)",
      d["prio_text"] == "DF scheduler uses: DRONE > GNSS > IMSI; a drone source 5x, an other source 2x per round.", d["prio_text"])
check("1 Approve names the best waiting request (#2, drone)", d["approve"] == "Approve #2" and d["approve_enabled"], d["approve"])
check("1 the band list is the requests received (not the refused one)",
      sorted(b["text"].split()[0] for b in d["bands"]) == ["1575.420", "1842.600", "2437.000", "5785.000"], d["bands"])

# ---- 2. the automatic run
d = load("d2.json")
check("2 DF RUNNING, monitoring paused", d["badge"].startswith("DF RUNNING") and d["paused"].startswith("Monitoring paused"), d)
check("2 one run of 3 bands: both drones + GNSS run, IMSI waits", all(row(d, i)[4] == "DF RUNNING" for i in (2, 3, 5))
      and row(d, 4)[4] == "WAITING" and row(d, 2)[6] == row(d, 3)[6] == row(d, 5)[6] == "1" and d["run"] == "Run 1: 3 band(s)",
      (d["queue"], d["run"]))
check("2 the scheduler's phase is shown (tracking, or the next cycle's scan with the last track plan kept)",
      "tracking round" in d["phase"] or "revisit" in d["phase"] or "the last answers" in d["phase"], d["phase"])
tr = {(t[1], t[0]): t for t in d["track"]}
check("2 track plan: drone 2437 S1, S2 and 5785 S1 at 5 looks per round, GNSS S1 at 2; drone first",
      set(tr) == {("2437.000", "S1"), ("2437.000", "S2"), ("5785.000", "S1"), ("1575.420", "S1")}
      and all(tr[k][4].endswith("(5/round)") for k in (("2437.000", "S1"), ("2437.000", "S2"), ("5785.000", "S1")))
      and tr[("1575.420", "S1")][4].endswith("(2/round)") and d["track"][-1][1] == "1575.420", d["track"])
check("2 AZ / EL as the AoA answered", tr[("2437.000", "S1")][6] == "45.0 / 15.0" and tr[("2437.000", "S2")][6] == "200.0 / 20.0"
      and tr[("1575.420", "S1")][6] == "120.0 / 35.0" and tr[("5785.000", "S1")][6] == "90.0 / 12.0", d["track"])
check("2 STOP DF enabled", d["stop_enabled"])
mlog = open(m_drone).read()
check("2 the drone module got its P4 results through the gate", "S1: AZ 45.00 deg" in mlog and "S2: AZ 200.00 deg" in mlog, mlog[-600:])
slog = open(os.path.join(TMP, "sched.log")).read()
check("2 the scheduler looked at drone sources 5 in a row, GNSS 2", "x5" in slog and "x2" in slog and "look 5/5" in slog,
      [l for l in slog.splitlines() if "step 6" in l][:3])

# ---- 3. STOP
d = load("d3.json")
check("3 STOP DF: the run's rows STOPPED, IMSI still WAITING, back to MONITORING, Automatic stays",
      all(row(d, i)[4] == "STOPPED" for i in (2, 3, 5)) and row(d, 4)[4] == "WAITING" and d["badge"] == "MONITORING" and d["auto"]
      and not d["stop_enabled"], (d["queue"], d["badge"]))

# ---- 4. Manual + Custom from the console
d = load("d4.json")
glog = open(os.path.join(TMP, "gate.log")).read()
check("4 Manual, Custom, group other, band 1842.6 shown", d["manual"] and d["custom"] and d["group"] == "other"
      and [b["text"].split()[0] for b in d["bands"] if b["checked"]] == ["1842.600"], d)
check("4 ... and they reached the gate (its log)", "mode MANUAL (by the control port)" in glog
      and "priority CUSTOM: group other, bands 1842.600 MHz" in glog, glog[-1500:])
check("4 the IMSI band is selected (no 'not selected'), the drone bands would not be", row(d, 4)[4] == "WAITING", row(d, 4))

# ---- 5. Approve in Manual
d = load("d5.json")
check("5 Approve #4 (console): IMSI 1842.6 DF RUNNING, pinned, run 2", row(d, 4)[4] == "DF RUNNING (pinned)" and row(d, 4)[6] == "2"
      and d["badge"].startswith("DF RUNNING"), (row(d, 4), d["badge"]))
check("5 track plan: IMSI S1, 2 looks per round, AZ / EL as answered", len(d["track"]) == 1 and d["track"][0][1] == "1842.600"
      and d["track"][0][4].endswith("(2/round)") and d["track"][0][6] == "300.0 / 8.0", d["track"])
mlog = open(m_imsi).read()
check("5 the IMSI module got its P4 results", "S1: AZ 300.00 deg" in mlog, mlog[-400:])

# ---- 6. Back to MON
d = load("d6.json")
check("6 Back to MON: the run ENDED, Manual, MONITORING", row(d, 4)[4].startswith("ENDED") and d["manual"] and d["badge"] == "MONITORING",
      (row(d, 4), d["manual"], d["badge"]))
# 2026-12-22: the AZ / EL answers (sub port) stay after DF ends; the request rows keep the last answer with AZ
ans = {(a[1], a[3], a[4], a[5]) for a in d["answers"]}
check("6 AZ / EL answers table (sub port) after DF ended: every answer the AoA gave, kept",
      "connected" in d["answers_text"] and {("2437.000", "S1", "45.0", "15.0"), ("2437.000", "S2", "200.0", "20.0"),
                                            ("5785.000", "S1", "90.0", "12.0"), ("1575.420", "S1", "120.0", "35.0"),
                                            ("1842.600", "S1", "300.0", "8.0")} <= ans, (d["answers_text"], d["answers"][:8]))
check("6 the request rows show AZ / EL after the run (#4 IMSI: 300.0 / 8.0); a request without a run none (#1 refused)",
      row(d, 4)[7].startswith("300.0 / 8.0") and row(d, 1)[7] == "-", (row(d, 4), row(d, 1)))
# ---- 7. order and looks from the console
d = load("d7.json")
glog = open(os.path.join(TMP, "gate.log")).read()
slog = open(os.path.join(TMP, "sched.log")).read()
check("7 Up / Up on IMSI and looks 3 / 1: shown", d["order"] == ["1. IMSI", "2. DRONE", "3. GNSS"] and (d["looks_drone"], d["looks_other"]) == (3, 1),
      (d["order"], d["looks_drone"], d["looks_other"]))
check("7 the gate took them and saved them", "priority IMSI > DRONE > gnss (by the control port)" in glog
      and "looks per round: drone sources 3, other sources 1 (by the control port)" in glog
      and "order = imsi,drone,gnss" in open(pf).read() and "looks_drone = 3" in open(pf).read(), glog[-1200:])
check("7 the real DF scheduler got them (its log)", "track order IMSI > DRONE > gnss" in slog
      and "looks per round: drone sources 3, other sources 1" in slog, [l for l in slog.splitlines() if "settings" in l])
check("7 the console shows the scheduler uses them",
      d["prio_text"] == "DF scheduler uses: IMSI > DRONE > GNSS; a drone source 3x, an other source 1x per round.", d["prio_text"])
d = load("d8.json")
import re
m = re.findall(r"AUTO: check \(after 2 drone cycles\): DF run with 3 request\(s\): (.*) \[run", glog := open(os.path.join(TMP, "gate.log")).read())
check("7 Automatic again: the run takes its 3 bands in the new order (IMSI, DRONE, gnss)",
      bool(m) and re.findall(r"(DRONE|gnss|IMSI) [\d.]+ MHz", m[-1]) == ["IMSI", "DRONE", "gnss"], m[-1:] or glog[-800:])
check("7 ... and the scheduler tracks IMSI first (1 look), then the drone sources (3), then GNSS (1)",
      re.search(r"priority S1@1842\.6\d* MHz > S1@2437\.0\d* MHz x3 > S2@2437\.0\d* MHz x3 > S1@1575\.42\d* MHz "
                r"\(source order IMSI > DRONE > gnss\)", open(os.path.join(TMP, "sched.log")).read()) is not None,
      [l for l in open(os.path.join(TMP, "sched.log")).read().splitlines() if "step 6" in l][-2:])
tr = d["track"]
check("7 the console's track plan: IMSI S1 at 1/round first, drone 3/round, GNSS 1/round last, every source answered (the last one too)",
      len(tr) == 4 and tr[0][1] == "1842.600" and tr[0][4].endswith("(1/round)") and tr[1][4].endswith("(3/round)")
      and tr[-1][1] == "1575.420" and tr[-1][4].endswith("(1/round)") and all(int(t[5]) >= 1 for t in tr)
      and tr[-1][6] == "120.0 / 35.0", tr)
clog = open(os.path.join(TMP, "console.log")).read()
check("every console command answered 'done' by the gate", all(f"{c}: done" in clog for c in
      ("stop", "mode manual", "priority custom", "custom group other", "approve 4", "tomon", "prio 4,7,1", "prio 7,4,1",
       "looks 3 1", "priority default", "mode auto")), clog[-1500:])
check("the console and the gate exit cleanly (exit code 0, no abort)", console.returncode == 0 and gate.returncode == 0
      and "corrupted" not in clog and "Abort" not in clog, (console.returncode, gate.returncode))
check("screenshots saved", all(os.path.getsize(os.path.join(SHOTS, f)) > 20000 for f in
      ("df_console_auto_run.png", "df_console_manual_approve.png", "df_console_order_looks.png", "df_console_new_order_run.png")))
print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}  (logs, dumps: {TMP}; screenshots: {SHOTS})")
sys.exit(1 if fails else 0)
