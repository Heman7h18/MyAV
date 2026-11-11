# v6 block 6 -- out-of-context synthesis + implementation of one block 6 top (non-project, nothing else touched).
#   vivado -mode batch -source scripts/run_ooc.tcl -tclargs <report dir> <top: v6_sync_group | v6_lane | v6_sync_ctrl>
# v6_sync_group (NL 4, the whole block 6) is the timing claim: the release loop between the controller and the
# lanes is register to register only inside it. The two sub-tops are kept for resource numbers only (their
# controller <-> lane ports are combinational in-to-out paths that a half-period port budget cannot model).
set F [file normalize [file dirname [info script]]/..]
set d [lindex $argv 0]
set top [lindex $argv 1]
file mkdir $d
if {$top == "v6_lane" || $top == "v6_sync_group"} {
    foreach f [regexp -all -inline {\S+} [read [open $F/build/core_files.txt]]] { read_verilog $f }
    read_verilog [list $F/src/v6_sync_lane.v $F/src/v6_lane.v $F/src/v6_sync_ctrl.v $F/src/v6_sync_group.v $F/../resamp/src/v6_resampler.v]
    # the core's xfft-free fft4 and theseus IP-free sources only; no .xci in the v6 core
} else {
    read_verilog $F/src/v6_sync_ctrl.v
}
read_xdc $F/constr/v6_sync_ooc.xdc
synth_design -top $top -part xc7k410tffg900-2 -mode out_of_context
report_utilization -file $d/utilization_synth.rpt
# the X310 image's implementation strategy (fpga-uhd-3.15/usrp3/top/x300/build_x300.tcl:16-28)
opt_design -directive NoBramPowerOpt
place_design -directive ExtraNetDelay_high
phys_opt_design -directive AggressiveExplore
route_design -directive Explore -tns_cleanup
phys_opt_design -directive Explore
report_timing_summary -max_paths 10 -file $d/timing_summary.rpt
report_utilization -file $d/utilization.rpt
report_timing -max_paths 5 -sort_by slack -file $d/worst_paths.rpt
check_timing -file $d/check_timing.rpt
# every failing setup path, classified by its two ends (input / output port or register pin)
set fp [open $d/fail_classes.txt w]
foreach p [get_timing_paths -setup -max_paths 20000 -nworst 1 -slack_lesser_than 0] {
    set sp [get_property STARTPOINT_PIN $p]; set ep [get_property ENDPOINT_PIN $p]
    set sk [expr {[llength [get_ports -quiet $sp]] ? "in" : "reg"}]
    set ek [expr {[llength [get_ports -quiet $ep]] ? "out" : "reg"}]
    puts $fp "[get_property SLACK $p] $sk->$ek $sp $ep"
}
close $fp
write_checkpoint -force $d/routed.dcp
puts "OOC_DONE wns=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] whs=[get_property SLACK [get_timing_paths -max_paths 1 -hold]] reports=$d"
