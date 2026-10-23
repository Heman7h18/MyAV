source /home/avgarde/MyAV/manual_sim/coherent_start_sim/wave_coherent.tcl
puts "NWAVES [llength [get_waves *]]"
run 25us
puts "vt0=[get_value -radix unsigned /tb_coherent_start/vt0] ch0_state=[get_value /tb_coherent_start/CH\[0\]/u_rx/ibs_state]"
quit
