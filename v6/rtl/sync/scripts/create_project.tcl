# v6 block 6 -- Vivado project for the sync release (v6_sync_group = 4 x v6_lane + v6_sync_ctrl).
# Creates v6/rtl/sync/project/v6_sync.xpr:
#   sources_1 : v6_sync_group (top), v6_lane, v6_sync_lane, v6_sync_ctrl (src/), v6_resampler, the 1:4 core (v6_chan_top,
#               detector, gate, fft4, v6_pfb_2x ..., the unchanged theseus modules read in place); synthesis
#               out-of-context, constr/v6_sync_ooc.xdc (214.286 MHz, every port timed), implementation = the X310
#               image's strategy (build_x300.tcl:16-28)
#   sim_1     : tb/tb_sync.v with the scenario "df" (a DF pair: stale + untimed packets, tap load, one-edge release,
#               128-zero flush, packets out) generated into results/gui by model/gen_sync.py
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh ; vivado -mode batch -source ~/MyAV/v6/rtl/sync/scripts/create_project.tcl
set F    [file normalize [file dirname [info script]]/..]
set MYAV [file normalize $F/../../..]
set C    $MYAV/v6/rtl/core
set R    $MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
if {$argc > 0} { set P [lindex $argv 0] } else { set P $F/project }
# never overwrite an existing project (it may hold HemP's runs / settings): pass -tclargs <dir> force to replace it
if {[llength [glob -nocomplain $P/*.xpr]] && !($argc > 1 && [lindex $argv 1] eq "force")} {
    puts "ERROR: $P already holds a project -- not overwritten (add: -tclargs $P force)"; exit 1
}
create_project v6_sync $P -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]
set src [list $F/src/v6_sync_group.v $F/src/v6_lane.v $F/src/v6_sync_lane.v $F/src/v6_sync_ctrl.v \
              $MYAV/v6/rtl/resamp/src/v6_resampler.v $C/src/v6_chan_top.v \
              $MYAV/v6/rtl/gate/src/v6_chan_activity_det.v $MYAV/v6/rtl/gate/src/v6_chan_pkt_gate.v \
              $MYAV/v6/rtl/pfb/src/v6_pfb_2x.v $MYAV/v6/rtl/pfb/src/v6_mem_ctrl_pfb.v $MYAV/v6/rtl/pfb/src/v6_tap_rom_m4.v \
              $MYAV/v6/rtl/fft4/src/fft4.v]
set fh [open $C/scripts/files_theseus.txt r]
foreach l [split [read $fh] "\n"] { if {$l ne "" && [string index $l 0] ne "#"} { lappend src $R/$l.v } }
close $fh
add_files -norecurse $src
set_property top v6_sync_group [get_filesets sources_1]
add_files -fileset constrs_1 -norecurse $F/constr/v6_sync_ooc.xdc
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} -objects [get_runs synth_1]
set i [get_runs impl_1]
set_property STEPS.OPT_DESIGN.ARGS.DIRECTIVE NoBramPowerOpt $i
set_property STEPS.PLACE_DESIGN.ARGS.DIRECTIVE ExtraNetDelay_high $i
set_property STEPS.PHYS_OPT_DESIGN.IS_ENABLED true $i
set_property STEPS.PHYS_OPT_DESIGN.ARGS.DIRECTIVE AggressiveExplore $i
set_property STEPS.ROUTE_DESIGN.ARGS.DIRECTIVE Explore $i
set_property -name {STEPS.ROUTE_DESIGN.ARGS.MORE OPTIONS} -value {-tns_cleanup} -objects $i
set_property STEPS.POST_ROUTE_PHYS_OPT_DESIGN.IS_ENABLED true $i
set_property STEPS.POST_ROUTE_PHYS_OPT_DESIGN.ARGS.DIRECTIVE Explore $i
# the simulation's scenario files
set G $F/results/gui
file mkdir $G
exec $env(HOME)/miniforge3/envs/sdr_env/bin/python -I $F/model/gen_sync.py gen --scn df --dir $G
set fh [open $G/expect.json r]; regexp {"step": ([0-9]+)} [read $fh] -> step; close $fh
set fs [get_filesets sim_1]
add_files -fileset $fs -norecurse $F/tb/tb_sync.v
set_property top tb_sync $fs
set_property top_lib xil_defaultlib $fs
set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
set_property -name {xsim.simulate.custom_tcl} -value $F/scripts/wave_sync.tcl -objects $fs
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg SCRIPT=$G/script.txt -testplusarg STIM=$G/stim.hex -testplusarg TAPS=$G/taps.hex -testplusarg STEP=$step -testplusarg OUT=$G/log" \
    -objects $fs
update_compile_order -fileset sources_1
update_compile_order -fileset $fs
puts "v6_sync project ready: sources_1 top = v6_sync_group, sim_1 = tb_sync (scenario df in results/gui)"
