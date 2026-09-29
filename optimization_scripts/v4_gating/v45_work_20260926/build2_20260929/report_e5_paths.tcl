# report_e5_paths.tcl -- READ-ONLY timing detail on the build-2 routed checkpoint (2026-09-30). Local only.
# Writes: the worst paths INTO and OUT OF the new E5 register (in_pipe_i), the worst paths ending in the
# old build-1 failing endpoints (rx_dma_clock_crossing_fifo), worst bus_clk paths inside / outside
# x300_pcie_int, and ce_clk top 10.  usage: vivado -mode batch -source report_e5_paths.tcl -tclargs <dcp> <out_dir>
set DCP [lindex $argv 0]; set OUT [lindex $argv 1]; file mkdir $OUT
open_checkpoint $DCP
set e5  [get_cells -hier -quiet -filter {NAME =~ *rx_dma_clock_crossing_fifo*in_pipe_i* && IS_SEQUENTIAL}]
set fif [get_cells -hier -quiet -filter {NAME =~ *rx_dma_clock_crossing_fifo* && IS_SEQUENTIAL && NAME !~ *in_pipe_i*}]
set pci [get_cells -hier -quiet -filter {NAME =~ x300_pcie_int/* && IS_SEQUENTIAL}]
puts "E5PATHS: E5 sequential cells [llength $e5], other FIFO sequential cells [llength $fif], x300_pcie_int sequential [llength $pci]"
report_timing -setup -to $e5   -max_paths 10 -nworst 1 -file $OUT/into_E5_register.rpt
report_timing -setup -from $e5 -max_paths 10 -nworst 1 -file $OUT/out_of_E5_register.rpt
report_timing -setup -to $fif  -max_paths 10 -nworst 1 -file $OUT/into_old_failing_FIFO_endpoints.rpt
report_timing -setup -group bus_clk -to $pci -max_paths 10 -nworst 1 -path_type summary -file $OUT/bus_clk_inside_pcie_top10.rpt
set npci [get_cells -hier -quiet -filter {NAME !~ x300_pcie_int/* && IS_SEQUENTIAL}]
report_timing -setup -group bus_clk -to $npci -max_paths 10 -nworst 1 -path_type summary -file $OUT/bus_clk_outside_pcie_top10.rpt
report_timing -setup -group ce_clk -max_paths 10 -nworst 1 -path_type summary -file $OUT/ce_clk_top10.rpt
set a [get_timing_paths -setup -max_paths 1 -to $e5]; set b [get_timing_paths -setup -max_paths 1 -from $e5]; set c [get_timing_paths -setup -max_paths 1 -to $fif]
puts "E5PATHS: into E5 register  slack [get_property SLACK $a] levels [get_property LOGIC_LEVELS $a] data [get_property DATAPATH_DELAY $a]"
puts "E5PATHS: out of E5 register slack [get_property SLACK $b] levels [get_property LOGIC_LEVELS $b] data [get_property DATAPATH_DELAY $b]"
puts "E5PATHS: into FIFO (build-1 failing endpoints) slack [get_property SLACK $c] levels [get_property LOGIC_LEVELS $c] data [get_property DATAPATH_DELAY $c]"
close_design
exit 0
