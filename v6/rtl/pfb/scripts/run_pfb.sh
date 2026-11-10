#!/bin/bash
# v6 block 2 -- PFB gate. input_buffer + PFB + circ_buffer at M=4 and M=16, eight input cadences.
#   bash scripts/run_pfb.sh          -> everything (about 30 minutes)
#   bash scripts/run_pfb.sh noooc    -> without the Vivado out-of-context run
# Writes only under v6/rtl/pfb/{build,results,project}; reads the theseus RTL in place (never edits it).
# Verdict line at the end: "ALL EXPECTATIONS MET" or "EXPECTATIONS NOT MET".
set -u
F=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$F/../../.." && pwd)
R=$MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
S2=$MYAV/v6/sim/s2_pfb4; PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/$STAMP; B=$F/build; mkdir -p $RES $B
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
note "v6 PFB gate $STAMP"
note "md5 v6_pfb_2x.v $(md5sum < $F/src/v6_pfb_2x.v | cut -c1-32)  original pfb_2x $(md5sum < $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v | cut -c1-32)  tb $(md5sum < $F/diag/tb_pfb_stages.v | cut -c1-32)"

# ---- 1. the fix is exactly two lines against the original: the tag edge and the mem_ctrl instance name (+ module name, + header comment)
D=$(diff <(sed 's/module pfb_2x_2048Mmax_16iw_16ow_32tps/module v6_pfb_2x/' $R/pfb_2x_2048Mmax_16iw_16ow_32tps.v) \
         <(awk 'f||/^$/{f=1; print}' $F/src/v6_pfb_2x.v) | grep '^[<>]')
[ "$D" = "$(printf '%s\n%s\n%s\n%s' "<     if (tvalid_d[5] == 1'b1) begin" ">     if (tvalid_d[6] == 1'b1) begin          // v6: was tvalid_d[5] (see header)" \
               "< mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps tap_ctrl" "> v6_mem_ctrl_pfb tap_ctrl                      // v6: renamed copy that reads the M=4 ROM v6_tap_rom_m4")" ] \
  && ok "v6_pfb_2x differs from theseus pfb_2x in exactly two lines: tvalid_d[5] -> tvalid_d[6] (phase_d shift) and the mem_ctrl instance name (v6_mem_ctrl_pfb)" \
  || bad "diff against the original is not the two expected lines: $D"

# ---- 2. compile: orig, fix, mutant d7, for M=4 (v6 ROM) and M=16 (v5 ROM)
$PY -I $F/scripts/mk_mutants.py $F/src/v6_pfb_2x.v $B > $RES/mutants.txt 2>&1 || bad "mutant: $(cat $RES/mutants.txt)"
RTL="$R/input_buffer.v $R/circ_buffer.v \
     $R/dp_block_read_first_ram.v $R/dp_block_write_first_ram.v $R/dsp48_pfb_mac_0.v $R/dsp48_pfb_mac.v $R/dsp48_pfb_rnd.v \
     $R/axi_fifo_3.v $R/axi_fifo_19.v $R/count_cycle_cw16_8.v $R/count_cycle_cw16_18.v $R/axi_fifo_18.v"
