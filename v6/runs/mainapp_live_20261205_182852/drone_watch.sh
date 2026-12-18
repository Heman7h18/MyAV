#!/usr/bin/env bash
# Live view of the four drone-tab warnings (2026-12-04), every 10 s. Read-only: logs, /proc and the drone binary.
A=~/MAIN_APP_V6
D=$A/modules/drone
C=$A/cpp/mon_scheduler.log
while :; do
  clear
  echo "drone tab check  $(date +%T)"
  echo
  echo "1+3) storage / carrier offset log: the binary writes under its BUILD-TIME folder"
  echo "     compiled-in root: $(strings $D/build/rf_monitor_gui | grep -m1 '^/home/shankar/radar2/MAIN_APP/modules/drone$')"
  echo "     /home/shankar exists on this PC: $([ -d /home/shankar ] && echo yes || echo "NO: every write fails")"
  echo
  echo "2) classifier: the ML worker is started with $(strings $D/build/rf_monitor_gui | grep -m1 '^/usr/bin/python3')"
  echo "     on this PC: $(ls /usr/bin/python3.[0-9]* 2>/dev/null | grep -v config | tr '\n' ' ')"
  echo
  echo "4) receiver overflows / empty captures on lane 0 (core log since the core start)"
  echo "     lane 0 looks with samples  [ACTIVE]: $(grep -c '^\[ACTIVE\] lane 0' $C)"
  echo "     lane 0 looks with NO ch0 samples [OPEN] (= empty capture): $(grep -c '^\[OPEN\]   lane 0' $C)"
  echo "     core queue overflows, lane 0 stream: $(grep -c '\[ovf\] radio stream 0' $C)   lane 3: $(grep -c '\[ovf\] radio stream 3' $C)"
  echo "     drone.log 'receive stalled': $(grep -c 'receive stalled' $A/run_logs/drone.log)"
  echo
  echo "core threads (one per 20 MS/s lane; ~100 % = the core cannot keep up -> overflow):"
  p=$(pgrep -x mon_scheduler) && top -b -H -n1 -p "$p" | awk 'NR>7 && $9>20 {printf "     thread %s  %s %%CPU\n", $1, $9}'
  sleep 10
done
