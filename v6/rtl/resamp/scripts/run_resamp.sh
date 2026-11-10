#!/bin/bash
# v6 block 5 -- gate: v6_resampler against its bit-exact model (model/resamp_model.py), two lanes per run.
#   1  compile + 23 negative controls (mutants)
#   2  bit-exact at r = 2/3+, 0.70, 0.765, 0.8, 0.9, 0.95, 0.99, 1.0 and a random step, 3 rhythm / back-pressure pairs
#      each; lanes identical; tap count + checksum read back; effective plusargs read back; runs differ in clocks
#   3  directed: r = 1 identity (out[m] == in[m - 16]); round-half-up ties; random full-range taps (small input: big
#      sums unsaturated; full-range input: the top bits, saturated) -- width / sign / tap-order errors are visible
#   3b power-up INIT (no load: identity, step 0); extreme taps + input (every adder at its width limit); tap writes on
#      every clock across the first sample (accepted exactly until it, per lane); write to row 300 (rejected); r 0.55
#   4  clear: drained clear (restart == fresh model); HOT clear with both handshakes busy (old stream = model prefix,
#      new stream == model from the first sample after the clear); step changed without a clear (no effect);
#      saturation (never a wrap; sat_cnt == model); tap write while running (ignored, tw_err set, output == model);
#      clear resets tw_err / tw_cnt / sat_cnt; sat_cnt stops at 65535
#   5  throughput: 1 sample / 2 clocks never refused at r = 1 and 2/3; bursts at 1 / clock stall but stay exact;
#      100 MS/s timed bursts (364 at 1 / clock every 779 clocks) with the output ready every other clock: the source
#      queue stays bounded (< 364)
#   6  quality on the RTL output at 50 % FS: passband tones error <= 0.55 LSB rms per component and SNR >= 85 dB after
#      ONE fitted complex gain per tone; that gain within +-0.03 dB (ripple); stopband tones at r 0.70 <= -76 dBc.
#      (0.55: an ideal floating-point implementation of the same 32-tap filter measures 0.51 at r 0.99, 3/8 fout --
#      filter design 0.27 + input quantisation + output rounding 0.29; the RTL adds nothing, DESIGN.md 2)
#   7  mutants must FAIL
#   8  OOC synthesis + implementation at 214.286 MHz, every port timed
#   bash scripts/run_resamp.sh [noooc]
set -u
F=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$F/../../.." && pwd)
PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/$STAMP; B=$F/build; D=$F/data; mkdir -p $RES $B $D
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
C="$PY -I $F/model/chk_resamp.py"
note "v6 block 5 gate $STAMP"
for f in $F/src/v6_resampler.v $F/tb/tb_resamp.v $F/model/resamp_model.py $F/model/chk_resamp.py; do
  note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done

