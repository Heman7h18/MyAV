#!/bin/bash
# v6.1 (2026-12-12) -- the v6 block 4 gate bench re-pointed at v6/rtl/v61/src/v6_chan_pkt_gate.v (W0 A6, W3 frame
# index, W4 dBFS, cap 347) and v6/rtl/v61/model/gate_model.py. Sections 4 / 5 (detector) are not run: the detector
# is unchanged (v6 block 4 gate results/20261110_185154). New mutants: idx, dBFS pending, reader wait, K constant.
# Original header:
# v6 block 4 -- gate: the M = 4 activity detector + packet gate, alone and inside the whole 1:4 core.
#   1  compile (gate unit, detector at M = 16 next to v5, detector at M = 4, whole core GATING = 1) + negative controls
#   2  gate unit vs model/gate_model.py, bit-exact, at 8 input rhythms / output back-pressure patterns; schedule and
#      output identical across rhythms; overload case (whole-packet discard, never a fragment, never a stall)
#   3  6 gate mutants must FAIL
#   4  DET16: v6 detector at M = 16 cycle-for-cycle == v5 detector (v5 stimuli H / L / Q) + the v5 checker; 1 mutant
#   5  DET4: M = 4 scenarios H4 / L4 / Q4 / P4; 2 mutants
#   6  whole core, detector live: lockstep vs the gate model, 5 rhythms; mask behaviour; FMASK (forced mask schedule):
#      output identical at every rhythm; lockstep with a gate mutant must FAIL
#   7  out-of-context synthesis + implementation of v6_chan_top (GATING = 1), every port timed
#   bash scripts/run_gate4.sh [noooc]
# Writes only under v6/rtl/gate/{build,data,results}. Verdict: "ALL EXPECTATIONS MET" / "EXPECTATIONS NOT MET".
set -u
V=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$V/../../.." && pwd); F=$MYAV/v6/rtl/gate; C=$MYAV/v6/rtl/core
R=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
V4=$MYAV/optimization_scripts/v4_gating; P6=$MYAV/v6/rtl/pfb/src
PY=$HOME/miniforge3/envs/sdr_env/bin/python; GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/gate_$STAMP; B=$V/build/gate; D=$V/data; mkdir -p $RES $B $D
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
GM="$PY -I $V/model/gate_model.py check"
note "v6.1 gate (v6 block 4 bench) $STAMP"
for f in $F/src/v6_chan_activity_det.v $V/src/v6_chan_pkt_gate.v $V/model/dbfs_model.py $C/src/v6_chan_top.v $V/tb/tb_v6_gate.v $F/tb/tb_det16.v \
         $F/tb/tb_det4.v $F/tb/tb_core_gated.v $F/model/gate_model.py $F/model/gen_det4_stim.py $F/model/chk_det4.py \
         $F/model/gen_core4_stim.py $F/model/chk_core4_mask.py $V/model/gate_model.py; do
  note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done

# ---------------------------------------------------------------- 1. compile
COMMON=$(grep -v '^#' $C/scripts/files_theseus.txt | sed "s#^#$R/#; s#\$#.v#" | tr '\n' ' ')
CORE="$COMMON $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v $C/src/v6_chan_top.v"
mut() {  # name file sed-expression -> $B/mut_<name>.v (fails the gate if the sed changed nothing)
  sed "$3" $2 > $B/mut_$1.v; cmp -s $2 $B/mut_$1.v && bad "mutant $1: sed did not apply"; }
