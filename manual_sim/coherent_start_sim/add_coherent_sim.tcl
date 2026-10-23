# Adds two simulation sets for tb_coherent_start to the open x310_v5 project:
#   sim_coherent_radio : PART A only (the 4 radio channels' timed start)            ~1-2 min of simulation
#   sim_coherent       : PART A + PART B (also the 4 channelizers, the real core)  ~20 min of simulation
# and makes sim_coherent_radio the active one. Run once, in the Vivado Tcl console, with x310_v5.xpr open:
#   source /home/avgarde/MyAV/manual_sim/coherent_start_sim/add_coherent_sim.tcl
# Design sources (timekeeper, rx_control_gen3, chan_top_2x_gated, xfft IP ...) come from sources_1 -- the same files
# the v5 image is built from. Only the testbench is added; nothing else in the project changes.
set tb /home/avgarde/MyAV/manual_sim/coherent_start_sim/tb_coherent_start.v
foreach {name args} {sim_coherent_radio {-testplusarg PARTA_ONLY} sim_coherent {-testplusarg GO_DELAY=200}} {
  if {[llength [get_filesets -quiet $name]] == 0} { create_fileset -simset $name }
  set fs [get_filesets $name]
  if {[llength [get_files -quiet -of_objects $fs $tb]] == 0} { add_files -fileset $fs -norecurse $tb }
  set_property file_type SystemVerilog [get_files -of_objects $fs $tb]
  set_property top tb_coherent_start $fs
  set_property top_lib xil_defaultlib $fs
  set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
  set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
  set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
  set_property -name {xsim.simulate.xsim.more_options} -value $args -objects $fs
  update_compile_order -fileset $fs
}
current_fileset -simset [get_filesets sim_coherent_radio]
puts "sim_coherent_radio (active) and sim_coherent ready. Next: Flow Navigator > SIMULATION > Run Simulation > Run Behavioral Simulation"
