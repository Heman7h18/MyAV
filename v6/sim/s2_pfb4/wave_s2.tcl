# v6 S2 waveform set (used by create_s2_project.tcl as the simulation tcl): adds the signals, then runs.
add_wave_divider {input (TB driver -> input_buffer)}
add_wave /tb_s2_pfb/clk /tb_s2_pfb/sync_reset /tb_s2_pfb/in_valid /tb_s2_pfb/in_ready
add_wave -radix hex /tb_s2_pfb/in_data
add_wave_divider {input_buffer -> pfb (commutator: phase = which PFB arm)}
add_wave /tb_s2_pfb/buffer_tvalid /tb_s2_pfb/buffer_tready /tb_s2_pfb/buffer_tlast
add_wave -radix unsigned /tb_s2_pfb/buffer_phase
add_wave -radix hex /tb_s2_pfb/buffer_tdata
add_wave_divider {pfb internals (sample RAM addresses, 2 offset bits + 4 phase bits)}
add_wave -radix unsigned /tb_s2_pfb/u_pfb/num_phases /tb_s2_pfb/u_pfb/offset_cnt /tb_s2_pfb/u_pfb/rd_addr /tb_s2_pfb/u_pfb/wr_addr
add_wave /tb_s2_pfb/u_pfb/bot_half /tb_s2_pfb/u_pfb/almost_full
add_wave_divider {pfb -> circ_buffer}
add_wave /tb_s2_pfb/pfb_tvalid /tb_s2_pfb/pfb_tready /tb_s2_pfb/pfb_tlast
add_wave -radix unsigned /tb_s2_pfb/pfb_phase
add_wave -radix hex /tb_s2_pfb/pfb_tdata
add_wave_divider {circ_buffer output (where the xfft takes it)}
add_wave /tb_s2_pfb/circ_tvalid /tb_s2_pfb/circ_tlast
add_wave -radix unsigned /tb_s2_pfb/circ_phase
add_wave -radix hex /tb_s2_pfb/circ_tdata
add_wave_divider {counters}
add_wave -radix unsigned /tb_s2_pfb/sent /tb_s2_pfb/out_beats /tb_s2_pfb/out_frames /tb_s2_pfb/bad_frames /tb_s2_pfb/circ_refused
run all
