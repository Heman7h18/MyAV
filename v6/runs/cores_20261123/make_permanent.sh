#!/bin/bash
# Root part of the v6 permanent receive-path fix (PERMFIX_PROPOSAL.md R2 + R1 as tested: RPS 1ff), HemP runs it ONCE:
#   sudo bash make_permanent.sh show     what is set now and what would change (changes nothing)
#   sudo bash make_permanent.sh apply    make it permanent (survives reboots); backups of every file it changes
#   sudo bash make_permanent.sh undo     put the backed-up files back, remove what it added
# What "apply" does (exactly the tuning of the zero-drop runs S15-S19, 2026-11-24):
#   1 /etc/sysctl.d/99-uhd-x310.conf: net.core.rmem_max = 134217728, net.core.netdev_max_backlog = 250000 (the file
#     existed with rmem_max 32 MB -> after a reboot UHD's 100 MB socket buffer was capped); applied now with sysctl -p
#   2 NetworkManager profile usrp10g: ethtool.ring-rx 8184 (the AQC113 maximum), applied at the next connection up
#   3 udev rule /etc/udev/rules.d/90-v6-rps.rules: RPS mask 1ff (CPUs 0-8) on every enp101s0 RX queue, so the network
#     protocol work never lands on the lane cores 10-15 / 26-31 (the host's pinning checks this); applied now too
# Never run it while a test is streaming (an RPS change under traffic reorders packets: S15).
set -u
IF=enp101s0; CONN=usrp10g; SYS=/etc/sysctl.d/99-uhd-x310.conf; RULE=/etc/udev/rules.d/90-v6-rps.rules
BK=/etc/v6_permfix_backup; TS=$(date +%Y%m%d_%H%M%S)
[ $(id -u) = 0 ] || { echo "run with sudo"; exit 1; }
show() {
    echo "sysctl: rmem_max $(cat /proc/sys/net/core/rmem_max), netdev_max_backlog $(cat /proc/sys/net/core/netdev_max_backlog)"
    echo "$SYS:"; [ -e $SYS ] && sed 's/^/    /' $SYS || echo "    (none)"
    echo "NIC ring: $(ethtool -g $IF 2>/dev/null | awk '/Current/{c=1} c&&/^RX:/{print $2}'), profile $CONN ring-rx: $(nmcli -g ethtool.ring-rx connection show $CONN 2>/dev/null || echo '?')"
    echo "RPS: $(cat /sys/class/net/$IF/queues/rx-*/rps_cpus | sort | uniq -c | tr '\n' ' ')"
    echo "$RULE: $([ -e $RULE ] && cat $RULE || echo '(none)')"
}
case ${1:-show} in
  show) show ;;
  apply)
    pgrep -f "^./v6/host/rx_channelize_v6" > /dev/null && { echo "a v6 host is running: stop it first"; exit 1; }
    mkdir -p $BK; [ -e $SYS ] && cp -a $SYS $BK/99-uhd-x310.conf.$TS
    nmcli -g ethtool.ring-rx connection show $CONN > $BK/ring-rx.$TS 2>/dev/null
    { [ -e $SYS ] && grep -vE "^\s*net\.core\.(rmem_max|netdev_max_backlog)\s*=" $SYS
      echo "# v6 permanent receive-path fix $TS (make_permanent.sh): UHD recv_buff_size 100e6 needs rmem_max >= 1e8"
      echo "net.core.rmem_max = 134217728"; echo "net.core.netdev_max_backlog = 250000"; } > $SYS.new && mv $SYS.new $SYS
    sysctl -p $SYS
    nmcli connection modify $CONN ethtool.ring-rx 8184 && echo "profile $CONN: ethtool.ring-rx 8184 (active at the next 'nmcli connection up $CONN' / reboot)"
    ethtool -G $IF rx 8184 2>/dev/null || true
    echo "SUBSYSTEM==\"queues\", ACTION==\"add\", KERNEL==\"rx-*\", DEVPATH==\"*/net/$IF/queues/*\", ATTR{rps_cpus}=\"1ff\"" > $RULE
    udevadm control --reload
    for q in /sys/class/net/$IF/queues/rx-*; do echo 1ff > $q/rps_cpus; done
    echo "== applied (backups in $BK)"; show ;;
  undo)
    S0=$(ls -t $BK/99-uhd-x310.conf.* 2>/dev/null | head -1); R0=$(ls -t $BK/ring-rx.* 2>/dev/null | head -1)
    [ -n "$S0" ] && cp -a $S0 $SYS && sysctl -p $SYS
    rm -f $RULE && udevadm control --reload
    [ -n "$R0" ] && nmcli connection modify $CONN ethtool.ring-rx "$(cat $R0)"
    echo "== undone (RPS stays as it is until reboot; the host warns if it is unsuitable)"; show ;;
  *) echo "usage: sudo bash make_permanent.sh show|apply|undo" ;;
esac
