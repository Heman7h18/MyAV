# closure_v6.tcl -- v6 image (block 10): timing closure on the Ettus flow's ROUTED checkpoint, used ONLY when the
# stock X310 build (build_x300.tcl, its own strategy) ends with timing not met. The steps are the v5 closure steps
# (v5/build/impl_incr_v5.tcl, closure section, which closed v5 from -0.168 to +0.016 ns): phys_opt directives, then
# a re-route of the nets of the failing paths, rejected if it errors / leaves nets unrouted / makes WNS worse.
# No timing constraint is touched; no pblock; no source change. Bitstream properties exactly as build_x300.tcl.
# usage: vivado -mode batch -source closure_v6.tcl -tclargs <post_route.dcp of the Ettus flow> <fresh out_dir>
if {[llength $argv] != 2} { puts "usage: -tclargs <post_route.dcp> <out_dir>"; exit 2 }
set SRC [lindex $argv 0]
set OUT [lindex $argv 1]
if {[file exists $OUT/x300.bit] || [file exists $OUT/x300.bin] || [file exists $OUT/post_route.dcp]} { puts "refusing: $OUT is not a fresh folder"; exit 2 }
file mkdir $OUT
proc wns {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup] }
proc whs {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold] }
proc met {} { expr {[wns] >= 0 && [whs] >= 0} }
proc say {msg} { puts "CLOSURE: [clock format [clock seconds] -format %T] $msg"; flush stdout }
proc fully_routed {} {
    set r [report_route_status -return_string]
    if {![regexp {# of routable nets[. ]*:\s*(\d+)} $r -> a] || ![regexp {# of fully routed nets[. ]*:\s*(\d+)} $r -> b]} { return 0 }
    if {![regexp {# of nets with routing errors[. ]*:\s*(\d+)} $r -> e]} { return 0 }
    expr {$a == $b && $e == 0}
}
open_checkpoint $SRC
say "opened $SRC  WNS=[wns] WHS=[whs] fully_routed=[fully_routed]"
foreach d {AggressiveExplore AlternateReplication AggressiveFanoutOpt Explore} {
    if {[met]} break
    if {[catch {phys_opt_design -directive $d} e]} { say "phys_opt $d not run: $e"; continue }
    say "closure phys_opt $d  WNS=[wns] WHS=[whs]"
}
write_checkpoint -force $OUT/02_after_physopt.dcp
set best_wns [wns]
if {![met]} {
    set p [get_timing_paths -setup -max_paths 200 -nworst 1 -slack_lesser_than 0]
    if {![llength $p]} { set p [get_timing_paths -hold -max_paths 200 -nworst 1 -slack_lesser_than 0] }
    set n [get_nets -quiet -of_objects $p]
    say "closure: re-routing [llength $n] nets of [llength $p] failing paths"
    if {![llength $n]} { set rerr 1; set e "no nets on the failing paths" } else {
    set rerr [catch { route_design -unroute -nets $n; route_design -directive AggressiveExplore -tns_cleanup } e] }
    if {$rerr} { say "re-route error: $e" }
    set fr [fully_routed]
    say "after re-route   WNS=[wns] WHS=[whs] fully_routed=$fr"
    if {$rerr || !$fr || (![met] && [wns] < $best_wns)} {
        say "re-route rejected (error=$rerr fully_routed=$fr); reverting to 02_after_physopt.dcp"
        close_design
        open_checkpoint $OUT/02_after_physopt.dcp
    }
}
write_checkpoint -force $OUT/post_route.dcp
report_route_status -file $OUT/route_status.rpt
report_timing_summary -file $OUT/post_route_timing_summary.rpt
report_timing -sort_by group -max_paths 10 -path_type summary -file $OUT/post_route_timing.rpt
report_timing -setup -max_paths 30 -nworst 1 -file $OUT/worst30_setup.rpt
report_timing -hold -max_paths 10 -nworst 1 -file $OUT/worst10_hold.rpt
report_utilization -file $OUT/post_route_util.rpt
report_utilization -hierarchical -file $OUT/post_route_util_hier.rpt
report_drc -file $OUT/post_imp_drc.rpt
report_utilization -omit_locs -file $OUT/build.rpt
report_timing_summary -no_detailed_paths -file $OUT/build.rpt -append
set fh [open $OUT/build.rpt]; set txt [read $fh]; close $fh
if {![string match -nocase {*timing constraints are met*} $txt]} { say "RESULT: TIMING NOT MET (WNS=[wns] WHS=[whs]) -- no bitstream written"; exit 1 }
if {![fully_routed]} { say "RESULT: routing errors or unrouted nets present -- no bitstream written"; exit 1 }
set_property BITSTREAM.STARTUP.MATCH_CYCLE  NoWait  [get_designs *]
set_property BITSTREAM.GENERAL.COMPRESS     False   [get_designs *]
set_property BITSTREAM.CONFIG.CONFIGRATE    6       [get_designs *]
write_bitstream -force $OUT/x300.bit
set binsize [expr [file size $OUT/x300.bit]/(1024*1024)]
set binsize_pow2 [expr {int(pow(2,ceil(log($binsize)/log(2))))}]
write_cfgmem -force -quiet -interface SMAPx8 -format BIN -size $binsize_pow2 -disablebitswap -loadbit "up 0x0 $OUT/x300.bit" $OUT/x300.bin
if {![file exists $OUT/x300.bin]} { say "RESULT: TIMING MET but x300.bin was NOT written"; exit 1 }
say "RESULT: TIMING MET (WNS=[wns] WHS=[whs]); wrote x300.bit and x300.bin (size $binsize_pow2 MB) -- verify before any flash"
exit 0
