#!/usr/bin/env python3
"""Offline test of the Operations tab (ops_console) against the REAL programs on test ports, no X310:
mon_scheduler_testradio (the core's own code on a test radio, lane 3 started with --disable 3; lanes = docs/NAMING.md), the AoA bridge (flow-test angles),
the DF request gate (df_gate) and ops_console (offscreen), driven by a --script with the same code paths as its buttons.

Checks (each from the programs' own output, nothing assumed):
  1. lane 3 is disabled from the start (core log) and the console shows it.
  2. Disable / Enable lane 1 from the console reach the core ([ctl] answers) and the console reports both changes.
  3. A terrestrial request waits in the gate; the console shows WAITING; Approve from the console -> DF RUNNING, the core
     pauses monitoring, scans, tracks, AoA answers arrive, and after the request ends monitoring resumes.
  4. Bandwidth settings (no host DSP, 2026-12-07): the field is the FPGA lane BW; above 80 MHz, below 100 kHz and a raw lane
     that is not 100 MHz / N are refused; lane BW 80 / 0.8 / 80 MHz + raw lane 3 20 MS/s is saved as rate = BW / 2 (raw = BW).
  5. A module switch runs run_all.sh module NAME stop (a fake run_all here: the real modules are not touched).
    python3 tests/test_ops_console.py
"""
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

APP = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(APP, "DF", "python"))
import df_packets as dp  # noqa: E402

