#!/usr/bin/env python3
# antsw_cli -- send one command to antsw_host and print the reply (rfnoc3 env: pyzmq).
#   python3 fp_uart/host/antsw_cli.py ant 3        (antenna 3 = Y2)
#   python3 fp_uart/host/antsw_cli.py ant none
#   python3 fp_uart/host/antsw_cli.py status
#   python3 fp_uart/host/antsw_cli.py --addr tcp://127.0.0.1:5570 out a5
# Local work, never published.
import sys
import time

import zmq


def main(argv):
    addr = "tcp://127.0.0.1:5570"
    if len(argv) >= 2 and argv[0] == "--addr":
        addr, argv = argv[1], argv[2:]
    if not argv:
        print(__doc__ or "usage: antsw_cli.py [--addr ADDR] ping|status|ant <1..8|none>|out <hex>")
        return 2
    s = zmq.Context.instance().socket(zmq.REQ)
    for o, v in ((zmq.LINGER, 0), (zmq.RCVTIMEO, 3000), (zmq.SNDTIMEO, 3000), (zmq.IMMEDIATE, 1)):
        s.setsockopt(o, v)
    s.connect(addr)
    try:
        s.send_string("%s until=%d" % (" ".join(argv), int(time.time() * 1000) + 1500))   # half the reply timeout
        rep = s.recv_string()
    except zmq.ZMQError:
        print("no reply from antsw_host at %s" % addr)
        return 1
    print(rep)
    return 0 if rep.startswith("OK") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
