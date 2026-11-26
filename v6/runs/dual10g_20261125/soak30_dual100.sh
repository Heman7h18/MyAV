#!/bin/bash
# HemP 2026-11-25 11:35: after soak30.sh (B, A, dual 72 + 72) a 4th 30-min soak: both links at 100 + 100 MS/s (the image's
# maximum; D1 showed one UHD receive thread per lane saturates at 576k pkt/s). Waits for soak30.sh to exit (pid $1).
cd ~/MyAV
while kill -0 "$1" 2>/dev/null; do sleep 5; done
sleep 10
D=v6/runs/dual10g_20261125
taskset -c 16 /tmp/claude-1000/-home-avgarde-imsi-2-MyAV/cf5f0b90-f12a-443f-a035-f3d5cb2f5258/scratchpad/errlog.sh $D/errlog_soak30_dual100.txt &
LOG=$!; trap 'kill $LOG 2>/dev/null' EXIT
echo "== soak 4/4: both links, lane 0 -> link A, lane 2 -> link B, 100 + 100, 30 min ($(date +%T))"
env HOSTDEF=1 RPS=1ff THR=3 HI=31.5 UP=0.25 DOWN=0.25 HACKRF="--freq 437.106e6 --bw 18e6 --on 0.25 --off 0.25" ADDR2=192.168.30.2 \
  bash v6/runs/cores_20261123/run_try.sh s30_dual100 256 0 0,2 100e6,100e6 3600
echo "== soak 4/4 done $(date +%T)"
