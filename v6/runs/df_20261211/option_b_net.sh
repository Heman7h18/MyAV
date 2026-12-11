#!/bin/sh
# option_b_net.sh (2026-12-11, HemP chose option B): free CPUs for the modules without touching the host's lane CPUs.
# The atlantic driver here has no `ethtool -L` (queue count fixed at 8), so instead:
#   RSS indirection table -> queues 0-3 only (ethtool -X equal 4): queues 4-7 get no packets, their IRQ CPUs (5-8 / 21-24) go idle
#   RPS (protocol work) only on the active queues' CPUs: enp101s0 1-4 (mask 1e), enp180s0 17-20 (mask 1e0000); idle queues 0
# After this: network CPUs 1-4 / 17-20 (each other's twins), host 10-15 / 26-31, modules 0, 5-9, 16, 21-25 (run_all.sh).
# NOT permanent: a reboot or the 90-v6-net dispatcher at a link up puts RPS back to 1ff / 1fe0000 (the table stays until
# reboot). Undo now: sudo sh option_b_net.sh undo
#   sudo sh option_b_net.sh        apply + show
#   sudo sh option_b_net.sh undo   equal 8, RPS back to the dispatcher's 1ff / 1fe0000
set -u
[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
if [ "${1:-}" = undo ]; then N=8; A=1ff; B=1fe0000; else N=4; A=1e; B=1e0000; fi
for pair in enp101s0:$A enp180s0:$B; do
    IF=${pair%:*}; M=${pair#*:}
    /usr/sbin/ethtool -X "$IF" equal $N || echo "ethtool -X $IF equal $N FAILED"
    for q in /sys/class/net/$IF/queues/rx-*; do
        i=${q##*rx-}
        if [ "$i" -lt "$N" ]; then echo "$M" > "$q/rps_cpus"; else echo 0 > "$q/rps_cpus"; fi
    done
    echo "== $IF: indirection uses queues $(/usr/sbin/ethtool -x "$IF" | awk 'NR>1 && /:/{for(i=2;i<=NF;i++) s[$i]=1} END{for(k in s) printf "%s ", k}')"
    echo "   RPS per queue: $(for q in /sys/class/net/$IF/queues/rx-*; do printf '%s=%s ' "${q##*/}" "$(cat $q/rps_cpus)"; done)"
done
echo "carrier: enp101s0 $(cat /sys/class/net/enp101s0/carrier) enp180s0 $(cat /sys/class/net/enp180s0/carrier)"
