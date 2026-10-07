# Out-of-context synthesis + place + route of fp_uart_tx on the X310's xc7k410tffg900-2 at 200 MHz
# (radio_clk; 184.32 MHz is the other master clock rate, 200 is the harder one). Internal paths only.
set out [lindex $argv 0]
file mkdir $out
read_verilog [file normalize ../rtl/fp_uart_tx.v]
read_xdc fp_uart_clk.xdc
synth_design -top fp_uart_tx -part xc7k410tffg900-2 -mode out_of_context
opt_design
place_design
route_design
report_utilization    -file $out/utilization.rpt
report_timing_summary -max_paths 10 -file $out/timing_summary.rpt
report_timing -max_paths 5 -nworst 1 -file $out/worst_paths.rpt
report_methodology    -file $out/methodology.rpt
