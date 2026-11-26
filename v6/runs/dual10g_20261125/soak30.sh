#!/bin/bash
# 30-minute soaks (HemP 2026-11-25): link B alone, link A alone, then both links (lane 0 -> SFP+ 1 / enp101s0, lane 2 ->
# SFP+ 0 / enp180s0), each 72 + 72 MS/s, every channel open, brutal (HackRF noise keyed 0.25 / 0.25 s + gain toggled
# every 0.25 s), GUI on, 3600 onsets = 30 min. A 0.1 s logger records rx_errors of both NICs + their PHY temperatures for
# the whole sequence (errlog_soak30.txt). Each soak runs through run_try.sh (retries an interrupt-CPU collision).
cd ~/MyAV
D=v6/runs/dual10g_20261125
H="--freq 437.106e6 --bw 18e6 --on 0.25 --off 0.25"
common() { env HOSTDEF=1 RPS=1ff THR=3 HI=31.5 UP=0.25 DOWN=0.25 HACKRF="$H" "$@"; }
taskset -c 16 /tmp/claude-1000/-home-avgarde-imsi-2-MyAV/cf5f0b90-f12a-443f-a035-f3d5cb2f5258/scratchpad/errlog.sh $D/errlog_soak30.txt &
LOG=$!
trap 'kill $LOG 2>/dev/null' EXIT
echo "== soak 1/3: link B alone (enp180s0, SFP+ 0), 72 + 72, 30 min"; common ADDR=192.168.30.2 OVERSUB=1 bash v6/runs/cores_20261123/run_try.sh s30_linkB 256 0 0,2 72e6,72e6 3600
sleep 10
echo "== soak 2/3: link A alone (enp101s0, SFP+ 1), 72 + 72, 30 min"; common ADDR=192.168.40.2 OVERSUB=1 bash v6/runs/cores_20261123/run_try.sh s30_linkA 256 0 0,2 72e6,72e6 3600
sleep 10
echo "== soak 3/3: both links, lane 0 -> link A, lane 2 -> link B, 72 + 72, 30 min"; common ADDR2=192.168.30.2 bash v6/runs/cores_20261123/run_try.sh s30_dual 256 0 0,2 72e6,72e6 3600
echo "== all three soaks done $(date +%T)"