# ---------------------------------------------------------------- 1. compile + mutants
SRC=$F/src/v6_resampler.v; Q="'"
mut() { sed "$2" $SRC > $B/mut_$1.v; cmp -s $SRC $B/mut_$1.v && bad "mutant $1: sed did not apply"; }
mut pbits   's/        p_s <= {1.b0, acc\[31:24\]};/        p_s <= {1'"$Q"'b0, acc[30:23]};/'
mut nointp  's/wv <= wsr\[11\];/wv <= 16'"$Q"'d0;/'
mut nocarry 's/            need <= (2.d1 + {1.b0, acc_n\[32\]}) - {1.b0, take};/            need <= 2'"$Q"'d1 - {1'"$Q"'b0, take};/'
mut nohold  's/        xm\[i\]   <= sd\[2\] ? s_win\[i\] : hi_h\[i\];/        xm[i]   <= sd[2] ? s_win[i] : s_win[i + H];/'
mut wrap    's/    oI <= sat16(yI >>> 38); oQ <= sat16(yQ >>> 38);/    oI <= yI[53:38]; oQ <= yQ[53:38];/'
mut clrdl   's/        for (i = 0; i < T; i = i + 1) dl\[i\] <= 32.d0;/        for (i = 0; i < T; i = i + 1) dl[i] <= rst_q ? 32'"$Q"'d0 : dl[i];/'
mut steplive 's/wire \[32:0\] acc_n = {1.b0, acc} + {1.b0, step_l};/wire [32:0] acc_n = {1'"$Q"'b0, acc} + {1'"$Q"'b0, step};/'
mut rhd     's/66.sd137438953472/66'"$Q"'sd137438953471/g'
mut rowb    's/wire  \[9:0\] b_ad = {p_s + 9.d1, rd_h};/wire  [9:0] b_ad = {p_s, rd_h};/'
mut rowwrap 's/wire  \[9:0\] b_ad = {p_s + 9.d1, rd_h};/wire  [9:0] b_ad = {1'"$Q"'b0, p_s[7:0] + 8'"$Q"'d1, rd_h};/'
mut twany   's/wire        tw_ok  = tw_we_q \& (loadable | rc) \& tw_row_ok;/wire        tw_ok  = tw_we_q \& tw_row_ok;/'
mut clrin   's/        iwp <= {2.d0, s_take}; irp <= 3.d0;/        iwp <= 3'"$Q"'d0; irp <= 3'"$Q"'d0;/'
mut mvalid  's/assign m_valid = ov \& ~rc; /assign m_valid = ov; /'
mut w_t4    's/        t4\[q\] <= t3\[q\]\[0\] + t3\[q\]\[1\];/        t4[q] <= (t3[q][0] + t3[q][1]) <<< 1 >>> 1;/'
mut w_tot   's/^reg signed \[45:0\] h0 \[0:3\], tot \[0:3\];/reg signed [45:0] h0 [0:3]; reg signed [44:0] tot [0:3];/'
mut w_d     's/^reg signed \[46:0\] dI, dQ, dI2, dQ2;/reg signed [44:0] dI, dQ, dI2, dQ2;/'
mut w_p     's/pI <= dI2 \* \$signed({1.b0, wv2}); pQ <= dQ2 \* \$signed({1.b0, wv2});/pI <= (dI2 * $signed({1'"$Q"'b0, wv2})) <<< 3 >>> 3; pQ <= (dQ2 * $signed({1'"$Q"'b0, wv2})) <<< 3 >>> 3;/'
mut lateld  's/        if (take) loadable <= 1.b0;/        if (sd[3]) loadable <= 1'"$Q"'b0;/'
mut credit34 's/(credit < 7.d32)/(credit < 7'"$Q"'d34)/'
mut noready 's/    s_ready_r <= ~rst \& (icnt_n != 3.d4);/    s_ready_r <= ~rst;/'
mut nospace 's/ \& ~sd\[1\] \& / \& /'
mut nclrerr 's/        tw_err <= tw_we_q \& ~tw_row_ok;/        tw_err <= tw_err | (tw_we_q \& ~tw_row_ok);/'
mut nclrsat 's/        fwp <= 6.d0; frp <= 6.d0; ov <= 1.b0; sat <= 1.b0; sat_cnt <= 16.d0;/        fwp <= 6'"$Q"'d0; frp <= 6'"$Q"'d0; ov <= 1'"$Q"'b0;/'
MUTS="pbits nointp nocarry nohold wrap clrdl steplive rhd rowb rowwrap twany clrin mvalid w_t4 w_tot w_d w_p lateld credit34 noready nospace nclrerr nclrsat"
comp() {  # snap rtl
  ( cd $B && rm -rf xsim.dir/$1 xsim.dir/w_$1 && xvlog --relax -work w_$1 $2 $F/tb/tb_resamp.v > xvlog_$1.log 2>&1 &&
    xelab --relax --debug off -L w_$1 -s $1 w_$1.tb_resamp > xelab_$1.log 2>&1 ) }
cerr=""; comp rs $SRC || cerr="$cerr rs"
for m in $MUTS; do comp m_$m $B/mut_$m.v || cerr="$cerr m_$m"; done
nw=$(grep -h "^WARNING" $B/xvlog_rs.log $B/xelab_rs.log | grep -c "v6_resampler\|tb_resamp")
[ -z "$cerr" ] && [ "$nw" = 0 ] && ok "compile: resampler + testbench + 23 mutants build, no warning in a v6 file" || bad "compile:$cerr; warnings $nw"

simrun() {  # dir snap plusargs...
  local d=$1 s=$2; shift 2; rm -rf $RES/$d; mkdir -p $RES/$d/xsim.dir; cp -r $B/xsim.dir/$s $RES/$d/xsim.dir/
  ( cd $RES/$d && xsim $s -R -testplusarg OUTA=outa.txt -testplusarg OUTB=outb.txt "$@" > sim.log 2>&1 ); }
