#!/bin/bash
# v6.1 copy of v6/sim/coherent_v6/build/comp.sh (v6_files61.txt = the v6.1 image list).
# compile the block 9 system bench: comp.sh <snapshot> [extra xvlog defines]
# Ettus sources: read in place from the image's Ettus tree COPY v6/build/fpga-uhd-3.15-v6 (never written by this);
# list = build/ettus_need.txt (deps.py over radio core, db_fe_core, DDC, wrapper, crossbar); v6 sources = exactly
# the image's list (v6/rtl/top/oot/Makefile.inc -> build/v6_files.txt); the top-level CE file is `included.
set -e
cd "$(dirname "$0")"; source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
S=$1; shift
M=/home/avgarde-imsi-2/MyAV; E=$M/v6/build/fpga-uhd-3.15-v6/usrp3
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
INC="-i $E/sim/general -i $E/sim/axi -i $E/sim/control -i $E/sim/rfnoc -i $E/lib/rfnoc -i $E/lib/control -i $E/lib/radio -i $M/v6/rtl/top"
rm -rf xsim.dir/$S xsim.dir/w_$S
xvlog --relax -work w_$S $INC $(cat ettus_need.txt) $(cat v6_files61.txt) $GLBL "$@" > xvlog_$S.log 2>&1
xvlog -sv --relax -work w_$S $INC "$@" ../tb/tb_sys.sv >> xvlog_$S.log 2>&1
xelab --relax --debug off -L unisims_ver -L unimacro_ver -L w_$S -s $S w_$S.tb_sys w_$S.glbl > xelab_$S.log 2>&1
