#!/bin/bash
# 2026-11-23 worst case, BOTH lanes: lane 0 BW 80, lane 2 BW 40, LO 446.106 MHz, MON mode, B210 4-tone comb at
# X310-LO-relative -10, -5, +15, +30 MHz that opens all 4 channels of both lanes. Plan rev 2 (after a fresh-context
# review): thr is clamped >= 6 dB in the RTL and a steady tone becomes its own floor, so "all open" is held by keying.
# Phases (wall-clock seconds after the host's first "t=" line):
#   P0   0- 15  no B210, thr 9                       background (does it open anything by itself?)
#        15     thr 18                               bursts then start from closed channels
#   PA  20-110  B210 --burst 3 --ramp 0.001          1.5 s on / 1.5 s off: hard simultaneous 8-channel switch-ons
#   PB 115-175  B210 --burst 0.5 --ramp 0.001        0.25 on / 0.25 off < 350 ms hang: every channel held open
#                                                    (= sustained maximum rate), floor stays at the off level
# Untuned PC (rebooted 2026-11-22): rmem_max 32 MB, ring 2048, backlog 1000, RPS off -- see pc_state.txt.
set -u
D=~/MyAV/v6/runs/w8040_20261123; cd ~/MyAV
LOG=$D/host.log
SYSPY="env -i HOME=$HOME PATH=/usr/bin:/bin DISPLAY=:0 WAYLAND_DISPLAY=wayland-0 XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus /usr/bin/python3"
now() { date +%s.%N; }
mark() { echo "$(now) $*" >> $D/phases.txt; echo "[$(date +%T)] $*"; }
ctl() { $SYSPY -c "import zmq,sys; c=zmq.Context(); s=c.socket(zmq.REQ); s.setsockopt(zmq.RCVTIMEO,5000); s.setsockopt(zmq.LINGER,0)
s.connect('tcp://127.0.0.1:5590'); s.send_string(sys.argv[1]); print(s.recv_string())" "$1"; }
B210="v6/tools/b210_tx.py --mode tone --freq 456.106e6 --comb -20e6,-15e6,5e6,20e6 --rate 46e6 --otw sc8 --lo-offset 0 --gain 45 --ramp 0.001"
TS='import sys,time
for l in sys.stdin: sys.stdout.write("%.3f %s" % (time.time(), l)); sys.stdout.flush()'

bash check_device_free.sh | tail -1 | grep -q "device free" || { echo "device not free"; exit 1; }
ss -ltn | grep -qE ":(5590|5591) " && { echo "control/meta port busy"; exit 1; }
{ date; uptime; sysctl net.core.rmem_max net.core.rmem_default net.core.netdev_max_backlog; ethtool -g enp101s0 | tail -6
  echo governor $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor); echo rps $(cat /sys/class/net/enp101s0/queues/rx-0/rps_cpus)
  grep enp101s0 /proc/interrupts | awk '{print $1, $NF}'; lsusb | grep -i ettus; } > $D/pc_state.txt 2>&1
ethtool -S enp101s0 > $D/eth0.txt; nstat -asz > $D/nstat0.txt; cat /proc/net/softnet_stat > $D/softnet0.txt
: > $D/phases.txt

stdbuf -oL -eL ./v6/host/rx_channelize_v6 --mode mon --lanes 0,2 --freq 446.106e6 --bw 80e6,40e6 --gain 20 --thr-db 9 \
    --secs 0 --devargs recv_buff_size=100000000 2>&1 | python3 -u -c "$TS" > $LOG &
sleep 1; H=$(pgrep -n -f "^./v6/host/rx_channelize_v6"); mark "host pid $H"
for i in $(seq 900); do grep -q ' t= ' $LOG && break; kill -0 $H 2>/dev/null || { mark "host exited early"; exit 1; }; sleep 0.1; done
T0=$(now); mark "T0 first t= line"
taskset -c 15 python3 $D/sampler.py $H $D/sampler.txt & S=$!
( while kill -0 $H 2>/dev/null; do t=$(now); for k in /proc/$H/task/*; do echo "th $t $(cat $k/comm 2>/dev/null | tr ' ' _) $(awk '{print $14+$15, $39}' $k/stat 2>/dev/null)"; done; sleep 1; done ) > $D/threads.txt 2>/dev/null &

setsid $SYSPY v6/grc/chan4_v6_operator.py --mode mon --lo-mhz 446.106 --bw-msps 80 --gain-db 20 --thr-db 9 \
    > $D/gui.log 2>&1 < /dev/null &
mark "GUI pid $!"

echo "$T0" > $D/T0_host.txt; echo "$H" > $D/host.pid
mark "host + GUI up: waiting for phases.sh"
