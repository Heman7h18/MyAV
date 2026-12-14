#!/bin/bash
# v6.1 (2026-12-13) 4-lane proofs on the lane bench (tb_sync = 4 x lane: real resampler + core + gate + v6_sync_ctrl):
#   sw4 / sw4c  : mode switching on ALL 4 lanes (MON, own groups): 3 toggles at the same instant, 3 staggered
#   aoa4 / aoa4s / aoa4m : DF group of 4 lanes, a 5.8 GHz source at az 137 seen by the AoA team's UCA; channel closes
#                 and reopens (hang 8 ticks); then v61/aoa/aoa_proof.py rebuilds channel 0 by W3 and runs THEIR MUSIC
#   bash v61/scripts/run_proof61.sh
set -u
V=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$V/../../.." && pwd); S6=$MYAV/v6/rtl/sync
PY=$HOME/miniforge3/envs/sdr_env/bin/python; GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/proof_$STAMP; B=$V/build/proof; mkdir -p $RES $B
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
G="$PY -I $V/model/gen_sync61.py"
note "v6.1 4-lane proofs $STAMP"
CORE=$(cat $S6/build/core_files.txt | sed "s#$MYAV/v6/rtl/gate/src/v6_chan_pkt_gate.v#$V/src/v6_chan_pkt_gate.v#")
RTL="$V/src/v6_sync_lane.v $S6/src/v6_sync_ctrl.v $V/src/v6_lane.v $V/src/v6_sync_group.v $MYAV/v6/rtl/resamp/src/v6_resampler.v $V/src/v6_dbfs_code.v $V/src/v6_raw_pkt.v"
for f in $RTL $V/src/v6_chan_pkt_gate.v $V/tb/tb_sync61.v $V/model/gen_sync61.py $V/aoa/aoa_proof.py $V/aoa/aoa_w3_proof.cpp; do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
( cd $B && rm -rf xsim.dir && xvlog --relax -work w_p $RTL $CORE $V/tb/tb_sync61.v $GLBL > xvlog.log 2>&1 &&
  xelab --relax --debug off -L unisims_ver -L w_p -generic_top "GATING=1" -s p_def w_p.tb_sync w_p.glbl > xelab_def.log 2>&1 &&
  xelab --relax --debug off -L unisims_ver -L w_p -generic_top "GATING=1" -generic_top "HANG_TICKS=8" -s p_h8 w_p.tb_sync w_p.glbl > xelab_h8.log 2>&1 ) \
  && ok "compile: lane bench snapshots p_def (hang 286) + p_h8 (hang 8 ticks)" || { bad "compile (see $B/*.log)"; exit 1; }
bash $V/aoa/build.sh > $RES/aoa_build.txt 2>&1 && ok "aoa_w3_proof built against MAIN_APP_V6 AoA code" || bad "aoa_w3_proof build"
runscn() {  # snapshot dir
  ( cd $2 && rm -rf xsim.dir && mkdir xsim.dir && cp -r $B/xsim.dir/$1 xsim.dir/ && timeout 7200 xsim $1 -R $(cat plusargs.txt) > sim.log 2>&1; [ $? = 124 ] && echo "FAIL wall-clock limit reached" > wall.txt
    $G check --dir . > check.txt 2>&1; [ -f wall.txt ] && cat wall.txt >> check.txt; rm -rf xsim.dir ) }
export -f runscn; export B G
gen() { local d=$1 s=$2; shift 2; rm -rf $d; $G gen --scn $s --dir $d "$@" > /dev/null || bad "gen $s ($d)"; }
gen $RES/sw4   sw4  --cad 1,1,1,1 --swgap 5000; echo p_def > $RES/sw4/snap
gen $RES/sw4c  sw4  --cad 2,3,2,4 --swgap 7000; echo p_def > $RES/sw4c/snap
gen $RES/aoa4  aoa4 --cad 2,3,2,3; echo p_h8 > $RES/aoa4/snap
gen $RES/aoa4s aoa4 --cad 1,4,2,3; echo p_h8 > $RES/aoa4s/snap
gen $RES/aoa4m aoa4m --cad 2,3,2,3; echo p_h8 > $RES/aoa4m/snap
ls -d $RES/*/ | xargs -P 5 -I{} bash -c 'runscn $(cat {}/snap) {}'
for d in sw4 sw4c aoa4 aoa4s aoa4m; do
  if grep -q "^RESULT PASS" $RES/$d/check.txt; then ok "$d: lane bench checks $(grep -c '^PASS' $RES/$d/check.txt) PASS"
  else bad "$d: $(grep -E '^FAIL' $RES/$d/check.txt | head -3 | tr '\n' ';')"; fi
done
for d in aoa4 aoa4s aoa4m; do
  $PY -I $V/aoa/aoa_proof.py $RES/$d > $RES/$d/aoa.txt 2>&1
  if grep -q "^AOA RESULT PASS" $RES/$d/aoa.txt; then ok "$d AoA: $(grep '^AOA SUMMARY' $RES/$d/aoa.txt | cut -c13-)"
  else bad "$d AoA: $(grep -E '^FAIL|AOA RESULT|Traceback|Error' $RES/$d/aoa.txt | head -3 | tr '\n' ';')"; fi
done
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
