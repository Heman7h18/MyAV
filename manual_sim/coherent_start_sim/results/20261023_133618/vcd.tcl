open_vcd /tmp/claude-1000/-home-avgarde-MyAV/2c6a5f23-e54d-4d40-b74d-d0fe3e832ae8/scratchpad/lesson/partA.vcd
set T /tb_coherent_start
log_vcd [get_objects $T/rclk $T/rcyc $T/adc_n $T/vt0 $T/vt1 $T/sync_in $T/phase $T/rx_tvalid $T/rx_tlast $T/rx_run $T/rc_stb $T/tk_stb $T/rc_addr $T/rc_data]
foreach s [lsearch -all -inline [get_scopes $T/*] {*u_rx*}] { current_scope $s; log_vcd [get_objects ibs_state now late rcvtime command_valid rx_tdata store_command]; current_scope $T }
current_scope $T/u_tk0; log_vcd [get_objects armed time_event]; current_scope $T/u_tk1; log_vcd [get_objects armed time_event]; current_scope $T
run all
close_vcd
quit
