#!/bin/bash
# Builds the original and the fixed PFB (M=4) with debug and writes trace_orig.csv / trace_fix.csv.
set -u
D=$(cd "$(dirname "$0")" && pwd); MYAV=$(cd "$D/../../../../.." && pwd)
R=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog; S2=$MYAV/v6/sim/s2_pfb4
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
B=$D/build; mkdir -p $B; cd $B
RTL="$R/input_buffer.v $R/circ_buffer.v $R/dp_block_read_first_ram.v \
     $R/dp_block_write_first_ram.v $R/dsp48_pfb_mac_0.v $R/dsp48_pfb_mac.v $R/dsp48_pfb_rnd.v $R/axi_fifo_3.v $R/axi_fifo_19.v \
     $R/count_cycle_cw16_8.v $R/count_cycle_cw16_18.v $R/axi_fifo_18.v"
G=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
for V in orig fix; do
  DEF=""; P="$R/pfb_2x_2048Mmax_16iw_16ow_32tps.v $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v $S2/gen/rom_m4.v"
  [ $V = fix ] && { DEF="-d V6_PFB"; P="$D/../../src/v6_pfb_2x.v $D/../../src/v6_mem_ctrl_pfb.v $D/../../src/v6_tap_rom_m4.v"; }
  xvlog --relax $DEF -work t_$V $RTL $P $D/../../diag/tb_pfb_stages.v $G > xvlog_$V.log 2>&1 || exit 1
  xelab --relax --debug typical -L unisims_ver -L t_$V -generic_top M=4 -s tr_$V t_$V.tb_pfb_stages t_$V.glbl > xelab_$V.log 2>&1 || exit 1
  TRACE_OUT=$D/trace_$V.csv xsim tr_$V -tclbatch $D/trace.tcl -testplusarg STIM=$S2/gen/stim.hex -testplusarg OUT=$B/out_$V.txt \
    -testplusarg NS=4000 -testplusarg BL=364 -testplusarg GL=200 > xsim_$V.log 2>&1
done
echo done
