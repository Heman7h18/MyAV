# impl_incr_v5.tcl -- v5 image (v4.5 channelizers + fp_uart antenna switch, E5 + E8, no new RTL):
# incremental implementation of the v5 post_synth netlist against build 2's ROUTED checkpoint
# (2026-10-14). Local only. Copied from build 2's impl_incr.tcl (which closed timing); changes:
#  * REF = build 2's routed checkpoint (md5 01d856ca, timing met: bus_clk +0.054, ce_clk +0.022);
#  * positive checks: fp_uart_x300_i (E8) and the E5 slices must be in the netlist, else abort before
#    placement; detector/gate counts are printed (run_v5_build.sh S2 already required 4 + 4).
# Same directives (2018.3 allows only Explore/Quick/Default incrementally), same closure steps, same
# gates (bitstream only if "timing constraints are met" and fully routed), same bitstream properties.
# No timing constraint is touched; no pblock; no source change.
#
# usage: vivado -mode batch -source impl_incr_v5.tcl -tclargs <v5 post_synth.dcp> <fresh out_dir>

set REF /home/avgarde/MyAV/bitstream_archive/v45b2_build_outputs_20260929/impl/post_route.dcp
if {[llength $argv] != 2} { puts "usage: -tclargs <post_synth.dcp> <out_dir>"; exit 2 }
set SRC [lindex $argv 0]
set OUT [lindex $argv 1]
if {[file exists $OUT/x300.bit] || [file exists $OUT/x300.bin] || [file exists $OUT/post_route.dcp]} { puts "refusing: $OUT is not a fresh folder"; exit 2 }
file mkdir $OUT

