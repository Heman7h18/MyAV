#!/bin/bash
# v6 S2 risk gate, batch runner (Vivado 2018.3 xsim). Reads the theseus RTL in place (never edits it);
# everything it writes goes under v6/sim/s2_pfb4/{gen,build,results}.
#   bash run_s2.sh            -> build both snapshots, run every case, check every case
#   bash run_s2.sh build      -> compile + elaborate only
set -u
S=$(cd "$(dirname "$0")" && pwd)
MYAV=$(cd "$S/../../.." && pwd)
R=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }

B=$S/build; mkdir -p $B $S/gen
RTL="$R/input_buffer.v $R/circ_buffer.v $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v \
     $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v $R/dp_block_read_first_ram.v \
     $R/dp_block_write_first_ram.v $R/dsp48_pfb_mac_0.v $R/dsp48_pfb_mac.v $R/dsp48_pfb_rnd.v \
     $R/axi_fifo_3.v $R/axi_fifo_19.v $R/count_cycle_cw16_8.v $R/count_cycle_cw16_18.v $R/axi_fifo_18.v"
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v

build() {
  [ -f $S/gen/rom_m4.v ] || $PY -I $S/gen_taps.py || exit 3
  cd $B
  # M=16: v5 ROM file (positive control). M=4: generated ROM. Separate libraries, same module names.
  xvlog --relax -work s2_m16 $RTL $R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v $S/tb_s2_pfb.v $GLBL > xvlog_m16.log 2>&1
  xvlog --relax -work s2_m4  $RTL $S/gen/rom_m4.v                           $S/tb_s2_pfb.v $GLBL > xvlog_m4.log 2>&1
  xelab --relax --debug typical -L unisims_ver -L s2_m16 -generic_top M=16 -s snap_m16 s2_m16.tb_s2_pfb s2_m16.glbl > xelab_m16.log 2>&1
  xelab --relax --debug typical -L unisims_ver -L s2_m4  -generic_top M=4  -s snap_m4  s2_m4.tb_s2_pfb  s2_m4.glbl  > xelab_m4.log 2>&1
  xelab --relax --debug off -L unisims_ver -L s2_m16 -generic_top M=16 -s fast_m16 s2_m16.tb_s2_pfb s2_m16.glbl > xelab_fast_m16.log 2>&1
  xelab --relax --debug off -L unisims_ver -L s2_m4  -generic_top M=4  -s fast_m4  s2_m4.tb_s2_pfb  s2_m4.glbl  > xelab_fast_m4.log 2>&1
  if grep -qi "^ERROR" xvlog_m16.log xvlog_m4.log xelab_m16.log xelab_m4.log; then
     grep -i "^ERROR" xvlog_*.log xelab_*.log | head; echo "BUILD FAILED"; exit 4; fi
  echo "build OK (snap_m16, snap_m4)"
}

[ -f $B/xsim.dir/fast_m4/xsimk ] && [ "${1:-}" != build ] || build
[ "${1:-}" = build ] && exit 0

NS=40000
[ -f $S/gen/stim.hex ] || $PY -I $S/chk_s2.py stim --n $NS --out $S/gen/stim.hex
STAMP=$(date +%Y%m%d_%H%M%S); RES=$S/results/$STAMP; mkdir -p $RES
# case name : plusargs
CASES="cad1:+CAD=1 cad2:+CAD=2 cad3:+CAD=3 cad4:+CAD=4 burst364:+BL=364+GL=200"
# one xsim per case, all in parallel (each is single-threaded, ~10-20 min)
run_case() {   # M name args
  local M=$1 name=$2 args=$3 D=$RES/m$1_$2 pa=""
  mkdir -p $D
  for p in $(echo "$args" | tr '+' ' '); do pa="$pa -testplusarg $p"; done
  mkdir -p $D/xsim.dir; cp -r $B/xsim.dir/fast_m$M $D/xsim.dir/; cp $B/xsim.ini $D/ 2>/dev/null
  ( cd $D && xsim fast_m$M -R -testplusarg STIM=$S/gen/stim.hex -testplusarg OUT=$D/out.txt \
      -testplusarg NS=$NS $pa > $D/xsim.log 2>&1 )
  grep "S2 SUMMARY\|S2 ERROR" $D/xsim.log > $D/summary.txt
  $PY -I $S/chk_s2.py check --m $M --taps $S/gen/taps_m$M.npy --stim $S/gen/stim.hex \
      --out $D/out.txt --ns $NS > $D/check.txt 2>&1
  rm -rf $D/xsim.dir                         # keep results small; snapshot stays in build/
}
for M in 16 4; do for c in $CASES; do run_case $M ${c%%:*} ${c#*:} & done; done
wait
for M in 16 4; do for c in $CASES; do D=$RES/m${M}_${c%%:*}
  echo "== m${M}_${c%%:*}"; cat $D/summary.txt; grep "RESULT" $D/check.txt; done; done | tee $RES/ALL.txt
echo "results: $RES"
