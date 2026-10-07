#!/bin/bash
# run_antsw_tests.sh -- offline evidence for live antenna selection: GNU Radio 3.8 -> antsw_host ->
# FPGA (fp_uart_x300 + stock db_control) -> SN74LV8153 model. Touches NO hardware: antsw_host runs
# only with --sim (no device), every command line that would open a device is excluded.
#   A  build antsw_host (no warnings outside UHD headers) + unit tests of antsw.hpp (plain, ASan/UBSan)
#   B  rejected command lines (exit 2), ZMQ port clash (exit 4)
#   C  ZMQ protocol, events, deadlines, literal trace, state file + resend      (test_antsw_sim.py)
#   D  GNU Radio 3.8: committed .grc/.py == regenerated; the real flowgraph (Qt offscreen) drives
#      the host; GRC-editor-style evaluation sends nothing
#   E  xsim: every host trace replayed through the RTL (tb_fp_uart_x300.v) -> chip model == host;
#      data pin moved to Data[1] at run time (also across a radio reset); negative controls that MUST
#      fail (trace mutations and RTL mutants of fp_uart_x300)
# Logs: fp_uart/host/results/<stamp>/ ; SUMMARY.txt. Exit 0 = every expectation met.
set -u
cd "$(dirname "$0")/../.."
ROOT=$PWD; F=$ROOT/fp_uart; H=$F/host; G=$F/grc
R=/home/avgarde/miniconda3/envs/rfnoc3; P=$R/bin/python
E=$ROOT/fpga-uhd-3.15/usrp3/lib
OUT=$H/results/$(date +%Y%m%d_%H%M%S); W=$OUT/work; mkdir -p $W
SUM=$OUT/SUMMARY.txt; bad=0
say() { echo "$*" | tee -a $SUM; }
expect() { if [ "$2" = "$3" ]; then say "  PASS  $1"; else say "  FAIL  $1 (exit $3, wanted $2)"; bad=1; fi; }
# run a python test mode: its exit code decides, its last log line is the label (rc captured FIRST)
pyt() { local log=$1; shift; "$@" > $log 2>&1; local rc=$?; expect "$(tail -1 $log)" 0 $rc; }
say "antsw offline tests, $(date '+%F %T'), tree $(git rev-parse --short HEAD 2>/dev/null)"
for f in $H/antsw.hpp $H/antsw_host.cpp $G/antsw_client.py $F/rtl/fp_uart_tx.v $F/rtl/fp_uart_x300.v $F/tb/tb_fp_uart_x300.v $F/tb/lv8153_model.v; do
    say "  md5 $(md5sum $f | cut -c1-8)  $(basename $f)"; done

say "== A  build + unit tests"
g++ -std=c++14 -O2 -Wall -Wextra $H/antsw_host.cpp -o $H/antsw_host -I$R/include -L$R/lib -luhd -lboost_system -lzmq \
    -lpthread -Wl,-rpath,$R/lib > $OUT/a_build.log 2>&1; expect "build antsw_host" 0 $?
grep -E "warning" $OUT/a_build.log | grep -v "envs/rfnoc3/include" > /dev/null && { say "  FAIL  antsw_host has warnings"; bad=1; }
g++ -std=c++14 -O2 -Wall -Wextra -Werror $H/test_antsw.cpp -o $W/test_antsw > $OUT/a_unit_build.log 2>&1 && $W/test_antsw > $OUT/a_unit.log 2>&1
rc=$?; expect "unit: $(tail -1 $OUT/a_unit.log)" 0 $rc
g++ -std=c++14 -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all $H/test_antsw.cpp -o $W/test_antsw_san > /dev/null 2>&1 \
    && $W/test_antsw_san > $OUT/a_unit_san.log 2>&1; rc=$?; expect "unit under ASan/UBSan: $(tail -1 $OUT/a_unit_san.log)" 0 $rc

say "== B  command line (only lines rejected BEFORE any device open) + port clash"
while IFS= read -r args; do
    [ -z "$args" ] && continue
    timeout 20 $H/antsw_host $args > $W/arg.log 2>&1; rc=$?
    grep -q "UHD\|X300\|claim" $W/arg.log && { say "  FAIL  [$args] reached UHD -- must be rejected first"; bad=1; continue; }
    expect "rejected: $args -> $(head -1 $W/arg.log | cut -c1-70)" 2 $rc
