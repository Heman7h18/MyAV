#!/bin/bash
# v6.1 manual bench (2026-12-13): a Vivado GUI project of the 4-lane lane bench (tb_sync: 4 x lane = real resampler +
# channelizer core + packet gate + v6_sync_ctrl), one simulation set per scenario, waveforms added by waves61.tcl.
#   bash v61/manual/create_manual61.sh          -> v61/manual/project/v61_manual.xpr (refuses if it exists)
#   vivado v61/manual/project/v61_manual.xpr    -> Flow Navigator: pick a simulation set (Sources: "Simulation Sources"
#                                                  -> right click -> Make Active), SIMULATION -> Run Behavioral Simulation
# Scenarios (inputs generated here, outputs written next to them as log_o<lane>.txt etc.):
#   sim_sw4   all 4 lanes MON, mode switched 6 x on every lane (3 x at the same instant, 3 x staggered)
#   sim_aoa4  DF group of 4 lanes, a 5.8 GHz CW from az 137 on the AoA team's UCA, channel closes and reopens
#   sim_aoa4m the same with a modulated source
#   sim_df4   the block 6 DF scenario on 4 lanes (identical input, short)
# After a run: python3 v61/manual/pkt_table61.py v61/manual/scn/<scenario>   (packets per lane, lined up by W3)
set -eu
V=$(cd "$(dirname "$0")/.." && pwd); MYAV=$(cd "$V/../../.." && pwd); S6=$MYAV/v6/rtl/sync; M=$V/manual
PY=$HOME/miniforge3/envs/sdr_env/bin/python
[ -e $M/project ] && { echo "refused: $M/project exists (never overwritten; move it away first)"; exit 1; }
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
CORE=$(cat $S6/build/core_files.txt | sed "s#$MYAV/v6/rtl/gate/src/v6_chan_pkt_gate.v#$V/src/v6_chan_pkt_gate.v#")
RTL="$V/src/v6_sync_lane.v $S6/src/v6_sync_ctrl.v $V/src/v6_lane.v $V/src/v6_sync_group.v $MYAV/v6/rtl/resamp/src/v6_resampler.v $V/src/v6_dbfs_code.v $V/src/v6_raw_pkt.v"
mkdir -p $M/scn
declare -A ARGS=( [sw4]="--scn sw4 --cad 2,3,2,4 --swgap 7000" [aoa4]="--scn aoa4 --cad 2,3,2,3" [aoa4m]="--scn aoa4m --cad 2,3,2,3" [df4]="--scn df4" )
for s in sw4 aoa4 aoa4m df4; do
  rm -rf $M/scn/$s; $PY -I $V/model/gen_sync61.py gen --dir $M/scn/$s ${ARGS[$s]} > /dev/null
  # absolute paths: the GUI runs xsim in project/v61_manual.sim/<set>/behav/xsim
  sed -e "s#SCRIPT=#SCRIPT=$M/scn/$s/#; s#STIM=#STIM=$M/scn/$s/#; s#TAPS=#TAPS=$M/scn/$s/#; s#OUT=#OUT=$M/scn/$s/#" $M/scn/$s/plusargs.txt > $M/scn/$s/plusargs_abs.txt
done
{ echo "set files [list $RTL $CORE $V/tb/tb_sync61.v]"
  echo "set M $M"
  cat <<'TCL'
create_project v61_manual $M/project -part xc7k410tffg900-2
set_property target_language Verilog [current_project]
foreach s {sw4 aoa4 aoa4m df4} {
  set fs sim_$s
  create_fileset -simset $fs
  add_files -fileset $fs -norecurse $files
  set_property top tb_sync [get_filesets $fs]
  set_property top_lib xil_defaultlib [get_filesets $fs]
  set h [expr {[string match aoa* $s] ? 8 : 286}]
  set_property generic "GATING=1 HANG_TICKS=$h" [get_filesets $fs]
  set fp [open $M/scn/$s/plusargs_abs.txt r]; set pa [string trim [read $fp]]; close $fp
  set_property -name {xsim.simulate.xsim.more_options} -value $pa -objects [get_filesets $fs]
  set_property -name {xsim.simulate.custom_tcl} -value $M/waves61.tcl -objects [get_filesets $fs]
  set_property -name {xsim.simulate.runtime} -value {} -objects [get_filesets $fs]
  set_property -name {xsim.elaborate.debug_level} -value {typical} -objects [get_filesets $fs]
}
current_fileset -simset [get_filesets sim_sw4]
delete_fileset [get_filesets sim_1]
close_project
TCL
} > $M/create_manual61.tcl
cd $M && vivado -mode batch -nojournal -nolog -source create_manual61.tcl > create.log 2>&1 && echo "created $M/project/v61_manual.xpr" || { echo "FAILED, see $M/create.log"; tail -20 $M/create.log; }
