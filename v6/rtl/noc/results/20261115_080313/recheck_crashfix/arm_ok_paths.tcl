# Read-only: the block 7 OOC failing path (hold_cnt -> clr_hold -> sync_arm_ok port) as it is in the ROUTED build 3 image.
# Nothing is written to the design; reports go to the scratchpad.
set D /tmp/claude-1000/-home-avgarde-imsi-2-MyAV/9bfe883e-1f4d-4df6-b4de-ad956eb62733/scratchpad
open_checkpoint /home/avgarde-imsi-2/MyAV/v6/build/fpga-uhd-3.15-v6/usrp3/top/x300/build-X310_RFNOC_XG/post_route.dcp
set out [open $D/arm_ok_paths.txt w]
foreach pat {*v6_arm_ok[0]* *v6_arm_ok[1]* *v6_arm_ok[2]* *v6_arm_ok[3]*} {
  set n [get_nets -hier -quiet -filter "NAME =~ $pat"]
  puts $out "NETS $pat: $n"
  if {[llength $n]} {
    set p [get_timing_paths -max_paths 1 -nworst 1 -setup -through [lindex $n 0]]
    puts $out "  worst setup through it: slack [get_property SLACK $p] from [get_property STARTPOINT_PIN $p] to [get_property ENDPOINT_PIN $p] levels [get_property LOGIC_LEVELS $p]"
  }
}
foreach i {inst_channelizer inst_channelizer2 inst_channelizer3 inst_channelizer4} {
  set c [get_cells -hier -quiet -filter "NAME =~ x300_core/$i/hold_cnt_reg*"]
  if {[llength $c]} {
    set p [get_timing_paths -max_paths 1 -nworst 1 -setup -from $c]
    puts $out "FROM x300_core/$i/hold_cnt_reg*: slack [get_property SLACK $p] to [get_property ENDPOINT_PIN $p] levels [get_property LOGIC_LEVELS $p]"
  } else { puts $out "FROM x300_core/$i/hold_cnt_reg*: no such cells" }
}
close $out
report_timing -max_paths 4 -nworst 1 -through [get_nets -hier -quiet -filter {NAME =~ *v6_arm_ok*}] -file $D/arm_ok_report.txt
puts "ARM_OK_DONE"
