#!/bin/bash
# phases of the w8040 test, run against the host started by start.sh (T0 = now: phase times are after this point)
set -u
D=~/MyAV/v6/runs/w8040_20261123; cd ~/MyAV
LOG=$D/host.log; H=$(cat $D/host.pid)
SYSPY="env -i HOME=$HOME PATH=/usr/bin:/bin DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus /usr/bin/python3"
now() { date +%s.%N; }
mark() { echo "$(now) $*" >> $D/phases.txt; echo "[$(date +%T)] $*"; }
ctl() { $SYSPY -c "import zmq,sys; c=zmq.Context(); s=c.socket(zmq.REQ); s.setsockopt(zmq.RCVTIMEO,5000); s.setsockopt(zmq.LINGER,0)
s.connect('tcp://127.0.0.1:5590'); s.send_string(sys.argv[1]); print(s.recv_string())" "$1"; }
B210="v6/tools/b210_tx.py --mode tone --freq 456.106e6 --comb -20e6,-15e6,5e6,20e6 --rate 46e6 --otw sc8 --lo-offset 0 --gain 45 --ramp 0.001"
TS='import sys,time
for l in sys.stdin: sys.stdout.write("%.3f %s" % (time.time(), l)); sys.stdout.flush()'
kill -0 $H || { echo "host not running"; exit 1; }
T0=$(now); mark "phases T0 (P0 = the time before this, thr 9)"
at() { local w; w=$(python3 -c "print(max(0, $T0 + $1 - $(now)))"); sleep $w; }   # sleep until T0 + $1 s
at 0;   mark "thr 18: $(ctl 'thr 18')"
at 3;   $SYSPY $B210 --burst 3 2>&1 | python3 -u -c "$TS" > $D/b210_A.log & mark "PA start: B210 --burst 3"
for i in $(seq 60); do grep -q "Operating over USB" $D/b210_A.log && break; sleep 0.5; done
grep -q "Operating over USB 3" $D/b210_A.log || { mark "ABORT: B210 not on USB 3: $(grep -o 'Operating over USB.' $D/b210_A.log)"; pkill -INT -f "^/usr/bin/python3 v6/tools/b210_tx"; exit 2; }
mark "B210 on USB 3"
at 93; pkill -INT -f "^/usr/bin/python3 v6/tools/b210_tx"; sleep 2; mark "PA end (B210 stopped)"
$SYSPY $B210 --burst 0.5 2>&1 | python3 -u -c "$TS" > $D/b210_B.log & mark "PB start: B210 --burst 0.5"
at 158; pkill -INT -f "^/usr/bin/python3 v6/tools/b210_tx"; sleep 2; mark "PB end (B210 stopped)"
at 163; kill -INT $H; mark "SIGINT host"
while kill -0 $H 2>/dev/null; do sleep 0.2; done; mark "host exited"
sleep 0.5; kill $S 2>/dev/null
ethtool -S enp101s0 > $D/eth1.txt; nstat -asz > $D/nstat1.txt; cat /proc/net/softnet_stat > $D/softnet1.txt
grep -A8 "=== SUMMARY" $LOG
