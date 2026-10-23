#!/usr/bin/env bash
# Batch run of tb_coherent_start (2026-10-23, local only). Same sources the v5 image is built from:
# Ettus UHD-3.15 radio timing RTL (unmodified) + the theseus v4.5 channelizer core. Always xil_defaultlib.
#   bash manual_sim/coherent_start_sim/run_coherent_start.sh   -> results/<stamp>/xsim.log (CHECK / VERDICT lines)
set -e
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
H=$(cd "$(dirname "$0")" && pwd)
E=/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib
W=/home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926/sim_inputs
T=/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer
R=$H/results/$(date +%Y%m%d_%H%M%S); mkdir -p $R; cd $R
ETTUS="$E/timing/timekeeper.v $E/timing/time_compare.v $E/radio/rx_control_gen3.v $E/control/setting_reg.v $E/fifo/axi_fifo_short.v $E/fifo/axi_fifo_flop2.v"
md5sum $ETTUS $(cat $W/files.txt) $T/ip/xfft/sim/xfft.vhd $H/tb_coherent_start.v > SOURCES_MD5.txt
xvhdl --relax -work xil_defaultlib $T/ip/xfft/sim/xfft.vhd > xvhdl.out 2>&1
xvlog --relax -work xil_defaultlib $ETTUS $(cat $W/files.txt) $W/glbl.v > xvlog.out 2>&1
xvlog --relax -sv -work xil_defaultlib $H/tb_coherent_start.v > xvlog_tb.out 2>&1
xelab --relax --mt 8 --debug off $(cat $W/xelab_ip_libs.txt) -s snap xil_defaultlib.tb_coherent_start xil_defaultlib.glbl > xelab.out 2>&1
grep -il "^error\|ERROR:" *.out && { echo "COMPILE ERROR (see $R/*.out)"; exit 1; } || echo "compile OK"
xsim snap -runall $XSIM_ARGS > run_transcript.txt 2>&1 || true   # XSIM_ARGS="-testplusarg PARTA_ONLY" = radio part only; not *.log (git-ignored, and xsim rewrites xsim.log)
grep -E "^----|^     |^CHECK|^VERDICT" run_transcript.txt
echo "transcript: $R/run_transcript.txt"