proc wns {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup] }
proc whs {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold] }
proc met {} { expr {[wns] >= 0 && [whs] >= 0} }
proc say {msg} { puts "INCR: [clock format [clock seconds] -format %T] $msg"; flush stdout }
proc fully_routed {} {
    set r [report_route_status -return_string]
    if {![regexp {# of routable nets[. ]*:\s*(\d+)} $r -> a] || ![regexp {# of fully routed nets[. ]*:\s*(\d+)} $r -> b]} { return 0 }
    if {![regexp {# of nets with routing errors[. ]*:\s*(\d+)} $r -> e]} { return 0 }
    expr {$a == $b && $e == 0}
}
proc reuse_summary {f} {
    set fh [open $f]; set t [read $fh]; close $fh
    set out {}
    foreach l [split $t \n] { if {[regexp -nocase {^\|\s*(Cells|Nets|Pins|Ports)\s*\|} $l]} { lappend out [string trim $l] } }
    return [join $out " ; "]
}

open_checkpoint $SRC
set bb [get_cells -hierarchical -quiet -filter {IS_BLACKBOX}]
say "opened $SRC: [llength [get_clocks]] clocks, [llength $bb] black boxes"
if {[llength $bb]} { say "ABORT: unresolved black boxes: [lrange $bb 0 9]"; exit 2 }
# positive check: the E5 register slice must be in the netlist (axi_fifo_2clk in_pipe_i instances)
set e5 [get_cells -hierarchical -quiet -filter {NAME =~ *rx_dma_clock_crossing_fifo*in_pipe_i* && IS_PRIMITIVE}]
set per {}
for {set j 0} {$j < 6} {incr j} { lappend per [llength [get_cells -hierarchical -quiet -filter "NAME =~ *rx_dma_stuff_generator\\\[$j\\\]*in_pipe_i* && IS_PRIMITIVE"]] }
say "E5 register-slice primitives in netlist: [llength $e5] total, per RX stream 0..5: $per"
if {![llength $e5]} { say "ABORT: no in_pipe_i cells under rx_dma_clock_crossing_fifo -- E5 edit not in this netlist"; exit 2 }
# positive check: E8 fp_uart and the four v4.5 detectors / gates
set fpu [get_cells -hierarchical -quiet -filter {NAME =~ *fp_uart_x300_i/* && IS_PRIMITIVE}]
set det [get_cells -hierarchical -quiet -filter {REF_NAME =~ chan_activity_det*}]
set gat [get_cells -hierarchical -quiet -filter {REF_NAME =~ chan_pkt_gate*}]
say "fp_uart_x300_i primitives: [llength $fpu]; chan_activity_det cells: [llength $det]; chan_pkt_gate cells: [llength $gat]"
if {![llength $fpu]} { say "ABORT: fp_uart_x300_i not in this netlist -- E8 missing"; exit 2 }

opt_design -directive NoBramPowerOpt
read_checkpoint -incremental $REF
report_incremental_reuse -file $OUT/incr_reuse_after_read.rpt
say "reuse after read_checkpoint: [reuse_summary $OUT/incr_reuse_after_read.rpt]"
place_design -directive Explore
say "placed           WNS=[wns] WHS=[whs]"
report_incremental_reuse -file $OUT/incr_reuse_after_place.rpt
say "reuse after place: [reuse_summary $OUT/incr_reuse_after_place.rpt]"
phys_opt_design -directive AggressiveExplore
say "post-place phys  WNS=[wns] WHS=[whs]"
route_design -directive Explore -tns_cleanup
say "routed           WNS=[wns] WHS=[whs]"
phys_opt_design -directive Explore
say "post-route phys  WNS=[wns] WHS=[whs]"
report_incremental_reuse -file $OUT/incr_reuse_after_route.rpt
say "reuse after route: [reuse_summary $OUT/incr_reuse_after_route.rpt]"
write_checkpoint -force $OUT/01_incr_routed.dcp

# ---- closure, only if still failing (same steps as closure_from_dcp.tcl on build 1), on a design
#      re-opened from its own routed checkpoint so that no incremental data is loaded any more
if {![met]} {
    close_design
    open_checkpoint $OUT/01_incr_routed.dcp
    say "closure: re-opened 01_incr_routed.dcp (incremental data cleared)  WNS=[wns] WHS=[whs]"
    foreach d {AggressiveExplore AlternateReplication AggressiveFanoutOpt Explore} {
        if {[met]} break
        if {[catch {phys_opt_design -directive $d} e]} { say "phys_opt $d not run: $e"; continue }
        say "closure phys_opt $d  WNS=[wns] WHS=[whs]"
    }
    write_checkpoint -force $OUT/02_after_physopt.dcp
    set best_wns [wns]
    if {![met]} {
        set p [get_timing_paths -setup -max_paths 200 -nworst 1 -slack_lesser_than 0]
        # v5 (review fix 7): a hold-only failure leaves no failing setup path -> nothing to re-route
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
}

# ---- final checks and reports (same names as the Ettus flow)
write_checkpoint -force $OUT/post_route.dcp
report_route_status -file $OUT/route_status.rpt
report_timing_summary -file $OUT/post_route_timing_summary.rpt
report_timing -sort_by group -max_paths 10 -path_type summary -file $OUT/post_route_timing.rpt
report_timing -setup -max_paths 30 -nworst 1 -file $OUT/worst30_setup.rpt
report_timing -hold -max_paths 10 -nworst 1 -file $OUT/worst10_hold.rpt
report_utilization -file $OUT/post_route_util.rpt
report_utilization -hierarchical -file $OUT/post_route_util_hier.rpt
report_drc -file $OUT/post_imp_drc.rpt
catch {report_incremental_reuse -file $OUT/incr_reuse_final.rpt}   ;# absent if the closure re-opened the design
report_utilization -omit_locs -file $OUT/build.rpt
report_timing_summary -no_detailed_paths -file $OUT/build.rpt -append
set fh [open $OUT/build.rpt]; set txt [read $fh]; close $fh
set fh [open $OUT/route_status.rpt]; set rs [read $fh]; close $fh
if {![string match -nocase {*timing constraints are met*} $txt]} {
    say "RESULT: TIMING NOT MET (WNS=[wns] WHS=[whs]) -- no bitstream written"
    exit 1
}
if {![regexp {routing errors[^0-9]*0[^0-9]} $rs] || ![fully_routed]} { say "RESULT: routing errors or unrouted nets present -- no bitstream written"; exit 1 }

# ---- bitstream exactly as build_x300.tcl STEP#5 + viv_utils::write_implementation_outputs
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
