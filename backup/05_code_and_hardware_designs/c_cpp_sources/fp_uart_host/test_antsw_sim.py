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


def ants(mask):
    a = [str(n) for n in range(1, 9) if mask >> (n - 1) & 1]
    return ",".join(a) if a else "none"


def mode_protocol(host, trace, port):
    import random
    p = start_host(host, trace, port)
    sent = []                                   # bytes the host must have sent, in order

    def ok(msg, mask):
        rep = req(port, msg)
        want = "OK ant=%s byte=%02x frames=%d" % (ants(mask), mask, 2 * (len(sent) + 1))
        good = rep == want
        check(good, "%-22s -> %s" % (msg, rep) + ("" if good else "   (wanted %s)" % want))
        if rep.startswith("OK ant="):
            sent.append(mask)

    def err(msg, start):
        rep = req(port, msg)
        check(rep.startswith(start), "%-22s -> %s" % (msg, rep))
    check(req(port, "ping") == "OK pong", "ping")
    rep = req(port, "status")
    check(rep.startswith("OK ant=unknown byte=-- db15=3 baud=9600 cpb=20833"), "status at start -> %s" % rep)
    # one antenna at a time: Y0 = ant 1 ... Y7 = ant 8
    for n, m in ((3, 0x04), (1, 0x01), (8, 0x80)):
        ok("ant %d" % n, m)
    ok("ant none", 0x00)
    err("ant 9", "ERR ant: antennas are 1..8")
    err("ant", "ERR ant: antenna missing")
    err("out a5", "ERR unknown command 'out'")
    err("pin 3", "ERR unknown command 'pin'")
    for n, m in ((6, 0x20), (2, 0x02), (4, 0x08), (5, 0x10), (7, 0x40)):
        ok("ant %d" % n, m)
    # any combination: lists in any order, all, none
    for msg, m in (("ant 2,3", 0x06), ("ant 3 2", 0x06), ("ant all", 0xFF), ("ant 1,4,6,7", 0x69),
                   ("ant 8 1", 0x81), ("ant 5,2,7", 0x52), ("ant 1,2,3,4,5,6,7,8", 0xFF), ("ant 0", 0x00),
                   ("ant 1,3,5,7", 0x55), ("ant 2 4,6 8", 0xAA)):
        ok(msg, m)
    for msg in ("ant 2,,3", "ant 2,", "ant none,3", "ant all 4"):
        err(msg, "ERR ant:")
    err("ant 2,9", "ERR ant: antennas are 1..8")
    rep = req(port, "status")
    check("ant=2,4,6,8 byte=aa" in rep, "rejected commands changed nothing -> %s" % rep)
    # random combinations (fixed seed), each written as a shuffled comma/space list
    rnd = random.Random(8153)
    for _ in range(14):
        m = rnd.randrange(1, 256)
        items = [str(n) for n in range(1, 9) if m >> (n - 1) & 1]
        rnd.shuffle(items)
        ok("ant " + "".join(x + rnd.choice((",", " ")) for x in items[:-1]) + items[-1], m)
    ok("ant none", 0x00)
    rep = req(port, "ant 2,3", until_ms=int(time.time() * 1000) - 5000)
    check(rep.startswith("ERR expired"), "expired deadline refused -> %s" % rep)
    rep = req(port, "status")
    check("ant=none byte=00" in rep, "the expired command changed nothing -> %s" % rep)
    rep = req(port, "ant 1", until_ms=0)
    check(rep.startswith("OK ant=1 byte=01"), "no deadline is accepted -> %s" % rep)
    sent.append(0x01)
    rc, out = stop_host(p)
    check(rc == 0, "Ctrl-C -> exit 0 (got %s)" % rc)
    check("data on DB-15 pin 3 (front-panel Data[1])" in out, "host reports DB-15 pin 3")
    check("last selection 1, byte 01" in out, "host reports the last selection on exit")
    want = list(BRINGUP)
    for m in sent:
        want += ["W fa %08x" % m, "X %02x" % m]
    got = trace_lines(trace)
    check(got == want, "trace == expected register sequence (%d lines, %d selections)" % (len(got), len(sent)))
    if got != want:
        print("    got :", got)
        print("    want:", want)


STATES = []                                     # every state the check boxes passed through, in order


def boxes(tb):
    from PyQt5 import Qt
    found = {b.text(): b for b in tb.findChildren(Qt.QCheckBox)}
    return [found.get("ant %d (Y%d)" % (n, n - 1)) for n in range(1, 9)]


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
        elif a[0] == "set":                       # click exactly the boxes whose state must change
            for n in range(1, 9):
                box = boxes(tb)[n - 1]
                if box.isChecked() != bool(a[1] >> (n - 1) & 1):
                    box.click()
                    STATES.append(sum(1 << (k - 1) for k in range(1, 9) if boxes(tb)[k - 1].isChecked()))
                    pump(0.01)
        elif a[0] == "call":
            a[1](tb)
    tb.stop()
    tb.wait()
    return tb


