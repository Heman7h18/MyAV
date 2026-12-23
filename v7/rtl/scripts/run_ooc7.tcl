# v7 -- out-of-context synthesis + implementation with the X310 image's strategy (build_x300.tcl:16-28). Non-project; the FFT IP is
# copied to the report directory and generated there (the theseus tree is not touched).
#   vivado -mode batch -source run_ooc7.tcl -tclargs <report dir> <top: v7_sync_group | v7_lane>
set V [file normalize [file dirname [info script]]/..]; set Y [file normalize $V/../..]
set d [lindex $argv 0]; set top [lindex $argv 1]
file mkdir $d; set_param general.maxThreads 8
set TH $Y/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer
create_project -in_memory -part xc7k410tffg900-2
foreach l [split [read [open $Y/v6/rtl/core/scripts/files_theseus.txt]] "\n"] { if {$l ne "" && [string index $l 0] ne "#"} { read_verilog $TH/src/verilog/$l.v } }
read_verilog [glob $V/src/v7_*.v]
read_verilog [list $Y/v6/rtl/gate/src/v6_chan_activity_det.v $Y/v6/rtl/v61/src/v6_dbfs_code.v $Y/v6/rtl/v61/src/v6_raw_pkt.v $Y/v6/rtl/sync/src/v6_sync_ctrl.v $Y/v6/rtl/resamp/src/v6_resampler.v]
file mkdir $d/ip/xfft; file copy -force $TH/ip/xfft/xfft.xci $d/ip/xfft/
read_ip $d/ip/xfft/xfft.xci
if {[get_property IS_LOCKED [get_ips xfft]]} { puts "OOC_NOTE xfft locked: [get_property LOCK_DETAILS [get_ips xfft]]"; upgrade_ip [get_ips xfft] }
set_property generate_synth_checkpoint false [get_files xfft.xci]
generate_target all [get_ips xfft]
read_xdc $V/constr/v7_ooc.xdc
synth_design -top $top -part xc7k410tffg900-2 -mode out_of_context
report_utilization -file $d/utilization_synth.rpt
report_utilization -hierarchical -file $d/utilization_synth_hier.rpt
puts "OOC_SYNTH done"
opt_design -directive NoBramPowerOpt
place_design -directive ExtraNetDelay_high
phys_opt_design -directive AggressiveExplore
route_design -directive Explore -tns_cleanup
phys_opt_design -directive Explore
report_timing_summary -max_paths 10 -file $d/timing_summary.rpt
report_utilization -file $d/utilization.rpt
report_utilization -hierarchical -file $d/utilization_hier.rpt
report_timing -max_paths 10 -sort_by slack -file $d/worst_paths.rpt
check_timing -file $d/check_timing.rpt
write_checkpoint -force $d/routed.dcp
puts "OOC_DONE top=$top wns=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] whs=[get_property SLACK [get_timing_paths -max_paths 1 -hold]] reports=$d"
