#!/bin/bash
# One v6 worst-case test, shown live in a terminal tab (every command is printed before it runs). Rev 2 after a
# fresh-context review: own device guard + trap (--auto-max 100 was tried in untuned_r1: the HOST CRASHED, "terminate
# called without an active exception", at a near-simultaneous death of both lanes -> back to the default 10),
# per-stage loss accounting, B210 LO leak outside the band in r3 / r4, timers start when the B210 really transmits.
#   r1 : lane 0 BW 80 + lane 2 BW 40 (MON), 4-tone comb opening all 4 channels of both lanes:
#        PA 90 s bursts 1.5 / 1.5 s (hard switch-ons), PB 60 s bursts 0.25 / 0.25 s (all held open = max rate)
#        (the B210 LO leaks at +10 MHz = lane 2 ch1 centre / lane 0 ch0-ch1 boundary: cannot be moved at 46 MS/s)
#   r2 : bandwidths SWAPPED (lane 0 BW 40, lane 2 BW 80), PA 90 s: do deaths follow the BW or the physical lane?
#   r3 : lane 0 alone, BW 66.66 (DDC N 3 = 66.67 MS/s output), one tone at ch1 centre, PA 72 s (DDC output rate test)
#   r4 : lane 0 alone, BW 80 (DDC N 2 = 100 MS/s, r 0.8), one tone at ch1 centre, PA 72 s
# usage: run_test.sh <r1|r2|r3|r4> <label: untuned|tuned>
set -u
T=$1; LBL=$2; TAG=${LBL}_$T
D=~/MyAV/v6/runs/w8040b_20261123; cd ~/MyAV
C="\033[1;36m"; B="\033[1m"; R="\033[1;31m"; X="\033[0m"
show() { echo -e "${C}\$ $*${X}"; }
note() { echo -e "${B}[$(date +%T)] $*${X}"; echo "$(date +%s.%N) $TAG $*" >> $D/phases.txt; }
TS='import sys,time
for l in sys.stdin: sys.stdout.write("%.3f %s" % (time.time(), l)); sys.stdout.flush()'
SYSPY="env -i HOME=$HOME PATH=/usr/bin:/bin /usr/bin/python3"
B210PAT="^/usr/bin/python3 v6/tools/b210_tx"
HOSTPAT="^./v6/host/rx_channelize_v6"
COMB="--mode tone --freq 456.106e6 --comb -20e6,-15e6,5e6,20e6 --rate 46e6 --otw sc8 --lo-offset 0 --gain 45 --ramp 0.001"
case $T in
  r1) HOST="--mode mon --lanes 0,2 --bw 80e6,40e6"; SIG="$COMB"; PA=90; PB=60; PLAN="" ;;
  r2) HOST="--mode mon --lanes 0,2 --bw 40e6,80e6"; SIG="$COMB"; PA=90; PB=0; PLAN="" ;;
  r3) HOST="--lanes 0 --bw 66.66e6"; PA=72; PB=0; PLAN="DDC N 3 "     # tone 462.776 = ch1 centre; B210 LO 485.106 = +39 MHz, outside +-33.3
      SIG="--mode tone --freq 485.106e6 --comb -22.33e6 --rate 50e6 --otw sc8 --lo-offset 0 --gain 45 --ramp 0.001" ;;
  r4) HOST="--lanes 0 --bw 80e6"; PA=72; PB=0; PLAN="DDC N 2 "         # tone 466.106 = ch1 centre; B210 LO 488.106 = +42 MHz, outside +-40
      SIG="--mode tone --freq 488.106e6 --comb -22e6 --rate 50e6 --otw sc8 --lo-offset 0 --gain 45 --ramp 0.001" ;;
  *) echo "usage: run_test.sh r1|r2|r3|r4 untuned|tuned"; exit 1 ;;
esac
H=""
cleanup() {    # whatever happens: B210 off, host stopped with one SIGINT, wait until both are gone
    pkill -INT -f "$B210PAT" 2>/dev/null
    [ -n "$H" ] && kill -INT $H 2>/dev/null
    for i in $(seq 150); do pgrep -f "$B210PAT" >/dev/null || pgrep -f "$HOSTPAT" >/dev/null || return 0; sleep 0.2; done
    echo -e "${R}cleanup: something still running:${X}"; pgrep -af "$B210PAT|$HOSTPAT"
}
abort() { note "ABORT: $*"; cleanup; exit 2; }
trap 'abort "interrupted"' INT TERM
b210_wait_gone() { for i in $(seq 50); do pgrep -f "$B210PAT" >/dev/null || return 0; sleep 0.2; done; abort "B210 process did not exit"; }

