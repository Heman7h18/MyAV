#!/bin/bash
# v6 S2 -- burst cases (how CHDR packets reach the core): 364 samples back to back, then a gap.
#   GL=200 ~ 84 MS/s average input, GL=833 ~ 50 MS/s (364 x 4.29 clocks per packet period)
S=$(cd "$(dirname "$0")" && pwd); B=$S/build; PY=$HOME/miniforge3/envs/sdr_env/bin/python; NS=40000
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
RES=$S/results/burst_$(date +%Y%m%d_%H%M%S); mkdir -p $RES
for M in 16 4; do for GL in 200 833; do (
  D=$RES/m${M}_bl364_gl$GL; mkdir -p $D/xsim.dir; cp -r $B/xsim.dir/fast_m$M $D/xsim.dir/
  cd $D && xsim fast_m$M -R -testplusarg STIM=$S/gen/stim.hex -testplusarg OUT=$D/out.txt -testplusarg NS=$NS \
      -testplusarg BL=364 -testplusarg GL=$GL > xsim.log 2>&1
  grep "S2 " xsim.log > summary.txt
  $PY -I $S/chk_s2.py check --m $M --taps $S/gen/taps_m$M.npy --stim $S/gen/stim.hex --out out.txt --ns $NS > check.txt 2>&1
  rm -rf xsim.dir ) & done; done; wait
for d in $RES/m*; do echo "== $(basename $d)"; cat $d/summary.txt; grep "RESULT\|^   " $d/check.txt | head -8; done | tee $RES/ALL.txt
