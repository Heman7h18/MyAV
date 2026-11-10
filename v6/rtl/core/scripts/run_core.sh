#!/bin/bash
# v6 block 3 -- core gate: v6_chan_top (M = 4) end to end, against per-stage bit-exact models, an independent scale
# check, an independent filter model, input-rhythm invariance, soft / hard reset, the stall and framing monitors, and
# the unmodified v5 1:16 core as quality control.
#   bash scripts/run_core.sh          -> everything (about 40 minutes)
#   bash scripts/run_core.sh noooc    -> without the Vivado out-of-context run
# Writes only under v6/rtl/core/{build,data,results}. Verdict: "ALL EXPECTATIONS MET" / "EXPECTATIONS NOT MET".
set -u
F=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$F/../../.." && pwd)
T=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer; R=$T/src/verilog
S2=$MYAV/v6/sim/s2_pfb4; PY=$HOME/miniforge3/envs/sdr_env/bin/python; GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/$STAMP; B=$F/build; D=$F/data; mkdir -p $RES $B $D
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
source $F/scripts/build_lib.sh
note "v6 core gate $STAMP"
for f in $F/src/v6_chan_top.v $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v $F/tb/tb_v6_core.v $F/model/chk_core.py; do
  note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done

# ---- 1. stimuli (8,000 samples each)
NS=8000
stim() { $PY -I $F/model/chk_core.py stim --n $NS "$@" > /dev/null; }
cp $S2/gen/stim.hex $D/s2.hex
stim --kind weak --m 4 --out $D/weak.hex
stim --kind loud --m 4 --out $D/loud4.hex;  stim --kind loud --m 16 --out $D/loud16.hex; stim --kind fstone --m 4 --out $D/fstone4.hex
for o in 0 0.25 0.5; do stim --kind tone --m 4 --off $o --amp 4000 --out $D/tone4_$o.hex; stim --kind tone --m 16 --off $o --amp 4000 --out $D/tone16_$o.hex; done
stim --kind tone --m 4 --off 0.25 --amp 16384 --out $D/tone4_fs50.hex; stim --kind tone --m 16 --off 0.25 --amp 16384 --out $D/tone16_fs50.hex

# ---- 2. builds: v6, v5 control, three mutants
$PY -I $MYAV/v6/rtl/fft4/scripts/mk_mutants.py $MYAV/v6/rtl/fft4/src/fft4.v $B > /dev/null 2>&1
sed 's/\.HEAD_ROOM(7.d2)/.HEAD_ROOM(7'"'"'d1)/' $F/src/v6_chan_top.v > $B/v6_chan_top_hr1.v
sed 's/^module pfb_2x_2048Mmax_16iw_16ow_32tps/module v6_pfb_2x/' $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v > $B/pfb_orig_as_v6.v
cmp -s $F/src/v6_chan_top.v $B/v6_chan_top_hr1.v && bad "mutant hr1: sed did not apply"
grep -q "^module v6_pfb_2x" $B/pfb_orig_as_v6.v || bad "mutant origpfb: rename did not apply"
build v6 core6 || bad "compile v6 core (build/xvlog_core6.log, xelab_core6.log)"
build v5 core5 || bad "compile v5 control core (build/xvlog_core5.log)"
build v6 mut_origpfb "$B/pfb_orig_as_v6.v $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v $S2/gen/rom_m4.v" || bad "compile mutant origpfb"
build v6 mut_fftfwd "" $B/fft4_forward.v || bad "compile mutant fftfwd"
build v6 mut_hr1 "" "" $B/v6_chan_top_hr1.v || bad "compile mutant hr1"
V6F="v6_chan_top\|v6_pfb_2x\|v6_mem_ctrl_pfb\|v6_tap_rom_m4\|fft4.v"
# XSIM 43-4099 ("module has no timescale") is excluded: every theseus file gets it too, and v6_pfb_2x must stay a
# two-line diff of the theseus file (block 2), so it cannot gain a timescale line
nw=$(grep -h "^WARNING" $B/xvlog_core6.log $B/xelab_core6.log | grep -v "XSIM 43-4099" | grep -c "$V6F")
nts=$(grep -h "^WARNING" $B/xvlog_core6.log $B/xelab_core6.log | grep "XSIM 43-4099" | grep -c "$V6F")
[ -d $B/xsim.dir/core6 ] && [ "$nw" = 0 ] && ok "compile: v6 core + v5 control core + 3 mutants build; no warning points into a v6 file (apart from $nts x XSIM 43-4099 'no timescale', which every theseus file also gets)" \
  || bad "compile: v6 warnings $nw: $(grep -h '^WARNING' $B/xvlog_core6.log $B/xelab_core6.log | grep -v 'XSIM 43-4099' | grep "$V6F" | head -2)"

