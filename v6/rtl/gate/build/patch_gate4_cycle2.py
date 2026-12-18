import sys
p = sys.argv[1]
s = open(p).read()


def R(o, n):
    global s
    assert s.count(o) == 1, o[:100]
    s = s.replace(o, n)


Q = "'\"'\"'"   # a single quote inside the script's single-quoted sed expressions
R(r"""mut d16fd   $DT""", r"""mut fitsr   $G 's/    fits_r <= ((wp - rp) < 11.d1019);/    fits_r <= 1QbQ1;/'
mut softrd  $G 's/        wp <= hard_rst ? 11.d0 : cpe; seq <= 8.d0;/        wp <= hard_rst ? 11QdQ0 : rp; seq <= 8QdQ0;/'
mut lolatch $G 's/    end else if (sync_release) begin/    end else begin/'
mut snap2   $G 's/    mask_r  <= mask_in;/    mask_r  <= mask_q; mask_q <= mask_in;/; s/reg  \[3:0\] mask_r;/reg  [3:0] mask_q, mask_r;/'
mut maskF   $C/src/v6_chan_top.v 's/        .mask_in(det_mask),/        .mask_in(4QhQF),/'
mut d4m0x2  $DT 's/wire \[CW-1:0\] m0 = m0w\[CW-1:0\];/wire [CW-1:0] m0 = k0 ^ 2QdQ2;/'
mut d16fd   $DT""".replace("QbQ", Q + "b").replace("QdQ", Q + "d").replace("QhQ", Q + "h"))
R(r"""for m in wrap16 fcap22 slotrev locommit masklive fmax348; do comp gm_$m tb_v6_gate $B/mut_$m.v $F/tb/tb_v6_gate.v || cerr="$cerr gm_$m"; done""",
  r"""GMUT="wrap16 fcap22 slotrev locommit masklive fmax348 fitsr softrd lolatch snap2"
for m in $GMUT; do comp gm_$m tb_v6_gate $B/mut_$m.v $F/tb/tb_v6_gate.v || cerr="$cerr gm_$m"; done""")
R(r"""comp d4skip3 tb_det4 $B/mut_d4skip3.v $F/tb/tb_det4.v || cerr="$cerr d4skip3"
""", r"""comp d4skip3 tb_det4 $B/mut_d4skip3.v $F/tb/tb_det4.v || cerr="$cerr d4skip3"
comp d4m0x2 tb_det4 $B/mut_d4m0x2.v $F/tb/tb_det4.v || cerr="$cerr d4m0x2"
""")
R(r"""comp cgm  tb_core_gated $CORE $DT $B/mut_wrap16.v $F/tb/tb_core_gated.v $GLBL || cerr="$cerr cgm"
""", r"""comp cgm  tb_core_gated $CORE $DT $B/mut_wrap16.v $F/tb/tb_core_gated.v $GLBL || cerr="$cerr cgm"
COREF="$COMMON $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v $B/mut_maskF.v"
comp cgF  tb_core_gated $COREF $DT $G $F/tb/tb_core_gated.v $GLBL || cerr="$cerr cgF"
""")
R("whole core + 10 mutants build;", "whole core + 16 mutants build;")
R(r"""summ() { grep -h "SUMMARY" $RES/$1/sim.log | head -1; }""", r"""summ() { grep -h "SUMMARY" $RES/$1/sim.log | head -1; }
conf() { grep -h "CONFIG" $RES/$1/sim.log | head -1; }
cfield() { conf $1 | sed -n "s/.* $2 \([^ ]*\).*/\1/p"; }
# the effective plusargs, read back from the simulation (a plusarg that did not take effect fails the run)
cfgok() { local n=$1; shift; for kv in "$@"; do [ "$(cfield $n ${kv%%=*})" = "${kv#*=}" ] || return 1; done; return 0; }""")
R(r"""U="u_cad2:CAD=2:BP=0 u_cad3:CAD=3:BP=0 u_cad4:CAD=4:BP=0 u_burst:CAD=2,BL=364,GL=400:BP=0 u_rand:CAD=2,RR=70,RSEED=3:BP=0 \
   u_cad4bp1:CAD=4:BP=1 u_cad4bp3:CAD=4:BP=3 u_cad8bp2:CAD=8:BP=2 u_cad1A:CAD=1,NF=6000:BP=0 u_cad2A:CAD=2,NF=6000:BP=0"
""", r"""# full schedule (27,000 frames, sections A-E) at 8 rhythms; *S = sections B / C replaced by a steady mask, which makes the
# whole schedule sustainable at 1 record / clock (full rate) and with back-pressure at 2 clocks / record
U="u_cad2:CAD=2:BP=0 u_cad3:CAD=3:BP=0 u_cad4:CAD=4:BP=0 u_burst:CAD=2,BL=364,GL=400:BP=0 u_rand:CAD=2,RR=70,RSEED=3:BP=0 \
   u_cad4bp1:CAD=4:BP=1 u_cad4bp3:CAD=4:BP=3 u_cad8bp2:CAD=8:BP=2 u_cad1S:CAD=1,SKIPBC=1:BP=0 u_cad2S:CAD=2,SKIPBC=1:BP=0 \
   u_cad2bp1S:CAD=2,SKIPBC=1:BP=1 u_rr90S:CAD=1,SKIPBC=1,RR=90,RSEED=7:BP=0"
""")
R(r"""simrun u_ovl gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=1 -testplusarg NF=3000 -testplusarg OVL=1 -testplusarg BP=0
for u in $U; do
  n=${u%%:*}
""", r"""simrun u_ovl gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=1 -testplusarg NF=3000 -testplusarg OVL=1 -testplusarg BP=0 &
simrun u_ovl2 gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=1 -testplusarg NF=6000 -testplusarg OVL=2 -testplusarg BP=2 &
simrun u_hr gu -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=4 -testplusarg HR=1 -testplusarg BP=2 &
wait
for u in $U; do
  IFS=: read n r bp <<< "$u"
""")
R(r"""  if [ $rc = 0 ] && [ "$fl" = 02 ] && [ "$sane" = 1 ]; then
    ok "unit $n: bit-exact vs model""", r"""  cfgok $n ${r//,/ } $bp || sane="0 (plusargs not in effect: $(conf $n))"
  if [ $rc = 0 ] && [ "$fl" = 02 ] && [ "$sane" = 1 ]; then
    ok "unit $n ($(cfield $n cycles) clocks): bit-exact vs model""")
