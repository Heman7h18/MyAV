#!/bin/bash
# v7 lane bench: v7_sync_group (4 x v7_lane: resampler + sync gate + 1:16 core with detector + gate + raw packer / switch, + v6_sync_ctrl),
# GATING = 1. Scenarios and checks of the v6.1 lane bench (core input == time gate + resampler model behind 512 zeros, release timing, DF
# lanes word for word identical, every packet well-formed, raw == core feed, dBFS == model) + mutants.
#   bash run_lane7.sh [scenario ...]    (default: all). FASTFFT=0 bash run_lane7.sh df4 sw   = with the real FFT IP (slow)
set -u; export FASTFFT=${FASTFFT:-1}; source "$(dirname "$0")/lib7.sh"
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/lane_$STAMP; B=$V/build/lane; mkdir -p $RES $B; ALL=$RES/ALL.txt; pass=0; fail=0
G="$PY -I $V/model/gen_sync7.py"; TB=$V/tb/tb_sync7.v; W1=$Y/v6/rtl/v61/src
LANE="$V/src/v7_sync_lane.v $V/src/v7_lane.v $V/src/v7_sync_group.v $W1/v6_raw_pkt.v $Y/v6/rtl/sync/src/v6_sync_ctrl.v $Y/v6/rtl/resamp/src/v6_resampler.v"
note "v7 lane bench $STAMP (FFT: $([ $FASTFFT = 1 ] && echo behavioural stand-in || echo xfft IP))"; for f in $CORE7 $LANE $TB $V/model/gen_sync7.py; do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
Q="'"; sed "s/parameter FLUSH       = 512,/parameter FLUSH       = 128,/" $V/src/v7_sync_lane.v > $B/fl128.v; cmp -s $B/fl128.v $V/src/v7_sync_lane.v && bad "mutant fl128 not applied"
sed 's/wire       sw    = (mode_raw != mode_act) & ~fmid;/wire       sw    = (mode_raw != mode_act);/' $V/src/v7_lane.v > $B/swnow.v; cmp -s $B/swnow.v $V/src/v7_lane.v && bad "mutant swnow not applied"
comp7 $B g1 tb_sync -generic_top "GATING=1" -- $THEO $CORE7 $LANE $TB &
comp7 $B g0fl128 tb_sync -generic_top "GATING=0" -- $THEO $CORE7 $(echo $LANE | sed "s#$V/src/v7_sync_lane.v#$B/fl128.v#") $TB &
comp7 $B g0 tb_sync -generic_top "GATING=0" -- $THEO $CORE7 $LANE $TB &
comp7 $B m_swnow tb_sync -generic_top "GATING=1" -- $THEO $CORE7 $(echo $LANE | sed "s#$V/src/v7_lane.v#$B/swnow.v#") $TB & wait
nw=$(grep -h "^WARNING" $B/xvlog_g1.log $B/xelab_g1.log | grep -v "43-4099" | grep -c "/v7/"); [ -d $B/xsim.dir/g1 ] && [ "$nw" = 0 ] && ok "compile, no warning in a v7 file" || bad "compile: $nw v7 warnings: $(grep -h '^WARNING' $B/x*_g1.log | grep -v 43-4099 | grep '/v7/' | head -3)"
run() { throttle ${NP:-14}; ( s=$1 d=$RES/$2 sc=$3; shift 3; $G gen --scn $sc --dir $d "$@" > $RES/gen_$(basename $d).txt 2>&1 || exit; cd $d; mkdir xsim.dir; cp -r $B/xsim.dir/$s xsim.dir/; xsim $s -R $(cat plusargs.txt) > sim.log 2>&1; rm -rf xsim.dir
  $G check --dir . > check.txt 2>&1 ) & }
ALLS="df4 df fill idle mon monstale mon2 mask mmiss kcancel kintmo relhalt arms restart eob hard early bp midpkt pkt wsoft sclr tedge kclamp tmo0 tmo2 khalt khalt2 masym qdrain armfill sclr2 sclr3 tmoclamp sat raw sw swbp rawre"
S=${*:-$ALLS}
for s in $S; do case $s in swbp) run g1 $s $s --cad 3,1,1,1;; *) run g1 $s $s;; esac; done
if [ $# = 0 ]; then run g1 df_cad3 df --cad 3,1,3,1; run g1 df4_full df4 --cad 2,2,2,2 --r 0.99; run g1 fill_full fill --cad 2,2,2,2 --r 0.99; run g1 df_r99 df --r 0.99; run g1 sw_c3 sw --cad 3,1,1,1 --swgap 1700; run g1 raw_r55 raw --r 0.55
  run g0 g0_restart restart; run g0fl128 m_fl128 restart; run m_swnow m_swnow swbp --cad 3,1,1,1; fi; wait
res() { grep -q "^RESULT PASS" $RES/$1/check.txt 2>/dev/null; }
n=0; nc=0; for d in $RES/*/; do s=$(basename $d); case $s in m_*) continue;; esac; n=$((n+1)); nc=$((nc + $(grep -c ^PASS $d/check.txt 2>/dev/null))); res $s || bad "scenario $s: $(grep -E '^FAIL|Error|assert' $d/check.txt $RES/gen_$s.txt 2>/dev/null | head -3 | cut -c1-260 | tr '\n' ';')"; done
[ $fail = 0 ] && ok "scenarios: all $n PASS ($nc checks)"
for s in df4 raw sw swbp sw_c3 rawre; do [ -d $RES/$s ] && note "INFO  $s: $(grep -hE '^PASS (same_out|v61_packets|hdr_0)' $RES/$s/check.txt | cut -c6-230 | tr '\n' ';')"; done
lv() { grep -h 'SYNC LANE' "$@" | sed 's/.* lvl_max \([0-9]*\).*/\1/' | sort -n | tail -1; }
note "INFO  hold FIFO peak level of 2048: $(lv $(ls $RES/*/sim.log | grep -v /bp/)) over all scenarios without output back-pressure; at 1 sample / 2 clocks (107 MS/s, above the 100 MS/s maximum): $(ls $RES/*_full/sim.log >/dev/null 2>&1 && lv $RES/*_full/sim.log)"
if [ $# = 0 ]; then for m in fl128 swnow; do grep -q "SYNC END" $RES/m_$m/sim.log && grep -q "^FAIL" $RES/m_$m/check.txt && ok "mutant $m caught: $(grep '^FAIL' $RES/m_$m/check.txt | tail -1 | cut -c1-200)" || bad "mutant $m NOT caught"; done; fi
finish
