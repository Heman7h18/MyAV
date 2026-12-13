#!/bin/bash
# v6.1 copy of v6/rtl/noc/scripts/run_noc.sh (v61 sources, gen_noc61, mutants61, + scenario mode; OOC in the 4-lane timing step).
# v6 block 7 -- gate: noc_block_channelizer_v6 (DESIGN.md revision 4, section 6) on the Ettus UHD-3.15 simulation
# library (real crossbar, noc_shell, axi_wrapper; CHDR command / response / data packets), two lanes + v6_sync_ctrl.
#   1  compile: bench (Ettus behavioural 2-clock FIFO), bench with the real FIFO IP netlists, 45 mutants
#   2  scenarios: regs df flags1 flags2 fault bp clr rst bcast tap (items 1-11); clr again on the real FIFO IP
#   3  block XML == the RTL (item 13), and the XML check fails on two mutants
#   4  mutants (item 12): each must FAIL its scenario with a real check (not only "finish")
#   5  OOC (item 14): ce_clk 214.286 MHz + bus_clk 187.5 MHz asynchronous, every port timed, X310 strategy
#   bash scripts/run_noc.sh [noooc]
# Writes only under v6/rtl/noc/{build,results}. Verdict: "ALL EXPECTATIONS MET" / "EXPECTATIONS NOT MET".
set -u
F=$(cd "$(dirname "$0")/.." && pwd); B=$F/build
PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/$STAMP; mkdir -p $RES
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
G="$PY -I $F/model/gen_noc61.py"
note "v6.1 block 7 gate $STAMP"
for f in $B/runscn61.sh $B/comp61.sh $F/../src/noc_block_channelizer_v6.v $F/tb/tb_noc61.sv $F/model/gen_noc61.py $F/scripts/mutants61.py $F/uhd/pfb_quad_v61.xml \
         $F/../src/v6_sync_lane.v $F/../src/v6_lane.v $F/../src/v6_raw_pkt.v $F/../src/v6_dbfs_code.v $F/../../sync/src/v6_sync_ctrl.v $F/../../resamp/src/v6_resampler.v \
         $F/../../core/src/v6_chan_top.v $F/../../gate/src/v6_chan_activity_det.v $F/../src/v6_chan_pkt_gate.v; do
  note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done
res() { grep -q "^RESULT PASS" $1/check.txt 2>/dev/null; }
par() { xargs -P ${2:-2} -I{} bash -c "$1" _ {}; }
NP=${NP:-2}                              # v6.1: simulations at once (one CPU thread each, ~1.3 GB each)

# ---------------------------------------------------------------- 1. compile
# the FIFO IP copies the OOC reads (from the v5 build's generated IP; the Ettus tree is only read)
for ip in fifo_short_2clk fifo_4k_2clk; do
  [ -d $B/ip/$ip ] || cp -r /home/avgarde-imsi-2/MyAV/fpga-uhd-3.15/usrp3/top/x300/build-ip/xc7k410tffg900-2/$ip $B/ip/; done
cerr=""
bash $B/comp61.sh g1 1 || cerr="$cerr g1"
FIFOIP=1 bash $B/comp61.sh g1ip 1 || cerr="$cerr g1ip"
rm -rf $B/mut; $PY -I $F/scripts/mutants61.py $B/mut > $RES/mutants.txt
grep -q BADMUT $RES/mutants.txt && cerr="$cerr $(grep BADMUT $RES/mutants.txt | tr '\n' ' ')"
for m in $(grep -v BADMUT $RES/mutants.txt | awk '{print $1}'); do   # one at a time: xvlog writes shared files in build/
  bash $B/comp61.sh m_$m 1 $B/mut/$m.v > /dev/null 2>&1 || echo $m >> $RES/mut_compile_fail.txt; done
[ -s $RES/mut_compile_fail.txt ] && cerr="$cerr mutants: $(tr '\n' ' ' < $RES/mut_compile_fail.txt)"
nw=$(grep -h "^WARNING" $B/xvlog_g1.log $B/xelab_g1.log | grep -c "noc_block_channelizer_v6\|v6_sync\|v6_lane\|v6_raw_pkt\|v6_dbfs_code\|v6_chan_pkt_gate")
nm=$(grep -vc BADMUT $RES/mutants.txt)
[ -z "$cerr" ] && [ "$nw" = 0 ] && ok "compile: bench, bench with the real FIFO IP netlists and $nm mutants build; no warning in a v6 file" \
  || bad "compile:$cerr; warnings in v6 files $nw"