# ---- 3. runs
run() {  # snap name stim cad bl gl rg rr [extra plusargs...]
  local s=$1 n=$2 st=$3 cad=$4 bl=$5 gl=$6 rg=$7 rr=$8; shift 8
  local d=$RES/$n; mkdir -p $d/xsim.dir && cp -r $B/xsim.dir/$s $d/xsim.dir/ && cd $d &&
  xsim $s -R -testplusarg STIM=$D/$st.hex -testplusarg OUT=$d/out.txt -testplusarg NS=$NS -testplusarg CAD=$cad \
    -testplusarg BL=$bl -testplusarg GL=$gl -testplusarg RG=$rg -testplusarg RR=$rr -testplusarg RSEED=$((31+rg)) "$@" > xsim.log 2>&1
  rm -rf xsim.dir
}
CAD=("cad1 1 0 0 0" "cad2 2 0 0 0" "cad3 3 0 0 0" "cad4 4 0 0 0" "burst200 1 364 200 0" "rand3 1 0 0 3" "rand7 1 0 0 7")
for c in "${CAD[@]}"; do set -- $c; run core6 v6_s2_$1 s2 $2 $3 $4 $5 0 & done; wait
run core6 v6_weak weak 1 0 0 0 0 & run core6 v6_weak_rand5 weak 1 0 0 5 0 & run core6 v6_loud loud4 1 0 0 0 0 &
run core6 v6_loud_rand loud4 1 0 0 7 0 & run core6 v6_fstone fstone4 1 0 0 0 0 &
run core6 v6_tone50 tone4_fs50 1 0 0 0 0 & run core6 v6_tone50_burst tone4_fs50 1 364 200 0 0 & wait
for o in 0 0.25 0.5; do run core6 v6_tone_$o tone4_$o 1 0 0 0 0 & run core5 v5_tone_$o tone16_$o 1 0 0 0 0 & done; wait
run core6 v6_soft_reset s2 1 0 0 0 0 -testplusarg SRAT=9000 -testplusarg SRBLK=1 &
run core6 v6_soft_reset_noblk s2 3 0 0 0 0 -testplusarg SRAT=9000 -testplusarg SRBLK=0 &
run core6 v6_flags s2 1 0 0 0 0 -testplusarg FLAGT=3000 -testplusarg SRAT=6000 -testplusarg HRCHK=1 &
run core6 v6_stall s2 1 0 0 0 6 -testplusarg HRCHK=1 & wait
run core5 v5_s2 s2 1 0 0 0 0 & run core5 v5_weak weak 1 0 0 0 0 & run core5 v5_loud loud16 1 0 0 0 0 & run core5 v5_tone50 tone16_fs50 1 0 0 0 0 & wait
run mut_origpfb neg_origpfb_cad3 s2 3 0 0 0 0 & run mut_origpfb neg_origpfb_cad1 s2 1 0 0 0 0 & run mut_fftfwd neg_fftfwd s2 1 0 0 0 0 & run mut_hr1 neg_hr1 s2 1 0 0 0 0 & wait

chk() {  # name M kind stimfile [--fft4]
  $PY -I $F/model/chk_core.py check --m $2 --taps $S2/gen/taps_m$2.npy --stim $D/$4.hex --out $RES/$1/out.txt --ns $NS --kind $3 ${5:-} > $RES/$1/check.txt 2>&1
}
summ() { grep "CORE SUMMARY" $RES/$1/xsim.log; }
field() { echo "$2" | tr ' ' '\n' | grep "^$1=" | cut -d= -f2; }
nstage() { grep -c "^PASS" $RES/$1/check.txt; }
flags0() {  # name -> "" or the failing flags
  local S=$(summ $1) e=""
  for k in up_stall frame_err shifter_almost_full_ever downselect_almost_full_ever pfb_almost_full_ever; do [ "$(field $k "$S")" = 0 ] || e="$e $k=$(field $k "$S")"; done
  echo "$e"
}
dat() { cut -d' ' -f1,2 $1; }     # data + tuser (count_cycle's tlast is rhythm-dependent, see v6_chan_top header)

