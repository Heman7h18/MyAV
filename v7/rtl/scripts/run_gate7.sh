#!/bin/bash
# v7 gate unit bench: v7_chan_pkt_gate vs model/gate_model7.py, word by word.
#   1 compile   2 full schedule (27,000 frames x 16 channels, order errors, soft + hard resets, every fcap edge value) at 9 rhythm /
#   back-pressure cases: bit-exact, identical output   3 three overload cases + hard reset under load   4 mutants must be caught
#   bash v7/rtl/scripts/run_gate7.sh      Writes only under v7/rtl/{build,results}.
set -u
V=$(cd "$(dirname "$0")/.." && pwd); Y=$(cd "$V/../.." && pwd); PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/gate_$STAMP; B=$V/build/gate; mkdir -p $RES $B
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }; ok() { pass=$((pass+1)); note "PASS  $*"; }; bad() { fail=$((fail+1)); note "FAIL  $*"; }
GM="$PY -I $V/model/gate_model7.py check"; G=$V/src/v7_chan_pkt_gate.v; TB=$V/tb/tb_v7_gate.v; DB=$Y/v6/rtl/v61/src/v6_dbfs_code.v
note "v7 gate bench $STAMP"; for f in $G $TB $V/model/gate_model7.py $DB; do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
comp() { local s=$1 g=$2; ( cd $B && rm -rf xsim.dir/$s xsim.dir/w_$s && xvlog --relax -work w_$s $g $DB $TB > xvlog_$s.log 2>&1 && xelab --relax --debug off -L w_$s -s $s w_$s.tb_v7_gate > xelab_$s.log 2>&1 ) || bad "compile $s: $(grep -h ERROR $B/xvlog_$s.log $B/xelab_$s.log | head -2)"; }
mut() { sed "$2" $G > $B/mut_$1.v; cmp -s $G $B/mut_$1.v && bad "mutant $1: sed did not apply"; comp m_$1 $B/mut_$1.v; }
comp gu $G; nw=$(grep -h "^WARNING" $B/xvlog_gu.log $B/xelab_gu.log | grep -c "v7_\|tb_v7"); [ "$nw" = 0 ] && ok "compile: no warning in a v7 file" || bad "compile: $nw warnings: $(grep -h '^WARNING' $B/x*_gu.log | head -2)"
Q="'"
mut wrap4    "s/exp_ch  <= s_ch + 4.d1;/exp_ch  <= {2${Q}b00, s_ch[1:0] + 2${Q}d1};/"
mut fmax22   "s/5.d16: fmax = 9.d21;/5${Q}d16: fmax = 9${Q}d20;/"
mut idxp1    "s/h_ant <= ant_l; h_idx <= fcnt;/h_ant <= ant_l; h_idx <= fcnt + 32${Q}d1;/"
mut masklive "s/wire \[15:0\] eM   = opening ? mask_r : M;/wire [15:0] eM   = mask_r;/"
mut locommit "s/cm_h <= {eHm, eHi, eHo, eHa};/cm_h <= {eHm, eHi, lo_l, eHa};/"
mut nowait   "s/    c_rdy <= (hs >= 4.d2).*/    c_rdy <= 1${Q}b1;/"
mut firstf   "s/d1_f <= (eFd == 9.d0);/d1_f <= opening;/"
mut nchan    "s/(a1_c <= a1_n\[3:0\])/(a1_c < a1_n[3:0])/"
mut slot     "s/wire \[6:0\] cslot = hq_wp + {6.d0, cm};/wire [6:0] cslot = hq_wp;/"
mut swearly  "s/if (cm_d\[3\]) sw <=/if (cm_d[0]) sw <=/"
mut softrd   "s/        wp <= hard_rst ? 11.d0 : cpe; seq <= 8.d0;/        wp <= hard_rst ? 11${Q}d0 : rp; seq <= 8${Q}d0;/"
mut fitsr    "s/    fits_r <= ((wp - rp) < 11.d1019);/    fits_r <= 1${Q}b1;/"
GMUT="wrap4 fmax22 idxp1 masklive locommit nowait firstf nchan slot swearly softrd fitsr"
simrun() { local d=$1 s=$2; shift 2; mkdir -p $RES/$d/xsim.dir; cp -r $B/xsim.dir/$s $RES/$d/xsim.dir/; local a=""; for kv in "$@"; do a="$a -testplusarg $kv"; done
  ( cd $RES/$d && xsim $s -R -testplusarg EV=ev.txt -testplusarg OUT=out.txt $a > sim.log 2>&1; rm -rf xsim.dir
    o=""; case $d in ovl*|m_fitsr) o=--overload;; esac; $GM ev.txt out.txt $o > check.txt 2>&1; echo $? > rc ); }
