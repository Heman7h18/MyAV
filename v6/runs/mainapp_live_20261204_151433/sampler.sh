#!/usr/bin/env bash
# every 30 s: core heartbeat, CPU of the key processes, link carrier; appended to sys.log
R="$1"; A=~/MAIN_APP_V6
while :; do
  { echo "=== $(date +%T)"
    grep '^\[hb\]' $A/cpp/mon_scheduler.log 2>/dev/null | tail -1
    echo "carrier A=$(cat /sys/class/net/enp101s0/carrier) B=$(cat /sys/class/net/enp180s0/carrier)"
    ps -eo pid,pcpu,rss,comm --sort=-pcpu | head -16
  } >> "$R/sys.log"
  sleep 30
done
