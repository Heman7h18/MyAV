# impl_from_synth.tcl -- re-implement v4.5 build 1 from its SYNTHESISED checkpoint (2026-09-29). Local only.
#
# Same netlist as build 1 (4 channelizers, 8 CE, exactly the simulated RTL), same implementation
# directives as build_x300.tcl lines 17-27. Optional extra: a placement pblock that keeps the stock
# PCIe DMA block (x300_pcie_int: 4,644 LUT / 5,601 FF / 24 RAMB36) inside the area it occupied in the
# v3 build (5-95% of its cells at SLICE X1..101, Y8..65; in build 1 it was stretched to X4..146,
# squashed to Y5..48, and its paths failed bus_clk by 94 ps). A pblock only restricts placement; no
# timing constraint is changed or relaxed.
#
# Input: the ARCHIVED build-1 post_synth.dcp. Output: only into <out_dir> (fresh directory required).
# Bitstream only if the final timing summary says "timing constraints are met" and routing has 0 errors,
# written exactly as build_x300.tcl STEP#5 + viv_utils::write_implementation_outputs.
#
# usage: vivado -mode batch -source impl_from_synth.tcl -tclargs <out_dir> <pblock|none>

set SRC /home/avgarde/MyAV/bitstream_archive/v45b1_build_outputs_20260928/build-X310_RFNOC_HG/post_synth.dcp
if {[llength $argv] != 2} { puts "usage: -tclargs <out_dir> <pblock|none>"; exit 2 }
set OUT [lindex $argv 0]
set MODE [lindex $argv 1]
if {[file exists $OUT/x300.bit] || [file exists $OUT/x300.bin]} { puts "refusing: $OUT already holds a bitstream"; exit 2 }
file mkdir $OUT

proc wns {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup] }
proc whs {} { get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -hold] }
proc say {msg} { puts "IMPL: [clock format [clock seconds] -format %T] $msg"; flush stdout }

open_checkpoint $SRC
set bb [get_cells -hierarchical -quiet -filter {IS_BLACKBOX}]
say "opened post_synth.dcp: [llength [get_clocks]] clocks, [llength $bb] black boxes, mode $MODE"
if {[llength $bb]} { say "ABORT: unresolved black boxes: [lrange $bb 0 9]"; exit 2 }

if {$MODE eq "pblock"} {
    # region: SLICE X0..105, Y0..74 (v3 home of x300_pcie_int, 5-95% X1..101 Y8..65, with margin),
    # plus the RAMB18/RAMB36 sites that lie inside the same rectangle (found by RPM coordinates).
    set s0 [get_sites SLICE_X0Y0]; set s1 [get_sites SLICE_X105Y74]
    set x0 [get_property RPM_X $s0]; set y0 [get_property RPM_Y $s0]
    set x1 [get_property RPM_X $s1]; set y1 [get_property RPM_Y $s1]
    set ranges [list SLICE_X0Y0:SLICE_X105Y74]
    foreach t {RAMB36 RAMB18} {
        set ss [get_sites -quiet -filter "NAME =~ ${t}_X* && RPM_X >= $x0 && RPM_X <= $x1 && RPM_Y >= $y0 && RPM_Y <= $y1"]
        if {![llength $ss]} continue
        set xs {}; set ys {}
        foreach s $ss { regexp {X(\d+)Y(\d+)} $s -> a b; lappend xs $a; lappend ys $b }
        set xs [lsort -integer $xs]; set ys [lsort -integer $ys]
        lappend ranges "${t}_X[lindex $xs 0]Y[lindex $ys 0]:${t}_X[lindex $xs end]Y[lindex $ys end]"
        say "pblock $t: [llength $ss] sites"
    }
    create_pblock pb_pcie_int
    resize_pblock pb_pcie_int -add $ranges
    add_cells_to_pblock pb_pcie_int [get_cells x300_pcie_int]
    say "pblock pb_pcie_int ranges: $ranges"
}

# ---- implementation, identical directives to build_x300.tcl lines 17-27
opt_design -directive NoBramPowerOpt
place_design -directive ExtraNetDelay_high
say "placed           WNS=[wns] WHS=[whs]"
phys_opt_design -directive AggressiveExplore
say "post-place phys  WNS=[wns] WHS=[whs]"
route_design -directive Explore -tns_cleanup
say "routed           WNS=[wns] WHS=[whs]"
phys_opt_design -directive Explore
say "post-route phys  WNS=[wns] WHS=[whs]"

# ---- final checks and reports (same names as the Ettus flow)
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
if {![file exists $OUT/x300.bin]} { say "RESULT: TIMING MET but x300.bin was NOT written"; exit 1 }
say "RESULT: TIMING MET (WNS=[wns] WHS=[whs]); wrote x300.bit and x300.bin (size $binsize_pow2 MB) -- verify before any flash"
exit 0