cfg() { grep -h "RESAMP CONFIG" $RES/$1/sim.log | sed -n "s/.* $2 \([^ ]*\).*/\1/p"; }
sm()  { grep -h "RESAMP SUMMARY" $RES/$1/sim.log | sed -n "s/.* $2 \([^ ]*\).*/\1/p"; }
pa()  { local a=""; for kv in ${1//,/ }; do a="$a -testplusarg $kv"; done; echo $a; }
cfgok() { local n=$1; shift; for kv in "$@"; do [ "$(cfg $n ${kv%%=*})" = "${kv#*=}" ] || return 1; done; return 0; }
fin()  { [ "$(sm $1 timeout)" = 0 ] && [ "$(sm $1 unstable)" = 0 ]; }
both() { [ "$(sm $1 ${2}_a)" = "$3" ] && [ "$(sm $1 ${2}_b)" = "$3" ]; }
loadok() { [ "$(sm $1 twcnt_a)" = 8224 ] && [ "$(sm $1 twcnt_b)" = 8224 ] && [ "$(sm $1 twsum_a)" = "$2" ] && [ "$(sm $1 twsum_b)" = "$2" ] \
           && [ "$(sm $1 twerr_a)" = 0 ] && [ "$(sm $1 twerr_b)" = 0 ]; }
tsum() { awk '{print $4}' $1; }     # "step S twsum X" -> X
stp()  { awk '{print $2}' $1; }

# ---------------------------------------------------------------- 2. bit-exact matrix
NS=8000
RS="0.666667 0.70 0.765 0.80 0.90 0.95 0.99 1.0"
for r in $RS; do
  $C taps --r $r --out $D/taps_$r.hex > $D/step_$r.txt
  $C stim --kind mix --r $r --n $NS --out $D/mix_$r.hex --seed 7 > /dev/null
done
$C taps --r 0.81370117 --out $D/taps_rnd.hex > $D/step_rnd.txt; $C stim --kind mix --r 0.8137 --n $NS --out $D/mix_rnd.hex --seed 11 > /dev/null
PAIRS="p1:CADA=2,CADB=3 p2:CADA=1,BLA=364,GLA=200,CADB=2,RRB=60,RSEED=3 p3:CADA=4,BPA=1,CADB=2,BPB=2,RSEED=5"
jobs=0
for r in $RS rnd; do for pp in $PAIRS; do
  n=${pp%%:*}; a=${pp#*:}
  simrun bx_${r}_$n rs -testplusarg STIM=$D/mix_$r.hex -testplusarg TAPS=$D/taps_$r.hex -testplusarg STEP=$(stp $D/step_$r.txt) -testplusarg NS=$NS $(pa $a) &
  jobs=$((jobs+1)); [ $((jobs % 6)) = 0 ] && wait
done; done; wait
cycs=""
for r in $RS rnd; do
  bx=1; detail=""; S=$(stp $D/step_$r.txt); TS=$(tsum $D/step_$r.txt)
  for pp in $PAIRS; do n=${pp%%:*}; a=${pp#*:}; d=bx_${r}_$n
    $C check --stim $D/mix_$r.hex --taps $D/taps_$r.hex --step $S --outa $RES/$d/outa.txt --outb $RES/$d/outb.txt > $RES/$d/check.txt 2>&1 || { bx=0; detail="$detail $n:$(grep FAIL $RES/$d/check.txt | head -1)"; }
    cfgok $d STEP=$S NS=$NS ${a//,/ } || { bx=0; detail="$detail $n:plusargs($(grep CONFIG $RES/$d/sim.log))"; }
    fin $d || { bx=0; detail="$detail $n:timeout/unstable"; }
    loadok $d $TS || { bx=0; detail="$detail $n:tap readback"; }
    cycs="$cycs $(cfg $d cycles)"
  done
  [ $bx = 1 ] && ok "bit-exact r $r (step $S): lanes A and B == model and identical in all 3 rhythm / back-pressure pairs ($(grep -o '[0-9][0-9]* outputs' $RES/bx_${r}_p1/check.txt | head -1)); tw_cnt 8224 and tw_sum == host checksum $TS, tw_err 0" \
    || bad "bit-exact r $r:$detail"
done
ncy=$(echo $cycs | tr ' ' '\n' | sort -u | wc -l); nru=$(echo $cycs | wc -w)
[ "$ncy" -ge 9 ] && ok "rhythm pairs really ran differently: $ncy different clock counts in $nru runs" || bad "clock counts: $ncy distinct of $nru"

# ---------------------------------------------------------------- 3. directed: identity, ties, random taps
$C taps --kind tie --out $D/taps_tie.hex > $D/step_tie.txt; $C stim --kind odd --n 4000 --out $D/odd.hex > /dev/null
$C taps --kind rnd --seed 3 --out $D/taps_rand.hex > $D/step_rand.txt
$C stim --kind small --n 4000 --out $D/small.hex > /dev/null; $C stim --kind big --n 4000 --out $D/big.hex > /dev/null
SR=1234567891
simrun id rs -testplusarg STIM=$D/mix_1.0.hex -testplusarg TAPS=$D/taps_1.0.hex -testplusarg STEP=0 -testplusarg NS=$NS -testplusarg CADB=1 &
simrun tie rs -testplusarg STIM=$D/odd.hex -testplusarg TAPS=$D/taps_tie.hex -testplusarg STEP=0 -testplusarg NS=4000 &
simrun rsm rs -testplusarg STIM=$D/small.hex -testplusarg TAPS=$D/taps_rand.hex -testplusarg STEP=$SR -testplusarg NS=4000 -testplusarg CADB=1 &
simrun rbg rs -testplusarg STIM=$D/big.hex -testplusarg TAPS=$D/taps_rand.hex -testplusarg STEP=$SR -testplusarg NS=4000 -testplusarg CADA=3 &
wait
$C check --stim $D/mix_1.0.hex --taps $D/taps_1.0.hex --step 0 --outa $RES/id/outa.txt --outb $RES/id/outb.txt > $RES/id/check.txt 2>&1; rc=$?
idn=$(python3 -c "
a=[l.strip() for l in open('$RES/id/outa.txt')]; s=[l.strip() for l in open('$D/mix_1.0.hex')]
print('yes' if a[16:] == s[:len(a)-16] and all(x == '00000000' for x in a[:16]) and len(a) == $NS else 'no')")
[ $rc = 0 ] && [ $idn = yes ] && ok "r = 1 identity taps: out[m] == in[m - 16] sample for sample ($NS samples; the same 16-sample delay as every filter), both lanes" || bad "identity: rc $rc identical $idn"
$C check --stim $D/odd.hex --taps $D/taps_tie.hex --step 0 --outa $RES/tie/outa.txt --outb $RES/tie/outb.txt > $RES/tie/check.txt 2>&1 \
  && ok "rounding ties: 0.5 taps, odd inputs (every output a tie), == model (round half up), both lanes" || bad "ties: $(grep FAIL $RES/tie/check.txt | head -1)"
$C check --stim $D/small.hex --taps $D/taps_rand.hex --step $SR --outa $RES/rsm/outa.txt --outb $RES/rsm/outb.txt > $RES/rsm/check.txt 2>&1 \
  && ok "random full-range taps (no symmetry), +-300 input, random step: == model, unsaturated ($(grep -o '[0-9][0-9]* outputs' $RES/rsm/check.txt | head -1))" || bad "random taps small: $(grep FAIL $RES/rsm/check.txt | head -1)"
$C check --stim $D/big.hex --taps $D/taps_rand.hex --step $SR --outa $RES/rbg/outa.txt --outb $RES/rbg/outb.txt --expect-sat > $RES/rbg/check.txt 2>&1; rc=$?
msat=$(grep "^MODEL satcnt" $RES/rbg/check.txt | awk '{print $3}')
[ $rc = 0 ] && [ "$(sm rbg satcnt_a)" = "$msat" ] && [ "$(sm rbg satcnt_b)" = "$msat" ] \
  && ok "random full-range taps, full-range input (sums near the top bits): == model, sat_cnt $msat == model on both lanes" || bad "random taps big: rc $rc satcnt $(sm rbg satcnt_a) vs $msat"

# ---------------------------------------------------------------- 3b. power-up INIT, extreme widths, write boundary, bad address
$C taps --kind ext --out $D/taps_ext.hex > $D/step_ext.txt; $C stim --kind ext --n 4000 --out $D/ext.hex > /dev/null
simrun nl rs -testplusarg STIM=$D/mix_1.0.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$(stp $D/step_0.70.txt) -testplusarg NS=$NS -testplusarg NOLOAD=1 -testplusarg CADB=1 &
simrun ext rs -testplusarg STIM=$D/ext.hex -testplusarg TAPS=$D/taps_ext.hex -testplusarg STEP=$SR -testplusarg NS=4000 -testplusarg CADB=3 &
simrun twb rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$(stp $D/step_0.70.txt) -testplusarg NS=$NS -testplusarg TWB=1 -testplusarg TWLOG=twlog.txt &
simrun bad rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$(stp $D/step_0.70.txt) -testplusarg NS=$NS -testplusarg TWBAD=1 &
S55=$(python3 -c "print(round(2**32 * (1/0.55 - 1)))")   # 3514064151; the tap designer only covers (2/3, 1], exactness needs no matching taps
simrun r55 rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.666667.hex -testplusarg STEP=$S55 -testplusarg NS=$NS -testplusarg CADA=2 -testplusarg CADB=1 &
wait
nlo=$(python3 -c "
a=[l.strip() for l in open('$RES/nl/outa.txt')]; b=[l.strip() for l in open('$RES/nl/outb.txt')]; s=[l.strip() for l in open('$D/mix_1.0.hex')]
print('yes' if a == b and a[16:] == s[:len(a)-16] and len(a) == $NS else 'no')")
[ $nlo = yes ] && fin nl && both nl twcnt 0 && ok "power-up path: no clear, no load after rst -> the bitstream INIT (identity, step 0) passes the input through, out[m] == in[m - 16], both lanes" || bad "power-up INIT: $nlo"
$C check --stim $D/ext.hex --taps $D/taps_ext.hex --step $SR --outa $RES/ext/outa.txt --outb $RES/ext/outb.txt --expect-sat > $RES/ext/check.txt 2>&1; rc=$?
msat=$(grep "^MODEL satcnt" $RES/ext/check.txt | awk '{print $3}')
[ $rc = 0 ] && fin ext && both ext satcnt "$msat" && ok "extreme widths: rows alternating -2^24 / 2^24-1, input -32768 then +32767 (|A| = 2^44, |B - A| ~ 2^45, every w): == model, sat_cnt $msat == model, both lanes" || bad "extreme widths: rc $rc satcnt $(sm ext satcnt_a)/$(sm ext satcnt_b) vs $msat"
ka=$(( $(sm twb twcnt_a) - 8224 )); kb=$(( $(sm twb twcnt_b) - 8224 ))
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $(stp $D/step_0.70.txt) --outa $RES/twb/outa.txt --outb $RES/twb/outb.txt --twlog $RES/twb/twlog.txt --twcnt-a $ka --twcnt-b $kb > $RES/twb/check.txt 2>&1; rc=$?
[ $rc = 0 ] && fin twb && both twb twerr 1 && ok "tap-write boundary: a write on every clock across the first input sample: lane A accepted $ka, lane B $kb (its own boundary), the rest rejected (tw_err); each output == the model with exactly the accepted writes" \
  || bad "write boundary: rc $rc $(grep FAIL $RES/twb/check.txt | head -1)"
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $(stp $D/step_0.70.txt) --outa $RES/bad/outa.txt --outb $RES/bad/outb.txt > $RES/bad/check.txt 2>&1; rc=$?
[ $rc = 0 ] && fin bad && both bad twerr 1 && both bad twcnt 8224 && both bad twsum "$(tsum $D/step_0.70.txt)" && ok "write to row 300 (out of range) during the load: rejected (tw_err, not counted, checksum unchanged), output == model, both lanes" || bad "bad address: rc $rc"
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.666667.hex --step $S55 --outa $RES/r55/outa.txt --outb $RES/r55/outb.txt > $RES/r55/check.txt 2>&1; rc=$?
[ $rc = 0 ] && fin r55 && [ "$S55" -ge 2147483648 ] && cfgok r55 STEP=$S55 && ok "step $S55 >= 2^31 (r = 0.55, outside the plan's range but inside the RTL's): == model, both lanes" || bad "r 0.55: rc $rc $(grep FAIL $RES/r55/check.txt | head -1)"

# ---------------------------------------------------------------- 4. clears, step latch, saturation, tap write
S7=$(stp $D/step_0.70.txt)
$C taps --r 0.70 --scale 1.9 --out $D/taps_x.hex > $D/step_x.txt; $C stim --kind fs --n 4000 --out $D/fs.hex > /dev/null
simrun clr rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=$NS -testplusarg CLRAT=3001 -testplusarg CADB=1 -testplusarg BPB=2 &
simrun hot rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=$NS -testplusarg CLRHOT=1 -testplusarg CLRAT=3001 -testplusarg CADA=1 -testplusarg BPA=1 -testplusarg CADB=2 -testplusarg BPB=3 &
simrun st2 rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=$NS -testplusarg STEP2=$(stp $D/step_0.90.txt) &
simrun sat rs -testplusarg STIM=$D/fs.hex -testplusarg TAPS=$D/taps_x.hex -testplusarg STEP=$S7 -testplusarg NS=4000 &
simrun tw rs -testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=$NS -testplusarg TWRUN=1 &
simrun sclr rs -testplusarg STIM=$D/fs.hex -testplusarg TAPS=$D/taps_x.hex -testplusarg STEP=$S7 -testplusarg NS=4000 -testplusarg TWRUN=1 -testplusarg CLRAT=2000 &
$C stim --kind ext --n 70000 --out $D/ext70.hex > /dev/null
simrun smax rs -testplusarg STIM=$D/ext70.hex -testplusarg TAPS=$D/taps_ext.hex -testplusarg STEP=0 -testplusarg NS=70000 &
wait
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $S7 --outa $RES/clr/outa.txt --outb $RES/clr/outb.txt --clrat 3001 > $RES/clr/check.txt 2>&1 \
  && ok "drained clear after 3,001 samples: the stream after it == a fresh model run from sample 3,001 (delay line, phase, FIFOs cleared; taps kept)" || bad "clear: $(grep FAIL $RES/clr/check.txt | head -2)"
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $S7 --outa $RES/hot/outa.txt --outb $RES/hot/outb.txt --hot > $RES/hot/check.txt 2>&1 && fin hot \
  && ok "hot clear (both lanes streaming; lane A had >= 3 words queued and ready forced high on the clear clocks -- the mvalid mutant shows a stale word would leak): $(grep 'PASS hot_A' $RES/hot/check.txt | sed 's/PASS hot_A //' | cut -c1-200); lane B the same" \
  || bad "hot clear: $(grep FAIL $RES/hot/check.txt | head -2) | withdrawn $(sm hot withdrawn_at_clear) $(grep SUMMARY $RES/hot/sim.log | grep -o 'unstable.*')"
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $S7 --outa $RES/st2/outa.txt --outb $RES/st2/outb.txt > $RES/st2/check.txt 2>&1 && cfgok st2 STEP2=$(stp $D/step_0.90.txt) \
  && ok "step input changed (r 0.70 -> 0.90) mid-stream without a clear: no effect, output == model with the latched step" || bad "step latch: $(grep FAIL $RES/st2/check.txt | head -1)"
$C check --stim $D/fs.hex --taps $D/taps_x.hex --step $S7 --outa $RES/sat/outa.txt --outb $RES/sat/outb.txt --expect-sat > $RES/sat/check.txt 2>&1; rc=$?
msat=$(grep "^MODEL satcnt" $RES/sat/check.txt | awk '{print $3}')
[ $rc = 0 ] && [ "$(sm sat sat_a)" = 1 ] && [ "$(sm sat satcnt_a)" = "$msat" ] && [ "$(sm sat satcnt_b)" = "$msat" ] \
  && ok "full-scale input, taps x 1.9: == model, saturates ($msat outputs; sat_cnt == model, sat set on both lanes), never wraps" \
  || bad "saturation: rc $rc sat $(sm sat sat_a) satcnt $(sm sat satcnt_a) vs $msat"
$C check --stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $S7 --outa $RES/tw/outa.txt --outb $RES/tw/outb.txt > $RES/tw/check.txt 2>&1; rc=$?
[ $rc = 0 ] && [ "$(sm tw twerr_a)" = 1 ] && [ "$(sm tw twerr_b)" = 0 ] && [ "$(sm tw twcnt_a)" = 8224 ] \
  && ok "tap write while running (lane A, after 1,000 samples): ignored (output == model on both lanes), tw_err set on lane A only, tw_cnt still 8224" \
  || bad "tap write: rc $rc tw_err $(sm tw twerr_a)/$(sm tw twerr_b) tw_cnt $(sm tw twcnt_a)"

$C check --stim $D/fs.hex --taps $D/taps_x.hex --step $S7 --outa $RES/sclr/outa.txt --outb $RES/sclr/outb.txt --clrat 2000 --expect-sat > $RES/sclr/check.txt 2>&1; rc=$?
msc=$(grep "^MODEL satcnt" $RES/sclr/check.txt | awk '{print $3}')
[ $rc = 0 ] && fin sclr && both sclr twerr 0 && both sclr twcnt 0 && both sclr satcnt "$msc" && [ "${msc:-0}" -gt 0 ] \
  && ok "clear resets the sticky flags and counters: saturating input + an ignored write on lane A (tw_err) before a clear at 2,000; after it tw_err 0, tw_cnt 0, sat_cnt $msc == model of the new stream only, both lanes; output == model" \
  || bad "clear reset: rc $rc twerr $(sm sclr twerr_a)/$(sm sclr twerr_b) twcnt $(sm sclr twcnt_a) satcnt $(sm sclr satcnt_a)/$(sm sclr satcnt_b) vs $msc"
$C check --stim $D/ext70.hex --taps $D/taps_ext.hex --step 0 --outa $RES/smax/outa.txt --outb $RES/smax/outb.txt --expect-sat > $RES/smax/check.txt 2>&1; rc=$?
msm=$(grep "^MODEL satraw" $RES/smax/check.txt | awk '{print $3}')
[ $rc = 0 ] && fin smax && both smax satcnt 65535 && [ "${msm:-0}" -gt 65535 ] \
  && ok "sat_cnt stops at 65535 (the model counts $msm saturated outputs in 70,000), never wraps to 0; output == model, both lanes" || bad "sat_cnt limit: rc $rc $(sm smax satcnt_a)/$(sm smax satcnt_b) model $msm"

# ---------------------------------------------------------------- 5. throughput
simrun tp1 rs -testplusarg STIM=$D/mix_1.0.hex -testplusarg TAPS=$D/taps_1.0.hex -testplusarg STEP=0 -testplusarg NS=$NS -testplusarg CADA=2 -testplusarg CADB=2 &
simrun tp6 rs -testplusarg STIM=$D/mix_0.666667.hex -testplusarg TAPS=$D/taps_0.666667.hex -testplusarg STEP=$(stp $D/step_0.666667.txt) -testplusarg NS=$NS -testplusarg CADA=2 -testplusarg CADB=1 &
simrun src rs -testplusarg STIM=$D/mix_1.0.hex -testplusarg TAPS=$D/taps_1.0.hex -testplusarg STEP=0 -testplusarg NS=$NS -testplusarg SRC=1 -testplusarg BPA=4 &
wait
$C check --stim $D/mix_0.666667.hex --taps $D/taps_0.666667.hex --step $(stp $D/step_0.666667.txt) --outa $RES/tp6/outa.txt --outb $RES/tp6/outb.txt > $RES/tp6/check.txt 2>&1; rc=$?
$C check --stim $D/mix_1.0.hex --taps $D/taps_1.0.hex --step 0 --outa $RES/src/outa.txt --outb $RES/src/outb.txt > $RES/src/check.txt 2>&1; rcs=$?
[ "$(sm tp1 stall_a)" = 0 ] && [ "$(sm tp1 stall_b)" = 0 ] && [ "$(sm tp6 stall_a)" = 0 ] && [ "$(sm tp6 stall_b)" -gt 0 ] && [ $rc = 0 ] \
  && ok "throughput: 1 sample / 2 clocks (107 MS/s) never refused at r = 1 and r = 2/3; at 1 / clock (lane B) refused $(sm tp6 stall_b) times, still bit-exact" \
  || bad "throughput: stalls r1 $(sm tp1 stall_a)/$(sm tp1 stall_b) r2/3 $(sm tp6 stall_a) (1/clk $(sm tp6 stall_b)) rc $rc"
qm=$(sm src qmax)
[ $rcs = 0 ] && cfgok src SRC=1 BPA=4 && [ "${qm:-999}" -lt 364 ] \
  && ok "sustained 100 MS/s: bursts of 364 at 1 / clock every 779 clocks, output ready every other clock (the core's rate): source queue max $qm samples (bounded, < one burst), bit-exact" \
  || bad "sustained 100 MS/s: rc $rcs qmax $qm"

# ---------------------------------------------------------------- 6. quality on the RTL output (50 % FS)
qok=1; qd=""
for r in 0.666667 0.70 0.765 0.80 0.90 0.95 0.99; do
  $C stim --kind tones --r $r --n 18000 --amp 16384 --out $D/tones_$r.hex > /dev/null
  simrun q_$r rs -testplusarg STIM=$D/tones_$r.hex -testplusarg TAPS=$D/taps_$r.hex -testplusarg STEP=$(stp $D/step_$r.txt) -testplusarg NS=18000 &
done
$C stim --kind stop --r 0.70 --n 18000 --out $D/stop.hex > /dev/null
simrun q_stop rs -testplusarg STIM=$D/stop.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=18000 &
wait
for r in 0.666667 0.70 0.765 0.80 0.90 0.95 0.99; do
  $C quality --stim $D/tones_$r.hex --out $RES/q_$r/outa.txt --r $r --kind tones > $RES/q_$r/quality.txt
  [ "$(grep -c SNR $RES/q_$r/quality.txt)" = 3 ] && fin q_$r || { qok=0; qd="$qd r$r:$(grep -c SNR $RES/q_$r/quality.txt)-lines/finish"; }
  while read -r _ _ _ _ f _ _ snr _ _ g _ _ e _; do
    awk "BEGIN{exit !($snr >= 85 && $g <= 0.03 && $g >= -0.03 && $e <= 0.55)}" || { qok=0; qd="$qd r$r@$f:$snr/$g/$e"; }
  done < $RES/q_$r/quality.txt
done
$C quality --stim $D/stop.hex --out $RES/q_stop/outa.txt --r 0.70 --kind stop > $RES/q_stop/quality.txt
[ "$(grep -c stop $RES/q_stop/quality.txt)" = 3 ] && fin q_stop || { qok=0; qd="$qd stop:lines/finish"; }
while read -r _ _ _ _ f _ _ v _; do awk "BEGIN{exit !($v <= -76)}" || { qok=0; qd="$qd stop$f:$v"; }; done < $RES/q_stop/quality.txt
er=$(cat $RES/q_*/quality.txt | grep SNR | awk '{print $14}' | sort -n | sed -n '1p;$p' | tr '\n' ' ')
snrr=$(cat $RES/q_*/quality.txt | grep SNR | awk '{print $8}' | sort -n | sed -n '1p;$p' | tr '\n' ' ')
gr=$(cat $RES/q_*/quality.txt | grep SNR | awk '{print $11}' | sort -n | sed -n '1p;$p' | tr '\n' ' ')
stopr=$(awk '{print $8}' $RES/q_stop/quality.txt | sort -n | sed -n '1p;$p' | tr '\n' ' ')
[ $qok = 1 ] && ok "quality on the RTL output, 50 % FS tones at 0.05 / 0.2 / 0.375 fout, r 2/3 .. 0.99: error $er LSB rms per component (<= 0.55; output rounding alone 0.29), SNR $snrr dB (>= 85), fitted gain $gr dB (ripple, +-0.03); stopband tones at r 0.70: $stopr dBc (<= -76)" \
  || bad "quality:$qd"
note "INFO error floor of an IDEAL float implementation of the same taps (50 % FS tone; the RTL's quality figures sit on it):"
for rf in "0.99 0.375" "0.70 0.375" "0.70 0.05"; do note "INFO   $($C floor --r ${rf% *} --f ${rf#* })"; done

# ---------------------------------------------------------------- 7. mutants
S8=$(stp $D/step_rnd.txt)      # mutants run at r = 0.8137 (r = 0.8 has step 2^30: w is always 0 -- interpolation idle)
margs() { case $1 in
  wrap)    echo "-testplusarg STIM=$D/fs.hex -testplusarg TAPS=$D/taps_x.hex -testplusarg STEP=$S7 -testplusarg NS=4000";;
  rhd)     echo "-testplusarg STIM=$D/odd.hex -testplusarg TAPS=$D/taps_tie.hex -testplusarg STEP=0 -testplusarg NS=4000";;
  rowwrap) echo "-testplusarg STIM=$D/small.hex -testplusarg TAPS=$D/taps_rand.hex -testplusarg STEP=$SR -testplusarg NS=4000";;
  twany)   echo "-testplusarg STIM=$D/mix_rnd.hex -testplusarg TAPS=$D/taps_rnd.hex -testplusarg STEP=$S8 -testplusarg NS=$NS -testplusarg TWRUN=1";;
  clrin|mvalid) echo "-testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=$NS -testplusarg CLRHOT=1 -testplusarg CLRAT=3001 -testplusarg CADA=1 -testplusarg BPA=1 -testplusarg CADB=2 -testplusarg BPB=3";;
  clrdl)   echo "-testplusarg STIM=$D/mix_rnd.hex -testplusarg TAPS=$D/taps_rnd.hex -testplusarg STEP=$S8 -testplusarg NS=$NS -testplusarg CLRAT=3001";;
  steplive) echo "-testplusarg STIM=$D/mix_rnd.hex -testplusarg TAPS=$D/taps_rnd.hex -testplusarg STEP=$S8 -testplusarg NS=$NS -testplusarg STEP2=$(stp $D/step_0.90.txt)";;
  w_*)     echo "-testplusarg STIM=$D/ext.hex -testplusarg TAPS=$D/taps_ext.hex -testplusarg STEP=$SR -testplusarg NS=4000 -testplusarg CADB=3";;
  lateld)  echo "-testplusarg STIM=$D/mix_0.70.hex -testplusarg TAPS=$D/taps_0.70.hex -testplusarg STEP=$S7 -testplusarg NS=$NS -testplusarg TWB=1 -testplusarg TWLOG=twlog.txt";;
  nclr*)   echo "-testplusarg STIM=$D/fs.hex -testplusarg TAPS=$D/taps_x.hex -testplusarg STEP=$S7 -testplusarg NS=4000 -testplusarg TWRUN=1 -testplusarg CLRAT=2000";;
  *)       echo "-testplusarg STIM=$D/mix_rnd.hex -testplusarg TAPS=$D/taps_rnd.hex -testplusarg STEP=$S8 -testplusarg NS=$NS -testplusarg CADA=1 -testplusarg BPA=2 -testplusarg CADB=2 -testplusarg BPB=1";;
  esac; }
