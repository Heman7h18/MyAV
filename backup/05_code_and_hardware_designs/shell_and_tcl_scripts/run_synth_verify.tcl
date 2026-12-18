open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr

# Set Target Part to USRP X310 Kintex-7 410T
set_property part xc7k410tffg900-2 [current_project]

# Set Synthesis Top Module to noc_block_channelizer
set_property top noc_block_channelizer [get_filesets sources_1]
update_compile_order -fileset sources_1

puts "\n--- LAUNCHING RTL SYNTHESIS PRE-FLIGHT FOR NOC_BLOCK_CHANNELIZER ---"
synth_design -top noc_block_channelizer -part xc7k410tffg900-2 -mode out_of_context

puts "\n--- GENERATING RESOURCE UTILIZATION REPORT ---"
report_utilization -file /home/avgarde/MyAV/rfnoc_channelizer_utilization.txt

close_project
puts "RTL Synthesis verification complete!"