GLBL=/tools/Xilinx/Vivado/2018.3/data/verilog/src/glbl.v
build() {  # variant M
  # orig: theseus pfb_2x + theseus mem_ctrl + a ROM with the theseus module name (S2's M=4 ROM / the v5 M=16 ROM).
  # fix/d7: v6_pfb_2x + v6_mem_ctrl_pfb + v6_tap_rom_m4 at M=4; at M=16 a TEST-ONLY v6_mem_ctrl_pfb that reads the
  # v5 M=16 ROM (theseus mem_ctrl renamed, made below) so the M=16 control runs the same PFB file.
  local V=$1 M=$2 ROM=$S2/gen/rom_m4.v DEF="" EXTRA="$R/pfb_2x_2048Mmax_16iw_16ow_32tps.v $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v"
  [ $M = 16 ] && ROM=$R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v
  local MC=$F/src/v6_mem_ctrl_pfb.v; [ $M = 4 ] && ROM6=$F/src/v6_tap_rom_m4.v || { MC=$B/v6_mem_ctrl_pfb_m16.v; ROM6=$ROM; }
  [ $V = fix ] && { DEF="-d V6_PFB"; EXTRA="$F/src/v6_pfb_2x.v $MC"; ROM=$ROM6; }
  [ $V = d7 ]  && { DEF="-d V6_PFB"; EXTRA="$B/v6_pfb_2x_d7.v $MC"; ROM=$ROM6; }
  ( cd $B && rm -rf xsim.dir/s_$V$M &&
    xvlog --relax $DEF -work w_$V$M $RTL $EXTRA $ROM $F/diag/tb_pfb_stages.v $GLBL > xvlog_$V$M.log 2>&1 &&
    xelab --relax --debug off -L unisims_ver -L w_$V$M -generic_top M=$M -s s_$V$M w_$V$M.tb_pfb_stages w_$V$M.glbl > xelab_$V$M.log 2>&1 &&
    xvlog --relax $DEF -work q_$V$M $EXTRA $R/dp_block_read_first_ram.v $R/dp_block_write_first_ram.v \
          $R/dsp48_pfb_mac_0.v $R/dsp48_pfb_mac.v $R/dsp48_pfb_rnd.v $R/axi_fifo_3.v $ROM $F/diag/tb_pfb_only.v $GLBL > xvlog_po_$V$M.log 2>&1 &&
    xelab --relax --debug off -L unisims_ver -L q_$V$M -generic_top M=$M -s po_$V$M q_$V$M.tb_pfb_only q_$V$M.glbl > xelab_po_$V$M.log 2>&1 )
}
sed 's/^module mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps/module v6_mem_ctrl_pfb/' $R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v > $B/v6_mem_ctrl_pfb_m16.v
for V in orig fix d7; do for M in 4 16; do build $V $M || bad "compile $V M=$M (build/xvlog_$V$M.log)"; done; done
norm() { grep -h "^WARNING" "$@" | sed -e "s#$R/pfb_2x_2048Mmax_16iw_16ow_32tps.v#PFB#g; s#$F/src/v6_pfb_2x.v#PFB#g; s#$B/v6_pfb_2x_d7.v#PFB#g" \
         -e "s#$R/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v#MEMC#g; s#$F/src/v6_mem_ctrl_pfb.v#MEMC#g; s#$R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v#ROM#g; s#$S2/gen/rom_m4.v#ROM#g; s#$F/src/v6_tap_rom_m4.v#ROM#g" \
         -e 's/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps/MEMCMOD/g; s/v6_mem_ctrl_pfb/MEMCMOD/g; s/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom/ROMMOD/g; s/v6_tap_rom_m4/ROMMOD/g' \
         -e 's/pfb_2x_2048Mmax_16iw_16ow_32tps/PFBMOD/g; s/v6_pfb_2x/PFBMOD/g; s/Line [0-9]*/Line N/g; s/:[0-9]*\]/:N]/g' | sort; }
if diff <(norm $B/xvlog_orig4.log $B/xelab_orig4.log) <(norm $B/xvlog_fix4.log $B/xelab_fix4.log) > $RES/warn_diff.txt; then
  ok "compile: the fix adds no warning (same $(norm $B/xvlog_fix4.log $B/xelab_fix4.log | wc -l) warnings as the original build, names and lines normalised; XSIM 43-4099 'no timescale' is in the original too)"
else bad "compile: warnings differ from the original build (results/$STAMP/warn_diff.txt)"; fi

# ---- 3. simulations
NS=8000
CASES=("cad1 1 0 0 0" "cad2 2 0 0 0" "cad3 3 0 0 0" "cad4 4 0 0 0" "burst200 1 364 200 0" "burst833 1 364 833 0" "rand3 1 0 0 3" "rand7 1 0 0 7" "rand5 1 0 0 5")
NEG=("cad1 1 0 0 0" "cad3 3 0 0 0" "burst200 1 364 200 0" "rand7 1 0 0 7")
run() {  # variant M case cad bl gl rg
  local d=$RES/$1/m$2/$3; mkdir -p $d/xsim.dir && cp -r $B/xsim.dir/s_$1$2 $d/xsim.dir/ && cd $d &&
  xsim s_$1$2 -R -testplusarg STIM=$S2/gen/stim.hex -testplusarg OUT=$d/out.txt -testplusarg NS=$NS \
    -testplusarg CAD=$4 -testplusarg BL=$5 -testplusarg GL=$6 -testplusarg RG=$7 -testplusarg RSEED=$((23+$7)) > xsim.log 2>&1; rm -rf xsim.dir
}
for M in 4 16; do
  for c in "${CASES[@]}"; do set -- $c; run fix $M $@ & done; wait
  for V in orig d7; do for c in "${NEG[@]}"; do set -- $c; run $V $M $@ & done; done; wait
done