G=$V/src/v6_chan_pkt_gate.v; DT=$F/src/v6_chan_activity_det.v
mut wrap16  $G 's/reg  \[1:0\]  exp_ch;/reg  [3:0]  exp_ch;/; s/exp_ch  <= s_ch + 2.d1;/exp_ch  <= {2'"'"'b00, s_ch} + 4'"'"'d1;/; s/(s_ch != exp_ch)/({2'"'"'b00, s_ch} != exp_ch)/'
mut fcap22  $G 's/(fcap > 9.d347) ? 9.d347/(fcap > 9'"'"'d22) ? 9'"'"'d22/'
mut slotrev $G 's/w\[31 - 8 \* n -: 8\] = b;/w[7 + 8 * n -: 8] = b;/'
mut locommit $G 's/cm_h <= {eHm, eHi, eHo, eHa};/cm_h <= {eHm, eHi, lo_l, eHa};/'
mut masklive $G 's/wire  \[3:0\] eM   = opening ? mask_r : M;/wire  [3:0] eM   = mask_r;/'
mut fmax346 $G 's/default: fmax = 9.d347;/default: fmax = 9'"'"'d346;/'
mut idxp1   $G 's/h_ant <= ant_l; h_idx <= fcnt;/h_ant <= ant_l; h_idx <= fcnt + 32'"'"'d1;/'
mut pendfe  $G 's/    nadd = fe ? (me ? pw : (op ? 33.d0 : pn)) : 33.d0;/    nadd = fe ? (me ? pw : 33'"'"'d0) : 33'"'"'d0;/'   # timing rev 2026-12-14: nadd
mut nowait  $G 's/wire       c_rdy   = (dcw != 7.d0) \& (dcw <= 7.d64);/wire       c_rdy   = 1'"'"'b1;/'
mut dcw6    $G 's/wire       c_rdy   = (dcw != 7.d0) \& (dcw <= 7.d64);/wire       c_rdy   = (dcw != 7'"'"'d0) \& ~dcw[6];/'   # the pre-review test
mut kconst  $G 's/a6_pr <= a5_zv \* 32.sd24660;/a6_pr <= a5_zv * 32'"'"'sd24600;/'
mut snapcm  $G 's/    if (cm_d\[3\]) stab\[sw\[5:0\]\] <=/    if (cm_d[2]) stab[sw[5:0]] <=/'   # snapshot one clock early: misses the last word
mut fitsr   $G 's/    fits_r <= ((wp - rp) < 11.d1019);/    fits_r <= 1'"'"'b1;/'
mut softrd  $G 's/        wp <= hard_rst ? 11.d0 : cpe; seq <= 8.d0;/        wp <= hard_rst ? 11'"'"'d0 : rp; seq <= 8'"'"'d0;/'
mut lolatch $G 's/    end else if (sync_release) begin/    end else begin/'
mut snap2   $G 's/    mask_r  <= mask_in;/    mask_r  <= mask_q; mask_q <= mask_in;/; s/reg  \[3:0\] mask_r;/reg  [3:0] mask_q, mask_r;/'
mut maskF   $C/src/v6_chan_top.v 's/        .mask_in(det_mask),/        .mask_in(4'"'"'hF),/'
comp() {  # snap top files...
  local S=$1 T=$2; shift 2
  ( cd $B && rm -rf xsim.dir/$S xsim.dir/w_$S && xvlog --relax -work w_$S "$@" > xvlog_$S.log 2>&1 &&
    xelab --relax --debug off -L unisims_ver -L w_$S -s $S w_$S.$T $( [ "$T" = tb_core_gated ] && echo w_$S.glbl ) > xelab_$S.log 2>&1 ) }
cerr=""
comp gu   tb_v6_gate $G $V/tb/tb_v6_gate.v || cerr="$cerr gu"
GMUT="wrap16 fcap22 slotrev locommit masklive fmax346 fitsr softrd lolatch snap2 idxp1 pendfe nowait kconst snapcm"
for m in $GMUT dcw6; do comp gm_$m tb_v6_gate $B/mut_$m.v $V/tb/tb_v6_gate.v || cerr="$cerr gm_$m"; done
comp cg   tb_core_gated $CORE $DT $G $F/tb/tb_core_gated.v $GLBL || cerr="$cerr cg"
comp cgm  tb_core_gated $CORE $DT $B/mut_wrap16.v $F/tb/tb_core_gated.v $GLBL || cerr="$cerr cgm"
COREF="$COMMON $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v $B/mut_maskF.v"
comp cgF  tb_core_gated $COREF $DT $G $F/tb/tb_core_gated.v $GLBL || cerr="$cerr cgF"
V6F="v6_chan_pkt_gate\|v6_chan_activity_det\|v6_chan_top\|tb_v6_gate\|tb_det16\|tb_det4\|tb_core_gated"
nw=$(grep -h "^WARNING" $B/xvlog_gu.log $B/xelab_gu.log $B/xvlog_cg.log $B/xelab_cg.log \
     | grep -v "XSIM 43-4099" | grep -c "$V6F")
