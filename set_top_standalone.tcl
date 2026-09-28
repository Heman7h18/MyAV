open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr
set_property top chan_top_2x_2048M_16iw_16ow_32tps_tb [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
update_compile_order -fileset sim_1
close_project
puts "Successfully set simulation top to chan_top_2x_2048M_16iw_16ow_32tps_tb!"
