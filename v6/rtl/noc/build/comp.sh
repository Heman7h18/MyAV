#!/bin/bash
# compile the block 7 bench: comp.sh <snapshot> <GATING> [the wrapper source replacing the default]
# Ettus sources: read in place from fpga-uhd-3.15 (never written); the list = build/ettus_need.txt (deps.py)
set -e
cd "$(dirname "$0")"; source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
S=$1; GT=$2; W=${3:-../src/noc_block_channelizer_v6.v}
M=/home/avgarde-imsi-2/MyAV; E=$M/fpga-uhd-3.15/usrp3; Y=$M/v6/rtl/sync
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
INC="-i $E/sim/general -i $E/sim/axi -i $E/sim/control -i $E/sim/rfnoc -i $E/lib/rfnoc -i $E/lib/control"
rm -rf xsim.dir/$S xsim.dir/w_$S
# FIFOIP=1: the real axi_fifo_2clk.v + the Xilinx FIFO IP simulation netlists (copies in build/ip) instead of the
# Ettus behavioural axi_fifo_2clk_sim.v (the clear timing then follows the IP's own reset behaviour)
LIST=$(cat ettus_need.txt)
[ "${FIFOIP:-0}" = 1 ] && LIST="$(sed 's#lib/sim/fifo/axi_fifo_2clk_sim.v#lib/fifo/axi_fifo_2clk.v#' ettus_need.txt) ip/fifo_short_2clk/fifo_short_2clk_sim_netlist.v ip/fifo_4k_2clk/fifo_4k_2clk_sim_netlist.v"
xvlog --relax -work w_$S $INC $LIST $(cat $Y/build/core_files.txt) $Y/src/v6_sync_lane.v $Y/src/v6_lane.v \
  $Y/src/v6_sync_ctrl.v $M/v6/rtl/resamp/src/v6_resampler.v $W $GLBL > xvlog_$S.log 2>&1
xvlog -sv --relax -work w_$S $INC ../tb/tb_noc.sv >> xvlog_$S.log 2>&1
xelab --relax --debug off -L unisims_ver -L w_$S -generic_top "GATING=$GT" -s $S w_$S.tb_noc w_$S.glbl > xelab_$S.log 2>&1