note "=== test $TAG ==="
show "pgrep -af 'rx_channelize|b210_tx'; ss -ltn | grep ':559[01]'   # nothing may own the X310 / B210"
pgrep -af "rx_channelize|b210_tx" | grep -v pgrep && abort "a host or B210 program is still running"
ss -ltn | grep -qE ":(5590|5591|5600) " && abort "v6 ports busy"
bash check_device_free.sh | tail -1 | grep -q "device free" || abort "check_device_free.sh: busy"
{ sysctl net.core.rmem_max net.core.rmem_default net.core.netdev_max_backlog; ethtool -g enp101s0 | awk '/Current/{c=1} c&&/^RX:/'
  cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort | uniq -c; grep . /sys/class/net/enp101s0/queues/rx-*/rps_cpus; } > $D/$TAG.pc_state 2>&1
ethtool -S enp101s0 > $D/$TAG.eth0; nstat -asz > $D/$TAG.nstat0; cat /proc/net/softnet_stat > $D/$TAG.softnet0
CMD="./v6/host/rx_channelize_v6 $HOST --freq 446.106e6 --gain 20 --thr-db 18 --secs 0 --devargs recv_buff_size=100000000"
show "$CMD"
stdbuf -oL -eL $CMD 2>&1 | python3 -u -c "$TS" > $D/$TAG.host.log &
sleep 1; H=$(pgrep -n -f "$HOSTPAT"); [ -n "$H" ] || abort "host did not start"; note "host pid $H (log $TAG.host.log)"
ok=0; for i in $(seq 900); do grep -q " t= " $D/$TAG.host.log && { ok=1; break; }; kill -0 $H 2>/dev/null || abort "host exited early"; sleep 0.1; done
[ $ok = 1 ] || abort "no per-second line after 90 s"
grep -E "lane [02]: LO|G start" $D/$TAG.host.log | cut -c16-150
[ -z "$PLAN" ] || grep -q "$PLAN" $D/$TAG.host.log || abort "host did not plan '$PLAN'"
taskset -c 15 python3 $D/sampler.py $H $D/$TAG.sampler.txt &
sleep 3
show "/usr/bin/python3 v6/tools/b210_tx.py $SIG --burst 3"
$SYSPY v6/tools/b210_tx.py $SIG --burst 3 2>&1 | python3 -u -c "$TS" > $D/$TAG.b210_A.log &
for i in $(seq 120); do grep -q "B210 TX:" $D/$TAG.b210_A.log && break; sleep 0.5; done
grep -q "Operating over USB 3" $D/$TAG.b210_A.log || abort "B210 not on USB 3"
grep -q "B210 TX:" $D/$TAG.b210_A.log || abort "B210 did not start transmitting"
note "PA: B210 bursting 1.5 s on / 1.5 s off for $PA s"
for i in $(seq $PA); do sleep 1; kill -0 $H 2>/dev/null || abort "HOST CRASHED during PA: $(tail -c 300 $D/$TAG.host.log | tail -1)"; done
pkill -INT -f "$B210PAT"; b210_wait_gone; note "PA end"
if [ $PB -gt 0 ]; then
    show "/usr/bin/python3 v6/tools/b210_tx.py $SIG --burst 0.5"
    $SYSPY v6/tools/b210_tx.py $SIG --burst 0.5 2>&1 | python3 -u -c "$TS" > $D/$TAG.b210_B.log &
    for i in $(seq 120); do grep -q "B210 TX:" $D/$TAG.b210_B.log && break; sleep 0.5; done
    grep -q "B210 TX:" $D/$TAG.b210_B.log || abort "B210 (PB) did not start transmitting"
    note "PB: B210 bursting 0.25 s on / 0.25 s off for $PB s (channels held open)"
    for i in $(seq $PB); do sleep 1; kill -0 $H 2>/dev/null || abort "HOST CRASHED during PB"; done
    pkill -INT -f "$B210PAT"; b210_wait_gone; note "PB end"
fi
trap - INT TERM
show "kill -INT $H   # = one Ctrl-C to the host"; kill -INT $H
while kill -0 $H 2>/dev/null; do sleep 0.2; done; note "host exited"
ethtool -S enp101s0 > $D/$TAG.eth1; nstat -asz > $D/$TAG.nstat1; cat /proc/net/softnet_stat > $D/$TAG.softnet1
grep -A6 "=== SUMMARY" $D/$TAG.host.log | cut -c16-260
python3 $D/losses.py $D $TAG
note "=== test $TAG done ==="