[ -z "$cerr" ] && [ "$nw" = 0 ] && ok "compile: gate unit, whole core + gate mutants build; no warning in a v6 file (XSIM 43-4099 'no timescale' excepted)" \
  || bad "compile:$cerr; v6 warnings $nw"

simrun() {  # dir snap plusargs... (runs in $RES/<dir>)
  local d=$1 s=$2; shift 2; mkdir -p $RES/$d; rm -rf $RES/$d/xsim.dir; mkdir -p $RES/$d/xsim.dir
  cp -r $B/xsim.dir/$s $RES/$d/xsim.dir/; ( cd $RES/$d && xsim $s -R "$@" > sim.log 2>&1 ); }
summ() { grep -h "SUMMARY" $RES/$1/sim.log | head -1; }
conf() { grep -h "CONFIG" $RES/$1/sim.log | head -1; }
cfield() { conf $1 | sed -n "s/.* $2 \([^ ]*\).*/\1/p"; }
# the effective plusargs, read back from the simulation (a plusarg that did not take effect fails the run)
cfgok() { local n=$1; shift; for kv in "$@"; do [ "$(cfield $n ${kv%%=*})" = "${kv#*=}" ] || return 1; done; return 0; }
field() { summ $1 | sed -n "s/.* $2 \([^ ]*\).*/\1/p"; }

# ---------------------------------------------------------------- 2. gate unit, rhythms
# full schedule (27,000 frames, sections A-E) at 8 rhythms; *S = sections B / C replaced by a steady mask, which makes the
# whole schedule sustainable at 1 record / clock (full rate) and with back-pressure at 2 clocks / record
U="u_cad2:CAD=2,HOLD=1:BP=0 u_cad3:CAD=3:BP=0 u_cad4:CAD=4:BP=0 u_burst:CAD=2,BL=364,GL=400:BP=0 u_rand:CAD=2,RR=70,RSEED=3:BP=0 \
   u_cad4bp1:CAD=4:BP=1 u_cad4bp3:CAD=4:BP=3 u_cad8bp2:CAD=8:BP=2 u_cad1S:CAD=1,SKIPBC=1,HOLD=1:BP=0 u_cad2S:CAD=2,SKIPBC=1:BP=0 \
   u_cad2bp1S:CAD=2,SKIPBC=1:BP=1 u_rr90S:CAD=1,SKIPBC=1,RR=90,RSEED=7,HOLD=1:BP=0"
