#!/bin/bash
# Hardware check of the "never dead" host fix: BW 100 + 2-channel B210 signal makes the lane die often;
# --auto-max 2 forces the hold quickly. At t=110 s an operator "start" is sent on the control port.
S=/tmp/claude-1000/-home-avgarde-imsi-2-MyAV/cf5f0b90-f12a-443f-a035-f3d5cb2f5258/scratchpad
cd ~/MyAV
./v6/host/rx_channelize_v6 --lanes 0 --freq 446.106e6 --bw 100e6 --gain 20 --thr-db 9 --secs 150 --auto-max 2 \
    --devargs recv_buff_size=100000000 > $S/fix.txt 2>&1 &
H=$!
sleep 5
/usr/bin/python3 v6/tools/b210_tx.py --mode noise --freq 458.606e6 --bw 1.6e6 --rate 2e6 --otw sc16 --gain 40 \
    --lo-offset 8e6 --burst 0 > $S/fix_b210.txt 2>&1 &
B=$!
sleep 105
/usr/bin/python3 - <<'EOF' >> $S/fix_ctl.txt 2>&1
import zmq, time
c = zmq.Context(); r = c.socket(zmq.REQ); r.setsockopt(zmq.LINGER, 0); r.connect("tcp://127.0.0.1:5590")
r.send_string("start"); print(time.strftime("%H:%M:%S"), "start ->", r.recv_string() if r.poll(30000) else "NO REPLY")
EOF
wait $H
kill -INT $B 2>/dev/null; wait $B 2>/dev/null
echo DONE