R(r"""ref=$RES/u_cad2; refA=$RES/u_cad2A; dev=""
for u in $U; do n=${u%%:*}; r=$ref; case $n in *A) r=$refA;; esac
  cmp -s $RES/$n/ev.txt $r/ev.txt && cmp -s $RES/$n/out.txt $r/out.txt || dev="$dev $n"; done
[ -z "$dev" ] && ok "unit: input record log and output identical across all rhythms / back-pressure patterns ($(wc -l < $ref/out.txt) output words at 24,000 frames; $(wc -l < $refA/out.txt) at 6,000)" \
  || bad "unit: differs across rhythms:$dev"
""", r"""ref=$RES/u_cad2; refS=$RES/u_cad2S; dev=""
for u in $U; do n=${u%%:*}; r=$ref; case $n in *S) r=$refS;; esac
  cmp -s $RES/$n/ev.txt $r/ev.txt && cmp -s $RES/$n/out.txt $r/out.txt || dev="$dev $n"; done
ncyc=$(for u in $U; do cfield ${u%%:*} cycles; done | sort -u | wc -l); nrun=$(echo $U | wc -w)
[ -z "$dev" ] && [ "$ncyc" = "$nrun" ] && ok "unit: input record log and output identical across all $nrun rhythm / back-pressure runs, which took $ncyc different clock counts ($(wc -l < $ref/out.txt) output lines, full schedule; $(wc -l < $refS/out.txt) with B / C steady)" \
  || bad "unit: differs across rhythms:$dev; distinct clock counts $ncyc of $nrun"
""")
R(r"""  || bad "unit overload: rc $rc flags $fl backlog $bh: $(grep FAIL $RES/u_ovl/check.txt | head -2)"
""", r"""  || bad "unit overload: rc $rc flags $fl backlog $bh: $(grep FAIL $RES/u_ovl/check.txt | head -2)"
$GM $RES/u_ovl2/ev.txt $RES/u_ovl2/out.txt --overload > $RES/u_ovl2/check.txt 2>&1; rc=$?
fl=$(field u_ovl2 flags); om=$(field u_ovl2 occ_max)
[ $rc = 0 ] && [ $(( 0x$fl & 8 )) = 8 ] && [ "${om:-0}" -ge 1019 ] && cfgok u_ovl2 OVL=2 BP=2 CAD=1 && grep -q "unstable 0 " $RES/u_ovl2/sim.log \
  && ok "unit payload-buffer overload (fcap 349, 4 channels, 1 record/clk, output stalled 1500 of 3000 clocks, order errors on): buffer reached $om of 1019 words, whole packets discarded + flags[3], every delivered packet (incl. early-closed ones) = a model packet, never a fragment ($(grep overload_lost $RES/u_ovl2/check.txt | sed 's/.*discarded: //') discarded)" \
  || bad "unit payload overload: rc $rc flags $fl occ_max $om: $(grep FAIL $RES/u_ovl2/check.txt | head -2)"
$GM $RES/u_hr/ev.txt $RES/u_hr/out.txt --overload > $RES/u_hr/check.txt 2>&1; rc=$?
[ $rc = 0 ] && cfgok u_hr HR=1 BP=2 CAD=4 && grep -q "hard 1 " $RES/u_hr/sim.log \
  && ok "unit hard reset under load (output busy, packets queued): every packet = a model packet in order, at most one packet cut at the reset ($(grep hard_reset_cuts $RES/u_hr/check.txt | sed 's/.*reset: //'))" \
  || bad "unit hard reset under load: rc $rc: $(grep FAIL $RES/u_hr/check.txt | head -2)"
""")
R(r"""i=0
for m in wrap16 fcap22 slotrev locommit masklive fmax348; do
  simrun m_$m gm_$m -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg CAD=2 &
  i=$((i+1)); [ $((i % 3)) = 0 ] && wait
done; wait
for m in wrap16 fcap22 slotrev locommit masklive fmax348; do
  $GM $RES/m_$m/ev.txt $RES/m_$m/out.txt > $RES/m_$m/check.txt 2>&1 && bad "mutant $m PASSED the model check (the check cannot see it)" \
    || ok "mutant $m caught: $(grep '^FAIL' $RES/m_$m/check.txt | head -1 | cut -c1-150)"
done""", r"""# each mutant in the run that exercises it; it must FAIL the model check while its simulation itself ran to the end
margs() { case $1 in
  fitsr) echo "-testplusarg CAD=1 -testplusarg NF=6000 -testplusarg OVL=2 -testplusarg BP=2";;
  softrd) echo "-testplusarg CAD=8 -testplusarg BP=2";;
  snap2) echo "-testplusarg CAD=1 -testplusarg SKIPBC=1";;
  *) echo "-testplusarg CAD=2";; esac; }
i=0
for m in $GMUT; do
  simrun m_$m gm_$m -testplusarg EV=ev.txt -testplusarg OUT=out.txt $(margs $m) &
  i=$((i+1)); [ $((i % 5)) = 0 ] && wait
done; wait
for m in $GMUT; do
  o=""; [ $m = fitsr ] && o=--overload
  if ! grep -q "SUMMARY.*timeout 0$" $RES/m_$m/sim.log; then bad "mutant $m: simulation did not finish (no SUMMARY / timeout)"
  elif $GM $RES/m_$m/ev.txt $RES/m_$m/out.txt $o > $RES/m_$m/check.txt 2>&1; then bad "mutant $m PASSED the model check (the check cannot see it)"
  else ok "mutant $m caught: $(grep '^FAIL' $RES/m_$m/check.txt | head -1 | cut -c1-150)"; fi
done""")
R(r"""for s in H L Q; do [ -s $D/det16_$s.txt ] || $PY -I $V4/gen_det_stim.py $s $D/det16_$s.txt > /dev/null; done""",
  r"""for s in H L Q; do $PY -I $V4/gen_det_stim.py $s $D/det16_$s.txt > /dev/null; note "md5 det16_$s.txt $(md5sum < $D/det16_$s.txt | cut -c1-32)"; done""")