done <<'EOF'
--pin 12
--pin -1
--baud 115200
--baud 1999
--chip-addr 8
--ctl-port 5570 --meta-port 5570
--ctl-port 80
--frobnicate
--pin
EOF
$H/antsw_host --sim $W/clash1.txt --ctl-port 5600 --meta-port 5601 > $W/clash1.log 2>&1 & C1=$!; sleep 0.7
timeout 20 $H/antsw_host --sim $W/clash2.txt --ctl-port 5600 --meta-port 5602 > $W/clash2.log 2>&1; expect "second host on a busy port -> exit 4" 4 $?
kill -INT $C1; wait $C1

say "== C  protocol / events / deadlines / literal trace / state + resend"
cd $W
HB=$H/antsw_host
pyt $OUT/c_protocol.log $P $H/test_antsw_sim.py protocol $HB $W/t_proto.txt $W/state.txt 5610
pyt $OUT/c_resend.log   $P $H/test_antsw_sim.py resend $HB $W/t_resend.txt $W/state.txt 5610
pyt $OUT/c_rawsend.log  $P $H/test_antsw_sim.py rawsend $HB $W/t_raw.txt $W/state_raw.txt 5610
pyt $OUT/c_reset.log    $P $H/test_antsw_sim.py reset $HB $W/t_reset.txt 5610
$H/antsw_host --sim $W/t_pin1.txt --pin 1 --ctl-port 5612 --meta-port 5613 > $W/pin1.log 2>&1 & C2=$!; sleep 0.7
for c in "ant 2" "ant 7" "ant none" "ant 4"; do $P $H/antsw_cli.py --addr tcp://127.0.0.1:5612 $c >> $OUT/c_pin1.log 2>&1; done
kill -INT $C2; wait $C2
grep -q "W fc 00000011" $W/t_pin1.txt && grep -q "DB-15 pin 3" $W/pin1.log; expect "--pin 1: pin register 0x11, DB-15 pin 3" 0 $?
# run-time pin + radio reset: the moved pin must stay owned (and high) through the reset
$H/antsw_host --sim $W/t_pin1reset.txt --pin 1 --sim-reset-after 2 --ctl-port 5612 --meta-port 5613 > $W/pin1reset.log 2>&1 & C3=$!; sleep 0.7
for c in "ant 2" "ant 7" "ant none" "ant 4"; do $P $H/antsw_cli.py --addr tcp://127.0.0.1:5612 $c >> $OUT/c_pin1reset.log 2>&1; done
kill -INT $C3; wait $C3
[ "$(grep -c '^R$' $W/t_pin1reset.txt)" = 1 ] && [ "$(grep -c '^W fc 00000011$' $W/t_pin1reset.txt)" = 2 ] && grep -q "bring-up again" $W/pin1reset.log
expect "--pin 1 + radio reset: one reset, bring-up again, pin register rewritten 0x11" 0 $?
# the image's instance must match what the TB simulates (one default pin everywhere)
XC=$ROOT/fpga-uhd-3.15/usrp3/top/x300/x300_core.v
grep -q "fp_uart_x300 #(.SR_BASE(8'd248), .SR_PIN(8'd252), .RB_ADDR(8'd24), .DEFAULT_PIN(4'd3), .DEFAULT_OWN(1)) fp_uart_x300_i" $XC \
  && grep -q "fp_uart_x300 #(.SR_BASE(8'd248), .SR_PIN(8'd252), .RB_ADDR(8'd24), .DEFAULT_PIN(4'd3), .DEFAULT_OWN(1), .MUTANT(MUTANT)) dut" $F/tb/tb_fp_uart_x300.v \
  && grep -q "int pin = 3," $H/antsw_host.cpp
expect "x300_core.v instance parameters == the TB's == host default pin 3" 0 $?
say "  md5 $(md5sum $XC | cut -c1-8)  x300_core.v   md5 $(md5sum $ROOT/fpga-uhd-3.15/usrp3/top/x300/Makefile.x300.inc | cut -c1-8)  Makefile.x300.inc"