# ---- 4. v6 at every input rhythm: 4 stage checks, flags 0, every stage identical to the back-to-back run
for c in "${CAD[@]}"; do set -- $c; n=v6_s2_$1; chk $n 4 s2 s2 --fft4
  e="$(flags0 $n)"; [ "$(nstage $n)" = 5 ] || e="$e stages: $(grep '^FAIL' $RES/$n/check.txt | cut -c1-80)"
  if [ $1 != cad1 ]; then
    for s in .circ .fft .shf; do cmp -s $RES/v6_s2_cad1/out.txt$s $RES/$n/out.txt$s || e="$e stage$s-differs"; done
    cmp -s <(dat $RES/v6_s2_cad1/out.txt) <(dat $RES/$n/out.txt) || e="$e output-data-differs"
  fi
  pk=$(field packets "$(summ $n)")
  [ -z "$e" ] && ok "v6 s2 $1: data / fft4 / exp_shifter / scale / output checks 5/5; circ, fft, shift and output data identical to back-to-back; up_stall, frame_err, almost_full 0; $pk packets (whole frames)" \
              || bad "v6 s2 $1:$e"
done

# ---- 5. quality: error at the 16-bit output vs the filter model, v6 and the v5 control (bar: <= 1 LSB rms per component)
chk v6_weak 4 weak weak --fft4; chk v6_weak_rand5 4 weak weak --fft4; chk v5_s2 16 s2 s2; chk v5_weak 16 weak weak
for n in v6_s2_cad1 v6_weak v5_s2 v5_weak; do
  need=5; [ ${n:0:2} = v5 ] && need=4
  el=$(grep "^ERRLSB" $RES/$n/check.txt | awk '{print $3}')
  [ "$(nstage $n)" = $need ] && awk "BEGIN{exit !($el <= 1.0)}" && ok "$n: stage checks $need/$need; output error vs model max $el LSB rms per component (bar 1.0); $(grep '^MODEL total' $RES/$n/check.txt | cut -c7-)" \
                                                             || bad "$n: stages $(nstage $n)/$need, error $el LSB"
done
cmp -s <(dat $RES/v6_weak/out.txt) <(dat $RES/v6_weak_rand5/out.txt) && ok "v6 weak signal: output identical at random rhythm and back-to-back" || bad "v6 weak output depends on rhythm"
el() { grep "^ERRLSB" $RES/$1/check.txt | awk '{print $3}'; }
for p in "v6_s2_cad1 v5_s2" "v6_weak v5_weak"; do set -- $p
  awk "BEGIN{exit !($(el $1) <= $(el $2) + 0.05)}" && ok "quality vs the v5 control: $1 output error $(el $1) LSB <= $2 $(el $2) LSB + 0.05" \
                                                  || bad "quality: $1 error $(el $1) LSB > $2 $(el $2) + 0.05"
done

# ---- 6. loud signals. KNOWN LIMIT (README finding 2): the PFB output (theseus dsp48_pfb_rnd: p = p_s[39:24]) wraps
#      without saturation when an arm output passes 16 bits; a steady tone is safe to full scale, noise peaks are not.
chk v6_loud 4 loud loud4 --fft4; chk v5_loud 16 loud loud16; chk v6_loud_rand 4 loud loud4 --fft4; chk v6_fstone 4 fstone fstone4 --fft4
for n in v6_loud v5_loud; do need=5; [ ${n:0:2} = v5 ] && need=4
  [ "$(nstage $n)" = $need ] && ok "$n: stage checks $need/$need; $(grep -o 'BLK_EXP histogram 0..7 = \[[0-9, ]*\]' $RES/$n/check.txt)" \
                             || bad "$n: $(grep '^FAIL' $RES/$n/check.txt | head -2 | tr '\n' ' ')"
  note "INFO  $n (0.97 FS tone + noise): filter model $(grep '^MODEL total' $RES/$n/check.txt | cut -c7-); $(grep '^BADFRAMES' $RES/$n/check.txt) -- PFB output wrap at noise peaks (finding 2)"