R(r"""for s in H4 L4 Q4 P4; do [ -s $D/det4_$s.txt ] || $PY -I $F/model/gen_det4_stim.py $s $D/det4_$s.txt > /dev/null; done
for s in H4 L4 Q4 P4; do simrun det4_$s d4 -testplusarg STIM=$D/det4_$s.txt -testplusarg OUT=out.txt & done; wait
simrun det4m_img d4img -testplusarg STIM=$D/det4_H4.txt -testplusarg OUT=out.txt &
simrun det4m_skip3 d4skip3 -testplusarg STIM=$D/det4_P4.txt -testplusarg OUT=out.txt & wait
for s in H4 L4 Q4 P4; do""", r"""for s in H4 L4 Q4 P4 I4; do $PY -I $F/model/gen_det4_stim.py $s $D/det4_$s.txt > /dev/null; note "md5 det4_$s.txt $(md5sum < $D/det4_$s.txt | cut -c1-32)"; done
for s in H4 L4 Q4 P4 I4; do simrun det4_$s d4 -testplusarg STIM=$D/det4_$s.txt -testplusarg OUT=out.txt & done; wait
simrun det4m_img d4img -testplusarg STIM=$D/det4_H4.txt -testplusarg OUT=out.txt &
simrun det4m_skip3 d4skip3 -testplusarg STIM=$D/det4_P4.txt -testplusarg OUT=out.txt &
simrun det4m_m0x2 d4m0x2 -testplusarg STIM=$D/det4_I4.txt -testplusarg OUT=out.txt & wait
for s in H4 L4 Q4 P4 I4; do""")
R(r"""grep -q "FAIL  P3" $RES/det4m_skip3/check.txt && ok "DET4 negative control (pass 2 skips ch3): caught by P3" || bad "DET4 skip-ch3 mutant not caught"
""", r"""grep -q "FAIL  P3" $RES/det4m_skip3/check.txt && ok "DET4 negative control (pass 2 skips ch3): caught by P3" || bad "DET4 skip-ch3 mutant not caught"
$PY -I $F/model/chk_det4.py I4 $RES/det4m_m0x2/out.txt > $RES/det4m_m0x2/check.txt
grep -q "FAIL  I2" $RES/det4m_m0x2/check.txt && ok "DET4 negative control (mirror map k xor 2: pairs ch0 with ch2): caught by I2 (ch2 blocked as an image of ch0)" || bad "DET4 mirror-map mutant not caught"
""")
# core section: effective config, FMASK really forced, detector-link mutant
R(r"""coresane() { summ $1 | grep -q "up_stall 0 frame_err 0 gate_flags 00 .* srdy_bad 0 unstable 0 .* timeout 0$" ; }""",
  r"""coresane() { summ $1 | grep -q "up_stall 0 frame_err 0 gate_flags 00 .* srdy_bad 0 unstable 0 .* timeout 0$" ; }
simrun cm_maskF cgF -testplusarg STIM=$D/core4r.hex -testplusarg EV=ev.txt -testplusarg OUT=out.txt -testplusarg MLOG=mask.txt -testplusarg CAD=2""")
R(r"""  if [ $rc = 0 ] && [ $rm = 0 ] && coresane $n; then""", r"""  IFS=: read n r bp <<< "$u"; cfgok $n ${r//,/ } $bp FMASK=0 || rm="plusargs ($(conf $n))"
  if [ $rc = 0 ] && [ "$rm" = 0 ] && coresane $n; then""")