ua() { local s=$1 a=""; for kv in ${s//,/ }; do a="$a -testplusarg $kv"; done; echo $a; }
i=0
for u in $U; do
  IFS=: read n r bp <<< "$u"
  simrun $n gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt $(ua $r) -testplusarg $bp &
  i=$((i+1)); [ $((i % 6)) = 0 ] && wait
done; wait
simrun u_ovl gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=1 -testplusarg NF=3000 -testplusarg OVL=1 -testplusarg BP=0 &
simrun u_ovl2 gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=1 -testplusarg NF=6000 -testplusarg OVL=2 -testplusarg BP=2 &
simrun u_hr gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=4 -testplusarg HR=1 -testplusarg BP=2 &
O3="-testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=1 -testplusarg NF=6000 -testplusarg OVL=3 -testplusarg BP=2"
simrun u_ovl3 gu $O3 &
simrun m_dcw6 gm_dcw6 $O3 &
wait
for u in $U; do
  IFS=: read n r bp <<< "$u"
  $GM $RES/$n/ev.txt $RES/$n/out.txt > $RES/$n/check.txt 2>&1; rc=$?
  fl=$(field $n flags); su=$(summ $n)
  sane=$(echo "$su" | awk '{ok = ($0 ~ / srdy_bad 0 / && $0 ~ / unstable 0 / && $0 ~ / timeout 0$/); split($0, a, " frame_count "); split(a[2], b, " "); split($0, c, " ch0_since_reset "); split(c[2], d, " "); print (ok && b[1] == d[1]) ? 1 : 0}')
  cfgok $n ${r//,/ } $bp || sane="0 (plusargs not in effect: $(conf $n))"
  if [ $rc = 0 ] && [ "$fl" = 02 ] && [ "$sane" = 1 ]; then
    ok "unit $n ($(cfield $n cycles) clocks): bit-exact vs model ($(grep '^PASS bitexact' $RES/$n/check.txt | sed 's/PASS bitexact //')); flags 02 (order errors seen, no cap, no discard); s_ready 1, AXI output stable, frame_count == ch0 count"
  else bad "unit $n: rc $rc flags $fl sane $sane: $(grep FAIL $RES/$n/check.txt | head -2) | $su"; fi
done
# the schedule and the packets do not depend on rhythm
ref=$RES/u_cad2; refS=$RES/u_cad2S; dev=""
for u in $U; do n=${u%%:*}; r=$ref; case $n in *S) r=$refS;; esac
  cmp -s $RES/$n/ev.txt $r/ev.txt && cmp -s $RES/$n/out.txt $r/out.txt || dev="$dev $n"; done
ncyc=$(for u in $U; do cfield ${u%%:*} cycles; done | sort -u | wc -l); nrun=$(echo $U | wc -w)
[ -z "$dev" ] && [ "$ncyc" = "$nrun" ] && ok "unit: input record log and output identical across all $nrun rhythm / back-pressure runs, which took $ncyc different clock counts ($(wc -l < $ref/out.txt) output lines, full schedule; $(wc -l < $refS/out.txt) with B / C steady)" \
  || bad "unit: differs across rhythms:$dev; distinct clock counts $ncyc of $nrun"
$GM $RES/u_ovl/ev.txt $RES/u_ovl/out.txt --overload > $RES/u_ovl/check.txt 2>&1; rc=$?
fl=$(field u_ovl flags); bh=$(field u_ovl backlog_cycles)
[ $rc = 0 ] && [ $(( 0x$fl & 8 )) = 8 ] && [ "${bh:-0}" -gt 0 ] && grep -q "srdy_bad 0 " $RES/u_ovl/sim.log \
  && ok "unit overload (fcap 1, 4 channels, 1 record/clk = 2.25 words/record): backlog_hold raised ($bh clocks), whole packets discarded + flags[3], every delivered packet = a model packet, never a fragment, s_ready stays 1 ($(grep overload_lost $RES/u_ovl/check.txt | sed 's/.*discarded: //') discarded)" \
  || bad "unit overload: rc $rc flags $fl backlog $bh: $(grep FAIL $RES/u_ovl/check.txt | head -2)"
$GM $RES/u_ovl2/ev.txt $RES/u_ovl2/out.txt --overload > $RES/u_ovl2/check.txt 2>&1; rc=$?
fl=$(field u_ovl2 flags); om=$(field u_ovl2 occ_max)
[ $rc = 0 ] && [ $(( 0x$fl & 8 )) = 8 ] && [ "${om:-0}" -ge 1019 ] && cfgok u_ovl2 OVL=2 BP=2 CAD=1 && grep -q "unstable 0 " $RES/u_ovl2/sim.log \
  && ok "unit payload-buffer overload (fcap 349 -> 347, 4 channels, 1 record/clk, output stalled 1500 of 3000 clocks, order errors on): buffer reached $om of 1019 words, whole packets discarded + flags[3], every delivered packet (incl. early-closed ones) = a model packet, never a fragment ($(grep overload_lost $RES/u_ovl2/check.txt | sed 's/.*discarded: //') discarded)" \
  || bad "unit payload overload: rc $rc flags $fl occ_max $om: $(grep FAIL $RES/u_ovl2/check.txt | head -2)"
$GM $RES/u_hr/ev.txt $RES/u_hr/out.txt --overload > $RES/u_hr/check.txt 2>&1; rc=$?
[ $rc = 0 ] && cfgok u_hr HR=1 BP=2 CAD=4 && grep -q "hard 1 " $RES/u_hr/sim.log && grep -q "cut by a hard reset: 1 " $RES/u_hr/check.txt \
  && ok "unit hard reset under load (output busy, packets queued): every packet = a model packet in order, at most one packet cut at the reset ($(grep hard_reset_cuts $RES/u_hr/check.txt | sed 's/.*reset: //'))" \
  || bad "unit hard reset under load: rc $rc: $(grep FAIL $RES/u_hr/check.txt | head -2)"
# v6.1 review #1: header queue full (63 + the reader's slot) while a W0 waits in the output register -> the reader
# reaches W4 with 64 codes past its slot; must continue (every delivered packet = a model packet); the pre-review
# test (~dcw[6]) must get stuck there
$GM $RES/u_ovl3/ev.txt $RES/u_ovl3/out.txt --overload > $RES/u_ovl3/check.txt 2>&1; rc=$?
n64=$(sed -n 's/^GATE V61 dcw64_clocks \([0-9]*\) stuck \([01]\)$/\1/p' $RES/u_ovl3/sim.log)
st=$(sed -n 's/^GATE V61 dcw64_clocks [0-9]* stuck \([01]\)$/\1/p' $RES/u_ovl3/sim.log)
mst=$(sed -n 's/^GATE V61 dcw64_clocks [0-9]* stuck \([01]\)$/\1/p' $RES/m_dcw6/sim.log)
[ $rc = 0 ] && [ "$st" = 0 ] && cfgok u_ovl3 OVL=3 BP=2 CAD=1 \
  && ok "unit header-queue stress (1-record ch0 packets, early close every 13 frames, output stalled 1500 of 3000 clocks): never stuck, every delivered packet = a model packet, hq_max $(field u_ovl3 hq_max)" \
  || bad "unit header-queue stress: rc $rc stuck ${st:-?}: $(grep FAIL $RES/u_ovl3/check.txt | head -2)"
note "INFO  review #1 (W4 wait at dcw 64 = 63 queued + the reader's slot): reached for ${n64:-?} clocks in u_ovl3 (needs two commits on consecutive edges with 61 queued; the 2026-12-13 tries peaked at 62, so not reproduced); pre-review c_rdy mutant stuck: ${mst:-?}"

# ---------------------------------------------------------------- 3. gate mutants
# each mutant in the run that exercises it; it must FAIL the model check while its simulation itself ran to the end
margs() { case $1 in
  fitsr) echo "-testplusarg CAD=1 -testplusarg NF=6000 -testplusarg OVL=2 -testplusarg BP=2";;
  softrd) echo "-testplusarg CAD=8 -testplusarg BP=2";;
  snap2) echo "-testplusarg CAD=1 -testplusarg SKIPBC=1 -testplusarg HOLD=1";;
  *) echo "-testplusarg CAD=2 -testplusarg HOLD=1";; esac; }
