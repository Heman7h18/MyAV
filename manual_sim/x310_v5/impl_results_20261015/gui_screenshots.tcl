# Opens the routed checkpoint of HemP's GUI run (impl_1) in a SECOND Vivado GUI, opens the timing / utilisation /
# power reports as GUI tabs and screenshots this Vivado window after each one (ImageMagick `import`, X window).
# Read-only: opens a checkpoint, writes reports + PNGs into SHOT_DIR, never writes the project or the checkpoint.
# Run:  SHOT_DIR=<dir> SHOT_DCP=<routed .dcp> vivado -mode gui -source gui_screenshots.tcl
set out $::env(SHOT_DIR)
set dcp $::env(SHOT_DCP)
proc wid {} {
  foreach line [split [exec xwininfo -root -tree] "\n"] {
    if {[regexp {^\s*(0x[0-9a-f]+) "([^"]*Vivado 2018\.3[^"]*)"} $line -> id title] && ![string match "*x310_v5.xpr*" $title]} { return $id }
  }
  return ""
}
proc shot {name {wait 20000}} {
  global out
  after $wait
  set id [wid]
  if {$id eq ""} { puts "SHOT $name: no window"; return }
  if {[catch {exec import -window $id $out/screenshots/$name.png} e]} { puts "SHOT $name: $e" } else { puts "SHOT $name OK ($id)" }
}
open_checkpoint $dcp
shot 01_device_view 40000
report_timing_summary -max_paths 10 -name timing_1
report_timing_summary -max_paths 10 -file $out/timing_summary.rpt
shot 02_timing_summary
report_utilization -name utilization_1
report_utilization -file $out/utilization.rpt
shot 03_utilization
report_power -name power_1
report_power -file $out/power.rpt
shot 04_power
report_utilization -hierarchical -hierarchical_depth 3 -file $out/utilization_hier_depth3.rpt
report_clock_utilization -file $out/clock_utilization.rpt
report_route_status -file $out/route_status.rpt
puts SHOTS_DONE
exec touch $out/.shots_done
