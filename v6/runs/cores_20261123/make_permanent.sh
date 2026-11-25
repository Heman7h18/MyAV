#!/bin/bash
# Root part of the v6 receive-path tuning (PERMFIX_PROPOSAL.md R2 + R1 as tested; dual 10 GbE: v6/runs/dual10g_20261125/
# PLAN.md rev 1), HemP runs it:
#   sudo bash make_permanent.sh show     what is set now (changes nothing)
#   sudo bash make_permanent.sh apply    make it permanent (survives reboots and USRP power cycles); backups of every file
#                                        it changes; safe to run again (it rewrites the same settings)
#   sudo bash make_permanent.sh undo     put the backed-up sysctl file back, remove the dispatcher (IRQ / RPS / ring stay
#                                        as they are until the next reboot)
# What "apply" does:
#   1 /etc/sysctl.d/99-uhd-x310.conf: net.core.rmem_max = 134217728, net.core.netdev_max_backlog = 250000 (UHD's 100 MB
#     socket buffer needs rmem_max >= 1e8); applied now with sysctl -p. Verified to survive the 2026-11-25 reboot.
#   2 NetworkManager dispatcher /etc/NetworkManager/dispatcher.d/90-v6-net (= 90-v6-net beside this script): at every
#     link-up of enp101s0 / enp180s0 it sets RX ring 8184 (once per boot), the RX-queue interrupt CPUs and RPS (see that
#     file); run now for both NICs (each NIC's link resets ONCE for the ring change, ~15 s without link).
#   4 systemd unit /etc/systemd/system/v6-cpu-performance.service (enabled): CPU governor "performance" on every CPU at
#     boot, and now. 2026-11-25 D2: after the reboot the governor was schedutil (clocks 0.7-2.7 GHz), the NIC interrupt
#     CPUs needed twice the softirq time of 11-24 S19 (mean 60-66 % vs 32-40 %, saturated in 9-11 % of the 100 ms
#     samples) and the NICs dropped 5,685 frames in 200 s at only 49 % per link; S19 (0 drops) had "performance".
#   3 removes what did not work: the udev rule 90-v6-rps.rules (never fired after a reboot: the queues are created as
#     "eth0" and renamed later), the single-NIC dispatcher 90-v6-rps, and ethtool.ring-rx from the NM profiles usrp10g /
#     usrp10g-b (2026-11-25: NM re-applied the ring at every activation, the driver reset the link each time -> endless
#     flap, 14 s period).
# Never run it while a test is streaming (an IRQ / RPS / ring change under traffic reorders or drops packets: S15).
set -u
NICS="enp101s0 enp180s0"; CONNS="usrp10g usrp10g-b"; SYS=/etc/sysctl.d/99-uhd-x310.conf
RULE=/etc/udev/rules.d/90-v6-rps.rules; OLD=/etc/NetworkManager/dispatcher.d/90-v6-rps; DISP=/etc/NetworkManager/dispatcher.d/90-v6-net
SRC=$(cd "$(dirname "$0")" && pwd)/90-v6-net
UNIT=/etc/systemd/system/v6-cpu-performance.service
BK=/etc/v6_permfix_backup; TS=$(date +%Y%m%d_%H%M%S)
[ $(id -u) = 0 ] || { echo "run with sudo"; exit 1; }
show() {
    echo "sysctl: rmem_max $(cat /proc/sys/net/core/rmem_max), netdev_max_backlog $(cat /proc/sys/net/core/netdev_max_backlog)"
    echo "$SYS:"; [ -e $SYS ] && sed 's/^/    /' $SYS || echo "    (none)"
    for i in $NICS; do
        [ -d /sys/class/net/$i ] || { echo "$i: (absent)"; continue; }
        pci=$(basename "$(readlink -f /sys/class/net/$i/device)"); irq=""
        for p in $(awk -v t="MSIX-$pci" '{ for (k = 2; k < NF; k++) if ($k ~ t"$" && $(k + 1) ~ /^[0-9]+-edge$/) { split($(k + 1), v, "-"); sub(":", "", $1); print $1 ":" v[1] } }' /proc/interrupts); do
            irq="$irq q${p#*:}=$(cat /proc/irq/${p%:*}/effective_affinity_list)"; done
        echo "$i: carrier $(cat /sys/class/net/$i/carrier 2>/dev/null) ring $(ethtool -g $i 2>/dev/null | awk '/Current/{c=1} c&&/^RX:/{print $2; exit}') RPS $(cat /sys/class/net/$i/queues/rx-*/rps_cpus | sort | uniq -c | tr '\n' ' ')IRQ CPUs$irq"
    done
    for c in $CONNS; do echo "profile $c: ring-rx '$(nmcli -g ethtool.ring-rx connection show $c 2>/dev/null)' (must be empty)"; done
    for f in $RULE $OLD $DISP $UNIT; do echo "$f: $([ -e $f ] && stat -c '%U %a' $f || echo '(none)')"; done
    echo "governor: $(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort | uniq -c | tr '\n' ' ')unit $(systemctl is-enabled v6-cpu-performance.service 2>/dev/null)"
    journalctl -b -t v6-net --no-pager -q 2>/dev/null | tail -4 | sed 's/^/    /'
}
case ${1:-show} in
  show) show ;;
  apply)
    pgrep -f "^./v6/host/rx_channelize_v6" > /dev/null && { echo "a v6 host is running: stop it first"; exit 1; }
    [ -r "$SRC" ] && sh -n "$SRC" || { echo "$SRC missing or broken"; exit 1; }
    mkdir -p $BK; [ -e $SYS ] && cp -a $SYS $BK/99-uhd-x310.conf.$TS
    { [ -e $SYS ] && grep -vE "^\s*net\.core\.(rmem_max|netdev_max_backlog)\s*=|^# v6 permanent receive-path fix" $SYS
      echo "# v6 permanent receive-path fix $TS (make_permanent.sh): UHD recv_buff_size 100e6 needs rmem_max >= 1e8"
      echo "net.core.rmem_max = 134217728"; echo "net.core.netdev_max_backlog = 250000"; } > $SYS.new && mv $SYS.new $SYS
    sysctl -p $SYS
    for c in $CONNS; do [ -n "$(nmcli -g ethtool.ring-rx connection show $c 2>/dev/null)" ] && nmcli connection modify $c ethtool.ring-rx "" && echo "profile $c: ethtool.ring-rx removed"; done
    [ -e $RULE ] && { cp -a $RULE $BK/90-v6-rps.rules.$TS; rm -f $RULE; udevadm control --reload; echo "removed $RULE"; }
    [ -e $OLD ] && { rm -f $OLD; echo "removed $OLD"; }
    install -o root -g root -m 755 "$SRC" $DISP.new && mv $DISP.new $DISP && echo "dispatcher: $DISP installed (md5 $(md5sum < $DISP | cut -c1-8))"
    printf '%s\n' "[Unit]" "Description=v6 receive path: CPU governor performance on every CPU (make_permanent.sh $TS)" \
        "[Service]" "Type=oneshot" "ExecStart=/bin/sh -c 'for g in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo performance > \$\$g; done'" \
        "[Install]" "WantedBy=multi-user.target" > $UNIT.new && mv $UNIT.new $UNIT && systemctl daemon-reload && systemctl enable --now v6-cpu-performance.service \
        && echo "governor unit enabled: $(cat /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor | sort | uniq -c | tr '\n' ' ')"
    for i in $NICS; do [ "$(cat /sys/class/net/$i/carrier 2>/dev/null)" = 1 ] && { echo "running it for $i now"; $DISP $i up; }; done
    echo "waiting 25 s for the links to come back after the ring change ..."; sleep 25
    echo "== applied (backups in $BK)"; show ;;
  undo)
    S0=$(ls -t $BK/99-uhd-x310.conf.* 2>/dev/null | head -1)
    [ -n "$S0" ] && cp -a $S0 $SYS && sysctl -p $SYS
    systemctl disable v6-cpu-performance.service 2>/dev/null; rm -f $UNIT; systemctl daemon-reload
    rm -f $RULE $OLD $DISP && udevadm control --reload
    echo "== undone (ring / IRQ / RPS stay as they are until reboot; the host warns if unsuitable)"; show ;;
  *) echo "usage: sudo bash make_permanent.sh show|apply|undo" ;;
esac