CORE = os.path.join(APP, "cpp", "build", "tests", "mon_scheduler_testradio")
BRIDGE = os.path.join(APP, "AOA", "aoa_bridge", "build", "aoa_bridge")
GATE = os.path.join(APP, "DF", "df_gate", "build", "df_gate")
OPS = os.environ.get("OPS_BIN") or os.path.join(APP, "ops_console", "build", "ops_console")   # OPS_BIN: another build (test only)
QT_PLUGINS = os.path.expanduser("~/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_file(path, pattern, timeout):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with open(path, errors="replace") as f:
                if re.search(pattern, f.read()):
                    return True
        except OSError:
            pass
        time.sleep(0.2)
    return False


fails = []


def check(ok, what):
    print(("  [PASS] " if ok else "  [FAIL] ") + what, flush=True)
    if not ok:
        fails.append(what)


def main():
    tmp = tempfile.mkdtemp(prefix="ops_test_")
    procs = []
    env_qt = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_PLUGIN_PATH=QT_PLUGINS)
    try:
        feed, mod, dm, da, ds, gl, gc = (free_port() for _ in range(7))
        # DF config: the real one with test ports and small captures; the 12.5 kHz channel filter off (the test radio's
        # source is a wide test signal, not a DMR radio)
        over = {"module_port": dm, "aoa_port": da, "sub_port": ds, "scan_samples": 8192, "track_samples": 8192,
                "p3_timeout_s": 5, "p4_timeout_s": 5, "channel_bw_terrestrial": 0,
                "status_port": -1}   # DF plan 2026-12-21: the real file opens the status port 5804 (live); off in this test
        lines = []
        for line in open(os.path.join(APP, "DF", "config", "df_scheduler.cfg")):
            k = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
            lines.append(f"{k} = {over.pop(k)}\n" if k in over else line)
        lines += [f"{k} = {v}\n" for k, v in over.items()]
        dfcfg = os.path.join(tmp, "df.cfg")
        open(dfcfg, "w").writelines(lines)
        core_log = os.path.join(tmp, "core.log")
        procs.append(subprocess.Popen([CORE, "--test-source", "60,120", "--module-port", str(mod), "--feed-port", str(feed),
                                       "--results", tmp, "--df", dfcfg, "--disable", "3"],
                                      stdout=open(core_log, "w"), stderr=subprocess.STDOUT))
        if not wait_file(core_log, r"DF Freq Scheduler running inside", 30):
            sys.exit("core did not start:\n" + open(core_log).read()[-3000:])
        # AoA bridge (flow-test angles: uncalibrated, this is only the flow)
        bcfg = os.path.join(tmp, "aoa.cfg")
        txt = open(os.path.join(APP, "AOA", "aoa_bridge", "config", "aoa_bridge_flowtest.cfg")).read()
        txt = re.sub(r"(?m)^port\s*=.*$", f"port = {da}", txt)
        txt = re.sub(r"(?m)^cal_port\s*=.*$", "cal_port = 0", txt)
        txt = re.sub(r"(?m)^live_port\s*=.*$", "live_port = 0", txt)
        txt = re.sub(r"(?m)^cal_save_dir\s*=.*$", f"cal_save_dir = {tmp}", txt)
        open(bcfg, "w").write(txt)
        blog = os.path.join(tmp, "bridge.log")
        procs.append(subprocess.Popen([BRIDGE, "--config", bcfg], stdout=open(blog, "w"), stderr=subprocess.STDOUT))
        if not wait_file(blog, r"connected to the scheduler", 20):
            sys.exit("bridge did not connect:\n" + open(blog).read()[-2000:])
        glog = os.path.join(tmp, "gate.log")
        # DF plan 2026-12-21: the gate's defaults are now drone / GNSS / IMSI only and AUTOMATIC every 5 drone cycles; this test sends
        # a terrestrial request and Approves it by hand, so: terrestrial allowed, MANUAL, in a priority file of its own
        gprio = os.path.join(tmp, "df_priority.conf")
        open(gprio, "w").write("mode = manual\norder = terrestrial\n")
        procs.append(subprocess.Popen([GATE, "--listen", str(gl), "--control", str(gc), "--df", f"127.0.0.1:{dm}",
                                       "--core", f"127.0.0.1:{feed}", "--allow", "2", "--df-status", "off", "--prio-file", gprio],
                                      stdout=open(glog, "w"), stderr=subprocess.STDOUT, env=env_qt))
        time.sleep(2)
        # settings file + a fake run_all.sh (records its arguments)
        conf = os.path.join(tmp, "lanes.conf")
        # its own known settings (not the live file, which the user changes): all 4 on, the 2026-12-01 defaults
        open(conf, "w").write("# test settings\nlane0_enabled=1\nlane0_schedule=module\nlane0_rate=20000000\nlane1_enabled=1\nlane1_rate=2000000\n"
                              "lane3_enabled=1\nlane3_rate=1000000\nlane3_raw=1\nlane3_module_rate=0\nlane2_enabled=1\nlane2_rate=1000000\n"
                              "link_limit=24000000\nmodule_idle_s=10\n")
        runall = os.path.join(tmp, "run_all.sh")
        open(runall, "w").write(f"#!/bin/sh\necho \"fake run_all $*\" >> {tmp}/runall_calls.txt\necho \"[run_all] fake: $*\"\n")
        os.chmod(runall, 0o755)
        shot = os.path.join(tmp, "ops.png")
        script = os.path.join(tmp, "script.txt")
        open(script, "w").write("""3000 select-lane 1
3500 disable 1
9000 enable 1
10000 set-rate 0 90 MHz
10500 save
10600 set-rate 0 80 MHz
10650 set-rate 3 30 MHz
10700 save
10800 set-rate 3 20 MHz
10850 set-rate 2 50 kHz
10900 save
10950 set-rate 2 80 MHz
11000 set-rate 1 800 kHz
11500 save
12000 module drone stop
14000 approve-first
24000 shot %s
75000 shot %s
76000 quit
""" % (os.path.join(tmp, "ops_df.png"), shot))
        ops_out = os.path.join(tmp, "ops.out")
        ops = subprocess.Popen([OPS, "--feed-port", str(feed), "--gate-port", str(gc), "--sub-port", str(ds), "--core-log", core_log,
                                "--conf", conf, "--runall", runall, "--script", script],
                               stdout=open(ops_out, "w"), stderr=subprocess.STDOUT, env=dict(env_qt, OPS_ECHO="1"))
        procs.append(ops)
        # the terrestrial module's request (src 2) to the gate at ~5 s; the connection stays open (a closed one = module gone)
        time.sleep(5)
        m = socket.create_connection(("127.0.0.1", gl), timeout=5)
        dp.send_packet(m, dp.ModuleRequest(4.1e9, dp.SRC_TERRESTRIAL, dp.NULL))
        rc = ops.wait(timeout=120)
        procs.remove(ops)
        m.close()
        out = open(ops_out, errors="replace").read()
        clog = open(core_log, errors="replace").read()
        print("== results")
        check(rc == 0, "ops_console exits cleanly (rc %s)" % rc)
        check("[plan] lane 3 DISABLED from the start" in clog, "core: lane 3 disabled from the start (--disable 3)")
        check("-> core: DISABLE 1" in out and "[ctl] lane 1 DISABLED" in clog, "Disable lane 1 from the console reached the core")
        check("lane 1 DISABLED: not monitored" in out, "console reports lane 1 DISABLED (from the core's status)")
        check("-> core: ENABLE 1" in out and "[ctl] lane 1 ENABLED" in clog, "Enable lane 1 from the console reached the core")
        check("lane 1 ENABLED: monitored again" in out, "console reports lane 1 ENABLED again")
        check(re.search(r"request #1 from terrestrial, 4100\.0000 MHz: WAITING", out) is not None, "console shows the request WAITING")
        check("-> gate: approve 1" in out, "Approve sent from the console")
        check(re.search(r"request #1 .*: DF RUNNING", out) is not None, "gate: DF RUNNING after Approve")
        check("MONITORING PAUSED" in out, "console: monitoring paused while DF runs")
        n_ans = len(re.findall(r"P4 S\d+ from AoA: AZ", out))
        check(n_ans >= 3, "AoA answers shown in the event log (%d)" % n_ans)
        check(re.search(r"request #1 .*: DONE", out) is not None and "MONITORING RESUMED" in out,
              "request DONE and monitoring resumed (the 10-answers rule ended it)")
        check("settings NOT saved: lane 0: above 80 MHz" in out, "typed lane 0 BW 90 MHz refused (above the 80 MHz TwinRX band)")
        check("settings NOT saved: lane 3: raw lane: must be 100 MHz / N" in out, "typed raw lane 3 30 MHz refused (not 100 MHz / N)")
        check("settings NOT saved: lane 2: below 100 kHz" in out, "typed lane 2 BW 50 kHz refused (below 100 kHz)")
        c = dict(l.strip().split("=", 1) for l in open(conf) if "=" in l and not l.startswith("#"))
        got = {k: c.get(k) for k in ("lane0_rate", "lane1_rate", "lane2_rate", "lane3_rate")}
        check(got == {"lane0_rate": "40000000", "lane1_rate": "400000", "lane2_rate": "40000000", "lane3_rate": "20000000"}
              and "settings saved" in out, "lane BW 80 / 0.8 / 80 MHz + raw 20 MS/s saved as rates BW/2 (raw = BW) (%s)" % got)
        check(open(conf).read().startswith("# test settings") and c.get("link_limit") == "24000000",
              "comment line and unknown key (link_limit) kept in the file")
        calls = open(os.path.join(tmp, "runall_calls.txt")).read() if os.path.exists(os.path.join(tmp, "runall_calls.txt")) else ""
        check("fake run_all module drone stop" in calls, "module switch ran run_all.sh module drone stop")
        check(os.path.getsize(shot) > 20000 if os.path.exists(shot) else False, "screenshot written")
        keep = os.environ.get("OPS_KEEP")
        if keep:
            os.makedirs(keep, exist_ok=True)
            for f in ("ops.png", "ops_df.png", "ops.out", "core.log", "gate.log"):
                if os.path.exists(os.path.join(tmp, f)):
                    shutil.copy(os.path.join(tmp, f), keep)
    finally:
        for p in reversed(procs):
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        shutil.rmtree(tmp, ignore_errors=True)
    print("== %s (%d failed)" % ("PASS" if not fails else "FAIL", len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
