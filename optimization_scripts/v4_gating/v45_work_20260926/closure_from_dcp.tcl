# closure_from_dcp.tcl -- timing closure on v4.5 build 1's ROUTED checkpoint (2026-09-29). Local only.
#
# No source change: the synthesised netlist (4 channelizers, 8 CE, exactly the simulated RTL) is kept;
# only Vivado's post-route physical optimisation (register replication / cell moves, which preserve
# function) and re-routing are applied. Input is the ARCHIVED copy of build 1's post_route.dcp; all
# output goes to the directory given as the first argument. Nothing in fpga-uhd-3.15/.../build is touched.
#
# If -- and only if -- the final timing summary says "All user specified timing constraints are met",
# the bitstream is written exactly as the Ettus flow does it (build_x300.tcl STEP#5 properties +
# viv_utils.tcl::write_implementation_outputs: write_bitstream, then write_cfgmem SMAPx8 -disablebitswap).
#
# usage: vivado -mode batch -source closure_from_dcp.tcl -tclargs <out_dir>

set SRC /home/avgarde/MyAV/bitstream_archive/v45b1_build_outputs_20260928/build-X310_RFNOC_HG/post_route.dcp
set OUT [lindex $argv 0]
file mkdir $OUT

proc wns {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup] }
proc whs {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold] }
proc say {msg} { puts "CLOSURE: [clock format [clock seconds] -format %T] $msg"; flush stdout }
proc met {} { expr {[wns] >= 0 && [whs] >= 0} }

open_checkpoint $SRC
say "start            WNS=[wns] WHS=[whs]"
report_timing_summary -no_detailed_paths -file $OUT/00_start_summary.rpt

# ---- stage 1: post-route phys_opt, several directives (each commits only improvements)
foreach d {AggressiveExplore AlternateReplication AggressiveFanoutOpt AlternateDelayModeling Explore} {
    if {[met]} break
    if {[catch {phys_opt_design -directive $d} e]} { say "phys_opt $d not run: $e"; continue }
    say "phys_opt $d  WNS=[wns] WHS=[whs]"
}
write_checkpoint -force $OUT/01_after_physopt.dcp
set best_wns [wns]

# ---- stage 2: if still failing, re-route the nets of the failing paths with the most aggressive router
if {![met]} {
    set p [get_timing_paths -setup -max_paths 200 -nworst 1 -slack_lesser_than 0]
    set n [get_nets -of_objects $p]
    say "stage 2: re-routing [llength $n] nets of [llength $p] failing paths"
    if {[catch {
        route_design -unroute -nets $n
        route_design -directive AggressiveExplore -tns_cleanup
    } e]} { say "stage 2 route error: $e" }
    say "after re-route   WNS=[wns] WHS=[whs]"
    foreach d {AggressiveExplore AlternateReplication} {
        if {[met]} break
        if {[catch {phys_opt_design -directive $d} e]} { say "phys_opt $d not run: $e"; continue }
        say "phys_opt $d  WNS=[wns] WHS=[whs]"
    }
    if {![met] && [wns] < $best_wns} {
        say "stage 2 made it worse; reverting to the stage-1 checkpoint"
        close_design
        open_checkpoint $OUT/01_after_physopt.dcp
    }
}

# ---- final checks and reports (same report names as the Ettus flow)
write_checkpoint -force $OUT/post_route.dcp
report_route_status -file $OUT/route_status.rpt
report_timing_summary -file $OUT/post_route_timing_summary.rpt
report_timing -sort_by group -max_paths 10 -path_type summary -file $OUT/post_route_timing.rpt
report_utilization -file $OUT/post_route_util.rpt
report_drc -file $OUT/post_imp_drc.rpt
report_utilization -omit_locs -file $OUT/build.rpt
report_timing_summary -no_detailed_paths -file $OUT/build.rpt -append
set fh [open $OUT/build.rpt]; set txt [read $fh]; close $fh
set fh [open $OUT/route_status.rpt]; set rs [read $fh]; close $fh
if {![string match -nocase {*timing constraints are met*} $txt]} {
    say "RESULT: TIMING NOT MET (WNS=[wns] WHS=[whs]) -- no bitstream written"
    exit 1
}
if {![regexp {routing errors[^0-9]*0[^0-9]} $rs]} {
    say "RESULT: routing errors present -- no bitstream written"
    exit 1
}

# ---- bitstream exactly as build_x300.tcl STEP#5 + viv_utils::write_implementation_outputs
set_property BITSTREAM.STARTUP.MATCH_CYCLE  NoWait  [get_designs *]
set_property BITSTREAM.GENERAL.COMPRESS     False   [get_designs *]
set_property BITSTREAM.CONFIG.CONFIGRATE    6       [get_designs *]
write_bitstream -force $OUT/x300.bit
set binsize [expr [file size $OUT/x300.bit]/(1024*1024)]
set binsize_pow2 [expr {int(pow(2,ceil(log($binsize)/log(2))))}]
write_cfgmem -force -quiet -interface SMAPx8 -format BIN -size $binsize_pow2 -disablebitswap -loadbit "up 0x0 $OUT/x300.bit" $OUT/x300.bin
say "RESULT: TIMING MET (WNS=[wns] WHS=[whs]); wrote $OUT/x300.bit and x300.bin (size $binsize_pow2 MB)"
exit 0
