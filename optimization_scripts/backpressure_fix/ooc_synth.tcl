set V /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
create_project -in_memory -part xc7k410tffg900-2 ooc_gated -force
read_ip $V/../../ip/xfft/xfft.xci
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
opt_design -quiet
report_utilization -file /home/avgarde/MyAV/optimization_scripts/backpressure_fix/ooc_util.rpt
report_timing_summary -file /home/avgarde/MyAV/optimization_scripts/backpressure_fix/ooc_timing.rpt
puts "OOC_DONE"
