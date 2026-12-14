#!/bin/bash
# v6.1 copy of v6/sim/coherent_v6/scripts/run_sys.sh (v6.1 sources, + v61_hdr / W3 checks, all scenarios at once).
# v6 block 9 -- gate: system simulation radio -> frontend -> crossbar -> DDC -> crossbar -> v6 lane (DESIGN.md).
#   1  compile (tb/tb_sys.sv + the image's Ettus sources from the tree COPY + the image's v6 sources + the block 8
#      top-level file included verbatim); no ERROR in the logs
#   2  df   : DF pair (lanes 0 / 2 = the 2942), run 1 r 1.0 + run 2 (RESYNC) r 0.8 -> RESULT PASS
#   2b dfnco: the same with DDC frequency +6.25 MHz on both lanes (NCO path), stops paired into one radio packet
#   3  mon  : reference (no retune) + lane 2 retuned while lane 0 streams (checked against the reference) -> PASS
#   4  tmo  : lane 2's radio start refused (late) -> timeout release of the group -> PASS
#   5  negative controls: neg 1 (radio channel 2 started at T + 1) and neg 2 (radio core 1's time 777 ticks off)
#      must FAIL the start / vita / core-input checks; neg 3 (dfnco with unpaired stops) must FAIL stop_aligned only
#   6  cap4 (INFO, the 2945 case): all four channels of both radio cores stream: radio packet continuity reported
#   bash scripts/run_sys.sh
set -u
F=$(cd "$(dirname "$0")/.." && pwd); B=$F/build
PY=$HOME/miniforge3/envs/sdr_env/bin/python
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/$STAMP; mkdir -p $RES
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
note "v6.1 block 9 gate $STAMP"
for f in $F/tb/tb_sys.sv $B/runone61.sh $B/comp61.sh $F/model/check_sys.py $F/model/gen_stim.py /home/avgarde-imsi-2/MyAV/v6/rtl/top/rfnoc_ce_auto_inst_x310_v6.v \
         $(cat $B/v6_files61.txt); do note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
note "md5 ettus_need.txt $(md5sum < $B/ettus_need.txt | cut -c1-32) ($(wc -l < $B/ettus_need.txt) Ettus / IP files)"

# ---------------------------------------------------------------- 1. compile
bash $B/comp61.sh sys > $RES/comp.out 2>&1
if [ -d $B/xsim.dir/sys ] && ! grep -q "^ERROR" $B/xvlog_sys.log $B/xelab_sys.log; then
  ok "compile: xvlog + xelab, no ERROR ($(grep -c WARNING $B/xelab_sys.log) elaboration warnings, all in Ettus files: timescale / width notes)"
else bad "compile (see build/xvlog_sys.log, xelab_sys.log)"; exit 1; fi
cp $B/xvlog_sys.log $B/xelab_sys.log $RES/ 2>/dev/null

