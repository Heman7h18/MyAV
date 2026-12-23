#!/bin/bash
# v7 core bench: v7_chan_top GATING = 0 (input_buffer -> v7_pfb_2x -> circ_buffer -> xfft -> exp_shifter -> downselect) against the
# transcribed exp_shifter model, the exact transform of every frame, and the direct-form 1:16 filter-bank model (integer taps).
set -u; source "$(dirname "$0")/lib7.sh"
STAMP=$(date +%Y%m%d_%H%M%S); RES=$V/results/core_$STAMP; B=$V/build/core; D=$V/build/stim; mkdir -p $RES $B $D; ALL=$RES/ALL.txt; pass=0; fail=0
C="$PY -I $V/model/chk_core7.py"; NS=8000; TB=$V/tb/tb_v7_core.v; TAPS=$Y/v6/sim/s2_pfb4/gen/taps_m16.npy
note "v7 core bench $STAMP (FFT: $([ "${FASTFFT:-0}" = 1 ] && echo behavioural stand-in || echo xfft IP), PFB DSPs: $([ "${FASTDSP:-1}" = 1 ] && echo functional || echo DSP48E1 primitives))"; for f in $CORE7 $TB $V/model/chk_core7.py $TH/ip/xfft/xfft.xci; do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
st() { $C stim --n $NS --m 16 "$@" >/dev/null; }
cp $Y/v6/sim/s2_pfb4/gen/stim.hex $D/s2.hex; st --kind weak --out $D/weak.hex; st --kind loud --out $D/loud.hex; st --kind fstone --out $D/fstone.hex
for o in 0 0.25 0.5; do st --kind tone --off $o --amp 4000 --out $D/tone_$o.hex; done; st --kind tone --off 0.25 --amp 16384 --out $D/tone50.hex
Q="'"; sed 's/^module pfb_2x_2048Mmax_16iw_16ow_32tps/module v7_pfb_2x/' $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v > $B/pfb_orig.v
sed "s/HEAD_ROOM   = 7.d4,/HEAD_ROOM   = 7${Q}d2,/" $V/src/v7_chan_top.v > $B/top_hr2.v; cmp -s $B/top_hr2.v $V/src/v7_chan_top.v && bad "mutant hr2 not applied"
comp7 $B core7 tb_v7_core -- $THEO $CORE7 $TB & 
comp7 $B m_origpfb tb_v7_core -- $THEO $(echo $CORE7 | sed "s#$V/src/v7_pfb_2x.v#$B/pfb_orig.v $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v $R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v#") $TB &
comp7 $B m_hr2 tb_v7_core -- $THEO $(echo $CORE7 | sed "s#$V/src/v7_chan_top.v#$B/top_hr2.v#") $TB & wait
nw=$(grep -h "^WARNING" $B/xvlog_core7.log $B/xelab_core7.log | grep -v "43-4099" | grep -c "/v7/"); [ "$nw" = 0 ] && ok "compile: core with the xfft IP, no warning in a v7 file" || bad "compile: $nw v7 warnings: $(grep -h '^WARNING' $B/x*_core7.log | grep -v 43-4099 | grep '/v7/' | head -3)"
run() { throttle 14; ( s=$1 n=$2 st=$3 kind=$4; shift 4; d=$RES/$n; mkdir -p $d/xsim.dir; cp -r $B/xsim.dir/$s $d/xsim.dir/; cd $d; a=""; for kv in "$@"; do a="$a -testplusarg $kv"; done
  xsim $s -R -testplusarg STIM=$D/$st.hex -testplusarg OUT=$d/out.txt -testplusarg NS=$NS $a > xsim.log 2>&1; rm -rf xsim.dir
  $C check --m 16 --taps $TAPS --stim $D/$st.hex --out $d/out.txt --ns $NS --kind $kind > check.txt 2>&1 ) & }