# ---- 4. fix: every stage identical to its own back-to-back run (cad1), at every cadence
for M in 4 16; do
  for c in "${CASES[@]:1}"; do set -- $c
    r=$($PY -I $F/diag/cmp_stages.py $RES/fix/m$M/cad1/out.txt $RES/fix/m$M/$1/out.txt)
    n=$(echo "$r" | grep -c "IDENTICAL$")
    SUMM=$(grep "DIAG SUMMARY" $RES/fix/m$M/$1/xsim.log)
    echo "$SUMM" | grep -q "bad_len_frames=0 circ_refused_pfb=0" || n="$n $(echo "$SUMM" | grep -o 'bad_len_frames=[0-9]* circ_refused_pfb=[0-9]*')"
    [ "$n" = 3 ] && ok "fix M=$M $1: input_buffer, PFB and circ_buffer sequences identical to the back-to-back run; bad_len_frames 0, circ_refused_pfb 0" \
                 || bad "fix M=$M $1: $(echo "$r" | grep -v IDENTICAL | grep -v '^==' | head -2 | tr '\n' ' ')"
  done
done

# ---- 5. fix: independent model (chk_s2.py) at every cadence
for M in 4 16; do
  min=""; nok=""
  for c in "${CASES[@]}"; do set -- $c
    $PY -I $S2/chk_s2.py check --m $M --taps $S2/gen/taps_m$M.npy --stim $S2/gen/stim.hex --out $RES/fix/m$M/$1/out.txt --ns $NS > $RES/fix/m$M/$1/check.txt 2>&1
    L=$(grep "frame walk" $RES/fix/m$M/$1/check.txt)
    okf=$(echo "$L" | sed -n 's/.*: OK \([0-9]*\) .*/\1/p'); rep=$(echo "$L" | sed -n 's/.*REPEAT \([0-9]*\).*/\1/p')
    skp=$(echo "$L" | sed -n 's/.*SKIP \([0-9]*\).*/\1/p'); bd=$(echo "$L" | sed -n 's/.*BAD \([0-9]*\).*/\1/p')
    snr=$(grep "SNR of OK frames" $RES/fix/m$M/$1/check.txt | sed -n 's/.*SNR of OK frames \([0-9.]*\).*/\1/p')
    [ -z "$min" ] && { min=$(awk "BEGIN{print $snr - 0.2}"); nok=$okf; }   # cad1 sets the bar: its SNR - 0.2 dB, same frame count
    if [ -n "$okf" ] && [ "$rep$skp$bd" = 000 ] && [ "$okf" = "$nok" ] && awk "BEGIN{exit !($snr >= $min)}"; then
      ok "fix M=$M $1 vs model: $okf frames OK (= cad1), 0 repeated / skipped / bad, SNR $snr dB (bar: cad1 - 0.2 = $min)"
    else bad "fix M=$M $1 vs model: OK=$okf (cad1 $nok) REPEAT=$rep SKIP=$skp BAD=$bd SNR=$snr (bar $min)"; fi
  done
done

for M in 4 16; do   # the model must be able to reject the original under bursts
  $PY -I $S2/chk_s2.py check --m $M --taps $S2/gen/taps_m$M.npy --stim $S2/gen/stim.hex --out $RES/orig/m$M/burst200/out.txt --ns $NS > $RES/orig/m$M/burst200/check.txt 2>&1
  bd=$(grep "frame walk" $RES/orig/m$M/burst200/check.txt | sed -n 's/.*BAD \([0-9]*\).*/\1/p')
  [ -n "$bd" ] && [ "$bd" -gt 0 ] && ok "model rejects the original under bursts (M=$M): $bd bad frames" || bad "model did NOT reject the original M=$M (BAD=$bd)"
done

# ---- 6. back-to-back behaviour unchanged: fix cad1 == orig cad1, except the end of input (stated exactly)
#  The original mis-tags the very last PFB word (end of input is a gap): the PFB output differs only there, and
#  when that wrong tag closes a frame (M=4) circ_buffer releases one extra corrupt frame of M words; the fix does not.
for M in 4 16; do
  r=$($PY -I $F/diag/cmp_stages.py $RES/orig/m$M/cad1/out.txt $RES/fix/m$M/cad1/out.txt)
  bufl=$(echo "$r" | grep "buf "); pfbl=$(echo "$r" | grep "pfb "); circl=$(echo "$r" | grep "circ")
  nb=$(grep -c "" $RES/fix/m$M/cad1/out.txt.pfb); nfc=$(grep -c "" $RES/fix/m$M/cad1/out.txt); noc=$(grep -c "" $RES/orig/m$M/cad1/out.txt)
  okb=0; echo "$bufl" | grep -q "IDENTICAL$" && okb=1
  okp=0; { echo "$pfbl" | grep -q "first diff at beat $((nb-1)) .* 1 of $nb differ" || echo "$pfbl" | grep -q "IDENTICAL$"; } && okp=1
  okc=0; { echo "$circl" | grep -q "IDENTICAL$" || { echo "$circl" | grep -q "IDENTICAL (common part)" && [ $nfc = $((noc-M)) ]; }; } && okc=1
  if [ $okb$okp$okc = 111 ]; then
    ok "fix vs original, back-to-back M=$M: input_buffer identical; PFB identical except its last word (beat $((nb-1))); circ $nfc vs $noc beats, identical over the common part"
  else bad "fix vs original cad1 M=$M: $(echo "$r" | tr '\n' ' ')"; fi