# ---------------------------------------------------------------- scenario directories
mk() {  # mk <name> <adc0 seed f phase> <adc1: same | seed f phase> <plusargs>
  local d=$RES/$1; mkdir -p $d
  $PY -I $F/model/gen_stim.py $d/adc0.hex $2 $3 $4 > /dev/null
  if [ "$5" = same ]; then cp $d/adc0.hex $d/adc1.hex; shift 5; else $PY -I $F/model/gen_stim.py $d/adc1.hex $5 $6 $7 > /dev/null; shift 7; fi
  echo "$*" > $d/plusargs.txt
}
# gate phase: the run starts quiet (radio first sample = ADC 17,080; tone on where ((n - ph) mod 32768) >= 16384):
# ph 12,696 -> 12,000 quiet ADC samples = 3,000 lane samples (detector warm-up + floor) before the tone onset inside the
# run. ph 0 (gate 20261111_234954) started INSIDE the tone: the floor learnt the tone and no channel opened (the
# documented floor absorption, FROZEN_DESIGN_v4.md:42). MON lane 2: its own signal, onset ~3,250 lane samples.
mk df     1 11.3 12696 same     -testplusarg SCN=0 -testplusarg NEG=0 -testplusarg NRUN=8000
mk monref 1 11.3 12696 2 -9.7 13696 -testplusarg SCN=1 -testplusarg RETUNE=0 -testplusarg NRUN=8000
mk monre  1 11.3 12696 2 -9.7 13696 -testplusarg SCN=1 -testplusarg RETUNE=1 -testplusarg NRUN=8000
mk tmo    1 11.3 12696 same     -testplusarg SCN=2 -testplusarg NRUN=8000
mk neg1   1 11.3 12696 same     -testplusarg SCN=0 -testplusarg NEG=1 -testplusarg NRUN=4000
mk neg2   1 11.3 12696 same     -testplusarg SCN=0 -testplusarg NEG=2 -testplusarg NRUN=4000
# cap4 NRUN 3000 (2026-12-14): at 4000 radio core 1 overran (ERR_OVERRUN, both channels) before its stop = the 2-packet tail
mk cap4   1 11.3 12696 same     -testplusarg SCN=3 -testplusarg NRUN=3000
# dfnco: the DF pair with a DDC frequency (+6.25 MHz, both lanes): the NCO path in the coherence claim. df runs at DDC
# frequency 0, where the stock DDC's NCO phase reset (ddc.v:205) cannot show; stops paired into one radio packet (tb pstop)
mk dfnco  1 11.3 12696 same     -testplusarg SCN=0 -testplusarg NEG=0 -testplusarg NRUN=8000 -testplusarg DDCF=08000000
# neg3: dfnco with the plain sequential stops: the channels end in different radio packets -> runR_stop_aligned must FAIL
mk neg3   1 11.3 12696 same     -testplusarg SCN=0 -testplusarg NEG=3 -testplusarg NRUN=8000 -testplusarg DDCF=08000000
ls -d $RES/*/ | xargs -P ${NP:-9} -I{} bash $B/runone61.sh sys {}
# the MON retune run is checked against the reference run
$PY -I $F/model/check_sys.py --dir $RES/monre --ref $RES/monref > $RES/monre/check.txt 2>&1
res() { grep -q "^RESULT PASS" $1/check.txt; }
for s in df dfnco monref monre tmo; do  # v6.1: df / dfnco include run<R>_v61_hdr + run<R>_w3
  if res $RES/$s; then ok "$s: $(grep '^RESULT' $RES/$s/check.txt) ($(grep real $RES/$s/time.txt | awk '{print $2}') wall)"
  else bad "$s: $(grep '^RESULT' $RES/$s/check.txt 2>/dev/null) $(grep '^FAIL' $RES/$s/check.txt 2>/dev/null | head -2 | cut -c1-200)"; fi
  grep -E "^(PASS|FAIL|INFO)" $RES/$s/check.txt 2>/dev/null | cut -c1-260 | sed 's/^/      /' >> $ALL
done
# dfnco must really have run with the DDC frequency and the paired stops (not a df run under another name)
c=$RES/dfnco/check.txt
if grep -q "^# run .* ddcf 08000000" $c && grep -q "^PASS ddc_freq .*134217728" $c && grep -q "^PASS run1_stop_aligned" $c \
   && grep -q "^PASS run2_stop_aligned" $c && grep -q "^PASS run1_core_in .*before the last 2 DDC packets" $c; then
  ok "dfnco effective config: DDC frequency word 08000000 on both lanes, paired stops in runs 1 and 2, cut comparison used"
else bad "dfnco effective config / stop pairing / cut comparison not shown in $c"; fi
# ---------------------------------------------------------------- 5. negative controls
for s in neg1 neg2; do
  c=$RES/$s/check.txt
  # + 2026-12-14 (W3-matched checker, review 1 F7): the AoA checks must catch the misaligned lane too
  if grep -q "^RESULT FAIL" $c && grep -q "^FAIL run1_radio_start" $c && grep -q "^PASS config" $c \
     && grep -q "^FAIL run1_w3" $c && grep -q "^FAIL run1_core_out" $c && grep -q "^FAIL run1_packets" $c; then
    ok "negative control $s caught: $(grep '^FAIL' $c | cut -c1-90 | head -3 | tr '\n' ';')"
  else bad "negative control $s NOT caught: $(grep '^RESULT' $c 2>/dev/null)"; fi
done
c=$RES/neg3/check.txt
if grep -q "^RESULT FAIL" $c && grep -q "^FAIL run1_stop_aligned" $c && grep -q "^PASS config" $c && grep -q "^PASS run1_radio_start" $c \
   && grep -q "^PASS ddc_freq" $c && [ $(grep -c "^FAIL" $c) = 1 ]; then
  ok "negative control neg3 (unpaired stops) caught by run1_stop_aligned only: $(grep '^FAIL' $c | cut -c1-150)"
else bad "negative control neg3 NOT caught as expected: $(grep -E '^(RESULT|FAIL)' $c 2>/dev/null | cut -c1-150 | tr '\n' ';')"; fi
# ---------------------------------------------------------------- 6. cap4 (INFO)
# 2026-12-14: here both channels of a radio core share one crossbar port at radio_clk 200 MHz (the 2945 runs 100 MS/s):
# the lanes get their input at ~79 % of real time in uneven bursts, so their clock-timed detectors can split by more than
# one packet (cap4 2026-12-13: lane 2 two packets more at the end) -- shown, not gated
# 2026-12-14: that tail = radio core 1's ERR_OVERRUN before its stop (+ the serial stops), now shown by radio_errors
note "INFO  cap4 (both channels of each radio core streaming, radio_clk 200 MHz = 2 x the 2945 rate; input ~79 % of real time): $(grep -E 'radio_errors|run1_radio_start|run1_core_in|run1_core_out' $RES/cap4/check.txt 2>/dev/null | cut -c1-330 | tr '\n' ' ')"
for r in $RES/*/RETRY.txt; do [ -f $r ] && note "RETRY $(basename $(dirname $r)): $(tr '\n' ' ' < $r | cut -c1-700)"; done
note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
