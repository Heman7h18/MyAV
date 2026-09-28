# v4.5 whole-channelizer OOC with the X310 BUILD STRATEGY (build_x300.tcl x3xx_strategy) (chan_top_2x_gated = core + detector + gate + output FIFO), placed
# and routed, ce_clk 214.286 MHz. 2026-09-28. The xfft IP is read from a SCRATCH COPY of xfft.xci
# (~/MyAV/v45_simbuild/ooc_core/ip_xfft) so the tree's IP directory is never touched (cf. C3).
# Run: vivado -mode batch -source ooc_core_v45.tcl   (from ~/MyAV/v45_simbuild/ooc_core)
set V /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
set O /home/avgarde/MyAV/v45_simbuild/ooc_core_x3xx
create_project -in_memory -part xc7k410tffg900-2 ooc_core_v45 -force
read_ip $O/ip_xfft/xfft.xci
synth_ip [get_ips xfft]
set srcs {}
foreach f [glob $V/*.v] {
  if {[regexp {_tb\.v$} $f]} continue
  if {[regexp {grc_word} $f]} continue
  if {[regexp {chan_top_instr} $f]} continue
  lappend srcs $f
}
read_verilog $srcs
read_xdc /home/avgarde/MyAV/optimization_scripts/backpressure_fix/ooc_clk.xdc
synth_design -top chan_top_2x_gated -part xc7k410tffg900-2 -mode out_of_context
report_utilization -file $O/util_synth.rpt
opt_design -directive NoBramPowerOpt
place_design -directive ExtraNetDelay_high
phys_opt_design -directive AggressiveExplore
route_design -directive Explore -tns_cleanup
phys_opt_design -directive Explore
report_utilization -file $O/util.rpt
report_utilization -hierarchical -hierarchical_depth 3 -file $O/util_hier.rpt
report_timing_summary -max_paths 10 -file $O/timing.rpt
report_ram_utilization -file $O/ram.rpt
puts "OOC_DONE"
