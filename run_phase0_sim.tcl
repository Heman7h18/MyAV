#-----------------------------------------------------------------------------
# Phase 0 -- batch xsim run of the 1:16 PFB channelizer on real captured RF.
#
# Usage (no GUI):
#   /tools/Xilinx/Vivado/2022.2/bin/vivado -mode batch -source run_phase0_sim.tcl
#
# Override the run length (default 600us):
#   ... -source run_phase0_sim.tcl -tclargs 4.5ms
#
# The testbench has no $finish, so the run length here is what sets the
# record count. Timing notes, measured on this design:
#   - data_enable asserts at 90us (tap-load window), so nothing comes out
#     before then.
#   - flow_ctrl is high 100ns of every 150ns (2/3 duty) and drives
#     m_axis_tready, so the output side is the bottleneck.
#   - grc_word_writer has ARRAY_LENGTH(1024), so chan_results.bin always
#     ends on a multiple of 1024 records; the tail is truncated.
#
# Stimulus / mask / output paths are hardcoded localparams at lines 42-44 of
# chan_top_2x_2048M_16iw_16ow_32tps_tb.v -- change them there, not here.
#-----------------------------------------------------------------------------

set runtime "600us"
if {$argc > 0} {
    set runtime [lindex $argv 0]
}

set proj   /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr
set simtop chan_top_2x_2048M_16iw_16ow_32tps_tb

puts "=========================================================="
puts "Phase 0 channelizer simulation"
puts "  project : $proj"
puts "  sim top : $simtop"
puts "  runtime : $runtime"
puts "=========================================================="

open_project $proj

set_property top     $simtop        [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
update_compile_order -fileset sim_1

# Batch behaviour: run for $runtime, and do not log every signal -- keeps the
# .wdb small and the run fast. We only care about the written .bin here.
set_property -name {xsim.simulate.runtime}         -value $runtime -objects [get_filesets sim_1]
set_property -name {xsim.simulate.log_all_signals} -value false    -objects [get_filesets sim_1]

puts "=== launching simulation ==="
launch_simulation

puts "=== simulation stopped at [current_time] ==="

close_sim
close_project
puts "=== done ==="
