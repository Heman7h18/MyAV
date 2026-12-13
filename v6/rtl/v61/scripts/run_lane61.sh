#!/bin/bash
# v6.1 (2026-12-12) lane bench: the block 6 bench (tb_sync = 4 x lane with the real resampler + core + v6_sync_ctrl) on
# the v6.1 sources (sync lane, lane with raw packer + switch, gate with W3 / W4), GATING = 1 only (the image builds 1).
#   1 compile + 3 switch mutants   2 new scenarios raw / sw / swbp / rawre (check61: raw == core feed at W3, W4 ==
#   model, no cut packet, switch counters)   3 every block 6 scenario (regression; packet headers now A6, 5 words)
#   4 mutants caught
#   bash v61/scripts/run_lane61.sh
set -u
V=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$V/../../.." && pwd); S6=$MYAV/v6/rtl/sync
PY=$HOME/miniforge3/envs/sdr_env/bin/python; GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/lane_$STAMP; B=$V/build/lane; mkdir -p $RES $B $B/mut
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
G="$PY -I $V/model/gen_sync61.py"
note "v6.1 lane bench $STAMP"
CORE=$(cat $S6/build/core_files.txt | sed "s#$MYAV/v6/rtl/gate/src/v6_chan_pkt_gate.v#$V/src/v6_chan_pkt_gate.v#")
echo "$CORE" | grep -q "v61/src/v6_chan_pkt_gate.v" || { note "FAIL core file list: v6.1 gate not substituted"; exit 1; }
LN=$V/src/v6_lane.v
RTL="$V/src/v6_sync_lane.v $S6/src/v6_sync_ctrl.v $LN $V/src/v6_sync_group.v $MYAV/v6/rtl/resamp/src/v6_resampler.v $V/src/v6_dbfs_code.v $V/src/v6_raw_pkt.v"
for f in $RTL $V/tb/tb_sync61.v $V/model/gen_sync61.py $V/model/dbfs_model.py $V/src/v6_chan_pkt_gate.v; do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
comp() {  # snapshot files...
  local s=$1; shift
  ( cd $B && rm -rf xsim.dir/$s xsim.dir/w_$s && xvlog --relax -work w_$s "$@" $CORE $V/tb/tb_sync61.v $GLBL > xvlog_$s.log 2>&1 &&
    xelab --relax --debug off -L unisims_ver -L w_$s -generic_top "GATING=1" -s $s w_$s.tb_sync w_$s.glbl > xelab_$s.log 2>&1 ) }
Q="'"
mut() { local n=$1 f=$2; shift 2; sed "$@" $f > $B/mut/$n.v; cmp -s $f $B/mut/$n.v && bad "mutant $n: sed did not apply"; }
mut swnow    $LN -e 's/wire       sw    = (mode_raw != mode_act) \& ~fmid;/wire       sw    = (mode_raw != mode_act);/'
mut noskip   $LN -e 's/            if (mode_raw) r_skip <= r_x ? ~r_last : r_mid;   \/\/ raw becomes active: finish draining its packet/            if (mode_raw) r_skip <= 1'"$Q"'b0;/' \
                 -e 's/            else          g_skip <= g_x ? ~g_last : g_mid;/            else          g_skip <= 1'"$Q"'b0;/'
mut norawrst $V/src/v6_raw_pkt.v -e 's/    if (rst || hard_rst) begin$/    if (hard_rst) begin/'
declare -A MS=( [swnow]=swbp [noskip]=sw [norawrst]=rawre )
cerr=""
comp g1 $RTL || cerr="$cerr g1"
for m in swnow noskip norawrst; do
  case $m in norawrst) src=$(echo $RTL | sed "s#$V/src/v6_raw_pkt.v#$B/mut/$m.v#");; *) src=$(echo $RTL | sed "s#$LN#$B/mut/$m.v#");; esac
  comp m_$m $src || cerr="$cerr m_$m"
