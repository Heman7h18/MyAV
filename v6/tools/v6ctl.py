#!/usr/bin/python3
# Send ONE control command to a running rx_channelize_v6 (REP tcp://127.0.0.1:5590) and print its reply.
# Commands (rx_channelize_v6.cpp control loop): status | start | stop | thr <dB 0..24> | gain <dB 0..93> [lane]
#   | freq <Hz> [lane] | bw <S/s> [lane]   ([lane] only in --mode mon; without it: every lane)
# usage: /usr/bin/python3 v6/tools/v6ctl.py gain 60        /usr/bin/python3 v6/tools/v6ctl.py freq 446.2e6 2
import sys, zmq
if len(sys.argv) < 2:
    sys.exit(__doc__ or "usage: v6ctl.py <command> [args]  e.g. v6ctl.py status")
s = zmq.Context().socket(zmq.REQ)
s.setsockopt(zmq.RCVTIMEO, 15000); s.setsockopt(zmq.LINGER, 0)
s.connect("tcp://127.0.0.1:5590")
s.send_string(" ".join(sys.argv[1:]))
try:
    print(s.recv_string())
except zmq.Again:
    sys.exit("no reply in 15 s (is the host running?)")