cargs() { case $1 in
  wrap)    echo "--stim $D/fs.hex --taps $D/taps_x.hex --step $S7 --expect-sat";;
  rhd)     echo "--stim $D/odd.hex --taps $D/taps_tie.hex --step 0";;
  rowwrap) echo "--stim $D/small.hex --taps $D/taps_rand.hex --step $SR";;
  clrin|mvalid) echo "--stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $S7 --hot";;
  clrdl)   echo "--stim $D/mix_rnd.hex --taps $D/taps_rnd.hex --step $S8 --clrat 3001";;
  w_*)     echo "--stim $D/ext.hex --taps $D/taps_ext.hex --step $SR --expect-sat";;
  lateld)  echo "--stim $D/mix_0.70.hex --taps $D/taps_0.70.hex --step $S7";;
  nclr*)   echo "--stim $D/fs.hex --taps $D/taps_x.hex --step $S7 --clrat 2000 --expect-sat";;
  *)       echo "--stim $D/mix_rnd.hex --taps $D/taps_rnd.hex --step $S8";;
  esac; }
jobs=0
for m in $MUTS; do simrun mu_$m m_$m $(margs $m) & jobs=$((jobs+1)); [ $((jobs % 6)) = 0 ] && wait; done; wait
mcaught() {  # mutant -> 0 when one of the run's own checks fails (the same checks the real RTL passes above)
  local m=$1 d=$RES/mu_$1 x=""
  [ $m = lateld ] && x="--twlog $d/twlog.txt --twcnt-a $(( $(sm mu_$m twcnt_a) - 8224 )) --twcnt-b $(( $(sm mu_$m twcnt_b) - 8224 ))"
  if ! $C check $(cargs $m) $x --outa $d/outa.txt --outb $d/outb.txt > $d/check.txt 2>&1; then
    grep -q '^FAIL' $d/check.txt && return 0
    echo "CRASH checker exited without a FAIL line (X / unreadable output is not a catch)" >> $d/check.txt; return 2; fi
  case $m in
    nclr*) local ms=$(grep "^MODEL satcnt" $d/check.txt | awk '{print $3}')
           both mu_$m twerr 0 && both mu_$m satcnt "$ms" && return 1
           echo "FAIL after the clear: tw_err $(sm mu_$m twerr_a)/$(sm mu_$m twerr_b), sat_cnt $(sm mu_$m satcnt_a) (model of the new stream $ms)" >> $d/check.txt; return 0;;
    lateld) both mu_$m twerr 1 || { echo "FAIL tw_err $(sm mu_$m twerr_a)/$(sm mu_$m twerr_b)" >> $d/check.txt; return 0; }; return 1;;
  esac; return 1; }
