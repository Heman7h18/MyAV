#!/bin/bash
# v6 block 1 -- fft4 unit gate. Writes only under v6/rtl/fft4/{data,build,results,project}.
#   bash scripts/run_fft4.sh          -> everything (about 5 minutes)
#   bash scripts/run_fft4.sh noooc    -> without the Vivado out-of-context run
# Steps: model selftest, stimulus, clean compile, 21 cases, 8 negative controls, OOC synthesis + implementation
# at 214.286 MHz with every port timed. Verdict line at the end: "ALL EXPECTATIONS MET" or "EXPECTATIONS NOT MET".
set -u
F=$(cd "$(dirname "$0")/.." && pwd)
PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }

STAMP=$(date +%Y%m%d_%H%M%S)
R=$F/results/$STAMP; B=$F/build; mkdir -p $R $B $F/data
ALL=$R/ALL.txt
pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }

note "fft4 unit gate $STAMP"
note "md5 fft4.v $(md5sum < $F/src/fft4.v | cut -c1-32)  tb $(md5sum < $F/tb/tb_fft4.v | cut -c1-32)  model $(md5sum < $F/model/fft4_model.py | cut -c1-32)  xdc $(md5sum < $F/constr/fft4_ooc.xdc | cut -c1-32)"

# ---- 1. model selftest (numpy agreement, rounding ties, overflow corner, exponent coverage)
$PY -I $F/model/fft4_model.py selftest > $R/selftest.txt 2>&1
grep -q "SELFTEST PASS" $R/selftest.txt && ok "model selftest ($(grep -c OK $R/selftest.txt) checks OK)" || bad "model selftest (selftest.txt)"

# ---- 2. stimulus: two seeds of 20,000 frames for the batch, 1,000 frames for the GUI project
NF=20000; NW=$((NF*4))
$PY -I $F/model/fft4_model.py stim --out $F/data/stim.hex     --frames $NF --seed 1 > /dev/null
$PY -I $F/model/fft4_model.py stim --out $F/data/stim_s2.hex  --frames $NF --seed 2 > /dev/null
$PY -I $F/model/fft4_model.py stim --out $F/data/stim_gui.hex --frames 1000 --seed 3 > /dev/null

# ---- 3. compile: the real fft4 (must be warning-free) and the mutants (the real file is never touched)
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
build_one() {  # tag, rtl file
  rm -rf $B/xsim.dir/snap_$1
  ( cd $B && xvlog -work w_$1 $2 $F/tb/tb_fft4.v $GLBL > xvlog_$1.log 2>&1 &&
    xelab --debug off -L unisims_ver -L w_$1 -s snap_$1 w_$1.tb_fft4 w_$1.glbl > xelab_$1.log 2>&1 )
}
if build_one real $F/src/fft4.v; then
  if grep -q "^WARNING" $B/xvlog_real.log $B/xelab_real.log; then
    bad "compile fft4.v + tb: warnings: $(grep -h '^WARNING' $B/xvlog_real.log $B/xelab_real.log | head -3 | tr '\n' ' ')"
  else ok "compile fft4.v + tb (xvlog + xelab, 0 warnings)"; fi
else bad "compile fft4.v + tb (build/xvlog_real.log, xelab_real.log)"; note "EXPECTATIONS NOT MET"; exit 1; fi

