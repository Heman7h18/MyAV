# v6.1 ONE-LANE copy (2026-12-18, USRP-2942: 1 DDC + 1 v6.1 lane, target X310_RFNOC_HG = SFP+0 1 GbE + SFP+1 10 GbE) of the v6.1 script
# of the same name in v6/rtl/v61/image/scripts: record / archive / final dirs of its own, the 1-lane fragment, HG, 1-lane checks.
# reports_v6.tcl -- read-only checks on the final routed checkpoint of the v6 image (block 10):
#   route_status.rpt (if absent), the v6 instances in the routed netlist (exact names + their module,
#   ORIG_REF_NAME / REF_NAME), per-clock slack lines. Last line END (a truncated result is detectable).
# usage: vivado -mode batch -nojournal -nolog -source reports_v6.tcl -tclargs <post_route.dcp> <out dir> <result.txt>
set dcp [lindex $argv 0]; set O [lindex $argv 1]; set fo [open [lindex $argv 2] w]
puts $fo "CHECKPOINT $dcp"
open_checkpoint $dcp
if {![file exists $O/route_status.rpt]} { report_route_status -file $O/route_status.rpt }
proc mod_of {c} {
    set m [get_property ORIG_REF_NAME $c]
    if {$m eq ""} { set m [get_property REF_NAME $c] }
    return $m
}
# tag, exact instance names expected, module expected
set want {
    channelizer {x300_core/inst_channelizer} noc_block_channelizer_v6
    ddc         {x300_core/inst_ddc} v6_noc_block_ddc
    sync_ctrl   {x300_core/inst_v6_sync_ctrl} v6_sync_ctrl
    fp_uart     {x300_core/fp_uart_x300_i} fp_uart_x300
}
foreach {tag names mod} $want {
    set got {}
    foreach n $names {
        set c [get_cells -quiet $n]
        if {[llength $c] == 1 && [get_property IS_PRIMITIVE $c] == 0 && [mod_of $c] eq $mod} { lappend got $n }
    }
    puts $fo "CELLS $tag [llength $got] $mod [lsort $got]"
}
# v6.1: + the raw packetiser and its dBFS code in every lane
foreach {tag sub mod} {lane u_lane v6_lane resampler u_lane/u_rs v6_resampler core u_lane/u_core v6_chan_top sync_lane u_lane/u_sync v6_sync_lane raw u_lane/u_raw v6_raw_pkt dbfs u_lane/u_raw/u_code v6_dbfs_code} {
    set got {}
    foreach ch {inst_channelizer} {
        set n x300_core/$ch/$sub
        set c [get_cells -quiet $n]
        if {[llength $c] == 1 && [get_property IS_PRIMITIVE $c] == 0 && [mod_of $c] eq $mod} { lappend got $n }
    }
    puts $fo "CELLS $tag [llength $got] $mod [lsort $got]"
}
foreach c {bus_clk ce_clk radio_clk} {
    set p [get_timing_paths -quiet -setup -max_paths 1 -group $c]
    set h [get_timing_paths -quiet -hold -max_paths 1 -group $c]
    puts $fo "CLOCK $c setup [expr {[llength $p] ? [get_property SLACK $p] : {none}}] hold [expr {[llength $h] ? [get_property SLACK $h] : {none}}]"
}
puts $fo "END"
close $fo
