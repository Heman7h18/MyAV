# v6 block 1 -- Vivado project for fft4 (sources, OOC constraint, simulation set, synthesis + implementation runs).
# Creates v6/rtl/fft4/project/v6_fft4.xpr. Start it from a terminal:
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   vivado -mode gui -source ~/MyAV/v6/rtl/fft4/scripts/create_project.tcl
# (or batch: vivado -mode batch -source ...). Needs data/stim_gui.hex (scripts/run_fft4.sh makes it).
set F [file normalize [file dirname [info script]]/..]
if {![file exists $F/data/stim_gui.hex]} { error "data/stim_gui.hex missing: run scripts/run_fft4.sh first" }
create_project v6_fft4 $F/project -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]

# design source + constraint
add_files -norecurse $F/src/fft4.v
set_property top fft4 [get_filesets sources_1]
add_files -fileset constrs_1 -norecurse $F/constr/fft4_ooc.xdc
# out-of-context: fft4 is a block inside the channelizer, no I/O buffers
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} -objects [get_runs synth_1]

# simulation set: the testbench, random output stalls, 1000 frames
set fs [get_filesets sim_1]
add_files -fileset $fs -norecurse $F/tb/tb_fft4.v
set_property top tb_fft4 $fs
set_property top_lib xil_defaultlib $fs
file mkdir $F/results/gui
set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
set_property -name {xsim.simulate.custom_tcl} -value $F/scripts/wave_fft4.tcl -objects $fs
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg STIM=$F/data/stim_gui.hex -testplusarg OUT=$F/results/gui/out.txt -testplusarg NW=4000 -testplusarg VMODE=0 -testplusarg RMODE=1 -testplusarg SEED=3" \
    -objects $fs
update_compile_order -fileset sources_1
update_compile_order -fileset $fs
puts "v6_fft4 project ready: sources_1 = fft4.v, constrs_1 = fft4_ooc.xdc (214.286 MHz), sim_1 = tb_fft4"