i=0
for m in $GMUT; do
  simrun m_$m gm_$m -testplusarg EV=ev.txt -testplusarg OUT=out.txt $(margs $m) &
  i=$((i+1)); [ $((i % 5)) = 0 ] && wait
done; wait
for m in $GMUT; do
  o=""; [ $m = fitsr ] && o=--overload
  if ! grep -q "SUMMARY.*timeout 0$" $RES/m_$m/sim.log; then bad "mutant $m: simulation did not finish (no SUMMARY / timeout)"
  elif $GM $RES/m_$m/ev.txt $RES/m_$m/out.txt $o > $RES/m_$m/check.txt 2>&1; then bad "mutant $m PASSED the model check (the check cannot see it)"
  elif grep -q '^FAIL' $RES/m_$m/check.txt; then ok "mutant $m caught: $(grep '^FAIL' $RES/m_$m/check.txt | head -1 | cut -c1-150)"
  else bad "mutant $m: the checker failed without a FAIL line (crash?): $(tail -1 $RES/m_$m/check.txt)"; fi
done

# ---------------------------------------------------------------- 6. whole core, detector live + forced mask
$PY -I $F/model/gen_core4_stim.py $D/core4.hex > /dev/null           # hard on / off steps
$PY -I $F/model/gen_core4_stim.py $D/core4r.hex 400 > /dev/null      # raised-cosine ramps, 400 samples
CR="c_cad2:CAD=2:BP=0 c_cad3:CAD=3:BP=0 c_burst:CAD=2,BL=364,GL=200:BP=0 c_rand:CAD=2,RR=60,RSEED=5:BP=0 c_bp1:CAD=2:BP=1"
i=0
for u in $CR; do IFS=: read n r bp <<< "$u"
  simrun $n cg -testplusarg STIM=$D/core4r.hex -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg MLOG=mask.txt $(ua $r) -testplusarg $bp &
  simrun f${n#c} cg -testplusarg STIM=$D/core4r.hex -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg MLOG=mask.txt -testplusarg FMASK=1 $(ua $r) -testplusarg $bp &
  i=$((i+1)); [ $((i % 2)) = 0 ] && wait
done
simrun c_hard cg -testplusarg STIM=$D/core4.hex -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg MLOG=mask.txt -testplusarg CAD=2 &
simrun cm_wrap16 cgm -testplusarg STIM=$D/core4r.hex -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg MLOG=mask.txt -testplusarg CAD=2 &
wait
coresane() { summ $1 | grep -q "up_stall 0 frame_err 0 gate_flags 00 .* srdy_bad 0 unstable 0 .* timeout 0$" ; }
simrun cm_maskF cgF -testplusarg STIM=$D/core4r.hex -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg MLOG=mask.txt -testplusarg CAD=2
for u in $CR; do n=${u%%:*}
  $GM $RES/$n/ev.txt $RES/$n/out.txt > $RES/$n/check.txt 2>&1; rc=$?
  $PY -I $F/model/chk_core4_mask.py $RES/$n/mask.txt > $RES/$n/mask_check.txt 2>&1; rm=$?
  IFS=: read n r bp <<< "$u"; cfgok $n ${r//,/ } $bp FMASK=0 || rm="plusargs ($(conf $n))"
  if [ $rc = 0 ] && [ "$rm" = 0 ] && coresane $n; then
    ok "core $n (detector live, ramped tones): packets == gate model word by word ($(grep '^PASS bitexact' $RES/$n/check.txt | sed 's/PASS bitexact //')); detector mask right in every tone window and 0 between ($(grep -c '^PASS MASK' $RES/$n/mask_check.txt) checks); up_stall 0, frame_err 0, gate flags 00, downselect never stalled"
  else bad "core $n: model rc $rc mask rc $rm: $(grep FAIL $RES/$n/check.txt $RES/$n/mask_check.txt | head -2) | $(summ $n)"; fi
done
$GM $RES/c_hard/ev.txt $RES/c_hard/out.txt > $RES/c_hard/check.txt 2>&1; rc=$?
$PY -I $F/model/chk_core4_mask.py $RES/c_hard/mask.txt --hard > $RES/c_hard/mask_check.txt 2>&1; rm=$?
if [ $rc = 0 ] && [ $rm = 0 ] && coresane c_hard; then
  ok "core c_hard (hard on / off steps): packets == model; tone channel open from +600 samples, mask exact from +1,800 (after one hang) in every window, 0 between; extra channels opened by the step (one hang each): $(grep '^INFO MASK' $RES/c_hard/mask_check.txt | sed 's/.*step: //' | tr '\n' ' ')"
else bad "core c_hard: model rc $rc mask rc $rm: $(grep FAIL $RES/c_hard/check.txt $RES/c_hard/mask_check.txt | head -2)"; fi
dev=""
for u in $CR; do n=${u%%:*}; f=f${n#c}
  $GM $RES/$f/ev.txt $RES/$f/out.txt > $RES/$f/check.txt 2>&1 && coresane $f || dev="$dev $f(model/sanity)"
  [ "$(cfield $f FMASK)" = 1 ] && [ "$(cfield $f fmask_bad)" = 0 ] && [ "$(cfield $f fmask_values)" -ge 10 ] || dev="$dev $f(force not in effect: $(conf $f))"
  cmp -s $RES/$f/out.txt $RES/f_cad2/out.txt || dev="$dev $f(differs)"
done
[ -z "$dev" ] && ok "core FMASK (mask schedule keyed to the frame index): output identical at all 5 rhythms / back-pressure ($(wc -l < $RES/f_cad2/out.txt) words, $(grep -c ' 1$' $RES/f_cad2/out.txt) packets) and == the model -> packet boundaries do not depend on rhythm" \
  || bad "core FMASK:$dev"
ncyc=$(for n in c_cad2 c_cad3 c_burst c_rand; do cfield $n cycles; done | sort -u | wc -l)   # c_bp1 = c_cad2's input rhythm
[ "$ncyc" = 4 ] && ok "core: the 4 input rhythms really differed ($ncyc different clock counts; c_bp1 = c_cad2's rhythm with output back-pressure, checked by its BP=1 config)" || bad "core: only $ncyc different clock counts in 4 input-rhythm runs"
$GM $RES/cm_maskF/ev.txt $RES/cm_maskF/out.txt > $RES/cm_maskF/check.txt 2>&1 && bad "core lockstep with the gate's mask input tied to 1111 PASSED (the detector-to-gate link is not checked)" \
  || ok "core lockstep negative control (gate mask input tied to 1111 instead of the detector): caught: $(grep '^FAIL' $RES/cm_maskF/check.txt | head -1 | cut -c1-120)"
$GM $RES/cm_wrap16/ev.txt $RES/cm_wrap16/out.txt > $RES/cm_wrap16/check.txt 2>&1 && bad "core lockstep with the wrap16 gate mutant PASSED" \
  || ok "core lockstep negative control (gate exp_ch wraps at 16): caught: $(grep '^FAIL' $RES/cm_wrap16/check.txt | head -1 | cut -c1-120)"

# ---------------------------------------------------------------- 7. OOC v6_chan_top GATING = 1
if [ "${1:-}" = ooc ]; then
  ( cd $B && vivado -mode batch -nojournal -log $RES/create_project.log -source $F/scripts/create_project.tcl -tclargs $RES/ooc_project > /dev/null 2>&1 )
  ( cd $B && vivado -mode batch -nojournal -log $RES/ooc_vivado.log -source $C/scripts/run_ooc.tcl -tclargs $RES/ooc_project/v6_gate.xpr $RES/ooc > /dev/null 2>&1 )
  L=$(grep "^OOC_DONE wns=[-0-9]" $RES/ooc_vivado.log | tail -1)
  wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock|There are [1-9][0-9]* pins that are not constrained for maximum delay" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)
  [ -s $RES/ooc/check_timing.rpt ] || unc="check_timing.rpt missing"

  util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $RES/ooc/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); gsub(/ /,"",$3)} !seen[$2]++ {printf "%s %s, ", $2, $3}')
  r6849=$(grep -c "Synth 8-6849" $RES/ooc_project/v6_gate.runs/synth_1/runme.log 2>/dev/null)
  bram=$(grep -E "^\| Block RAM Tile " $RES/ooc/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$3); print $3; exit}')
  if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ] && [ "${r6849:-1}" = 0 ]; then
    ok "OOC v6_chan_top GATING = 1 at 214.286 MHz, all ports timed: WNS $wns ns, WHS $whs ns; $util (gate buffer in BRAM: no Synth 8-6849; block 3 core 38 tiles -> $bram)"
  else bad "OOC: wns=$wns whs=$whs ${unc:-} 8-6849=$r6849 (results/$STAMP/ooc)"; fi
fi

note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
echo "results: $RES"
