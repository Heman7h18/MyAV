open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr
open_run impl_1
puts "=== GET PINS OF CLK ==="
puts "ce_clk net loads: [llength [get_pins -of_objects [get_nets ce_clk]]]"
puts "bus_clk net loads: [llength [get_pins -of_objects [get_nets bus_clk]]]"
puts "All sequential cells: [llength [all_registers]]"