done
cmp -s <(dat $RES/v6_loud/out.txt) <(dat $RES/v6_loud_rand/out.txt) && ok "v6 loud input (BLK_EXP 2): output identical at random rhythm and back-to-back" || bad "v6 loud output depends on rhythm"
e6=$(el v6_fstone)
[ "$(nstage v6_fstone)" = 5 ] && awk "BEGIN{exit !($e6 <= 1.0)}" && grep -q "^BADFRAMES 0 " $RES/v6_fstone/check.txt \
  && ok "v6 0.97 FS steady tone (no noise): no wrap anywhere, output error $e6 LSB, 0 bad frames ($(grep -o 'BLK_EXP histogram 0..7 = \[[0-9, ]*\]' $RES/v6_fstone/check.txt))" \
  || bad "v6 0.97 FS steady tone: error $e6 LSB, $(grep '^BADFRAMES' $RES/v6_fstone/check.txt)"

# ---- 7. channel isolation: one tone (12 % FS) at 0, 1/4 and 1/2 channel off centre; per-channel power vs the model
for o in 0 0.25 0.5; do
  chk v6_tone_$o 4 tone tone4_$o --fft4; chk v5_tone_$o 16 tone tone16_$o
  for n in v6_tone_$o v5_tone_$o; do need=5; [ ${n:0:2} = v5 ] && need=4
    L=$(grep "^TONE" $RES/$n/check.txt)
    [ "$(nstage $n)" = $need ] && echo "$L" | grep -q "AGREE$" && ok "$n (tone $o channel off centre): stage checks $need/$need; ${L#TONE }" \
                                                             || bad "$n: stages $(nstage $n)/$need; $L"
  done
done
chk v6_tone50 4 tone tone4_fs50 --fft4; chk v6_tone50_burst 4 tone tone4_fs50 --fft4; chk v5_tone50 16 tone tone16_fs50
s6=$(grep "^RESULT" $RES/v6_tone50/check.txt | sed -n 's/.*SNR_TOTAL=\([-0-9.]*\).*/\1/p')
[ "$(nstage v6_tone50)" = 5 ] && awk "BEGIN{exit !($s6 >= 90)}" && cmp -s <(dat $RES/v6_tone50/out.txt) <(dat $RES/v6_tone50_burst/out.txt) \
  && ok "v6 50 % full-scale tone: no wrap (total SNR $s6 dB), identical with bursts" || bad "v6 50 % FS tone: SNR $s6"
L=$(grep "^TONE" $RES/v6_tone50/check.txt)
echo "$L" | grep -q "AGREE$" && ok "v6 isolation at 50 % FS (output LSB $(echo "$L" | grep -o 'LSB = [-0-9.]* dBc')): ${L#TONE }" || bad "v6 isolation at 50 % FS: $L"
w5=$(grep "^PASS scale\|^FAIL scale" $RES/v5_tone50/check.txt | grep -o "[0-9]* WRAP")
note "INFO  v5 control, same 50 % FS tone: $w5 output words wrapped (C19: BLK_EXP $(grep -o 'histogram 0..7 = \[[0-9, ]*\]' $RES/v5_tone50/check.txt) -> left shift +1 overflows); total SNR $(grep '^RESULT' $RES/v5_tone50/check.txt | sed -n 's/.*SNR_TOTAL=\([-0-9.]*\).*/\1/p') dB"

# ---- 8. soft reset in mid-stream, hard reset, stall monitor
chk v6_soft_reset 4 s2 s2 --fft4; S=$(summ v6_soft_reset)
[ "$(nstage v6_soft_reset)" = 5 ] && [ -z "$(flags0 v6_soft_reset)" ] && [ "$(field resets "$S")" = 1 ] && [ "$(field acked_in_reset "$S")" = 0 ] \
  && ok "soft reset in mid-stream (input paused during reset): data / stage checks 5/5 in both segments, output restarts at channel 0 with whole frames, up_stall/frame_err 0" \
  || bad "soft reset: stages $(nstage v6_soft_reset)/5 $(flags0 v6_soft_reset) $(grep '^FAIL' $RES/v6_soft_reset/check.txt | head -1)"
ar=$(field acked_in_reset "$(summ v6_soft_reset_noblk)")
note "INFO  soft reset with the input NOT paused: $ar samples acknowledged while in reset in this run (input_buffer's s_axis_tready = ~almost_full is not gated by reset, count_cycle_cw16_8.v:91-92, while take_data excludes sync_reset: a sample can be acknowledged and dropped on the first reset clock) -> integration obligation: the v6 sync gate must not send during reset (v5: in_block)"
S=$(summ v6_stall); H=$(grep "CORE HARDRESET" $RES/v6_stall/xsim.log)
[ "$(field up_stall "$S")" = 1 ] && echo "$H" | grep -q "up_stall_after=0 frame_err_after=0" \
  && ok "stall monitor: core output stalled (ready low 6 in 10) -> up_stall = 1; hard reset clears it (up_stall_after 0, frame_err_after 0)" \
  || bad "stall monitor: $S / $H"