RH="cad1:CAD=1 cad2:CAD=2 cad3:CAD=3 cad4:CAD=4 burst200:BL=364:GL=200 rand3:RG=3:RSEED=5 rand7:RG=7:RSEED=9"
for u in $RH; do IFS=: read -ra a <<< "$u"; run core7 s2_${a[0]} s2 s2 "${a[@]:1}"; done
run core7 weak weak weak; run core7 weak_rand weak weak RG=5; run core7 loud loud loud; run core7 fstone fstone fstone; run core7 tone50 tone50 tone; run core7 tone50_burst tone50 tone BL=364 GL=200
for o in 0 0.25 0.5; do run core7 tone_$o tone_$o tone; done
run core7 softrst s2 s2 SRAT=9000 SRBLK=1; run core7 flags s2 s2 FLAGT=3000 SRAT=6000 HRCHK=1; run core7 stall s2 s2 RR=6 HRCHK=1
run m_origpfb neg_origpfb s2 s2 CAD=3; run m_hr2 neg_hr2 tone50 tone; wait
nst() { grep -c "^PASS" $RES/$1/check.txt; }; summ() { grep "CORE SUMMARY" $RES/$1/xsim.log; }; clean() { summ $1 | grep -q "up_stall=0 frame_err=0 shifter_almost_full_ever=0 downselect_almost_full_ever=0 pfb_almost_full_ever=0"; }
dat() { cut -d' ' -f1,2 $1; }; g() { grep -E "^((PASS|FAIL) )?$2" $RES/$1/check.txt | head -1; }; wr() { g $1 scale | sed -n 's/.* \([0-9]*\) WRAP.*/\1/p'; }
for u in $RH; do n=s2_${u%%:*}; e=""; [ "$(nst $n)" = 4 ] || e="stages $(grep ^FAIL $RES/$n/check.txt | head -2)"; clean $n || e="$e flags"; cmp -s $RES/$n/out.txt.circ $RES/s2_cad1/out.txt.circ || e="$e circ-differs"; cmp -s <(dat $RES/$n/out.txt) <(dat $RES/s2_cad1/out.txt) || e="$e out-differs"
  [ -z "$e" ] && ok "$n: 4/4 stage checks, data identical to back-to-back input, no stall / framing flag" || bad "$n: $e | $(summ $n)"; done
for n in s2_cad1 weak fstone; do el=$(g $n ERRLSB | awk '{print $3}'); [ "$(nst $n)" = 4 ] && clean $n && awk "BEGIN{exit !(${el:-9} <= 1.0)}" && ok "$n vs the filter-bank model: error $el LSB rms max; $(g $n 'MODEL total' | cut -c7-); $(g $n BADFRAMES)" || bad "$n: $(nst $n)/4 error $el $(grep ^FAIL $RES/$n/check.txt | head -2)"; done
cmp -s <(dat $RES/weak/out.txt) <(dat $RES/weak_rand/out.txt) && ok "weak: identical at random rhythm" || bad "weak depends on rhythm"
note "INFO  loud (0.97 FS tone + noise, limit case as v6 / v5): $(g loud scale); $(g loud BADFRAMES)"
for n in tone_0 tone_0.25 tone_0.5 tone50 tone50_burst; do [ "$(nst $n)" = 4 ] && g $n TONE | grep -q " AGREE" && [ "$(wr $n)" = 0 ] && ok "$n: no wrap, every channel's power agrees with the model; $(g $n TONE | sed 's/; per channel.*; one/; one/' | cut -c6-); $(g $n 'MODEL total' | cut -c7-)" || bad "$n: $(g $n TONE | cut -c1-200) $(grep ^FAIL $RES/$n/check.txt | head -1)"; done
[ "$(nst softrst)" = 4 ] && clean softrst && ok "soft reset mid-stream: both segments pass, restart at ch0" || bad "softrst: $(grep ^FAIL $RES/softrst/check.txt | head -2) $(summ softrst)"
summ flags | grep -q "up_stall=1 frame_err=1" && grep -q "up_stall_after=0 frame_err_after=0" $RES/flags/xsim.log && ok "forced misframe + stall -> both flags; only hard reset clears them" || bad "flags: $(summ flags)"
summ stall | grep -q "up_stall=1" && ok "stalled output -> up_stall 1 (monitor works)" || bad "stall: $(summ stall)"
[ -s $RES/neg_origpfb/out.txt.circ ] || bad "origpfb: no output"; cmp -s $RES/neg_origpfb/out.txt.circ $RES/s2_cad1/out.txt.circ && bad "negative control origpfb not caught" || ok "negative control: the v5 PFB without the phase-tag fix gives different frames at 3 clocks / sample (defect C20), the v7 PFB does not"
grep -q "^FAIL scale" $RES/neg_hr2/check.txt && ok "negative control: v5 scaling (HEAD_ROOM 2) is rejected by the scale check: $(g neg_hr2 scale | grep -o '[0-9]* ERR') of 15952 words" || bad "negative control hr2 not caught"
finish
