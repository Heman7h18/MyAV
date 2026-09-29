open_checkpoint /home/avgarde/MyAV/bitstream_archive/v45b1_build_outputs_20260928/build-X310_RFNOC_HG/post_route.dcp
foreach g {bus_clk ce_clk radio_clk} {
  set ps [get_timing_paths -setup -group $g -max_paths 4000 -nworst 1]
  set n 0; set skipped 0
  foreach p $ps {
    set s [get_property STARTPOINT_PIN $p]; set e [get_property ENDPOINT_PIN $p]
    if {[string match *x300_pcie_int/* $s] || [string match *x300_pcie_int/* $e]} { incr skipped; continue }
    puts "NONPCIE $g [get_property SLACK $p] $s -> $e"
    incr n; if {$n >= 15} break
  }
  puts "NONPCIE $g skipped_pcie_paths=$skipped"
}
exit
