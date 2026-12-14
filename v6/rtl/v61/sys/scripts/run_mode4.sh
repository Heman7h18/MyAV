#!/bin/bash
# v6.1 (2026-12-13) block 9 mode4: all 4 real wrappers (Ettus radio cores + DDCs + crossbar) in MON, SR_MODE 160 switched
# on ALL 4 lanes while streaming (raw all at once, channelizer staggered, raw staggered, channelizer all at once), then a DF
# group of all 4 with raw requested on every lane (must be refused, every packet A6, W3 equal on all 4 lanes)
#   bash v61/sys/scripts/run_mode4.sh
set -u
F=$(cd "$(dirname "$0")/.." && pwd); B=$F/build; PY=$HOME/miniforge3/envs/sdr_env/bin/python
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/mode4_$STAMP; mkdir -p $RES
for f in $F/tb/tb_sys.sv $F/model/check_sys.py; do echo "md5 $(basename $f) $(md5sum < $f | cut -c1-32)" >> $RES/ALL.txt; done
bash $B/comp61.sh sys4 > $RES/comp.out 2>&1 && ! grep -q "^ERROR" $B/xvlog_sys4.log $B/xelab_sys4.log || { echo "FAIL compile" >> $RES/ALL.txt; exit 1; }
d=$RES/mode4; mkdir -p $d
$PY -I $F/model/gen_stim.py $d/adc0.hex 1 11.3 12696 > /dev/null; cp $d/adc0.hex $d/adc1.hex
# NRUN 4000 (2026-12-14): two radio chains per radio at radio_clk 200 MHz reach the lanes at only 79 % of real time in
# this bench (one crossbar port per radio; df with one chain per radio: 100 %), the backlog overflows the radio after
# ~16 packets per lane; NRUN 6000 needed ~16.5 -> EOB on every lane (stall 2026-12-14). NRUN 4000 (run 2026-12-14 01:44):
# radio core 1 overran in run 1 (ERR_OVERRUN at time T + 22,932, before its stop at T + 23,824) and all 4 channels in run 2
# (T + ~22,200; the later lanes also asked ~2 x nrun, tb fixed). NRUN 3000: run 1 ends near T + 16k (~25 % margin); run 2
# (resampler step, ~5 ADC per lane sample) at 3000 stopped lane 3 at T + 22,057 = the edge -> N2 2600 (~T + 19.5k).
# GPH = the gate phase given to gen_stim.py below: run 2 is placed QUIET2 8000 ADC samples (1,600 lane samples, warm-up
# 256 + 64 frames) before a tone onset; at the default timing the tone came on near the end (2026-12-14: one packet on
# lanes 0 / 1, run2_packets / v61_hdr need >= 2)
echo "-testplusarg SCN=4 -testplusarg NRUN=3000 -testplusarg N2=2600 -testplusarg GPH=12696 -testplusarg QUIET2=8000" > $d/plusargs.txt
bash $B/runone61.sh sys4 $d
grep -E "^(PASS|FAIL|RESULT)" $d/check.txt >> $RES/ALL.txt
tail -1 $d/check.txt
