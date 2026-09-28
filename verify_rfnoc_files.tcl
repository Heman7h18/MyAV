open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr

puts "\n=========================================================="
puts "       VIVADO PROJECT FILE INTEGRITY PROOF REPORT        "
puts "=========================================================="

puts "\n--- DESIGN SOURCES (sources_1) ---"
foreach f [get_files -of_objects [get_filesets sources_1]] {
    puts "  DESIGN FILE -> $f"
}

puts "\n--- SIMULATION SOURCES (sim_1) ---"
foreach f [get_files -of_objects [get_filesets sim_1]] {
    puts "  SIM FILE    -> $f"
}

puts "\n--- TOP SIMULATION MODULE ---"
puts "  TOP MODULE  -> [get_property top [get_filesets sim_1]]"

puts "\n--- VERILOG INCLUDE SEARCH PATHS ---"
puts "  INCLUDE DIRS -> [get_property include_dirs [current_fileset]]"
puts "==========================================================\n"
close_project
