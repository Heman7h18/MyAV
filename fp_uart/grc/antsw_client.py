# antsw_client -- GNU Radio 3.8 side of the live antenna selection (talks to antsw_host over ZMQ).
# Local work (HemP / Avgardesystems), never published. Python 3, pyzmq (conda env rfnoc3).
# Embedded in antenna_select.grc as a Python Module.
#
# In the flowgraph: variable  client = antsw.connect(host_addr)  (one client per process), eight
# check boxes a1..a8 (1 = on), variable  mask = a1*1 + a2*2 + ... + a8*128, and variable
# sent = antsw.select(mask)  (re-evaluated by GRC on every check-box change). Any combination of
# the 8 antennas can be on at once; each command replaces the whole byte. select()
# never blocks the GUI: the wish goes to a worker thread, which keeps only the LATEST one (a burst
# of clicks sends one command), adds the deadline "until=<unix ms>" (a host stalled longer than
# that refuses it instead of switching late; the deadline is HALF the reply timeout, so a command
# the host still accepts is always answered before the client gives up), and re-creates its REQ
# socket after a timeout (a REQ socket that missed a reply is stuck).
# SAFETY: the GRC editor evaluates variables while you edit. Nothing is ever sent, and no thread or
# socket is created, until the client is ARMED -- by the first status()/last() call, which only
# the running flowgraph's function probes make. The very first select() (GRC's evaluation at
# start) sends nothing either: the GUI shows the host's current antenna instead of overriding it.
import threading
import time

import zmq

def mask_ants(mask):
    """byte -> "2,3" (antenna numbers, ascending) or "none"; antenna n = bit n-1 = chip output Y(n-1)"""
    a = [str(n) for n in range(1, 9) if mask >> (n - 1) & 1]
    return ",".join(a) if a else "none"


def mask_name(mask):
    return "none" if mask == 0 else "ant " + mask_ants(mask)


def describe(ants, byte):
    """the host's "ant=" field + byte -> what the chip outputs should be"""
    if ants == "none":
        return "none -> all outputs low (byte 00)"
    try:
        ys = ",".join("Y%d" % (int(a) - 1) for a in ants.split(","))
    except ValueError:
        return "antennas unknown (nothing sent since antsw_host started)"
    return "antennas %s -> %s high (byte %s)" % (ants, ys, byte)


class Client(object):
    def __init__(self, addr="tcp://127.0.0.1:5570", timeout_s=2.0, poll_s=1.0):
        self.addr, self.timeout_s, self.poll_s = addr, float(timeout_s), float(poll_s)
        self._lock = threading.Lock()
        self._ev = threading.Event()
        self._want = None
        self._wanted = None
        self._armed = False
        self._status = "waiting for antsw_host at %s" % addr
        self._last = "no command sent yet"
        self._sock = None

    def _arm(self):
        with self._lock:
            if self._armed:
                return
            self._armed = True
        threading.Thread(target=self._run, name="antsw_client", daemon=True).start()

    # ---- called from GRC (GUI thread): must return at once
    def select(self, mask):
        mask = int(mask) & 0xFF
        with self._lock:
            self._want = mask                # sent by the worker once armed
            self._wanted = mask              # what the check boxes ask for (for the MISMATCH check)
        self._ev.set()
        return "sending %s ..." % mask_name(mask)

    def status(self):                        # function probe: arms the client
        self._arm()
        with self._lock:
            return self._status

    def last(self):
        self._arm()
        with self._lock:
            return self._last

    # ---- worker thread
    def _socket(self):
        if self._sock is None:
            s = zmq.Context.instance().socket(zmq.REQ)
            ms = int(self.timeout_s * 1000)
            s.setsockopt(zmq.LINGER, 0)
            s.setsockopt(zmq.RCVTIMEO, ms)
            s.setsockopt(zmq.SNDTIMEO, ms)
            s.setsockopt(zmq.IMMEDIATE, 1)   # do not queue a command for a host that is not there
            s.connect(self.addr)
            self._sock = s
        return self._sock

    def _ask(self, msg):
        until = int(time.time() * 1000 + self.timeout_s * 500)
        try:
            s = self._socket()
            s.send_string("%s until=%d" % (msg, until))
            return s.recv_string()
        except zmq.ZMQError:
            if self._sock is not None:
                self._sock.close()
                self._sock = None
            return None

    def _run(self):
        while True:
            try:
                self._step()
            except Exception as e:           # never let the worker die silently
                with self._lock:
                    self._status = "client error: %r" % (e,)
                time.sleep(self.poll_s)

    def _step(self):
        self._ev.wait(self.poll_s)
        with self._lock:
            want, self._want = self._want, None
            self._ev.clear()
        if want is not None:
            rep = self._ask("ant %s" % mask_ants(want))
            with self._lock:
                if rep is None:
                    self._last = "%s: NO REPLY from antsw_host (result unknown, see Host)" % mask_name(want)
                else:
                    self._last = "%s: %s" % (mask_name(want), rep)
        rep = self._ask("status")
        with self._lock:
            if rep is None:
                self._status = "NO antsw_host at %s" % self.addr
            elif rep.startswith("OK "):
                f = dict(kv.split("=", 1) for kv in rep[3:].split() if "=" in kv)
                byte = f.get("byte", "?")
                sel = describe(f.get("ant", "?"), byte)
                mis = ""
                if self._wanted is not None and self._want is None and byte != "%02x" % self._wanted:
                    mis = " | MISMATCH: check boxes = byte %02x, host = byte %s (toggle a box to resend)" % (
                        self._wanted, byte)
                self._status = "%s | DB-15 pin %s | %s baud | frames %s%s%s" % (
                    sel, f.get("db15", "?"), f.get("baud", "?"), f.get("frames", "?"),
                    "" if f.get("flags", "--") == "--" else " | UART FLAGS " + f.get("flags"), mis)
            else:
                self._status = rep


# ---- one client per process (GRC variables call these)
_client = None
_first = True


def connect(addr="tcp://127.0.0.1:5570"):
    global _client
    if _client is None or _client.addr != addr:
        _client = Client(addr)
    return _client


def select(mask):
    global _first
    if _first:                               # GRC's own evaluation at start (before or after connect)
        _first = False
        return "start: showing the host's antennas (nothing sent)"
    if _client is None:
        return "no client (nothing sent)"
    return _client.select(mask)