R(r"""  $GM $RES/$f/ev.txt $RES/$f/out.txt > $RES/$f/check.txt 2>&1 && coresane $f || dev="$dev $f(model/sanity)"
""",
  r"""  $GM $RES/$f/ev.txt $RES/$f/out.txt > $RES/$f/check.txt 2>&1 && coresane $f || dev="$dev $f(model/sanity)"
  [ "$(cfield $f FMASK)" = 1 ] && [ "$(cfield $f fmask_bad)" = 0 ] && [ "$(cfield $f fmask_values)" -ge 10 ] || dev="$dev $f(force not in effect: $(conf $f))"
""")
R(r"""  || bad "core FMASK:$dev"
""", r"""  || bad "core FMASK:$dev"
ncyc=$(for u in $CR; do n=${u%%:*}; cfield $n cycles; done | sort -u | wc -l)
[ "$ncyc" = 5 ] && ok "core: the 5 rhythm runs really ran at different rhythms ($ncyc different clock counts)" || bad "core: only $ncyc different clock counts in 5 rhythm runs"
$GM $RES/cm_maskF/ev.txt $RES/cm_maskF/out.txt > $RES/cm_maskF/check.txt 2>&1 && bad "core lockstep with the gate's mask input tied to 1111 PASSED (the detector-to-gate link is not checked)" \
  || ok "core lockstep negative control (gate mask input tied to 1111 instead of the detector): caught: $(grep '^FAIL' $RES/cm_maskF/check.txt | head -1 | cut -c1-120)"
""")
R(r"""  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)""",
  r"""  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock|There are [1-9][0-9]* pins that are not constrained for maximum delay" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)
  [ -s $RES/ooc/check_timing.rpt ] || unc="check_timing.rpt missing"
""")
open(p, 'w').write(s)
print('patched')
