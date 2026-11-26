#!/bin/bash
# One PLAN rev 3 hardware step (shown live; every command printed before it runs). No root (except STEER=1: sudo, typed by the user), no B210.
# Host on lane(s) with all channels able to open; onsets from RX gain UP-steps (onset_v6.py); per ~100 ms every thread's
# CPU time / wait / switches (thread_mon.py) incl. UHD's "zero_copy_recv"; 10 ms socket / softnet + 100 ms NIC counters
# (w8040b sampler.py); thread map (pin_threads.py; --show when unpinned). Analysis: onsets.py <dir> <tag>.
# usage: RPS=<fff|1ff> [C6OFF=0|1] [THR=18] [HI=30] [GUI=1] [OVERSUB=0|1] [UP=4] [DOWN=4] [HACKRF="<hackrf_burst.py args>"] [STEER=0|1|2] [HOSTDEF=0|1] run_cores.sh <tag> <num_recv_frames: 2|256|...> <pin 0|1> [lanes 0|0,2]
#        [bw 80e6|80e6,40e6] [cycles 20]
#   RPS / C6OFF = the PC state this step EXPECTS (the step refuses to start otherwise; set them with tune_cores.sh).
#   GUI=1 (default): the runner starts the v6 operator GUI after the host (View off = no host load; it sends nothing
#   at start: test_v6_gui.py) on CPUs away from the lane cores, and closes it at the end; GUI=0: no GUI.
#   A live line per second in this terminal (live_flow.py): per-lane status + CUMULATIVE raw loss counters (NIC, softnet,
#   socket, host); at the end flow_summary.py prints the whole-step packet accounting from before / after snapshots.
#   OVERSUB=1: pass --oversubscribe (all-open wire above the host's 90 % link budget, e.g. 80 + 60 = 9.51 Gb/s).
#   UP / DOWN = seconds at the high / low gain per onset (fast toggling, e.g. 0.25 / 0.25, keeps channels open).
#   HACKRF = arguments for hackrf_burst.py: the HackRF transmits from the first onset to the end of the step.
#   STEER=1 (2 lanes only; NEEDS ROOT for RPS: the runner asks for the sudo password in this terminal, the user types
#   it). Hardware ntuple steering is NOT available (atlantic in kernel 7.0 has no AQC113 L3/L4 filter ops: ethtool -N
#   -> EOPNOTSUPP; added upstream 2026-06-15, ddce0b1bc002). Instead: the NIC's RSS queue of each lane's data socket is
#   PREDICTED (Toeplitz over the 4-tuple, steer.py predict); if both lanes would share a queue the step stops (re-run:
#   new ephemeral ports; exit code 3 = only this collision). Each of the two queues gets its own RPS CPU (not an IRQ CPU of the pair, not CPU 0, not a lane
#   core). With traffic flowing the per-queue counters must confirm the two queues, or the step stops.
#   STEER=2: the same prediction / collision stop / proof, but NO per-run RPS (tests a permanent RPS map: RPS=0 or
#   RPS=map = tune_cores.sh rpsmap); no sudo.
#   Manual cleanup of RPS: echo 000001ff | sudo tee /sys/class/net/enp101s0/queues/rx-*/rps_cpus
#   ADDR2=192.168.30.2 (dual 10 GbE, v6/runs/dual10g_20261125/PLAN.md): host --addr2; lane k (in --lanes order) -> link
#   k % 2 (UHD 3.15). ADDR = the first link (default 192.168.40.2). Every NIC counter, ring / RPS precondition and
#   snapshot is taken for the interface of each address. Dual mode needs HOSTDEF=1 (host pinning + queue check) and refuses
#   PIN=1 / STEER (both single-NIC tools). RPS=1ff means the dispatcher layout: enp101s0 1ff, enp180s0 1fe0000.
#   HOSTDEF=1: test the host's OWN defaults (2026-11-24 permanent fix): no --devargs, no runner pinning (use PIN=0),
#   host --queue-check exit (a lane collision on one NIC queue -> this step exits 3 like STEER, retry loop restarts it).
#   THR = host --thr-db (detector threshold, dB); HI = gain of the onset up-step (dB; UBX max 31.5, TwinRX 93; down-step to 0).
#   More than 2 lanes (2945): the GUI is the 4-lane quad_v6_operator.
#   num_recv_frames 2 = UHD's default (eth_manager.cpp:338), passed explicitly so the command line shows it.
# Rev 3 review fixes: the host runs in its own process group with SIGINT restored (a background job of a script starts
# with SIGINT ignored, python ignores SIGPIPE / SIGXFSZ, and a terminal Ctrl-C must not reach the host): it gets exactly ONE SIGINT from this script, on
# every exit path, then 60 s to print its SUMMARY, then SIGKILL with a loud note. --auto-max 60 (restart holds would hide
# deaths). Preconditions enforced. Results analysed on every path once the host has run.
set -u
TAG=$1; NRF=$2; PIN=$3; LANES=${4:-0}; BW=${5:-80e6}; CYC=${6:-20}
: "${RPS:?set RPS=fff or RPS=1ff (the RPS mask this step expects)}"; C6OFF=${C6OFF:-0}; THR=${THR:-18}; HI=${HI:-30}; GUI=${GUI:-1}; OVERSUB=${OVERSUB:-0}; UP=${UP:-4}; DOWN=${DOWN:-4}; HACKRF=${HACKRF:-}; HP=""; STEER=${STEER:-0}; STEERED=0; HOSTDEF=${HOSTDEF:-0}; OS=""; [ "$OVERSUB" = 1 ] && OS="--oversubscribe"
D=~/MyAV/v6/runs/cores_20261123; S=$D/runs; mkdir -p $S; cd ~/MyAV
C="\033[1;36m"; B="\033[1m"; R="\033[1;31m"; X="\033[0m"
show() { echo -e "${C}\$ $*${X}"; }
note() { echo -e "${B}[$(date +%T)] $*${X}"; echo "$(date +%s.%N) $TAG $*" >> $S/phases.txt; }
die0() { echo -e "${R}$*${X}"; exit 2; }        # before anything was started
TS='import sys,time
for l in sys.stdin: sys.stdout.write("%.3f %s" % (time.time(), l)); sys.stdout.flush()'
LAUNCH='import os,signal,sys
[signal.signal(x, signal.SIG_DFL) for x in (signal.SIGINT, signal.SIGQUIT, signal.SIGPIPE, signal.SIGXFSZ)]; os.setpgrp()
os.execvp(sys.argv[1], sys.argv[1:])'
NL=$(echo $LANES | tr ',' '\n' | wc -l)
MODE=""; [ $NL -gt 1 ] && MODE="--mode mon"
ONL=$LANES; [ $NL -gt 1 ] && ONL=-1
HOT="10 11 12"; [ $NL -gt 1 ] && HOT="10 11 12 13 14 15"
ADDR=${ADDR:-192.168.40.2}; ADDR2=${ADDR2:-}
nic_of() { ip -o route get "$1" 2>/dev/null | grep -o "dev [^ ]*" | cut -d" " -f2; }
NIC1=$(nic_of $ADDR); NICS=$NIC1; [ -n "$ADDR2" ] && NICS="$NIC1 $(nic_of $ADDR2)"
rps_want() { [ "$RPS" = 1ff ] && [ "$1" = enp180s0 ] && { echo $((16#1fe0000)); return; }; case $RPS in map) echo $((1 << ($2 + 17))) ;; *) echo $((16#$RPS)) ;; esac; }
MON=16                                   # monitors / onset tool: CPU 16 (sibling of 0, off the NIC queue CPUs 1-8)
GCPU="13,14,29,30"; [ $NL -gt 1 ] && GCPU="0,16"   # operator GUI: away from the hot cores and their siblings
GP=""

# ---- refuse to start ------------------------------------------------------------------------------------------------
[ -e $S/$TAG.host.log ] && die0 "tag $TAG already used ($S/$TAG.host.log): pick a new tag"
pgrep -af "rx_channelize|b210_tx|hackrf_burst|hackrf_tx|offload_ceiling|udp_ceiling|uhd_xport_ceiling|chan4_v6_operator|quad_v6_operator" | grep -v pgrep && die0 "a host / B210 / benchmark / GUI is running"
ss -tanH | grep -v "^TIME-WAIT" | grep -qE ":(559[01]|56(0[0-9]|1[0-5])) " && die0 "something listens on / is connected to the v6 ports 5590-5591 / 5600-5615 (GUI?)"
bash check_device_free.sh | tail -1 | grep -q "device free" || die0 "check_device_free.sh: busy"
[ "$(cat /proc/sys/net/core/rmem_max)" -ge 134217728 ] || die0 "rmem_max $(cat /proc/sys/net/core/rmem_max) < 128 MB: root tuning missing (reboot?)"
[ "$(cat /proc/sys/net/core/netdev_max_backlog)" -ge 250000 ] || die0 "netdev_max_backlog < 250000: root tuning missing"
[ -n "$NIC1" ] || die0 "no interface reaches $ADDR"
g=$(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort -u | tr '\n' ' ')
[ "$g" = "performance " ] || die0 "CPU governor '$g' is not performance on every CPU (2026-11-25 D2: schedutil doubled the NIC softirq time -> NIC drops): sudo bash $D/make_permanent.sh apply"
if [ -n "$ADDR2" ]; then [ $(echo $NICS | wc -w) = 2 ] && [ "${NICS% *}" != "${NICS#* }" ] || die0 "ADDR2 $ADDR2: interfaces '$NICS' (need two different NICs)"
    [ "$HOSTDEF" = 1 ] || die0 "ADDR2 needs HOSTDEF=1 (host pinning + queue check; pin_threads / steer are single-NIC)"
    [ "$STEER" = 0 ] && [ "$PIN" = 0 ] || die0 "ADDR2: STEER and PIN=1 are single-NIC tools: use STEER=0 PIN=0"; fi
for N in $NICS; do
    ethtool -g $N | awk '/Current/{c=1} c&&/^RX:/{print $2}' | grep -qx 8184 || die0 "$N RX ring is not 8184: root tuning missing"
    for q in /sys/class/net/$N/queues/rx-*/rps_cpus; do v=$((16#$(cat $q))); n=${q%/rps_cpus}; n=${n##*rx-}
        [ $v = $(rps_want $N $n) ] || die0 "$q = $(cat $q), step expects RPS=$RPS"; done; done
for c in $HOT; do n=$(for s in /sys/devices/system/cpu/cpu$c/cpuidle/state*; do case $(cat $s/name) in C1E|C6) cat $s/disable;; esac; done | grep -c 1)
    [ "$C6OFF" = 1 ] && [ "$n" != 2 ] && die0 "cpu$c: C1E/C6 not both disabled, step expects C6OFF=1"
    [ "$C6OFF" = 0 ] && [ "$n" != 0 ] && die0 "cpu$c: C1E/C6 disabled, step expects C6OFF=0"; done

if [ "$STEER" != 0 ]; then          # ---- steering preconditions (no root needed to check)
    [ $NL = 2 ] || die0 "STEER=1 needs two lanes"
    [ "$STEER" = 2 ] || [ "$RPS" = 1ff ] || die0 "STEER=1 expects RPS=1ff"
    echo -e "${B}STEER=1: if this step dies, restore RPS by hand:${X}"
    echo "  echo 000001ff | sudo tee /sys/class/net/enp101s0/queues/rx-*/rps_cpus"
    if [ "$STEER" = 1 ]; then show "sudo -v   # type YOUR password here (root needed for rps_cpus)"; sudo -v || die0 "sudo failed"; fi
fi
steer_off() {    # restore the per-queue RPS of the two lane queues (idempotent)
    [ "$STEERED" = 1 ] || return 0
    show "rx-$QA, rx-$QB rps_cpus -> 000001ff"
    echo 000001ff | sudo -n tee /sys/class/net/enp101s0/queues/rx-$QA/rps_cpus /sys/class/net/enp101s0/queues/rx-$QB/rps_cpus > /dev/null \
        && { STEERED=0; note "RPS restored (rx-$QA / rx-$QB = $(cat /sys/class/net/enp101s0/queues/rx-$QA/rps_cpus) / $(cat /sys/class/net/enp101s0/queues/rx-$QB/rps_cpus))"; } \
        || echo -e "${R}RPS NOT RESTORED: run the manual cleanup printed at the start${X}"
}
H=""; P=(); OP=""; ENDED=0
stop_host() {    # exactly one SIGINT, wait for the SUMMARY, SIGKILL only as the last resort
    [ -n "$H" ] || return 0
    kill -0 $H 2>/dev/null || return 0
    show "kill -INT $H   # = one Ctrl-C to the host"; kill -INT $H
    for i in $(seq 300); do kill -0 $H 2>/dev/null || return 0; sleep 0.2; done
    echo -e "${R}host $H did not exit 60 s after SIGINT: SIGKILL (the next start may see clr_bad)${X}"; note "SIGKILL host"; kill -KILL $H
}
end_step() {     # every path after the host was started: onset tool, host, monitors, counters, analysis
    [ $ENDED = 1 ] && return; ENDED=1; trap - INT TERM HUP
    [ -n "$OP" ] && kill $OP 2>/dev/null
    [ -n "$GP" ] && kill $GP 2>/dev/null
    [ -n "$HP" ] && { kill -INT $HP 2>/dev/null; for i in $(seq 25); do kill -0 $HP 2>/dev/null || break; sleep 0.2; done; }
    stop_host
    steer_off     # only after the host has stopped: changing a queue's RPS CPU under traffic reorders packets (S15: 15 gap events at the restore)
    for i in $(seq 25); do alive=0; for p in "${P[@]}"; do kill -0 $p 2>/dev/null && alive=1; done; [ $alive = 0 ] && break; sleep 0.2; done
    for p in "${P[@]}"; do kill $p 2>/dev/null; done; wait 2>/dev/null
    for N in $NICS; do ethtool -S $N > $S/$TAG.eth1.$N; done; ethtool -S $NIC1 > $S/$TAG.eth1; nstat -asz > $S/$TAG.nstat1; cat /proc/net/softnet_stat > $S/$TAG.softnet1; cat /proc/interrupts > $S/$TAG.irq1
    grep -A6 "=== SUMMARY" $S/$TAG.host.log | cut -c16-260
    python3 $D/onsets.py $S $TAG | tee $S/$TAG.onsets_result.txt
    python3 $D/flow_summary.py $S $TAG | tee $S/$TAG.flow.txt
    note "=== step $TAG ended: $1 ==="
}
trap 'end_step "interrupted"; exit 2' INT TERM HUP

note "=== step $TAG: lanes $LANES bw $BW num_recv_frames $NRF pin $PIN RPS $RPS C6OFF $C6OFF thr $THR hi $HI oversub $OVERSUB up $UP down $DOWN hackrf '$HACKRF' onsets $CYC ==="
{ echo "# $(date)"; echo "args: $*"; sysctl net.core.rmem_max net.core.rmem_default net.core.netdev_max_backlog
  for N in $NICS; do echo "== $N"; ethtool -g $N | awk '/Current/{c=1} c&&/^RX:/'; ethtool -c $N | grep -E "rx-usecs|adaptive"; ip -o link show $N | grep -o "mtu [0-9]*"
    echo "rps $N: $(cat /sys/class/net/$N/queues/rx-*/rps_cpus | sort | uniq -c | tr '\n' ' ')"
    for i in $(grep -E " $N\$" /proc/interrupts | cut -d: -f1); do echo -n "irq$i->$(cat /proc/irq/$i/effective_affinity_list) "; done; echo; done
  echo "power profile: $(powerprofilesctl get 2>&1)"; echo "EPB: $(cat /sys/devices/system/cpu/cpu*/power/energy_perf_bias | sort | uniq -c | tr '\n' ' ')"
  echo "governor: $(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort | uniq -c | tr '\n' ' ')"
  echo "rps: $(cat /sys/class/net/enp101s0/queues/rx-*/rps_cpus | sort | uniq -c | tr '\n' ' ')"
  for c in 9 10 11 12 13 14 15; do echo "cpu$c cstates disabled: $(for s in /sys/devices/system/cpu/cpu$c/cpuidle/state*; do [ "$(cat $s/disable)" = 1 ] && cat $s/name; done | tr '\n' ' ')"; done
  for i in $(grep enp101s0 /proc/interrupts | cut -d: -f1); do echo -n "irq$i->$(cat /proc/irq/$i/effective_affinity_list) "; done; echo
  echo "load: $(cat /proc/loadavg)"; ps -eo pcpu,comm --sort=-pcpu | head -6
  md5sum v6/host/rx_channelize_v6 $D/*.py $D/run_cores.sh; } > $S/$TAG.pc_state 2>&1
for N in $NICS; do ethtool -S $N > $S/$TAG.eth0.$N; done; ethtool -S $NIC1 > $S/$TAG.eth0; nstat -asz > $S/$TAG.nstat0; cat /proc/net/softnet_stat > $S/$TAG.softnet0; cat /proc/interrupts > $S/$TAG.irq0
CMD="./v6/host/rx_channelize_v6 $MODE --lanes $LANES --bw $BW --freq 446.106e6 --gain 0 --thr-db $THR --secs 0 --auto-max 60 $OS --addr $ADDR --devargs recv_buff_size=100000000,num_recv_frames=$NRF"
[ "$HOSTDEF" = 1 ] && CMD="./v6/host/rx_channelize_v6 $MODE --lanes $LANES --bw $BW --freq 446.106e6 --gain 0 --thr-db $THR --secs 0 $OS --queue-check exit --addr $ADDR${ADDR2:+ --addr2 $ADDR2}"
show "$CMD"
stdbuf -oL -eL python3 -c "$LAUNCH" $CMD 2>&1 | python3 -u -c "$TS" > $S/$TAG.host.log &
for i in $(seq 25); do H=$(pgrep -n -f "^./v6/host/rx_channelize_v6"); [ -n "$H" ] && break; sleep 0.2; done
[ -n "$H" ] || { note "host did not start"; end_step "host did not start"; exit 2; }
note "host pid $H (log $TAG.host.log)"
ok=0; for i in $(seq 900); do grep -qE " t= *[0-9]+s" $S/$TAG.host.log && { ok=1; break; }; kill -0 $H 2>/dev/null || break; sleep 0.1; done
if [ $ok != 1 ] && grep -q "queue-check exit" $S/$TAG.host.log; then note "host: lanes share one NIC queue (--queue-check exit)"; end_step "lanes share a NIC queue"; exit 3; fi
[ $ok = 1 ] || { note "host exited early or no per-second line after 90 s: $(tail -3 $S/$TAG.host.log)"; end_step "no start"; exit 2; }
grep -E "lane [02]: |G start|command line" $S/$TAG.host.log | cut -c16-200
if [ "$STEER" != 0 ]; then
    PORTS=$(python3 $D/steer.py ports $H 150000000 2) || { end_step "data sockets not found"; exit 2; }
    PA=${PORTS% *}; PB=${PORTS#* }; QQ=$(python3 $D/steer.py predict $PA $PB); QA=${QQ% *}; QB=${QQ#* }
    echo "data ports $PA $PB -> predicted RSS queues $QA $QB (IRQ CPUs $((QA+1)) $((QB+1)))" | tee $S/$TAG.steer.txt
    [ "$QA" != "$QB" ] || { note "both lanes hash to queue $QA: this step stops, re-run it (new ports)"; end_step "lanes share queue $QA"; exit 3; }
    for q in $QA $QB; do [ "$(cat /proc/irq/$((95+q))/effective_affinity_list)" = $((q+1)) ] || { end_step "IRQ $((95+q)) not on CPU $((q+1))"; exit 2; }; done
    if [ "$STEER" = 2 ]; then      # check only: the permanent RPS map (RPS=$RPS) stays as it is
        echo "STEER=2: queues $QA / $QB, RPS left as set (RPS=$RPS): rx-$QA=$(cat /sys/class/net/enp101s0/queues/rx-$QA/rps_cpus) rx-$QB=$(cat /sys/class/net/enp101s0/queues/rx-$QB/rps_cpus)" | tee -a $S/$TAG.steer.txt
        note "queues checked: ports $PA / $PB -> queues $QA / $QB (RPS untouched, $RPS)"
    else
    CA=""; CB=""; for c in 3 4 5 7 8 1 2 6; do [ $c = $((QA+1)) ] || [ $c = $((QB+1)) ] && continue; [ -z "$CA" ] && { CA=$c; continue; }; [ -z "$CB" ] && CB=$c; done
    show "RPS: rx-$QA -> CPU $CA, rx-$QB -> CPU $CB (sudo tee)"
    STEERED=1
    printf '%08x' $((1 << CA)) | sudo -n tee /sys/class/net/enp101s0/queues/rx-$QA/rps_cpus > /dev/null \
        && printf '%08x' $((1 << CB)) | sudo -n tee /sys/class/net/enp101s0/queues/rx-$QB/rps_cpus > /dev/null || { end_step "RPS could not be set (sudo)"; exit 2; }
    echo "queue $QA: IRQ CPU $((QA+1)), RPS CPU $CA ($(cat /sys/class/net/enp101s0/queues/rx-$QA/rps_cpus)); queue $QB: IRQ CPU $((QB+1)), RPS CPU $CB ($(cat /sys/class/net/enp101s0/queues/rx-$QB/rps_cpus))" | tee -a $S/$TAG.steer.txt
    note "steering set: ports $PA / $PB -> queues $QA / $QB, RPS CPUs $CA / $CB"
    fi
    for f in eth0 nstat0 softnet0; do mv $S/$TAG.$f $S/$TAG.$f.pre; done
    ethtool -S enp101s0 > $S/$TAG.eth0; nstat -asz > $S/$TAG.nstat0; cat /proc/net/softnet_stat > $S/$TAG.softnet0
fi
taskset -c $MON python3 $D/thread_mon.py $H $S/$TAG.threads.txt & P+=($!)
taskset -c $MON python3 ~/MyAV/v6/runs/w8040b_20261123/sampler.py $H $S/$TAG.sampler.txt & P+=($!)
if [ "$GUI" = 1 ]; then
    L1=$(echo $LANES | cut -d, -f1); L2=$(echo $LANES, | cut -d, -f2); [ -z "$L2" ] && L2=-1
    GM=df; [ $NL -gt 1 ] && GM=mon
    GCMD="/usr/bin/python3 v6/grc/chan4_v6_operator.py --mode $GM --lane-a $L1 --lane-b $L2 --lo-mhz 446.106 --bw-msps $(python3 -c "print(float('${BW%%,*}')/1e6)") --gain-db 0 --thr-db $THR"
    [ $NL -gt 2 ] && GCMD="/usr/bin/python3 v6/grc/quad_v6_operator.py --lanes $LANES --lo-mhz 446.106 --bw-msps $(python3 -c "print(float('${BW%%,*}')/1e6)") --gain-db 0 --thr-db $THR"   # 2945: 4-lane window
    show "taskset -c $GCPU $GCMD   # operator GUI for watching (View off)"
    env -u PYTHONPATH -u LD_LIBRARY_PATH -u CONDA_PREFIX taskset -c $GCPU $GCMD > $S/$TAG.gui.log 2>&1 & GP=$!
fi
taskset -c $MON python3 $D/live_flow.py $H $S/$TAG.host.log $NICS & P+=($!)
sleep 2
if [ "$PIN" = 1 ]; then show "pin_threads.py $H $NL"; python3 $D/pin_threads.py $H $NL > $S/$TAG.pin.txt 2>&1 || { cat $S/$TAG.pin.txt; end_step "pin_threads refused"; exit 2; }
else python3 $D/pin_threads.py $H $NL --show > $S/$TAG.pin.txt 2>&1 || note "thread map not confirmed (no per-thread data): $(head -c 300 $S/$TAG.pin.txt)"; fi
cat $S/$TAG.pin.txt
if [ -n "$HACKRF" ]; then
    show "/usr/bin/python3 hackrf_burst.py $HACKRF   # HackRF transmits until the step ends"
    env -u PYTHONPATH -u LD_LIBRARY_PATH -u CONDA_PREFIX taskset -c $GCPU /usr/bin/python3 $D/hackrf_burst.py $HACKRF > $S/$TAG.hackrf.log 2>&1 & HP=$!
    for i in $(seq 50); do grep -q "HackRF TX:" $S/$TAG.hackrf.log && break; kill -0 $HP 2>/dev/null || break; sleep 0.2; done
    grep -q "HackRF TX:" $S/$TAG.hackrf.log || { cat $S/$TAG.hackrf.log; end_step "HackRF did not start"; exit 2; }
    grep "HackRF TX:" $S/$TAG.hackrf.log
fi
show "onset_v6.py --lane $ONL --cycles $CYC --up $UP --down $DOWN"
taskset -c $MON /usr/bin/python3 $D/onset_v6.py --lane $ONL --cycles $CYC --hi $HI --lo 0 --up $UP --down $DOWN --out $S/$TAG & OP=$!
if [ "$STEER" != 0 ]; then      # proof with traffic flowing: per-queue frames since the rules
    sleep 6; ethtool -S enp101s0 > $S/$TAG.ethv; cat /proc/net/softnet_stat > $S/$TAG.softnetv
    python3 $D/steer.py verify $S/$TAG.eth0 $S/$TAG.ethv $S/$TAG.softnet0 $S/$TAG.softnetv $QA $QB | tee -a $S/$TAG.steer.txt
    [ ${PIPESTATUS[0]} = 0 ] || { end_step "steering check FAILED"; exit 2; }
fi
lim=$(python3 -c "print(int($CYC * ($UP + $DOWN) + 60))"); for i in $(seq $lim); do kill -0 $OP 2>/dev/null || break
    kill -0 $H 2>/dev/null || { note "HOST CRASHED: $(tail -c 300 $S/$TAG.host.log | tail -1)"; end_step "host crashed"; exit 2; }; sleep 1; done
kill -0 $OP 2>/dev/null && note "onset tool still running after $lim s: stopped"
end_step "done"
