# v6 block 7 -- out-of-context synthesis + implementation of noc_block_channelizer_v6 (one lane), non-project.
#   vivado -mode batch -source scripts/run_ooc.tcl -tclargs <report dir>
# Ettus sources read in place (build/ettus_synth.txt: the modules the wrapper instantiates, the real axi_fifo_2clk);
# the FIFO IPs from a COPY of the v5 build's generated IP (build/ip/, from top/x300/build-ip/): the Ettus tree is
# never written. Implementation = the X310 image's strategy (build_x300.tcl:16-28).
set F [file normalize [file dirname [info script]]/..]
set Y $F/../sync
set d [lindex $argv 0]
file mkdir $d
set E /home/avgarde-imsi-2/MyAV/fpga-uhd-3.15/usrp3
foreach f [regexp -all -inline {\S+} [read [open $F/build/ettus_synth.txt]]] { read_verilog $f }
foreach f [regexp -all -inline {\S+} [read [open $Y/build/core_files.txt]]] { read_verilog $f }
read_verilog [list $Y/src/v6_sync_lane.v $Y/src/v6_lane.v $F/../resamp/src/v6_resampler.v $F/src/noc_block_channelizer_v6.v]
read_ip [list $F/build/ip/fifo_short_2clk/fifo_short_2clk.xci $F/build/ip/fifo_4k_2clk/fifo_4k_2clk.xci]
read_xdc $F/constr/v6_noc_ooc.xdc
synth_design -top noc_block_channelizer_v6 -part xc7k410tffg900-2 -mode out_of_context -include_dirs [list $E/lib/rfnoc $E/lib/control]
report_utilization -file $d/utilization_synth.rpt
opt_design -directive NoBramPowerOpt
place_design -directive ExtraNetDelay_high
phys_opt_design -directive AggressiveExplore
route_design -directive Explore -tns_cleanup
phys_opt_design -directive Explore
report_timing_summary -max_paths 10 -file $d/timing_summary.rpt
report_utilization -file $d/utilization.rpt
report_timing -max_paths 5 -sort_by slack -file $d/worst_paths.rpt
check_timing -file $d/check_timing.rpt
set fp [open $d/fail_classes.txt w]
foreach p [get_timing_paths -setup -max_paths 20000 -nworst 1 -slack_lesser_than 0] {
    set sp [get_property STARTPOINT_PIN $p]; set ep [get_property ENDPOINT_PIN $p]
    puts $fp "[get_property SLACK $p] [expr {[llength [get_ports -quiet $sp]] ? "in" : "reg"}]->[expr {[llength [get_ports -quiet $ep]] ? "out" : "reg"}] $sp $ep"
}
close $fp
puts "OOC_DONE wns=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] whs=[get_property SLACK [get_timing_paths -max_paths 1 -hold]] reports=$d"