def mode_grc(host, trace, port, gen_dir):
    import random
    p = start_host(host, trace, port)
    seen = {}

    def snap(key):
        return ("call", lambda tb: seen.__setitem__(key, (tb.get_host_status(), tb.get_last_cmd(), tb.get_sent())))
    labels = ("call", lambda tb: seen.__setitem__("labels", [b.text() if b else None for b in boxes(tb)]))
    other = ("call", lambda tb: seen.__setitem__("other", req(port, "ant 5")))   # another client changes it
    burst = [("set", m) for m in random.Random(3).sample(range(256), 7)] + [("set", 0x69)]
    run_qt(gen_dir, port, [labels, ("wait", 2.0), snap("start"), ("set", 0x06), ("wait", 1.5), snap("23"),
                           ("set", 0xFF), ("wait", 1.5), snap("all"), ("set", 0x00), ("wait", 1.5), snap("none"),
                           ("set", 0x04), ("wait", 1.5), snap("3")] + burst + [("wait", 2.5), snap("burst"),
                           ("set", 0x81), ("wait", 1.5), snap("18"), other, ("wait", 2.5), snap("mismatch")])
    rc, out = stop_host(p)
    for k in ("start", "23", "all", "none", "3", "burst", "18", "mismatch"):
        print("    %-8s status=%r last=%r gui=%r" % ((k,) + seen.get(k, ("?", "?", "?"))))
    check(seen["labels"] == ["ant %d (Y%d)" % (n, n - 1) for n in range(1, 9)],
          "GUI: 8 check boxes 'ant n (Y(n-1))' (%s)" % seen["labels"])
    check(seen["start"][0].startswith("antennas unknown") and "nothing sent" in seen["start"][2],
          "at start the GUI shows the host's antennas (unknown) and sends nothing")
    check(seen["23"][0].startswith("antennas 2,3 -> Y1,Y2 high (byte 06)") and "OK ant=2,3 byte=06" in seen["23"][1],
          "boxes 2+3 -> Y1,Y2 (byte 06)")
    check(seen["all"][0].startswith("antennas 1,2,3,4,5,6,7,8 -> Y0,Y1,Y2,Y3,Y4,Y5,Y6,Y7 high (byte ff)"), "all 8 boxes -> byte ff")
    check(seen["none"][0].startswith("none -> all outputs low (byte 00)"), "no box -> none, all low")
    check(seen["3"][0].startswith("antennas 3 -> Y2 high (byte 04)"), "box 3 alone -> Y2 (byte 04)")
    check(seen["burst"][0].startswith("antennas 1,4,6,7 -> Y0,Y3,Y5,Y6 high (byte 69)") and "MISMATCH" not in seen["burst"][0],
          "a fast random burst of clicks ends on the boxes' final state (1,4,6,7 = byte 69)")
    check(seen["18"][0].startswith("antennas 1,8 -> Y0,Y7 high (byte 81)") and "DB-15 pin 3" in seen["18"][0],
          "boxes 1+8 -> Y0,Y7 (byte 81), DB-15 pin 3")
    check(seen["other"].startswith("OK ant=5 byte=10") and seen["mismatch"][0].startswith("antennas 5 -> Y4 high (byte 10)")
          and "MISMATCH: check boxes = byte 81, host = byte 10" in seen["mismatch"][0],
          "another client changed the antennas -> the GUI shows the host's state and MISMATCH")
    xs = [int(l.split()[1], 16) for l in trace_lines(trace) if l.startswith("X ")]
    it = iter(STATES)
    check(all(x in it for x in xs[:-1]) and xs[-1] == 0x10,
          "every byte sent is a state the check boxes passed through, in click order (%d sent, %d box states; "
          "the last, 10, from the other client)" % (len(xs), len(STATES)))
    i = [xs.index(m) for m in (0x06, 0xFF, 0x00)]
    check(i == sorted(i) and 0x69 in xs[i[-1]:-2] and xs[-2:] == [0x81, 0x10],
          "snapshot states reached in order: 06, ff, 00, ..., 69, ..., 81, then 10")
    check(rc == 0, "host exit 0")


def mode_editor(host, trace, port, gen_dir):
    """What the GRC editor does: import the module, evaluate connect()/select() repeatedly, never call
    status(). Nothing may reach the host."""
    p = start_host(host, trace, port)
    sys.path.insert(0, gen_dir)
    import antsw
    c = antsw.connect("tcp://127.0.0.1:%d" % port)
    for m in (0x00, 0x06, 0xFF, 0x81, 0x55, 0x06):
        antsw.select(m)
    time.sleep(2.5)
    pairs = [l for l in trace_lines(trace) if l.startswith("W fa ")]
    check(len(pairs) == 0, "editor-style evaluation sent nothing (pairs %d)" % len(pairs))
    check(c._sock is None and not c._armed, "no socket, no thread while not armed")
    c.status()                                   # positive control: arming must release the wish
    time.sleep(2.5)
    pairs = [l for l in trace_lines(trace) if l.startswith("W fa ")]
    check(pairs == ["W fa 00000006"], "positive control: once armed, the last wish (ant 2,3) is sent once (%s)" % pairs)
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
    sys.stdout.flush()
    sys.stderr.flush()
    # GR 3.8's generated function-probe threads loop forever; leaving through interpreter teardown
    # while they run can abort Python 3.11 (stderr lock) AFTER every check has printed. Exit at once.
    os._exit(1 if fails else 0)


if __name__ == "__main__":
    main()