U="cad2:CAD=2:HOLD=1 cad3:CAD=3 burst:CAD=2:BL=364:GL=400 rand:CAD=2:RR=70:RSEED=3 cad4bp1:CAD=4:BP=1 cad4bp3:CAD=4:BP=3 cad8bp2:CAD=8:BP=2 cad1S:CAD=1:SKIPBC=1:HOLD=1 cad2bp1S:CAD=2:SKIPBC=1:BP=1:HOLD=1"
O="ovl1:CAD=1:NF=1500:OVL=1 ovl2:CAD=1:NF=3000:OVL=2:BP=2 ovl3:CAD=1:NF=3000:OVL=3:BP=2 ovlhr:CAD=4:HR=1:BP=2"
margs() { case $1 in fitsr) echo "CAD=1 NF=3000 OVL=2 BP=2";; softrd) echo "CAD=8 BP=2";; swearly|slot) echo "CAD=1 SKIPBC=1 HOLD=1";; *) echo "CAD=2 HOLD=1";; esac; }
run() { while [ $(jobs -rp | wc -l) -ge 10 ]; do wait -n; done; simrun "$@" & }
for u in $U $O; do IFS=: read -ra a <<< "$u"; run ${a[0]} gu "${a[@]:1}"; done
for m in $GMUT; do run m_$m m_$m $(margs $m); done; wait
S() { grep -h "SUMMARY" $RES/$1/sim.log | head -1; }; fld() { S $1 | sed -n "s/.* $2 \([^ ]*\).*/\1/p"; }
sane() { S $1 | grep -q " srdy_bad 0 unstable 0 .* timeout 0$"; }
ref=""
for u in $U; do n=${u%%:*}
  if [ "$(cat $RES/$n/rc)" = 0 ] && sane $n && [ "$(fld $n flags)" = 02 ] && [ "$(fld $n frame_count)" = "$(fld $n ch0_since_reset)" ]; then
    ok "unit $n: bit-exact ($(grep '^PASS bitexact' $RES/$n/check.txt | cut -c15-)), $(grep '^PASS dbfs' $RES/$n/check.txt | cut -c20-); flags 02 (order errors only), AXI stable, occ_max $(fld $n occ_max), hq_max $(fld $n hq_max)"
  else bad "unit $n: $(grep FAIL $RES/$n/check.txt | head -2) | $(S $n)"; fi; done
dev=""; for u in $U; do n=${u%%:*}; case $n in *S) r=cad1S;; *) r=cad2;; esac; cmp -s $RES/$n/out.txt $RES/$r/out.txt || dev="$dev $n"; done
[ -z "$dev" ] && ok "output identical at every rhythm / back-pressure ($(wc -l < $RES/cad2/out.txt) words)" || bad "output depends on rhythm:$dev"
for u in $O; do n=${u%%:*}; [ "$(cat $RES/$n/rc)" = 0 ] && S $n | grep -q "srdy_bad 0 unstable 0" && grep -q "stuck 0" $RES/$n/sim.log \
  && ok "overload $n: every delivered packet is a whole model packet, never stuck, never a stall ($(grep '^PASS overload_lost' $RES/$n/check.txt | cut -c25-); occ_max $(fld $n occ_max), hq_max $(fld $n hq_max), hold $(fld $n backlog_cycles) clocks, flags $(fld $n flags))" || bad "overload $n: $(grep FAIL $RES/$n/check.txt | head -2) | $(S $n)"; done
for m in $GMUT; do if ! grep -q SUMMARY $RES/m_$m/sim.log; then bad "mutant $m: no summary"; elif grep -q '^FAIL' $RES/m_$m/check.txt; then ok "mutant $m caught: $(grep '^FAIL' $RES/m_$m/check.txt | head -1 | cut -c1-130)"; else bad "mutant $m NOT caught"; fi; done
note "PASS $pass  FAIL $fail"; [ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"; echo "results: $RES"
