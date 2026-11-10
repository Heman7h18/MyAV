#!/bin/bash
# Builds the v6 core testbench with debug and writes trace_core.csv (70 clocks from TRACE_T0, default 9501.0 ns).
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$(cd "$D/../.." && pwd); MYAV=$(cd "$F/../../.." && pwd)
T=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer; R=$T/src/verilog
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
B=$D/build; mkdir -p $B; cd $B
COMMON=$(grep -v '^#' $F/scripts/files_theseus.txt | sed "s#^#$R/#; s#\$#.v#" | tr '\n' ' ')
P6=$MYAV/v6/rtl/pfb/src
xvlog --relax -work tr $COMMON $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v \
      $F/src/v6_chan_top.v $F/tb/tb_v6_core.v $GLBL > xvlog.log 2>&1 || exit 1
xelab --relax --debug typical -L unisims_ver -L tr -s trc tr.tb_v6_core tr.glbl > xelab.log 2>&1 || exit 1
TRACE_OUT=$D/trace_core.csv TRACE_T0=${TRACE_T0:-9501.0} xsim trc -tclbatch $D/trace.tcl -testplusarg STIM=$F/data/s2.hex \
  -testplusarg OUT=$B/out.txt -testplusarg NS=4000 -testplusarg BL=364 -testplusarg GL=200 > xsim.log 2>&1
echo done
