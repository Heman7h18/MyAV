# v6 block 5 -- out-of-context synthesis + implementation of v6_resampler (non-project, nothing else touched).
#   vivado -mode batch -source scripts/run_ooc.tcl -tclargs <report dir>
set F [file normalize [file dirname [info script]]/..]
set d [lindex $argv 0]
file mkdir $d
read_verilog $F/src/v6_resampler.v
read_xdc $F/constr/v6_resamp_ooc.xdc
synth_design -top v6_resampler -part xc7k410tffg900-2 -mode out_of_context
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
