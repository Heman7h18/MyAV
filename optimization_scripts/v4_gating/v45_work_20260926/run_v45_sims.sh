#!/usr/bin/env bash
# v4.5 simulation rebuild + run, written 2026-09-26 for the Monday restart. NOT RUN YET.
# The original compiled sim database lived in /tmp (lost at power-off); this recreates it
# under ~/MyAV/v45_simbuild. Usage:
#   bash run_v45_sims.sh unit        # gate unit suite (6 runs + buggy control), ~5 min
#   bash run_v45_sims.sh build       # compile + elaborate full-core snapshots, ~5 min
#   bash run_v45_sims.sh v3hold      # THE PENDING EXPERIMENT (see README), 4 runs, ~1-2 h
#   bash run_v45_sims.sh fullcore    # round 6 again: 5 BP modes + forced-stall control, ~2 h
# LESSON (2026-09-26): always compile with -work xil_defaultlib. Rounds 4/5 compiled into the
# default 'work' library while xelab read a stale xil_defaultlib and silently ran v4.4.
set -e
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
W=/home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926
G=/home/avgarde/MyAV/optimization_scripts/v4_gating
T=/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer
B=/home/avgarde/MyAV/v45_simbuild
mkdir -p $B; cd $B

case "$1" in
unit)
  run() { D=$B/unit_$1; rm -rf $D; mkdir -p $D; cd $D
    xvlog $2 $G/tb_gate_unit.v > xvlog.out 2>&1
    xelab --relax -debug off -generic_top OUTF="$D/out.txt" -generic_top EVF="$D/ev.txt" \
          -generic_top BP=$3 -generic_top HOLD=$4 tb_gate_unit -s snap > xelab.out 2>&1
    xsim snap -R > xsim.out 2>&1
    { echo "== $1"; grep "GATE UNIT" xsim.out; python3 $G/chk_gate_unit.py out.txt ev.txt; } > res.txt; }
  for bp in 0 1 2; do run n_bp$bp $G/chan_pkt_gate.v $bp 0 & run h_bp$bp $G/chan_pkt_gate.v $bp 1 & done
  run BUG_h_bp2 $W/chan_pkt_gate_BUGGY_pocc.v 2 1 &
  wait; cat $B/unit_*/res.txt | grep -E "==|GATE UNIT|FAIL|VERDICT" ;;
build)
  cp $W/sim_inputs/* $B/
  xvhdl --relax -work xil_defaultlib $T/ip/xfft/sim/xfft.vhd > xvhdl.out 2>&1
  xvlog --relax -work xil_defaultlib $(cat files.txt) glbl.v > xvlog.out 2>&1
  xvlog --relax -sv -work xil_defaultlib $G/tb_v4_core.v $W/tb_v3hold.v > xvlog_tb.out 2>&1
  LIBS=$(cat xelab_ip_libs.txt)
  xelab --relax --mt 8 --debug off $LIBS -generic_top STIM="$B/v4_core_stim.hex" -s snap_v46 xil_defaultlib.tb_v4_core xil_defaultlib.glbl > xelab_v46.out 2>&1
  xelab --relax --mt 8 --debug off $LIBS -generic_top STIM="$B/v4_core_stim.hex" -s snap_v3h xil_defaultlib.tb_v3hold xil_defaultlib.glbl > xelab_v3h.out 2>&1
  grep -il error *.out || echo "build OK" ;;
lockbuild)
  # 2026-09-28: lockstep reference TB (u_ref fed exactly what u_gd accepted, same cycles)
  xvlog --relax -sv -work xil_defaultlib $W/tb_v4_core_lockstep.v > xvlog_lock.out 2>&1
  LIBS=$(cat xelab_ip_libs.txt)
  xelab --relax --mt 8 --debug off $LIBS -generic_top STIM="$B/v4_core_stim.hex" -s snap_lock xil_defaultlib.tb_v4_lock xil_defaultlib.glbl > xelab_lock.out 2>&1
  grep -il error xvlog_lock.out xelab_lock.out || echo "lockstep build OK" ;;
lockstep)
  R=$B/lockstep; mkdir -p $R
  go() { D=$R/$1; rm -rf $D; mkdir -p $D/xsim.dir; cp -r $B/xsim.dir/snap_lock $D/xsim.dir/; cp $B/xsim.ini $D/ 2>/dev/null || true
         ( cd $D && xsim snap_lock -testplusarg BP=$2 -testplusarg DIR=$D $3 -runall > xsim.out 2>&1 ); }
  for bp in 0 1 2 3 4; do go run_bp$bp $bp "" & done
  go ctl_fstall 0 "-testplusarg FSTALL=30000" &      # negative control: MUST fail
  wait
  for d in $R/*/; do python3 $W/chk_lockstep.py $d $B/v4_core_sched.json | grep -E "==|FAIL|VERDICT"; done ;;
v3hold|fullcore)
  # v3hold: only the FIRST check line matters (downselect records vs reference); the packet
  # checks fail by design there because the second DUT is ungated v3.
  if [ "$1" = v3hold ]; then SNAP=snap_v3h; else SNAP=snap_v46; fi
  R=$B/$1; mkdir -p $R
  go() { D=$R/$1; rm -rf $D; mkdir -p $D/xsim.dir; cp -r $B/xsim.dir/$SNAP $D/xsim.dir/; cp $B/xsim.ini $D/ 2>/dev/null || true
         ( cd $D && xsim $SNAP -testplusarg BP=$2 -testplusarg DIR=$D $3 -runall > xsim.out 2>&1 ); }
  if [ "$1" = v3hold ]; then for bp in 1 2 3 4; do go bp$bp $bp "" & done
  else for bp in 0 1 2 3 4; do go run_bp$bp $bp "" & done; go ctl_fstall 0 "-testplusarg FSTALL=30000" & fi
  wait
  for d in $R/*/; do python3 $G/chk_v4_core.py $d $B/v4_core_sched.json | grep -E "==|FAIL|VERDICT|mismatched"; done ;;
*) echo "usage: $0 unit|build|v3hold|fullcore|lockbuild|lockstep"; exit 1 ;;
esac
