#!/bin/bash
# compile the block 6 DF arm-skew bench (tb/tb_dfx.v): comp.sh <snapshot> <GATING> [rtl files replacing the defaults...]
set -e
cd "$(dirname "$0")"; source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
S=$1; GT=$2; shift 2
M=/home/avgarde-imsi-2/MyAV; GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v; CORE=$(cat core_files.txt)
SRC="${*:-../src/v6_sync_lane.v ../src/v6_sync_ctrl.v ../src/v6_lane.v ../src/v6_sync_group.v $M/v6/rtl/resamp/src/v6_resampler.v}"
rm -rf xsim.dir/$S xsim.dir/w_$S
xvlog --relax -work w_$S $SRC $CORE ../tb/tb_dfx.v $GLBL > xvlog_$S.log 2>&1
xelab --relax --debug off -L unisims_ver -L w_$S -generic_top "GATING=$GT" -s $S w_$S.tb_sync w_$S.glbl > xelab_$S.log 2>&1
