# v6 block 4 waveform set: the core's channels -> detector mask -> packet gate -> packets.
add_wave_divider {core input: Real [31:16], Imag [15:0] (tones switch on / off by sample index)}
add_wave /tb_core_gated/clk /tb_core_gated/in_valid /tb_core_gated/in_ready
add_wave -radix unsigned /tb_core_gated/sent
add_wave_divider {downselect -> gate: one record per channel, tuser [1:0] = channel}
add_wave /tb_core_gated/dut/down_sel_tvalid /tb_core_gated/dut/down_sel_tready
add_wave -radix unsigned {/tb_core_gated/dut/down_sel_tuser[1:0]}
add_wave -radix hex /tb_core_gated/dut/down_sel_tdata
add_wave_divider {detector: mask bit k = channel k open (after debounce, held for the hang)}
add_wave -radix bin /tb_core_gated/det_mask
add_wave -radix unsigned /tb_core_gated/det_occupancy
add_wave /tb_core_gated/dut/g_gate/det_tick
add_wave_divider {gate: snapshot at the opening ch0, packet open, frames done, payload count}
add_wave -radix bin /tb_core_gated/dut/g_gate/u_gate/mask_r /tb_core_gated/dut/g_gate/u_gate/M
add_wave /tb_core_gated/dut/g_gate/u_gate/pkt_open /tb_core_gated/dut/g_gate/u_gate/aligned
add_wave -radix unsigned /tb_core_gated/dut/g_gate/u_gate/F_l /tb_core_gated/dut/g_gate/u_gate/fdone /tb_core_gated/dut/g_gate/u_gate/pcnt
add_wave -radix hex /tb_core_gated/dut/g_gate/u_gate/lo_l /tb_core_gated/dut/g_gate/u_gate/ant_l
add_wave_divider {gate output = packets: W0 A5 ant 0000, W1 LO/2, W2 channel slots, then IQ; tlast on the last word}
add_wave /tb_core_gated/m_valid /tb_core_gated/m_ready /tb_core_gated/m_last
add_wave -radix hex /tb_core_gated/m_data
add_wave -radix unsigned /tb_core_gated/dut/g_gate/u_gate/hs
add_wave_divider {monitors (must stay 0 / constant)}
add_wave /tb_core_gated/up_stall /tb_core_gated/frame_err /tb_core_gated/gate_hold
add_wave -radix hex /tb_core_gated/gate_flags
run all
