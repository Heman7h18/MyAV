open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr
open_run impl_1
puts "=== CLOCK NETWORKS ==="
report_clock_networks
puts "=== TIMING REPORT ==="
report_timing -max_paths 5
