# Waveform set for tb_coherent_start. In the Tcl console of the open simulation:
#   source /home/avgarde/MyAV/manual_sim/coherent_start_sim/wave_coherent.tcl
# then:  restart   and   run all
set T /tb_coherent_start
add_wave_divider "clock, cycle count, shared ADC sample index"
add_wave $T/rclk
add_wave -radix unsigned $T/rcyc
add_wave -radix unsigned $T/adc_n
add_wave_divider "time: radio core 0 / radio core 1 counters (vita_time) and the sync pulse"
add_wave $T/sync_in
add_wave -radix unsigned $T/vt0
add_wave -radix unsigned $T/vt1
add_wave_divider "test phase (2 = START, 3 = RESYNC, 4/5/6 = negative controls)"
add_wave -radix unsigned $T/phase
add_wave_divider "the 4 channels' outputs (bit k = channel k)"
add_wave -radix bin $T/rx_tvalid
add_wave -radix bin $T/rx_run
add_wave -radix unsigned $T/rx_tdata
# per-channel internals of rx_control_gen3 (xsim names the generate scopes "\CH[k].u_rx ")
set k 0
foreach s [lsearch -all -inline [get_scopes $T/*] {*u_rx*}] {
  add_wave_divider "channel $k: rx_control_gen3 (ibs_state 0 = idle, 1 = running; now = vita_time == T)"
  current_scope $s
  add_wave -radix unsigned [get_objects ibs_state]
  add_wave -radix unsigned [get_objects rcvtime]
  add_wave [get_objects now]
  add_wave [get_objects late]
  current_scope $T
  incr k
}
add_wave_divider "part B: channelizer input (v = valid, i = sample count) and first output records"
foreach k {0 1 2 3} {
  add_wave $T/v$k
  add_wave -radix unsigned $T/i$k
  add_wave $T/u_g$k/u_core/down_sel_tvalid
  add_wave -radix hex $T/u_g$k/u_core/down_sel_tdata
}
puts "waves added. Now type:  restart   then   run all"