# ---------------------------------------------------------------- 2. scenarios
SCNS="regs df flags1 flags2 fault bp clr rst bcast tap mode"
for s in $SCNS; do $G gen --scn $s --dir $RES/s/$s > /dev/null || bad "gen $s"; done
$G gen --scn clr --dir $RES/ip/clr > /dev/null
( ls -d $RES/s/*/ | par "bash $B/runscn61.sh g1 {}" $NP; bash $B/runscn61.sh g1ip $RES/ip/clr )
n=0; nc=0; badl=""
for d in $RES/s/*/ $RES/ip/clr/; do
  n=$((n+1)); nc=$((nc + $(grep -c '^PASS' $d/check.txt)))
  res $d || badl="$badl ${d#$RES/}: $(grep '^FAIL' $d/check.txt | head -2 | cut -c1-200 | tr '\n' ';')"
done
[ -z "$badl" ] && ok "scenarios: all $n PASS ($nc checks: identity + constants, every register field + the value at the lane / controller ports, unknown addresses, flags made 1 and 0, T rules, shadows, faults, tap broadcast + collision, end-to-end DF pairs (core input == model, every CHDR packet == the core beats, header fields, release edge), back-pressure, clears (also on the real FIFO IP), reset of both clocks)" \
  || bad "scenarios:$badl"
L1=$(grep -h "clr_fifo_reset" $RES/s/clr/check.txt | grep -o "emptied it \[[0-9]*\]" | grep -o "[0-9]*")
L2=$(grep -h "clr_fifo_reset" $RES/ip/clr/check.txt | grep -o "emptied it \[[0-9]*\]" | grep -o "[0-9]*")
note "INFO  clear on an IDLE lane with an old packet inside the deframer: its FIFO reset emptied it ${L1:-?} clocks after clear_tx_seqnum (Ettus behavioural FIFO), ${L2:-?} (real FIFO IP netlists); the hold is 64"

# ---------------------------------------------------------------- 3. XML
$PY -I $F/scripts/check_xml.py > $RES/xml.txt 2>&1 && xok=1 || xok=0
xneg=1; for m in nocid_v5 armaddr; do $PY -I $F/scripts/check_xml.py $B/mut/$m.v > $RES/xml_$m.txt 2>&1 && xneg=0; done
[ $xok = 1 ] && [ $xneg = 1 ] && ok "block XML: id == NOC_ID, all $(grep -o '[0-9]* RTL registers' $RES/xml.txt) == the RTL, blockname without a trailing digit, no <arg> actions; the check FAILS on mutants nocid_v5 and armaddr" \
  || bad "block XML: check $xok, negative controls $xneg"

# ---------------------------------------------------------------- 4. mutants
mkdir -p $RES/mut
while read m s; do $G gen --scn $s --dir $RES/mut/$m > /dev/null; done < <(grep -v BADMUT $RES/mutants.txt)
grep -v BADMUT $RES/mutants.txt | awk '{print $1}' | par "bash $B/runscn61.sh m_{} $RES/mut/{}" $NP
missed=""; nmc=0
while read m s; do
  d=$RES/mut/$m
  if grep -q "^RESULT FAIL" $d/check.txt && grep "^FAIL" $d/check.txt | grep -vq "^FAIL finish"; then
    nmc=$((nmc+1)); note "      mutant $m ($s): $(grep '^FAIL' $d/check.txt | grep -v '^FAIL finish' | head -1 | cut -c1-150)"
  else missed="$missed $m"; fi
done < <(grep -v BADMUT $RES/mutants.txt)
[ -z "$missed" ] && ok "mutants: all $nmc caught by a real check failure in their scenario" || bad "mutants NOT caught:$missed"

# ---------------------------------------------------------------- 5. OOC
if [ "${1:-}" = ooc ]; then
  ( cd $B && vivado -mode batch -nojournal -log $RES/ooc.log -source $F/scripts/run_ooc.tcl -tclargs $RES/ooc > /dev/null 2>&1 )
  L=$(grep "^OOC_DONE wns=[-0-9]" $RES/ooc.log | tail -1)
  wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
  unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock|There are [1-9][0-9]* pins that are not constrained for maximum delay" $RES/ooc/check_timing.rpt 2>/dev/null | head -2)
  [ -s $RES/ooc/check_timing.rpt ] || unc="check_timing.rpt missing"
  util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $RES/ooc/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); gsub(/ /,"",$3)} !seen[$2]++ {printf "%s %s, ", $2, $3}')
  r6849=$(grep -c "Synth 8-6849" $RES/ooc.log 2>/dev/null)
  if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ] && [ "${r6849:-1}" = 0 ]; then
    ok "OOC noc_block_channelizer_v6 (ce_clk 214.286 + bus_clk 187.5 MHz asynchronous, every port timed, X310 strategy): WNS $wns ns, WHS $whs ns; $util no Synth 8-6849"
  else bad "OOC: wns=$wns whs=$whs ${unc:-} 8-6849=$r6849 (results/$STAMP/ooc)"; fi
fi
for r in $(find $RES -name RETRY.txt | sort); do note "RETRY ${r#$RES/}: $(tr '\n' ' ' < $r | cut -c1-700)"; done
note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
