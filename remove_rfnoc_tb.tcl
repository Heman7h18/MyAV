open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr
catch { remove_files -fileset sim_1 [get_files -of_objects [get_filesets sim_1] noc_block_channelizer_tb.sv] }
catch { remove_files -fileset sim_1 [get_files -of_objects [get_filesets sim_1] grc_word_writer.sv] }
set_property top chan_top_2x_2048M_16iw_16ow_32tps_tb [get_filesets sim_1]
update_compile_order -fileset sim_1
close_project
puts "Successfully removed RFNoC testbench files from sim_1 set!"
