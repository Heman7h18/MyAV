#!/bin/bash
# v6.1 copy of v6/rtl/noc/build/comp.sh: compile the block 7 bench on the v6.1 sources (v61/src: wrapper, lane,
# sync_lane, gate, raw packetiser, dBFS code; v6 sync_ctrl / resampler / core unchanged).
#   comp61.sh <snapshot> <GATING> [the wrapper source replacing the default]
set -e
cd "$(dirname "$0")"; source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
S=$1; GT=$2; V=/home/avgarde-imsi-2/MyAV/v6/rtl/v61; W=${3:-$V/src/noc_block_channelizer_v6.v}
M=/home/avgarde-imsi-2/MyAV; E=$M/fpga-uhd-3.15/usrp3; Y=$M/v6/rtl/sync
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
INC="-i $E/sim/general -i $E/sim/axi -i $E/sim/control -i $E/sim/rfnoc -i $E/lib/rfnoc -i $E/lib/control"
rm -rf xsim.dir/$S xsim.dir/w_$S
LIST=$(cat ettus_need.txt)
[ "${FIFOIP:-0}" = 1 ] && LIST="$(sed 's#lib/sim/fifo/axi_fifo_2clk_sim.v#lib/fifo/axi_fifo_2clk.v#' ettus_need.txt) ip/fifo_short_2clk/fifo_short_2clk_sim_netlist.v ip/fifo_4k_2clk/fifo_4k_2clk_sim_netlist.v"
CORE=$(sed "s#$M/v6/rtl/gate/src/v6_chan_pkt_gate.v#$V/src/v6_chan_pkt_gate.v#" $Y/build/core_files.txt)
echo "$CORE" | grep -q "v61/src/v6_chan_pkt_gate.v" || { echo "v6.1 gate not substituted" > xvlog_$S.log; exit 1; }
xvlog --relax -work w_$S $INC $LIST $CORE $V/src/v6_sync_lane.v $V/src/v6_lane.v $V/src/v6_raw_pkt.v $V/src/v6_dbfs_code.v \
  $Y/src/v6_sync_ctrl.v $M/v6/rtl/resamp/src/v6_resampler.v $W $GLBL > xvlog_$S.log 2>&1
xvlog -sv --relax -work w_$S $INC ../tb/tb_noc61.sv >> xvlog_$S.log 2>&1
xelab --relax --debug off -L unisims_ver -L w_$S -generic_top "GATING=$GT" -s $S w_$S.tb_noc w_$S.glbl > xelab_$S.log 2>&1