say "== D  GNU Radio 3.8 flowgraph"
mkdir -p $W/grc && cp $G/antsw_client.py $G/build_antenna_select.py $W/grc/
( cd $W/grc && $P build_antenna_select.py && $R/bin/grcc antenna_select.grc -o . ) > $OUT/d_build.log 2>&1; expect "generate + grcc 3.8 compile" 0 $?
for f in antenna_select.grc antenna_select.py antsw.py; do cmp -s $W/grc/$f $G/$f; expect "committed $f == freshly generated" 0 $?; done
QT_QPA_PLATFORM=offscreen pyt $OUT/d_grc.log timeout 120 $P $H/test_antsw_sim.py grc $HB $W/t_grc.txt 5614 $G
pyt $OUT/d_editor.log timeout 60 $P $H/test_antsw_sim.py editor $HB $W/t_editor.txt 5616 $G
say "   harness self-check (must FAIL): a python test that crashes is not a PASS"
$P -c "raise SystemExit(3)" > $W/neg_harness.log 2>&1; rc=$?; [ $rc -ne 0 ]; expect "crashing test mode reports exit $rc" 0 $?

say "== E  xsim: host traces through fp_uart_x300 + stock db_control + pins + LV8153 model"
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null
cd $W
xvlog -work xil_defaultlib $F/rtl/fp_uart_tx.v $F/rtl/fp_uart_x300.v $F/tb/lv8153_model.v $F/tb/tb_fp_uart_x300.v \
      $E/control/setting_reg.v $E/control/gpio_atr.v $E/control/gpio_atr_io.v $E/radio/db_control.v \
      $E/control/simple_spi_core.v > $OUT/e_xvlog.log 2>&1; expect "compile (stock db_control, gpio_atr, gpio_atr_io, setting_reg, simple_spi_core)" 0 $?
replay() {  # name trace txbit want [mutant]
    xelab -L xil_defaultlib --debug off --relax -generic_top "TRACE=$2" -generic_top TX_BIT=$3 -generic_top MUTANT=${5:-0} \
          xil_defaultlib.tb_fp_uart_x300 -s s_$1 > $W/xe_$1.log 2>&1 || { say "  FAIL  elaborate $1"; bad=1; return; }
    timeout 1800 xsim s_$1 -R > $OUT/e_$1.log 2>&1
    local v=$(grep -o "X300 VERDICT: [A-Z]*" $OUT/e_$1.log)
    local n=$(grep -c "X #" $OUT/e_$1.log)
    if [ "$v" = "X300 VERDICT: $4" ]; then say "  PASS  $1: $v as required ($n selections; $(grep -m1 'ERROR' $OUT/e_$1.log | cut -c1-80))"
    else say "  FAIL  $1: got '${v:-no verdict}', required $4"; bad=1; fi
}
replay proto  $W/t_proto.txt  3 PASS
replay resend $W/t_resend.txt 3 PASS
replay grc    $W/t_grc.txt    3 PASS
replay pin1   $W/t_pin1.txt   1 PASS
replay reset  $W/t_reset.txt  3 PASS
replay raw    $W/t_raw.txt    3 PASS
replay pin1reset $W/t_pin1reset.txt 1 PASS
say "   negative controls (must FAIL)"
awk '{ if ($1=="W" && $2=="fa" && !d) { $3="00000008"; d=1 } print }' $W/t_proto.txt > $W/n_byte.txt
replay neg_pair_byte_changed $W/n_byte.txt 3 FAIL
replay neg_wrong_pin $W/t_pin1.txt 3 FAIL
sed 's/^W fc 00000013$/W fc 00000003/' $W/t_proto.txt > $W/n_noown.txt
replay neg_pin_not_owned $W/n_noown.txt 3 FAIL
grep -v "^W f8 80005161$" $W/t_proto.txt > $W/n_noen.txt
replay neg_uart_not_enabled $W/n_noen.txt 3 FAIL
awk '{ if ($1=="R") seen=1; if (seen && $1=="W" && $2=="f8" && $3=="80005161") next; print }' $W/t_reset.txt > $W/n_noreup.txt
replay neg_no_reenable_after_reset $W/n_noreup.txt 3 FAIL
sed 's/^X 80$/X 40/' $W/t_proto.txt > $W/n_x.txt
replay neg_wrong_expectation $W/n_x.txt 3 FAIL
replay neg_rtl_pin_cleared_by_reset $W/t_pin1reset.txt 1 FAIL 1
replay neg_rtl_all_pins_outputs     $W/t_proto.txt     3 FAIL 2
replay neg_rtl_stock_outputs_lost   $W/t_proto.txt     3 FAIL 3
say "== RESULT: $([ $bad -eq 0 ] && echo 'ALL EXPECTATIONS MET' || echo 'FAILURES -- see above')"
cp $W/t_*.txt $OUT/ 2>/dev/null
rm -rf $W/xsim.dir $W/*.pb $W/*.jou $W/grc
exit $bad