done

# ---- 6b. PFB alone: input gaps at ANY position (also inside a frame) + random output stalls (review #3).
#   Driven with the beats input_buffer produced in the fix cad1 run; the output must equal that run's PFB output.
PO=("po33 3 3 5" "po0_12 0 12 6" "po1_8 1 8 7" "po7_1 7 1 8")
po() {  # variant M name rg rr seed
  local d=$RES/po/$1/m$2/$3; mkdir -p $d/xsim.dir && cp -r $B/xsim.dir/po_$1$2 $d/xsim.dir/ && cd $d &&
  xsim po_$1$2 -R -testplusarg IN=$RES/fix/m$2/cad1/out.txt.buf -testplusarg NB=$(grep -c "" $RES/fix/m$2/cad1/out.txt.buf) \
    -testplusarg OUT=$d/out.txt -testplusarg RG=$4 -testplusarg RR=$5 -testplusarg SEED=$6 > xsim.log 2>&1; rm -rf xsim.dir
}
for M in 4 16; do
  for c in "${PO[@]}"; do set -- $c; po fix $M $@ & done
  po orig $M po33 3 3 5 & po d7 $M po33 3 3 5 & wait
done
for M in 4 16; do
  for c in "${PO[@]}"; do set -- $c
    read nb na nd fd <<< "$($PY -I $F/diag/cmp_beats.py $RES/fix/m$M/cad1/out.txt.pfb $RES/po/fix/m$M/$1/out.txt)"
    S=$(grep "PFBONLY SUMMARY" $RES/po/fix/m$M/$1/xsim.log | grep -o "gaps_inside_frames=[0-9]* input_refused=[0-9]*")
    [ "$nb" = "$na" ] && [ "$nd" = 0 ] && ok "PFB alone M=$M $1 (valid 1 in $(( $2 + 1 )), ready low $3 in $(( $3 + 4 ))): $nb output beats identical to the full-chain run; $S" \
                                     || bad "PFB alone M=$M $1: beats $nb/$na, $nd differ (first $fd); $S"
  done
  for V in orig d7; do
    read nb na nd fd <<< "$($PY -I $F/diag/cmp_beats.py $RES/fix/m$M/cad1/out.txt.pfb $RES/po/$V/m$M/po33/out.txt)"
    [ "$nd" -gt 0 ] && ok "negative control PFB alone $V M=$M caught: $nd of $nb beats differ (first $fd)" || bad "negative control PFB alone $V M=$M NOT caught"
  done
done

# ---- 7. negative controls: the original and the d7 mutant must break under gaps (and not at cad1)
for V in orig d7; do for M in 4 16; do
  for c in cad3 burst200 rand7; do
    r=$($PY -I $F/diag/cmp_stages.py $RES/fix/m$M/cad1/out.txt $RES/$V/m$M/$c/out.txt | grep "pfb ")
    echo "$r" | grep -q "first diff" && ok "negative control $V M=$M $c caught: PFB $(echo $r | sed 's/.*first diff/first diff/' | cut -c1-80)" \
                                      || bad "negative control $V M=$M $c NOT caught"
  done
done; done

# ---- 8. out-of-context synthesis + implementation of v6_pfb_2x (M=4 ROM), every port timed
if [ "${1:-}" != noooc ]; then
  ( cd $B && vivado -mode batch -nojournal -log $RES/create_project.log -source $F/scripts/create_project.tcl -tclargs $RES/ooc_project > /dev/null 2>&1 )
  ( cd $B && vivado -mode batch -nojournal -log $RES/ooc_vivado.log -source $F/scripts/run_ooc.tcl -tclargs $RES/ooc_project/v6_pfb.xpr $RES/ooc > /dev/null 2>&1 )
  L=$(grep "^OOC_DONE wns=[-0-9]" $RES/ooc_vivado.log | tail -1)
  wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)
  util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $RES/ooc/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); gsub(/ /,"",$3)} !seen[$2]++ {printf "%s %s, ", $2, $3}')
  if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ]; then
    ok "OOC v6_pfb_2x at 214.286 MHz, all ports timed: WNS $wns ns, WHS $whs ns; $util"
  else bad "OOC: wns=$wns whs=$whs ${unc:-} (results/$STAMP/ooc)"; fi
fi

note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
echo "results: $RES"