for m in $MUTS; do
  if ! grep -q "RESAMP SUMMARY.*timeout 0$" $RES/mu_$m/sim.log; then bad "mutant $m: simulation did not finish"
  else mcaught $m; mc=$?; fi
  if ! grep -q "RESAMP SUMMARY.*timeout 0$" $RES/mu_$m/sim.log; then :
  elif [ $mc = 2 ]; then bad "mutant $m: checker crashed ($(tail -2 $RES/mu_$m/check.txt | head -1 | cut -c1-100)) -- not a catch"
  elif [ $mc = 1 ]; then bad "mutant $m PASSED (the checks cannot see it)"
  else ok "mutant $m caught: $(grep '^FAIL' $RES/mu_$m/check.txt | head -1 | cut -c1-140)"; fi
done

# ---------------------------------------------------------------- 8. OOC
if [ "${1:-}" != noooc ]; then
  ( cd $B && vivado -mode batch -nojournal -log $RES/ooc_vivado.log -source $F/scripts/run_ooc.tcl -tclargs $RES/ooc > /dev/null 2>&1 )
  L=$(grep "^OOC_DONE wns=[-0-9]" $RES/ooc_vivado.log | tail -1)
  wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock|There are [1-9][0-9]* pins that are not constrained for maximum delay" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)
  [ -s $RES/ooc/check_timing.rpt ] || unc="check_timing.rpt missing"
  util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $RES/ooc/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); gsub(/ /,"",$3)} !seen[$2]++ {printf "%s %s, ", $2, $3}')
  if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ]; then
    ok "OOC v6_resampler at 214.286 MHz, every port timed: WNS $wns ns, WHS $whs ns; $util"
  else bad "OOC: wns=$wns whs=$whs ${unc:-} (results/$STAMP/ooc)"; fi
fi

note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
echo "results: $RES"
