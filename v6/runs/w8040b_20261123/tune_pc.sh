#!/bin/bash
# PC network tuning for the X310 v6 host on THIS workstation (10 GbE = enp101s0). HemP runs it: sudo bash tune_pc.sh
# Not permanent: everything here is lost at reboot. Same values as the 11-16/11-17 tuning (HANDOFF).
# The NIC ring change briefly resets the link: run it only while no host is streaming.
set -e
IF=enp101s0
show() {
    echo "  rmem_max $(sysctl -n net.core.rmem_max)  rmem_default $(sysctl -n net.core.rmem_default)  backlog $(sysctl -n net.core.netdev_max_backlog)"
    echo "  NIC rx ring $(ethtool -g $IF | awk '/Current/{c=1} c&&/^RX:/{print $2; exit}')  governor $(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor)  RPS rx-0 $(cat /sys/class/net/$IF/queues/rx-0/rps_cpus)"
}
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
echo "before:"; show
sysctl -q -w net.core.rmem_max=134217728 net.core.rmem_default=134217728   # 128 MB socket receive buffers
sysctl -q -w net.core.netdev_max_backlog=250000                            # kernel per-CPU input queue (default 1000)
ethtool -G $IF rx 8184                                                     # NIC receive ring: 2048 -> 8184 descriptors
for c in /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor; do echo performance > $c; done   # no clock ramp-up delay
for q in /sys/class/net/$IF/queues/rx-*/rps_cpus; do echo fff > $q; done   # RPS: spread UDP work over CPUs 0-11
sleep 3
echo "after:"; show
echo "done -- tell Claude 'tuned'"
