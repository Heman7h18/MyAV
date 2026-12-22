#!/usr/bin/env python3
"""Offline test of the drone cycle count (DF plan 2026-12-21) on the REAL core code (build/tests/mon_scheduler_testradio, test radio,
free ports, the DF scheduler inside with the real DF config on test ports), and of df_gate reading it.

  1. A module on lane 0 says hello (MODH) and sends 'C' (CYCLE_DONE) 3 times, a module on lane 1 once: the core's status on the feed
     port shows "module_cycles":[3,1,0,0] and its log names the module and the count.
  2. The DF scheduler inside the core opens its status port (DF console): one df_status line, idle, drone x5 / other x2.
  3. df_gate (offscreen) on this core: reads the count; 2 more drone cycles -> "since" 2; a DRONE request waits (cycles = 5 in its
     priority file); 3 more cycles -> the 5th: the gate releases it to the core's DF scheduler (which waits for the AoA: none here).
     The gate's order and looks (from its priority file: 4 and 3 looks, order drone,gnss,imsi) reach the DF scheduler inside the core
     through its status port: its status shows them, the gate reports "in sync".
  4. Bytes from an old module (no 'C') change nothing; the core still answers credits.
    python3 cpp/tests/test_module_cycles.py
"""
import json, os, re, socket, struct, subprocess, sys, tempfile, time
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(APP, "DF", "python"))
import df_packets as dp  # noqa: E402
CORE = os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
GATE = os.path.join(APP, "DF", "df_gate", "build", "df_gate")
QT_PLUGINS = os.path.expanduser("~/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins")
OFFSET = [0, 1, 3, 2]                      # protocol.hpp LANE_PORT_OFFSET: lane 0 base+0, lane 1 base+1, lane 2 base+3, lane 3 base+2
fails, procs = [], []
tmp = tempfile.mkdtemp(prefix="module_cycles_")


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "   " + str(info)[:1500]), flush=True)
    if not cond: fails.append(name)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def wait_file(path, pattern, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if os.path.exists(path) and re.search(pattern, open(path, errors="replace").read()): return True
        time.sleep(0.2)
    return False


class Feed:
    def __init__(s, port):
        s.c = socket.create_connection(("127.0.0.1", port), timeout=5); s.f = s.c.makefile()
    def status(s, cond=lambda st: True, timeout=10):
        end = time.time() + timeout; st = None
        while time.time() < end:
            o = json.loads(s.f.readline())
            if o.get("type") == "status":
                st = o
                if cond(o): return o
        return st


def module(lane, name):
    m = socket.create_connection(("127.0.0.1", base + OFFSET[lane]), timeout=5)
    m.sendall(b"MODH" + name.encode().ljust(28, b"\0"))
    h = b""
    while len(h) < 20: h += m.recv(20 - len(h))
    magic, ver, ln = h[:4], *struct.unpack_from("<II", h, 4)
    return m, (magic, ver, ln)


def gate_list():
    with socket.create_connection(("127.0.0.1", gc)) as c:
        c.sendall(b"list\n"); b = b""
        while not b.endswith(b"\n"): b += c.recv(65536)
    return json.loads(b)


base, feed, dm, da, ds, dst, gl, gc = (free_port() for _ in range(8))
over = {"module_port": dm, "aoa_port": da, "sub_port": ds, "status_port": dst}
lines = []
for line in open(os.path.join(APP, "DF", "config", "df_scheduler.cfg")):
    k = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
    lines.append(f"{k} = {over.pop(k)}\n" if k in over else line)
lines += [f"{k} = {v}\n" for k, v in over.items()]
open(os.path.join(tmp, "df.cfg"), "w").writelines(lines)
core_log = os.path.join(tmp, "core.log")
procs.append(subprocess.Popen([CORE, "--test-source", "60,120", "--module-port", str(base), "--feed-port", str(feed), "--results", tmp,
                               "--df", os.path.join(tmp, "df.cfg"), "--disable", "3"], stdout=open(core_log, "w"), stderr=subprocess.STDOUT))
try:
    if not wait_file(core_log, r"DF Freq Scheduler running inside", 30): sys.exit("core did not start:\n" + open(core_log).read()[-3000:])
    time.sleep(0.5)
    f = Feed(feed)
    st = f.status()
    check("1 the core's status carries module_cycles, all 0 at the start", st.get("module_cycles") == [0, 0, 0, 0], st.get("module_cycles"))
    m0, h0 = module(0, "drone_test")
    m1, h1 = module(1, "terr_test")
    # (the hello's lane field is lane + 1 today, module_server.cpp "sh.lane = ch_ + 1", while PROTOCOL.md says 0..3: older than
    #  this change and not touched by it, reported in the change notes; only magic + version are checked here)
    check("1 modules say hello on lanes 0 and 1 (MONS v2)", h0[:2] == (b"MONS", 2) and h1[:2] == (b"MONS", 2), (h0, h1))
    m0.sendall(b"C"); time.sleep(0.05); m0.sendall(b"CC"); m1.sendall(b"C")
    st = f.status(lambda o: o.get("module_cycles") == [3, 1, 0, 0])
    check("1 3 'C' on lane 0 + 1 on lane 1 -> module_cycles [3,1,0,0]", st.get("module_cycles") == [3, 1, 0, 0], st.get("module_cycles"))
    log = open(core_log, errors="replace").read()
    check("1 the core logs each cycle with the module's name",
          "[cycle] lane 0: 'drone_test' finished cycle 3" in log and "[cycle] lane 1: 'terr_test' finished cycle 1" in log,
          [l for l in log.splitlines() if "[cycle]" in l])

    s = socket.create_connection(("127.0.0.1", dst), timeout=5)
    o = json.loads(s.makefile().readline()); s.close()
    check("2 the core's DF scheduler opens the status port: df_status, idle, priority groups, drone x5 / other x2",
          o.get("type") == "df_status" and o.get("phase") == "idle" and o.get("priority_groups") is True
          and o.get("weights") == {"drone": 5, "other": 2}, o)

    prio = os.path.join(tmp, "df_priority.conf")
    open(prio, "w").write("mode = auto\norder = drone,gnss,imsi\ncycles = 5\nno_cycle_s = 0\nbatch = 3\nlooks_drone = 4\nlooks_other = 3\n")
    procs.append(subprocess.Popen([GATE, "--listen", str(gl), "--control", str(gc), "--df", f"127.0.0.1:{dm}", "--core", f"127.0.0.1:{feed}",
                                   "--df-status", f"127.0.0.1:{dst}", "--prio-file", prio], env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_PLUGIN_PATH=QT_PLUGINS),
                                  stdout=open(os.path.join(tmp, "gate.log"), "w"), stderr=subprocess.STDOUT))
    time.sleep(2)
    c = gate_list()["cycles"]
    check("3 the gate reads the core's drone cycle count (3), counting from there", c["count"] == 3 and c["since"] == 0, c)
    s = socket.create_connection(("127.0.0.1", dst), timeout=5)
    o = json.loads(s.makefile().readline()); s.close()
    check("3 the gate's order and looks reach the DF scheduler inside the core (weights 4 / 3, order 4,1,7), gate in sync",
          o.get("weights") == {"drone": 4, "other": 3} and o.get("order") == [4, 1, 7] and gate_list()["sched"]["in_sync"],
          (o.get("weights"), o.get("order"), gate_list()["sched"]))
    check("3 the core's log shows the settings", wait_file(core_log, r"settings \(conn \d+, .*\): track order DRONE > gnss > IMSI", 3)
          and wait_file(core_log, r"looks per round: drone sources 4, other sources 3", 3), open(core_log).read()[-1200:])
    req = socket.create_connection(("127.0.0.1", gl), timeout=5)
    dp.send_packet(req, dp.ModuleRequest(2.437e9, dp.SRC_DRONE, dp.NULL))
    m0.sendall(b"CC"); time.sleep(1.5)
    l = gate_list()
    check("3 2 more drone cycles: since 2, the DRONE request still WAITING", l["cycles"]["since"] == 2
          and l["requests"][0]["state"] == "WAITING", (l["cycles"], l["requests"]))
    m0.sendall(b"CCC"); time.sleep(1.5)
    l = gate_list(); glog = open(os.path.join(tmp, "gate.log")).read()
    check("3 the 5th drone cycle: the gate releases it to the core's DF scheduler",
          l["requests"][0]["state"] in ("DF RUNNING", "CONNECTING") and "AUTO: check (after 5 drone cycles)" in glog, (l, glog[-800:]))
    check("3 the core's DF scheduler got the request (it waits for the AoA, none in this test)",
          wait_file(core_log, r"module request req_id=1 CF 2437\.000000 MHz .* from DRONE", 5), open(core_log).read()[-1500:])

    m0.sendall(b"R"); time.sleep(0.5)
    st = f.status(lambda o: o.get("module_cycles") != [3, 1, 0, 0] and o.get("module_cycles")[0] >= 8, timeout=5)
    check("4 a credit byte ('R') does not count as a cycle", st.get("module_cycles") == [8, 1, 0, 0], st.get("module_cycles"))
    req.close(); m0.close(); m1.close()
finally:
    for p in reversed(procs): p.terminate()
    for p in procs:
        try: p.wait(10)
        except subprocess.TimeoutExpired: p.kill()
check("the core and the gate exit cleanly on SIGTERM", all(p.returncode == 0 for p in procs), [p.returncode for p in procs])
print(f"\n{'ALL PASS' if not fails else 'FAILED: ' + ', '.join(fails)}  (logs: {tmp})")
sys.exit(1 if fails else 0)