done
nw=$(grep -h "^WARNING" $B/xvlog_g1.log $B/xelab_g1.log | grep -c "v6_raw_pkt\|v6_dbfs_code\|v6_lane\|v6_sync_lane\|v6_sync_group\|v6_chan_pkt_gate\|tb_sync")
[ -z "$cerr" ] && [ "$nw" = 0 ] && ok "compile: v6.1 lane bench (GATING 1) + 3 switch mutants, no warning in a v6.1 file" || bad "compile:$cerr; warnings $nw"

runscn() {  # snapshot dir
  ( cd $2 && rm -rf xsim.dir && mkdir xsim.dir && cp -r $B/xsim.dir/$1 xsim.dir/ && timeout 5400 xsim $1 -R $(cat plusargs.txt) > sim.log 2>&1; [ $? = 124 ] && echo "FAIL wall-clock limit reached (simulation killed by timeout)" > wall.txt
    $G check --dir . > check.txt 2>&1; [ -f wall.txt ] && cat wall.txt >> check.txt; rm -rf xsim.dir ) }
export -f runscn; export B G
gen() { local d=$1 s=$2; shift 2; rm -rf $d; $G gen --scn $s --dir $d "$@" > /dev/null || bad "gen $s ($d)"; }
res() { grep -q "^RESULT PASS" $1/check.txt 2>/dev/null; }
NEW="raw sw swbp rawre"
SCNS="df df4 fill idle mon monstale mon2 mask mmiss kcancel kintmo relhalt arms restart eob hard early bp midpkt pkt wsoft
      sclr tedge kclamp tmo0 tmo1 tmo2 tmo3 khalt khalt2 masym qdrain armfill sclr2 sclr3 tmoclamp sat"
for s in $NEW; do case $s in swbp) gen $RES/new/$s $s --cad 3,1,1,1;; *) gen $RES/new/$s $s;; esac; done
gen $RES/new/sw_c3 sw --cad 3,1,1,1 --swgap 1700
gen $RES/new/swbp_r9 swbp --r 0.9 --swgap 3100 --cad 3,1,1,1
gen $RES/new/raw_r55 raw --r 0.55
for s in $SCNS; do gen $RES/s1/$s $s; done
for m in swnow noskip norawrst; do gen $RES/mut/$m ${MS[$m]} $( [ ${MS[$m]} = swbp ] && echo --cad 3,1,1,1 ); done
ls -d $RES/new/*/ $RES/s1/*/ | xargs -P 8 -I{} bash -c 'runscn g1 {}'
for m in swnow noskip norawrst; do echo "m_$m $RES/mut/$m"; done | xargs -P 3 -L1 bash -c 'runscn $0 $1'

for d in $RES/new/*/; do n=$(basename $d)
  res $d && ok "new $n: $(grep '^PASS v61_packets' $d/check.txt | cut -c19-200); $(grep '^PASS v61_mode' $d/check.txt | cut -c15-120); all $(grep -c '^PASS' $d/check.txt) checks PASS" \
         || bad "new $n: $(grep '^FAIL' $d/check.txt | head -3 | cut -c1-300 | tr '\n' ';')"; done
badl=""; nc=0; n=0
for d in $RES/s1/*/; do n=$((n+1)); nc=$((nc + $(grep -c '^PASS' $d/check.txt))); res $d || badl="$badl $(basename $d): $(grep '^FAIL' $d/check.txt | head -2 | cut -c1-200 | tr '\n' ';')"; done
[ -z "$badl" ] && ok "regression: all $n block 6 scenarios PASS on the v6.1 lane ($nc checks; packet headers A6, identical output across DF lanes incl. W3 / W4)" || bad "regression:$badl"
for m in swnow noskip norawrst; do d=$RES/mut/$m
  if ! grep -q "SYNC END" $d/sim.log; then bad "mutant $m: simulation did not finish"
  elif res $d; then bad "mutant $m PASSED ${MS[$m]} (not caught)"
  elif grep -q '^FAIL' $d/check.txt; then ok "mutant $m caught by ${MS[$m]}: $(grep '^FAIL' $d/check.txt | head -1 | cut -c1-200)"
  else bad "mutant $m: checker failed without a FAIL line: $(tail -1 $d/check.txt)"; fi
done
note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
echo "results: $RES"
