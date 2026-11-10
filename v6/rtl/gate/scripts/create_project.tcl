# v6 block 4 -- Vivado project for the 1:4 core WITH the M = 4 detector and packet gate (v6_chan_top, GATING = 1).
# Creates v6/rtl/gate/project/v6_gate.xpr:
#   sources_1 : v6_chan_top (top, GATING = 1 = default), v6_chan_activity_det, v6_chan_pkt_gate (src/), fft4, v6_pfb_2x +
#               v6_mem_ctrl_pfb + v6_tap_rom_m4, the unchanged theseus modules (core/scripts/files_theseus.txt, read in
#               place); synthesis out-of-context, core/constr/v6_core_ooc.xdc (every port timed at 214.286 MHz)
#   sim_1     : tb/tb_core_gated.v -- the whole core, tones ramped on / off (data/core4r.hex), detector live, packets out
#               (wave_gate.tcl); about 9 minutes of simulation
#   sim_unit  : tb/tb_v6_gate.v    -- the gate alone, the frame-keyed schedule (masks, fcaps, releases, errors, resets)
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh ; vivado -mode gui -source ~/MyAV/v6/rtl/gate/scripts/create_project.tcl
set F    [file normalize [file dirname [info script]]/..]
set MYAV [file normalize $F/../../..]
set C    $MYAV/v6/rtl/core
set R    $MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
if {$argc > 0} { set P [lindex $argv 0] } else { set P $F/project }
create_project v6_gate $P -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]
set P6 $MYAV/v6/rtl/pfb/src
set src [list $C/src/v6_chan_top.v $F/src/v6_chan_activity_det.v $F/src/v6_chan_pkt_gate.v \
              $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v]
set fh [open $C/scripts/files_theseus.txt r]
foreach l [split [read $fh] "\n"] { if {$l ne "" && [string index $l 0] ne "#"} { lappend src $R/$l.v } }
close $fh
add_files -norecurse $src
set_property top v6_chan_top [get_filesets sources_1]
add_files -fileset constrs_1 -norecurse $C/constr/v6_core_ooc.xdc
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} -objects [get_runs synth_1]
file mkdir $F/results/gui
# sim_1: the whole core
set fs [get_filesets sim_1]
add_files -fileset $fs -norecurse $F/tb/tb_core_gated.v
set_property top tb_core_gated $fs
set_property top_lib xil_defaultlib $fs
set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
set_property -name {xsim.simulate.custom_tcl} -value $F/scripts/wave_gate.tcl -objects $fs
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg STIM=$F/data/core4r.hex -testplusarg EV=$F/results/gui/ev.txt -testplusarg OUT=$F/results/gui/out.txt -testplusarg MLOG=$F/results/gui/mask.txt -testplusarg NS=37000" \
    -objects $fs
# sim_unit: the gate alone
create_fileset -simset sim_unit
set fu [get_filesets sim_unit]
add_files -fileset $fu -norecurse [list $F/src/v6_chan_pkt_gate.v $F/tb/tb_v6_gate.v]
set_property top tb_v6_gate $fu
set_property top_lib xil_defaultlib $fu
set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fu
set_property -name {xsim.simulate.runtime} -value {all} -objects $fu
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg EV=$F/results/gui/unit_ev.txt -testplusarg OUT=$F/results/gui/unit_out.txt -testplusarg NF=6000" -objects $fu
update_compile_order -fileset sources_1
update_compile_order -fileset $fs
current_fileset -simset $fs
puts "v6_gate project ready: sources_1 top = v6_chan_top (GATING = 1), sim_1 = tb_core_gated, sim_unit = tb_v6_gate"
