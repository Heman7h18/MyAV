#!/bin/bash
# run_fp_uart_sims.sh -- batch xsim (Vivado 2018.3) for fp_uart_tx. Simulation only: builds no image.
#   bash fp_uart/sim/run_fp_uart_sims.sh            unit (all 256 values) + 11 mutants
#   bash fp_uart/sim/run_fp_uart_sims.sh quick      unit with QUICK=1, same otherwise
# Logs + SUMMARY.txt in fp_uart/sim/results/<stamp>/. Exit 0 = every expectation met:
#   the real design PASSES the unit testbench, and EVERY mutant FAILS for its expected reason.
# (The X310 integration -- fp_uart_x300 on Data[1] = DB-15 pin 3 -- is tested by
#  fp_uart/host/run_antsw_tests.sh with tb/tb_fp_uart_x300.v.)
set -u
cd "$(dirname "$0")/.."
ROOT=$PWD
E=/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/control     # stock Ettus RTL, compiled read-only
OUT=$ROOT/sim/results/$(date +%Y%m%d_%H%M%S); mkdir -p $OUT
SUM=$OUT/SUMMARY.txt; bad=0
QUICK=0; [ "${1:-}" = quick ] && QUICK=1
say() { echo "$*" | tee -a $SUM; }
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null
say "fp_uart sims $(date '+%F %T'), QUICK=$QUICK"
for f in rtl/fp_uart_tx.v tb/lv8153_model.v tb/tb_fp_uart_tx.v tb/exp_lv8153.vh sim/run_fp_uart_sims.sh; do say "  md5 $(md5sum $f | cut -c1-8)  $(basename $f)"; done

cd $OUT
# --relax: the Ettus-style RTL has no `timescale while the testbenches do (XSIM 43-4099)
xvlog -work xil_defaultlib -i $ROOT/tb $ROOT/rtl/fp_uart_tx.v $ROOT/tb/lv8153_model.v $ROOT/tb/tb_fp_uart_tx.v > xvlog.log 2>&1 \
    || { say "  FAIL  compile (see xvlog.log)"; exit 1; }

run_unit() {  # name mutant quick stop a5 want reason-substring
    xelab -L xil_defaultlib --debug off --relax -generic_top MUTANT=$2 -generic_top QUICK=$3 -generic_top STOP_ON_ERR=$4 \
          -generic_top MODEL_A5=$5 xil_defaultlib.tb_fp_uart_tx -s snap_$1 > xelab_$1.log 2>&1 || { say "  FAIL  elaborate $1"; bad=1; return; }
    local t0=$(date +%s)
    timeout 3600 xsim snap_$1 -R > sim_$1.log 2>&1
    local v=$(grep -o "TB VERDICT: [A-Z]*" sim_$1.log | head -1)
    local why=$(grep -m1 'ERROR' sim_$1.log | cut -c1-120)
    local dt=$(( $(date +%s) - t0 ))
    if [ "$v" != "TB VERDICT: $6" ]; then say "  FAIL  $1: got '${v:-no verdict}', required TB VERDICT: $6 (${dt}s) $why"; bad=1
    elif [ -n "$7" ] && ! echo "$why" | grep -q -- "$7"; then say "  FAIL  $1: failed for the WRONG reason (wanted '$7'): $why"; bad=1
    else say "  PASS  $1: $v as required (${dt}s)  $why"; fi
}

say "== unit testbench, real design"
run_unit real 0 $QUICK 0 1 PASS ""
grep -E "^\[.*\]   (S|final)|frames on the line|^chip " $OUT/sim_real.log >> $SUM
say "== mutants: each MUST fail, for its own reason (QUICK=1, stop at first error)"
run_unit mut1 1 1 1 1 FAIL "frame 0 is"                  # MSB first
run_unit mut2 2 1 1 1 FAIL "frame 0 is"                  # pair order swapped
run_unit mut3 3 1 1 1 FAIL "frame 48 is"                 # address bits reversed (first non-zero address, S2)
run_unit mut4 4 1 1 1 FAIL "line changed inside bit"     # bit one clock too long
run_unit mut5 5 1 1 1 FAIL "S1 spacing"                  # idle clock between entries
run_unit mut6 6 1 1 1 FAIL "stop bit is not 1"           # stop bit dropped
run_unit mut7 7 1 1 1 FAIL "S7 flush"                    # flush splits a pair
run_unit mut8 8 1 1 1 FAIL "frame 2 is"                  # decode ignores set_stb
run_unit mut9 9 1 1 1 FAIL "S6 push on pop"              # full-queue push refused on the pop clock
run_unit mut10 10 1 1 1 FAIL "S7c"                       # flush on frame 1's last clock drops frame 2
run_unit mut11 11 1 1 1 FAIL "line changed inside bit"   # frame 2 re-reads clks_per_bit (S7b)
say "== RESULT: $([ $bad -eq 0 ] && echo 'ALL EXPECTATIONS MET' || echo 'FAILURES -- see above')"
rm -rf xsim.dir/snap_* 2>/dev/null
exit $bad
