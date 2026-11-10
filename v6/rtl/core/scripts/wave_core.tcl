# v6 block 3 waveform set: one input sample's path through the whole 1:4 core.
add_wave_divider {core input (the host's samples): Real [31:16], Imag [15:0]}
add_wave /tb_v6_core/clk /tb_v6_core/in_valid /tb_v6_core/in_ready
add_wave -radix hex /tb_v6_core/in_data
add_wave_divider {input_buffer -> PFB: frames of 4 words, phases 0..3}
add_wave /tb_v6_core/dut/buffer_tvalid /tb_v6_core/dut/buffer_tready
add_wave -radix unsigned /tb_v6_core/dut/buffer_phase
add_wave_divider {PFB -> circ_buffer (phase tag, block 2)}
add_wave /tb_v6_core/dut/pfb_tvalid /tb_v6_core/dut/pfb_tlast
add_wave -radix unsigned /tb_v6_core/dut/pfb_phase
add_wave_divider {circ_buffer -> fft4: one frame = 4 words, tlast on the 4th}
add_wave /tb_v6_core/dut/circ_tvalid /tb_v6_core/dut/circ_tready /tb_v6_core/dut/circ_tlast
add_wave -radix hex /tb_v6_core/dut/circ_tdata
add_wave_divider {fft4 -> exp_shifter: tuser [3:0] = channel, [12:8] = BLK_EXP}
add_wave /tb_v6_core/dut/fft_tvalid /tb_v6_core/dut/fft_tready /tb_v6_core/dut/fft_tlast
add_wave -radix hex /tb_v6_core/dut/fft_tdata_s /tb_v6_core/dut/fft_tuser_raw
add_wave_divider {exp_shifter: shift = BLK_EXP - 2 (HEAD_ROOM 2), then downselect (all 4 channels pass)}
add_wave -radix dec /tb_v6_core/dut/u_shifter/shift_val
add_wave /tb_v6_core/dut/shift_tvalid
add_wave -radix hex /tb_v6_core/dut/shift_tdata /tb_v6_core/dut/shift_tuser
add_wave_divider {core output (count_cycle: tlast every 352 records = 88 frames)}
add_wave /tb_v6_core/m_valid /tb_v6_core/m_ready /tb_v6_core/m_last
add_wave -radix hex /tb_v6_core/m_data /tb_v6_core/m_user
add_wave_divider {contract monitors (must stay 0)}
add_wave /tb_v6_core/up_stall /tb_v6_core/dut/u_shifter/almost_full /tb_v6_core/dut/u_downselect/almost_full
add_wave -radix unsigned /tb_v6_core/sent /tb_v6_core/n_out
run all
