# v6 block 6 waveform set: lanes 0 and 2 of a DF pair -- time gate -> hold FIFO -> group release -> flush -> core.
set L0 /tb_sync/u_grp/\\L\[0\]\\.lane/u_sync
set L2 /tb_sync/u_grp/\\L\[2\]\\.lane/u_sync
set C  /tb_sync/u_grp/ctrl
add_wave_divider {controller: 64-bit counter, the group's registered terms, decision (rel) and release edge (release_out)}
add_wave /tb_sync/clk
add_wave -radix unsigned $C/cnt
add_wave -radix bin $C/armed $C/ready $C/all_r $C/any_r $C/fill_r $C/rel $C/release_out $C/mask_err $C/member_missing
foreach {n L} [list 0 $L0 2 $L2] {
    add_wave_divider "lane $n: input packets (has_time / eob / vita_time per packet) and the time gate"
    add_wave $L/in_valid $L/in_ready $L/in_last $L/in_has_time $L/in_eob
    add_wave -radix unsigned $L/in_time $L/t_start_l
    add_wave $L/sof $L/gate_open $L/pkt_pass $L/ended $L/ldp
    add_wave -radix unsigned $L/stale_pkts $L/notime_pkts
    add_wave_divider "lane $n: state (0 IDLE 1 ARMED 2 RUN), hold FIFO level, ready, release, flush zeros, core feed"
    add_wave -radix unsigned $L/state $L/lvl
    add_wave $L/settled $L/st_ready $L/release_in $L/go $L/core_release
    add_wave -radix unsigned $L/zcnt
    add_wave $L/core_valid $L/core_ready $L/gate_hold
    add_wave -radix hex $L/core_data
    add_wave -radix unsigned $L/t_first $L/t_rel $L/t_go $L/vita_first
}
add_wave_divider {lane 0 / lane 2 core output = packets (W0 A5 ant, W1 LO/2, W2 slots, IQ)}
add_wave -radix bin /tb_sync/m_valid /tb_sync/m_last
add_wave -radix hex /tb_sync/f_mdata
run all
