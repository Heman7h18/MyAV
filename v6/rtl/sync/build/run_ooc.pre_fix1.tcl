# v6 block 6 -- out-of-context synthesis + implementation of one block 6 top (non-project, nothing else touched).
#   vivado -mode batch -source scripts/run_ooc.tcl -tclargs <report dir> <top: v6_lane | v6_sync_ctrl>
set F [file normalize [file dirname [info script]]/..]
set d [lindex $argv 0]
set top [lindex $argv 1]
file mkdir $d
if {$top == "v6_lane"} {
    foreach f [split [string trim [read [open $F/build/core_files.txt]]]] { read_verilog $f }
    read_verilog [list $F/src/v6_sync_lane.v $F/src/v6_lane.v $F/../resamp/src/v6_resampler.v]
    # the core's xfft-free fft4 and theseus IP-free sources only; no .xci in the v6 core
} else {
    read_verilog $F/src/v6_sync_ctrl.v
}
read_xdc $F/constr/v6_sync_ooc.xdc
synth_design -top $top -part xc7k410tffg900-2 -mode out_of_context
report_utilization -file $d/utilization_synth.rpt
opt_design
place_design
phys_opt_design
route_design
report_timing_summary -max_paths 10 -file $d/timing_summary.rpt
report_utilization -file $d/utilization.rpt
report_timing -max_paths 5 -sort_by slack -file $d/worst_paths.rpt
check_timing -file $d/check_timing.rpt
puts "OOC_DONE wns=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] whs=[get_property SLACK [get_timing_paths -max_paths 1 -hold]] reports=$d"