S=$(summ v6_flags); H=$(grep "CORE HARDRESET" $RES/v6_flags/xsim.log)
[ "$(field up_stall "$S")" = 1 ] && [ "$(field frame_err "$S")" = 1 ] && [ "$(field resets "$S")" = 1 ] && echo "$H" | grep -q "up_stall_after=0 frame_err_after=0" \
  && ok "flags: forced misframe + fft4 stall -> frame_err 1 and up_stall 1; a later soft reset does NOT clear them; hard reset alone clears both" \
  || bad "flags: $S / $H"

# ---- 9. negative controls
o1=$RES/v6_s2_cad1/out.txt.circ; o2=$RES/neg_origpfb_cad3/out.txt.circ; o0=$RES/neg_origpfb_cad1/out.txt.circ
# back-to-back the original PFB equals v6 except at the very end of input (it mis-tags the last word, block 2): there it
# releases exactly one extra frame of 4 words. So: same common part, exactly 4 extra words, and different at 3 clk/sample.
n1=$(grep -c "" $o1 2>/dev/null); n0=$(grep -c "" $o0 2>/dev/null)
if [ -s $o1 ] && [ -s $o2 ] && [ -s $o0 ] && cmp -s <(head -n $n1 $o0) $o1 && [ "$n0" = $((n1+4)) ] && ! cmp -s $o1 $o2; then
  ok "negative control origpfb (theseus PFB inside the v6 core): back-to-back identical to v6 except one extra end-of-input frame ($n0 vs $n1 words; the build is valid), different at 3 clk/sample (the defect is caught)"
else bad "negative control origpfb: no valid comparison (files: $(ls $o2 2>&1 | head -1))"; fi
chk neg_fftfwd 4 s2 s2 --fft4; grep -q "^FAIL fft" $RES/neg_fftfwd/check.txt && ok "negative control fftfwd (forward DFT in fft4): $(grep '^FAIL fft' $RES/neg_fftfwd/check.txt | cut -c10-80)" || bad "negative control fftfwd NOT caught"
chk neg_hr1 4 s2 s2 --fft4; grep -q "^FAIL shift" $RES/neg_hr1/check.txt && grep -q "^FAIL scale" $RES/neg_hr1/check.txt \
  && ok "negative control hr1 (exp_shifter HEAD_ROOM 1): caught by the transcribed model AND the independent scale check ($(grep '^FAIL scale' $RES/neg_hr1/check.txt | grep -o '[0-9]* ERR'))" \
  || bad "negative control hr1 not caught by both checks"

# ---- 10. quality table (information)
chl() { grep "^MODEL ch" $RES/$1/check.txt | awk '{printf "%s %s/%s ", $2, $4, $7}'; }
note "INFO  per channel SNR dB / error LSB:  v6 s2: $(chl v6_s2_cad1)"
note "INFO                                    v5 s2: $(chl v5_s2)"
note "INFO                                  v6 weak: $(chl v6_weak)"
note "INFO                                  v5 weak: $(chl v5_weak)"

# ---- 11. out-of-context synthesis + implementation of v6_chan_top (fresh private project), every port timed
if [ "${1:-}" != noooc ]; then
  ( cd $B && vivado -mode batch -nojournal -log $RES/create_project.log -source $F/scripts/create_project.tcl -tclargs $RES/ooc_project > /dev/null 2>&1 )
  ( cd $B && vivado -mode batch -nojournal -log $RES/ooc_vivado.log -source $F/scripts/run_ooc.tcl -tclargs $RES/ooc_project/v6_core.xpr $RES/ooc > /dev/null 2>&1 )
  L=$(grep "^OOC_DONE wns=[-0-9]" $RES/ooc_vivado.log | tail -1)
  wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)
  util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $RES/ooc/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); gsub(/ /,"",$3)} !seen[$2]++ {printf "%s %s, ", $2, $3}')
  if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ]; then
    ok "OOC v6_chan_top at 214.286 MHz, all ports timed: WNS $wns ns, WHS $whs ns; $util"
  else bad "OOC: wns=$wns whs=$whs ${unc:-} (results/$STAMP/ooc)"; fi
fi

note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
echo "results: $RES"