# mutants (scripts/mk_mutants.py: exact replacements, refuses if a target text is missing)
MUTS=()
while IFS= read -r m; do MUTS+=("$m"); done < <($PY -I $F/scripts/mk_mutants.py $F/src/fft4.v $B 2> $R/mutants.err)
[ ${#MUTS[@]} = 8 ] || bad "mutants: $(cat $R/mutants.err)"
for m in "${MUTS[@]}"; do
  name=${m%%|*}
  build_one $name $B/fft4_$name.v || bad "mutant $name does not compile (build/xvlog_$name.log)"
done

# ---- 4. one case: snap name stim vmode rmode tlerr tlerr2 rstat -> CASE_ERR ("" = every check passed)
field() { echo "$SUM" | tr ' ' '\n' | grep "^$1=" | cut -d= -f2; }
run_case() {
  local snap=$1 name=$2 stim=$3 vm=$4 rm=$5 t1=$6 t2=$7 rs=$8 d=$R/$2
  mkdir -p $d
  ( cd $B && xsim snap_$snap -R -testplusarg STIM=$stim -testplusarg OUT=$d/out.txt -testplusarg NW=$NW \
      -testplusarg VMODE=$vm -testplusarg RMODE=$rm -testplusarg SEED=$((7+vm*3+rm)) \
      -testplusarg TLERR=$t1 -testplusarg TLERR2=$t2 -testplusarg RSTAT=$rs > $d/xsim.log 2>&1 )
  SUM=$(grep TB_SUMMARY $d/xsim.log)
  $PY -I $F/model/fft4_model.py check --stim $stim --out $d/out.txt > $d/check.txt 2>&1
  CMP=$(grep compared $d/check.txt)
  CASE_ERR=""
  [ -n "$SUM" ] || { CASE_ERR=" no TB_SUMMARY"; return; }
  echo "$SUM" | grep -q " DONE$" || CASE_ERR="$CASE_ERR watchdog"
  grep -q "RESULT PASS" $d/check.txt || CASE_ERR="$CASE_ERR model-mismatch"
  for f in axi_err cfg_err misc_err; do [ "$(field $f)" = 0 ] || CASE_ERR="$CASE_ERR $f=$(field $f)"; done
  [ "$(field ev_frame_started)" = "$(field starts)" ] || CASE_ERR="$CASE_ERR frame_started $(field ev_frame_started)/$(field starts)"
  if [ "$rs" = -1 ]; then
    [ "$(field out_words)" = "$NW" ] || CASE_ERR="$CASE_ERR out_words=$(field out_words)"
    if [ "$rm" = 0 ]; then   # output always ready: input never refused, latency constant
      [ "$(field in_stall)" = 0 ] || CASE_ERR="$CASE_ERR in_stall=$(field in_stall)"
      [ "$(field latency_min)" = "$(field latency_max)" ] || CASE_ERR="$CASE_ERR latency=$(field latency_min)..$(field latency_max)"
    fi
  else
    [ "$(field resets)" = 1 ] || CASE_ERR="$CASE_ERR resets=$(field resets)"
  fi
}
evts() { [ "$(field ev_unexpected)" = "$1" ] && [ "$(field ev_missing)" = "$2" ] || CASE_ERR="$CASE_ERR events u=$(field ev_unexpected)/$1 m=$(field ev_missing)/$2"; }
S1=$F/data/stim.hex; S2=$F/data/stim_s2.hex

# ---- 5. rate x stall cases   (VMODE 0 full rate, 1 random, 2 every 2nd clock, 3 bursts 364/200, 4 random gaps;
#                               RMODE 0 always ready, 1 random 70 %, 2 low 37 of 100 clocks)
for c in "full_ready $S1 0 0" "full_randstall $S1 0 1" "full_stall37 $S1 0 2" "rand_ready $S1 1 0" \
         "rand_randstall $S1 1 1" "half_ready $S1 2 0" "half_stall37 $S1 2 2" "burst_ready $S1 3 0" \
         "burst_randstall $S1 3 1" "sparse_stall37 $S1 4 2" "seed2_full_randstall $S2 0 1" "seed2_burst_stall37 $S2 3 2"; do
  set -- $c
  run_case real $1 $2 $3 $4 -1 -1 -1; evts 0 0
  [ -z "$CASE_ERR" ] && ok "case $1: $CMP; in_stall $(field in_stall), latency $(field latency_min)..$(field latency_max) clk" \
                     || bad "case $1:$CASE_ERR"
done

# ---- 6. input tlast errors (framing is by count: data must stay bit-exact, each error raises its own event)
for c in "tl_missing 0 0 1003 -1 0 1" "tl_extra 0 0 1001 -1 1 0" "tl_extra_word0 0 0 0 -1 1 0" \
         "tl_missing_then_extra 0 0 1003 1004 1 1" "tl_missing_stalled 0 2 1003 -1 0 1"; do
  set -- $c
  run_case real $1 $S1 $2 $3 $4 $5 -1; evts $6 $7
  w="word $4"; [ "$5" != -1 ] && w="words $4 and $5"
  [ -z "$CASE_ERR" ] && ok "case $1 (tlast inverted at $w, RMODE $3): events unexpected $6 missing $7, data bit-exact" \
                     || bad "case $1:$CASE_ERR"
done

# ---- 7. reset in mid-stream (s_valid held high across it; output before = prefix, after = exact from frame f)
for c in "reset_full 0 0 5001" "reset_stalled 0 2 7777" "reset_burst 3 1 12345" "reset_half 2 2 2222"; do
  set -- $c
  run_case real $1 $S1 $2 $3 -1 -1 $4; evts 0 0
  [ -z "$CASE_ERR" ] && ok "case $1 (aresetn low 3 clk at clock $4, VMODE $2 RMODE $3): $(grep RESET $R/$1/out.txt), $CMP" \
                     || bad "case $1:$CASE_ERR"
done

# ---- 8. negative controls: each mutant must FAIL the case that exposes it
for c in "halfdown full_stall37 0 2 -1" "halfup full_stall37 0 2 -1" "forward full_stall37 0 2 -1" \
         "expmin full_stall37 0 2 -1" "slots full_stall37 0 2 -1" "stallfull full_ready 0 0 -1" \
         "unstable full_stall37 0 2 -1" "noreset reset_stalled 0 2 7777"; do
  set -- $c
  [ -d $B/xsim.dir/snap_$1 ] || { bad "negative control $1: not built"; continue; }
  run_case $1 neg_$1 $S1 $3 $4 -1 -1 $5
  what=$(printf '%s\n' "${MUTS[@]}" | grep "^$1|" | cut -d'|' -f2)
  [ -n "$CASE_ERR" ] && ok "negative control $1 ($what) caught by:$CASE_ERR" \
                     || bad "negative control $1 ($what) NOT caught"
done

# ---- 9. out-of-context synthesis + implementation in the Vivado project, every port timed
if [ "${1:-}" != noooc ]; then
  [ -f $F/project/v6_fft4.xpr ] || ( cd $B && vivado -mode batch -nojournal -log create_project.log -source $F/scripts/create_project.tcl > /dev/null 2>&1 )
  ( cd $B && vivado -mode batch -nojournal -log $R/ooc_vivado.log -source $F/scripts/run_ooc.tcl -tclargs $R/ooc > /dev/null 2>&1 )
  L=$(grep "^OOC_DONE wns=[-0-9]" $R/ooc_vivado.log | tail -1)
  wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock" $R/ooc/check_timing.rpt | head -2)
  util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $R/ooc/utilization.rpt | awk -F'|' '!seen[$2]++ {gsub(/ /,"",$2); gsub(/ /,"",$3); printf "%s %s, ", $2, $3}')
  if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ]; then
    ok "OOC synthesis + implementation at 214.286 MHz, all ports timed: WNS $wns ns, WHS $whs ns; $util"
  else bad "OOC: wns=$wns whs=$whs ${unc:-} (results/$STAMP/ooc)"; fi
fi

note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
echo "results: $R"
