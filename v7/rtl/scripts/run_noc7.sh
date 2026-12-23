#!/bin/bash
# v7 wrapper bench: noc_block_channelizer_v7 (lanes 0 and 2 + v6_sync_ctrl) on the Ettus UHD-3.15 simulation library (crossbar, noc_shell,
# axi_wrapper, CHDR command / response / data packets): every register, DF pairs, MON raw switch, back-pressure, clears, resets, tap broadcast.
#   bash run_noc7.sh [scenario ...]
set -u; export FASTFFT=${FASTFFT:-1}; source "$(dirname "$0")/lib7.sh"
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/noc_$STAMP; B=$V/build/noc; mkdir -p $RES $B; ALL=$RES/ALL.txt; pass=0; fail=0
G="$PY -I $V/model/gen_noc7.py"; W1=$Y/v6/rtl/v61/src; E=$Y/fpga-uhd-3.15/usrp3; N6=$Y/v6/rtl/v61/noc/build
LANE="$V/src/v7_sync_lane.v $V/src/v7_lane.v $V/src/noc_block_channelizer_v7.v $W1/v6_raw_pkt.v $Y/v6/rtl/sync/src/v6_sync_ctrl.v $Y/v6/rtl/resamp/src/v6_resampler.v"
INC="-i $E/sim/general -i $E/sim/axi -i $E/sim/control -i $E/sim/rfnoc -i $E/lib/rfnoc -i $E/lib/control"
note "v7 wrapper bench $STAMP (FFT: $([ $FASTFFT = 1 ] && echo behavioural stand-in || echo xfft IP))"; for f in $CORE7 $LANE $V/tb/tb_noc7.sv $V/model/gen_noc7.py $V/uhd/pfb_hexa_v7.xml; do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
$PY -I $V/scripts/check_xml7.py > $RES/xml.txt 2>&1 && ok "block XML == RTL ($(grep -o '[0-9]* RTL registers' $RES/xml.txt), id V7CHAN16)" || bad "XML: $(grep FAIL $RES/xml.txt | head -2)"
s=g1; ( cd $B && rm -rf xsim.dir/$s xsim.dir/w_$s && { [ $FASTFFT = 1 ] || xvhdl --relax -work w_$s $XFFT > xvhdl.log 2>&1; } && xvlog --relax -work w_$s $INC $(cat $N6/ettus_need.txt) $THEO $CORE7 $LANE $([ $FASTFFT = 1 ] && echo $V/tb/xfft_fast.v) $GLBL > xvlog.log 2>&1 &&
  xvlog -sv --relax -work w_$s $INC $V/tb/tb_noc7.sv >> xvlog.log 2>&1 &&
  xelab --relax --debug off $IPLIBS -L unisims_ver -L w_$s -L unimacro_ver -L secureip -L xpm -generic_top "GATING=1" -s $s w_$s.tb_noc w_$s.glbl > xelab.log 2>&1 )
nw=$(grep -h "^WARNING" $B/xvlog.log $B/xelab.log | grep -v "43-4099" | grep -c "/v7/rtl/src/"); [ -d $B/xsim.dir/g1 ] && [ "$nw" = 0 ] && ok "compile, no warning in a v7 source" || { bad "compile: warnings $nw $(grep -h ERROR $B/xv*.log $B/xelab.log | head -3)"; finish; exit 1; }
S=${*:-regs df flags1 flags2 fault bp clr rst bcast tap mode}
for sc in $S; do throttle ${NP:-11}; ( d=$RES/$sc; $G gen --scn $sc --dir $d > $RES/gen_$sc.txt 2>&1; cd $d; mkdir xsim.dir; cp -r $B/xsim.dir/g1 xsim.dir/; xsim g1 -R $(cat plusargs.txt) > sim.log 2>&1; rm -rf xsim.dir; $G check --dir . > check.txt 2>&1 ) & done; wait
n=0; nc=0; for sc in $S; do n=$((n+1)); nc=$((nc + $(grep -c ^PASS $RES/$sc/check.txt))); grep -q "^RESULT PASS" $RES/$sc/check.txt || bad "scenario $sc: $(grep -E '^FAIL|Error' $RES/$sc/check.txt $RES/gen_$sc.txt | head -3 | cut -c1-300 | tr '\n' ';')"; done
[ $fail = 0 ] && ok "scenarios: all $n PASS ($nc checks)"
finish
