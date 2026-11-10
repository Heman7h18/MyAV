# v6 block 3 -- out-of-context synthesis + implementation of v6_chan_top in the project (runs show in the GUI).
#   vivado -mode batch -source scripts/run_ooc.tcl [-tclargs <report dir>]   (after create_project.tcl)
set F [file normalize [file dirname [info script]]/..]
# arguments: [<project .xpr> [<report dir>]] (default: the GUI project in project/)
if {$argc > 0} { open_project [lindex $argv 0] } else { open_project $F/project/v6_core.xpr }
reset_run synth_1
launch_runs synth_1 -jobs 4
wait_on_run synth_1
launch_runs impl_1 -jobs 4
wait_on_run impl_1
open_run impl_1
if {$argc > 1} { set d [lindex $argv 1] } else { set d $F/results/ooc_[clock format [clock seconds] -format %Y%m%d_%H%M%S] }
file mkdir $d
report_timing_summary -max_paths 10 -file $d/timing_summary.rpt
report_utilization -file $d/utilization.rpt
report_timing -max_paths 5 -sort_by slack -file $d/worst_paths.rpt
check_timing -file $d/check_timing.rpt
puts "OOC_DONE wns=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] whs=[get_property SLACK [get_timing_paths -max_paths 1 -hold]] reports=$d"
