#!/usr/bin/env python3
# test_antsw_sim.py -- host / GNU Radio checks for antsw_host in --sim mode (no USRP is touched).
# Run with the rfnoc3 python (pyzmq, GNU Radio 3.8). Local work, never published.
#   protocol HOST TRACE PORT          replies, deadlines, literal register trace, exit code
#   grc      HOST TRACE PORT GRCDIR   the generated GR 3.8 flowgraph drives the host (Qt offscreen)
#   editor   HOST TRACE PORT GRCDIR   GRC-editor-style evaluation must send nothing (+ positive control)
# Exit 0 = all checks of that mode passed.
import os
import signal
import subprocess
import sys
import time

import zmq

fails = 0


def check(cond, what):
    global fails
    print("  %s  %s" % ("ok  " if cond else "FAIL", what))
    if not cond:
        fails += 1


def start_host(host, trace, port):
    p = subprocess.Popen([host, "--sim", trace, "--ctl-port", str(port)],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(0.7)
    return p


def stop_host(p):
    p.send_signal(signal.SIGINT)
    out, _ = p.communicate(timeout=10)
    return p.returncode, out


def req(port, msg, until_ms=None, timeout=3000):
    s = zmq.Context.instance().socket(zmq.REQ)
    for o, v in ((zmq.LINGER, 0), (zmq.RCVTIMEO, timeout), (zmq.SNDTIMEO, timeout)):
        s.setsockopt(o, v)
    s.connect("tcp://127.0.0.1:%d" % port)
    if until_ms is None:
        until_ms = int(time.time() * 1000) + 3000
    s.send_string(msg if until_ms == 0 else "%s until=%d" % (msg, until_ms))
    try:
        return s.recv_string()
    finally:
        s.close()


def trace_lines(path):
    return [l.rstrip("\n") for l in open(path) if not l.startswith("#")]


# CTRL off (flush), CTRL on 9600 baud @ 200 MHz, CLEAR -- nothing else (no GPIO register)
BRINGUP = ["W f8 00000000", "W f8 80005161", "W fb 00000000"]


def mode_protocol(host, trace, port):
    p = start_host(host, trace, port)
    cases = [("ping", "OK pong"), ("status", "OK ant=unknown byte=-- db15=3 baud=9600 cpb=20833"),
             ("ant 3", "OK ant=3 byte=04 frames=2"), ("ant 1", "OK ant=1 byte=01 frames=4"),
             ("ant 8", "OK ant=8 byte=80 frames=6"), ("ant none", "OK ant=none byte=00 frames=8"),
             ("ant 9", "ERR ant: must be 1..8 or none"), ("ant", "ERR ant: antenna missing"),
             ("out a5", "ERR unknown command 'out'"), ("pin 3", "ERR unknown command 'pin'"),
             ("ant 6", "OK ant=6 byte=20 frames=10"), ("ant 2", "OK ant=2 byte=02 frames=12"),
             ("ant 4", "OK ant=4 byte=08 frames=14"), ("ant 5", "OK ant=5 byte=10 frames=16"),
             ("ant 7", "OK ant=7 byte=40 frames=18")]
    for msg, want in cases:
        rep = req(port, msg)
        check(rep.startswith(want), "%-12s -> %s" % (msg, rep))
    rep = req(port, "ant 2", until_ms=int(time.time() * 1000) - 5000)
    check(rep.startswith("ERR expired"), "expired deadline refused -> %s" % rep)
    rep = req(port, "status")
    check("ant=7 byte=40" in rep, "the expired command changed nothing -> %s" % rep)
    rep = req(port, "ant 1", until_ms=0)
    check(rep.startswith("OK ant=1 byte=01"), "no deadline is accepted -> %s" % rep)
    rc, out = stop_host(p)
    check(rc == 0, "Ctrl-C -> exit 0 (got %s)" % rc)
    check("data on DB-15 pin 3 (front-panel Data[1])" in out, "host reports DB-15 pin 3")
    # Y0 = ant 1 ... Y7 = ant 8: the expected chip outputs are LITERAL bytes, one line high each
    want = BRINGUP + ["W fa 00000004", "X 04", "W fa 00000001", "X 01", "W fa 00000080", "X 80",
                      "W fa 00000000", "X 00", "W fa 00000020", "X 20", "W fa 00000002", "X 02",
                      "W fa 00000008", "X 08", "W fa 00000010", "X 10", "W fa 00000040", "X 40",
                      "W fa 00000001", "X 01"]
    got = trace_lines(trace)
    check(got == want, "trace == literal expected register sequence (%d lines)" % len(got))
    if got != want:
        print("    got :", got)
        print("    want:", want)


def run_qt(gen_py_dir, port, actions):
    """Run the generated flowgraph in this process (Qt offscreen) and perform actions."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, gen_py_dir)
    from PyQt5 import Qt
    import antenna_select
    qapp = Qt.QApplication([])
    tb = antenna_select.antenna_select(host_addr="tcp://127.0.0.1:%d" % port)
    tb.start()
    tb.show()

    def pump(sec):
        t = time.time() + sec
        while time.time() < t:
            qapp.processEvents()
            time.sleep(0.02)
    for a in actions:
        if a[0] == "wait":
            pump(a[1])
        elif a[0] == "set":
            tb.set_ant(a[1])
            pump(0.01)
        elif a[0] == "call":
            a[1](tb)
    tb.stop()
    tb.wait()
    return tb


def mode_grc(host, trace, port, gen_dir):
    p = start_host(host, trace, port)
    seen = {}

    def snap(key):
        return ("call", lambda tb: seen.__setitem__(key, (tb.get_host_status(), tb.get_last_cmd(), tb.get_sent())))
    labels = ("call", lambda tb: seen.__setitem__("labels", (list(tb._ant_options), list(tb._ant_labels))))
    run_qt(gen_dir, port, [labels, ("wait", 2.0), snap("start"), ("set", 3), ("wait", 1.5), snap("ant3"),
                           ("set", 0), ("wait", 1.5), snap("none"),
                           ("set", 1), ("set", 2), ("set", 5), ("wait", 2.0), snap("burst"), ("set", 8), ("wait", 1.5),
                           snap("ant8")])
    rc, out = stop_host(p)
    for k in ("start", "ant3", "none", "burst", "ant8"):
        print("    %-5s status=%r last=%r gui=%r" % ((k,) + seen.get(k, ("?", "?", "?"))))
    check(seen["start"][0].startswith("antenna unknown") and "nothing sent" in seen["start"][2],
          "at start the GUI shows the host's antenna (unknown) and sends nothing")
    check(seen["ant3"][0].startswith("antenna 3 -> Y2 high (byte 04)") and "OK ant=3 byte=04" in seen["ant3"][1], "chooser -> ant 3 -> Y2")
    check(seen["none"][0].startswith("none -> all outputs low (byte 00)"), "chooser -> none -> all low")
    check(seen["burst"][0].startswith("antenna 5 -> Y4 high (byte 10)"), "a burst of 3 clicks ends on the last one (ant 5 -> Y4)")
    check(seen["ant8"][0].startswith("antenna 8 -> Y7 high (byte 80)") and "DB-15 pin 3" in seen["ant8"][0], "chooser -> ant 8 -> Y7, DB-15 pin 3")
    lab = seen.get("labels", ([], []))
    check(list(zip(lab[0], lab[1])) == [(0, "none")] + [(n, "ant %d" % n) for n in range(1, 9)],
          "GUI buttons: 'none' = 0, 'ant n' = n for n = 1..8 (%s)" % list(zip(lab[0], lab[1])))
    pairs = [l for l in trace_lines(trace) if l.startswith("W fa ")]
    xs = [l for l in trace_lines(trace) if l.startswith("X ")]
    check(xs[0] == "X 04" and xs[1] == "X 00" and xs[-2] == "X 10" and xs[-1] == "X 80", "trace order 04, 00, ..., 10, 80")
    check(4 <= len(pairs) <= 6, "burst: %d pairs for 6 clicks (latest wins; earlier ones only if already sent)" % len(pairs))
    check(rc == 0, "host exit 0")


def mode_editor(host, trace, port, gen_dir):
    """What the GRC editor does: import the module, evaluate connect()/select() repeatedly, never call
    status(). Nothing may reach the host."""
    p = start_host(host, trace, port)
    sys.path.insert(0, gen_dir)
    import antsw
    c = antsw.connect("tcp://127.0.0.1:%d" % port)
    for a in (0, 3, 5, 8, 1, 2):
        antsw.select(a)
    time.sleep(2.5)
    pairs = [l for l in trace_lines(trace) if l.startswith("W fa ")]
    check(len(pairs) == 0, "editor-style evaluation sent nothing (pairs %d)" % len(pairs))
    check(c._sock is None and not c._armed, "no socket, no thread while not armed")
    c.status()                                   # positive control: arming must release the wish
    time.sleep(2.5)
    pairs = [l for l in trace_lines(trace) if l.startswith("W fa ")]
    check(pairs == ["W fa 00000002"], "positive control: once armed, the last wish (ant 2) is sent once (%s)" % pairs)
    rc, out = stop_host(p)
    check(rc == 0, "host exit 0")


def main():
    mode = sys.argv[1]
    if mode == "protocol":
        mode_protocol(sys.argv[2], sys.argv[3], int(sys.argv[4]))
    elif mode == "grc":
        mode_grc(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5])
    elif mode == "editor":
        mode_editor(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5])
    print("%s: %s" % (mode, "PASS" if fails == 0 else "FAIL (%d)" % fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
