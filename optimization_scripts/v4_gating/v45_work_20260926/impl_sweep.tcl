# impl_sweep.tcl -- placement-directive sweep from v4.5 build 1's SYNTHESISED checkpoint (2026-09-29). Local only.
#
# Same netlist as build 1 (4 channelizers, 8 CE, exactly the simulated RTL); no source, XDC or pblock change.
# For each placement directive: opt_design NoBramPowerOpt -> place_design <dir> -> phys_opt AggressiveExplore
# (build_x300.tcl lines 17-23), record WNS/TNS, keep the checkpoint. Then route ONLY the best one with the
# build's route settings (route Explore -tns_cleanup, post-route phys_opt Explore, then AggressiveExplore if
# still failing). Build 1 (ExtraNetDelay_high) reference: post-place -0.361, after phys_opt -0.108, final -0.094.
# Bitstream only if "timing constraints are met" and 0 routing errors, written as the Ettus flow does.
#
# usage: vivado -mode batch -source impl_sweep.tcl -tclargs <fresh out_dir> <dir1,dir2,...>

set SRC /home/avgarde/MyAV/bitstream_archive/v45b1_build_outputs_20260928/build-X310_RFNOC_HG/post_synth.dcp
if {[llength $argv] != 2} { puts "usage: -tclargs <out_dir> <directive,directive,...>"; exit 2 }
set OUT [lindex $argv 0]
set DIRS [split [lindex $argv 1] ,]
if {[file exists $OUT/x300.bit] || [file exists $OUT/x300.bin]} { puts "refusing: $OUT already holds a bitstream"; exit 2 }
file mkdir $OUT

proc wns {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup] }
proc whs {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold] }
proc tns {} { set t 0.0; foreach p [get_timing_paths -setup -max_paths 20000 -nworst 1 -slack_lesser_than 0] { set t [expr {$t + [get_property SLACK $p]}] }; return [format %.3f $t] }
proc say {msg} { puts "SWEEP: [clock format [clock seconds] -format %T] $msg"; flush stdout }

set best ""; set best_wns -999.0; set best_tns -99999.0
foreach d $DIRS {
    open_checkpoint $SRC
    opt_design -directive NoBramPowerOpt
    if {[catch {place_design -directive $d} e]} { say "$d: place_design failed: $e"; close_design; continue }
    say "$d: placed          WNS=[wns]"
    phys_opt_design -directive AggressiveExplore
    set w [wns]; set t [tns]
    say "$d: post-place phys WNS=$w TNS(endpoints)=$t WHS=[whs]"
    report_timing_summary -no_detailed_paths -file $OUT/placed_${d}_summary.rpt
    report_timing -setup -max_paths 20 -nworst 1 -path_type summary -file $OUT/placed_${d}_worst20.rpt
    write_checkpoint -force $OUT/placed_${d}.dcp
    if {$w > $best_wns || ($w == $best_wns && $t > $best_tns)} { set best $d; set best_wns $w; set best_tns $t }
    close_design
}
if {$best eq ""} { say "RESULT: no directive placed successfully"; exit 1 }
say "best placement: $best (WNS=$best_wns TNS=$best_tns) -- routing it"

open_checkpoint $OUT/placed_${best}.dcp
route_design -directive Explore -tns_cleanup
say "routed           WNS=[wns] WHS=[whs]"
phys_opt_design -directive Explore
say "post-route phys  WNS=[wns] WHS=[whs]"
if {[wns] < 0} {
    phys_opt_design -directive AggressiveExplore
    say "post-route aggr  WNS=[wns] WHS=[whs]"
}

write_checkpoint -force $OUT/post_route.dcp
report_route_status -file $OUT/route_status.rpt
report_timing_summary -file $OUT/post_route_timing_summary.rpt
report_timing -sort_by group -max_paths 10 -path_type summary -file $OUT/post_route_timing.rpt
report_utilization -file $OUT/post_route_util.rpt
report_utilization -hierarchical -file $OUT/post_route_util_hier.rpt
report_drc -file $OUT/post_imp_drc.rpt
report_utilization -omit_locs -file $OUT/build.rpt
report_timing_summary -no_detailed_paths -file $OUT/build.rpt -append
set fh [open $OUT/build.rpt]; set txt [read $fh]; close $fh
set fh [open $OUT/route_status.rpt]; set rs [read $fh]; close $fh
if {![string match -nocase {*timing constraints are met*} $txt]} {
    say "RESULT: TIMING NOT MET with $best (WNS=[wns] WHS=[whs]) -- no bitstream written"
    exit 1
}
if {![regexp {routing errors[^0-9]*0[^0-9]} $rs]} { say "RESULT: routing errors present -- no bitstream written"; exit 1 }

set_property BITSTREAM.STARTUP.MATCH_CYCLE  NoWait  [get_designs *]
set_property BITSTREAM.GENERAL.COMPRESS     False   [get_designs *]
set_property BITSTREAM.CONFIG.CONFIGRATE    6       [get_designs *]
write_bitstream -force $OUT/x300.bit
set binsize [expr [file size $OUT/x300.bit]/(1024*1024)]
set binsize_pow2 [expr {int(pow(2,ceil(log($binsize)/log(2))))}]
write_cfgmem -force -quiet -interface SMAPx8 -format BIN -size $binsize_pow2 -disablebitswap -loadbit "up 0x0 $OUT/x300.bit" $OUT/x300.bin
if {![file exists $OUT/x300.bin]} { say "RESULT: TIMING MET but x300.bin was NOT written"; exit 1 }
say "RESULT: TIMING MET with $best (WNS=[wns] WHS=[whs]); wrote x300.bit and x300.bin -- verify before any flash"
exit 0
