#!/bin/bash
# 2945 worst case (HemP 2026-11-25: "send signal in all channels ... continuous 3 mins ... all lane all channels ... brutal",
# BW 72): 4 lanes x 72 MS/s on two 10 GbE links (lanes 0, 2 -> link A; 1, 3 -> link B), every channel filled by ONE HackRF
# 18 MHz noise hopped over the lane's 4 channel positions (LO, LO+18, LO+36 = the band-edge ch2, LO-18 MHz), 60 ms each =
# every position revisited every 240 ms, inside the detector's 350 ms hang -> all 16 channels stay open.
#   Q1 continuous: gain 60 dB for 180 s (one onset), every channel open the whole time.
#   Q2 brutal: gain 60 <-> 0 every 1 s, 90 cycles: every channel of every lane closes and all 16 reopen at once, 90 times.
# Host defaults (HOSTDEF=1: num_recv_frames 256, own pinning check, --queue-check exit -> run_try.sh retries on a
# collision), --oversubscribe (98 % per link > the 90 % budget), threshold 6 dB (the detector's T_MIN), 4-lane GUI.
cd ~/MyAV || exit 2
HOP="--freq 446.106e6 --bw 18e6 --on 1 --off 0 --vga 20 --hop 0,18e6,36e6,-18e6 --dwell 0.06"
export RPS=1ff HOSTDEF=1 ADDR2=192.168.30.2 OVERSUB=1 THR=6 HI=60 GUI=1 HACKRF="$HOP"
echo "=== Q1 continuous 180 s: $(date)"
UP=180 DOWN=1 bash v6/runs/cores_20261123/run_try.sh q72_cont 256 0 0,1,2,3 72e6 1; r1=$?
echo "=== Q1 exit $r1; Q2 starts in 20 s"; sleep 20
echo "=== Q2 brutal 90 x (1 s at 60 dB, 1 s at 0 dB): $(date)"
UP=1 DOWN=1 bash v6/runs/cores_20261123/run_try.sh q72_brutal 256 0 0,1,2,3 72e6 90; r2=$?
echo "=== done $(date): Q1 exit $r1, Q2 exit $r2"
