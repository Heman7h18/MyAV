open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr

# 1. Add RFNoC Design Sources
add_files -norecurse {
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/noc_block_channelizer.v
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/rfnoc_stubs.v
}

# 2. Add RFNoC Simulation Testbench Sources to sim_1
add_files -fileset sim_1 -norecurse {
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/testbenches/noc_block_channelizer_tb/noc_block_channelizer_tb.sv
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/testbenches/noc_block_channelizer_tb/grc_word_writer.sv
}

# 3. Add Verilog Include Search Paths (for chan_sim.vh and chan_rfnoc_sim.vh)
set_property include_dirs [list \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/testbenches/noc_block_channelizer_tb \
] [current_fileset]

set_property include_dirs [list \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/testbenches/noc_block_channelizer_tb \
] [get_filesets sim_1]

# 4. Set top simulation module
set_property top noc_block_channelizer_tb [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]

# 5. Update compile order and save
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
close_project
puts "Successfully added all RFNoC files to commutator_sim project!"
