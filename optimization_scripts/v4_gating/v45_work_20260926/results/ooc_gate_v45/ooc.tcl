create_project -in_memory -part xc7k410tffg900-2 ooc_gate45f -force
read_verilog /home/avgarde/MyAV/optimization_scripts/v4_gating/chan_pkt_gate.v
read_xdc /tmp/claude-1000/-home-avgarde-MyAV/b2ee2713-345a-4e98-bdf8-c632a5721474/scratchpad/ooc_gate45f/clk.xdc
synth_design -top chan_pkt_gate -part xc7k410tffg900-2 -mode out_of_context
opt_design
place_design
route_design
report_utilization -file /tmp/claude-1000/-home-avgarde-MyAV/b2ee2713-345a-4e98-bdf8-c632a5721474/scratchpad/ooc_gate45f/util.rpt
report_timing_summary -max_paths 5 -file /tmp/claude-1000/-home-avgarde-MyAV/b2ee2713-345a-4e98-bdf8-c632a5721474/scratchpad/ooc_gate45f/timing.rpt
puts "OOC_DONE"
