#!/bin/bash
# v6 block 2 diagnostic: unmodified input_buffer + pfb_2x + circ_buffer, stage sequences vs cadence.
# Writes only under v6/rtl/pfb/diag/{build,results}. Reads the theseus RTL in place (never edits it).
set -u
D=$(cd "$(dirname "$0")" && pwd); MYAV=$(cd "$D/../../../.." && pwd)
R=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
S2=$MYAV/v6/sim/s2_pfb4; PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
B=$D/build; mkdir -p $B; RES=$D/results/$(date +%Y%m%d_%H%M%S); mkdir -p $RES
RTL="$R/input_buffer.v $R/circ_buffer.v $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v \
     $R/dp_block_read_first_ram.v $R/dp_block_write_first_ram.v $R/dsp48_pfb_mac_0.v $R/dsp48_pfb_mac.v $R/dsp48_pfb_rnd.v \
     $R/axi_fifo_3.v $R/axi_fifo_19.v $R/count_cycle_cw16_8.v $R/count_cycle_cw16_18.v $R/axi_fifo_18.v"
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
cd $B
V6=$D/../src/v6_pfb_2x.v
for M in 4 16; do
  ROM=$S2/gen/rom_m4.v; [ $M = 16 ] && ROM=$R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v
  for V in orig fix; do
    DEF=""; EXTRA=""; [ $V = fix ] && { DEF="-d V6_PFB"; EXTRA=$V6; }
    xvlog --relax $DEF -work w_${V}$M $RTL $EXTRA $ROM $D/tb_pfb_stages.v $GLBL > xvlog_${V}$M.log 2>&1 || { tail xvlog_${V}$M.log; exit 1; }
    xelab --relax --debug off -L unisims_ver -L w_${V}$M -generic_top M=$M -s s_${V}$M w_${V}$M.tb_pfb_stages w_${V}$M.glbl > xelab_${V}$M.log 2>&1 || { tail xelab_${V}$M.log; exit 1; }
  done
done
NS=${NS:-8000}
CASES=("cad1 1 0 0 0" "cad2 2 0 0 0" "cad3 3 0 0 0" "cad4 4 0 0 0" "burst200 1 364 200 0" "burst833 1 364 833 0" "rand3 1 0 0 3" "rand7 1 0 0 7")
for M in 4 16; do for V in orig fix; do
  for c in "${CASES[@]}"; do set -- $c
    ( d=$RES/$V/m$M/$1; mkdir -p $d/xsim.dir && cp -r $B/xsim.dir/s_${V}$M $d/xsim.dir/ && cd $d && \
      xsim s_${V}$M -R -testplusarg STIM=$S2/gen/stim.hex -testplusarg OUT=$d/out.txt -testplusarg NS=$NS \
        -testplusarg CAD=$2 -testplusarg BL=$3 -testplusarg GL=$4 -testplusarg RG=$5 > xsim.log 2>&1; rm -rf xsim.dir ) &
  done; wait
done; done
for V in orig fix; do for M in 4 16; do
  echo "######## $V M=$M (reference = $V cad1)"
  $PY -I $D/cmp_stages.py $RES/$V/m$M/cad1/out.txt $(for c in "${CASES[@]:1}"; do set -- $c; echo $RES/$V/m$M/$1/out.txt; done)
done; done > $RES/ALL.txt
echo "######## fix vs orig at cad1 (the back-to-back reference must not change)" >> $RES/ALL.txt
for M in 4 16; do $PY -I $D/cmp_stages.py $RES/orig/m$M/cad1/out.txt $RES/fix/m$M/cad1/out.txt >> $RES/ALL.txt; done
echo "results: $RES"
