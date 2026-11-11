# v6 block 5 -- Vivado project for the resampler (v6_resampler).
# Creates v6/rtl/resamp/project/v6_resamp.xpr:
#   sources_1 : v6_resampler (src/); synthesis out-of-context, constr/v6_resamp_ooc.xdc (214.286 MHz, every port timed)
#   sim_1     : tb/tb_resamp.v -- two lanes fed the same input (r = 0.765, 20,000 samples, lane A 1 sample / 2 clocks,
#               lane B 1 / 3), the taps loaded through the tap port; data/ comes from the gate (scripts/run_resamp.sh)
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh ; vivado -mode batch -source ~/MyAV/v6/rtl/resamp/scripts/create_project.tcl
set F [file normalize [file dirname [info script]]/..]
if {$argc > 0} { set P [lindex $argv 0] } else { set P $F/project }
# never overwrite an existing project (it may hold HemP's runs / settings): pass -tclargs <dir> force to replace it
if {[llength [glob -nocomplain $P/*.xpr]] && !($argc > 1 && [lindex $argv 1] eq "force")} {
    puts "ERROR: $P already holds a project -- not overwritten (add: -tclargs $P force)"; exit 1
}
create_project v6_resamp $P -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]
add_files -norecurse $F/src/v6_resampler.v
set_property top v6_resampler [get_filesets sources_1]
add_files -fileset constrs_1 -norecurse $F/constr/v6_resamp_ooc.xdc
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} -objects [get_runs synth_1]
set fh [open $F/data/step_0.765.txt r]; regexp {step ([0-9]+)} [read $fh] -> step; close $fh
file mkdir $F/results/gui
set fs [get_filesets sim_1]
add_files -fileset $fs -norecurse $F/tb/tb_resamp.v
set_property top tb_resamp $fs
set_property top_lib xil_defaultlib $fs
set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
set_property -name {xsim.simulate.custom_tcl} -value $F/scripts/wave_resamp.tcl -objects $fs
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg STIM=$F/data/mix_0.765.hex -testplusarg TAPS=$F/data/taps_0.765.hex -testplusarg STEP=$step -testplusarg NS=20000 -testplusarg OUTA=$F/results/gui/outa.txt -testplusarg OUTB=$F/results/gui/outb.txt" \
    -objects $fs
update_compile_order -fileset sources_1
update_compile_order -fileset $fs
puts "v6_resamp project ready: sources_1 top = v6_resampler, sim_1 = tb_resamp (r 0.765)"
