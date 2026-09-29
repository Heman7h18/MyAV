#!/usr/bin/env bash
# Four-channelizer simulations (2026-09-29). Local only. Fresh compile of the CURRENT theseus tree
# (the same files the image is built from; md5 in build_record/SOURCES_MD5.txt), always into
# xil_defaultlib (lesson of 2026-09-26: never 'work').
#   bash run_chan_multi.sh        -> v45_simbuild/chan_multi/{same,diff}/verdict.txt
set -e
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
H=$(cd "$(dirname "$0")" && pwd)
W=/home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926
T=/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer
B=/home/avgarde/MyAV/v45_simbuild/chan_multi
rm -rf $B; mkdir -p $B; cd $B
cp $W/sim_inputs/files.txt $W/sim_inputs/glbl.v $W/sim_inputs/xelab_ip_libs.txt .
md5sum $(cat files.txt) $T/ip/xfft/sim/xfft.vhd $H/tb_chan_multi.v > SOURCES_MD5.txt
xvhdl --relax -work xil_defaultlib $T/ip/xfft/sim/xfft.vhd > xvhdl.out 2>&1
xvlog --relax -work xil_defaultlib $(cat files.txt) glbl.v > xvlog.out 2>&1
xvlog --relax -sv -work xil_defaultlib $H/tb_chan_multi.v > xvlog_tb.out 2>&1
xelab --relax --mt 8 --debug off $(cat xelab_ip_libs.txt) -s snap xil_defaultlib.tb_chan_multi xil_defaultlib.glbl > xelab.out 2>&1
grep -il "^error\|ERROR:" *.out && { echo "COMPILE ERROR"; exit 1; } || echo "compile OK"
go() {  # scenario
  D=$B/$1; mkdir -p $D/xsim.dir; cp -r $B/xsim.dir/snap $D/xsim.dir/
  python3 $H/gen_chan_multi.py $1 $D > $D/gen.out
  BPS=$(python3 -c "import json;b=json.load(open('$D/sched.json'))['bp'];print(' '.join(f'-testplusarg BP{k}={v}' for k,v in enumerate(b)))")
  ( cd $D && /usr/bin/time -v xsim snap $BPS -testplusarg DIR=$D -runall > xsim.out 2> time.out ) || true
  python3 $H/chk_chan_multi.py $D $D/sched.json > $D/verdict.txt || true; }
go same & go diff &
wait
cat $B/same/verdict.txt $B/diff/verdict.txt | grep -E "==|FAIL|VERDICT"
