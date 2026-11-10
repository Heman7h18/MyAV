# v6 block 2 waveform set: the tag path that was wrong, next to the data path it must follow.
add_wave_divider {input to the PFB (input_buffer output): a gap follows every 364-sample burst}
add_wave /tb_pfb_stages/clk /tb_pfb_stages/buffer_tvalid /tb_pfb_stages/buffer_tready /tb_pfb_stages/buffer_tlast
add_wave -radix unsigned /tb_pfb_stages/buffer_phase
add_wave_divider {take pipeline tvalid_d[7:0]: [5] = old tag shift edge, [6] = data CE + new tag shift, [7] = FIFO write}
add_wave -radix bin /tb_pfb_stages/u_pfb/tvalid_d
add_wave_divider {tag path: phase_d[2] (per clock) -> phase_d[3] .. phase_d[38] (per sample) -> phase_out}
add_wave -radix unsigned /tb_pfb_stages/u_pfb/rd_addr {/tb_pfb_stages/u_pfb/phase_d[2]} {/tb_pfb_stages/u_pfb/phase_d[3]} {/tb_pfb_stages/u_pfb/phase_d[38]}
add_wave_divider {data path: rounded MAC outputs and the FIFO input}
add_wave -radix dec /tb_pfb_stages/u_pfb/pouti /tb_pfb_stages/u_pfb/poutq
add_wave /tb_pfb_stages/u_pfb/fifo_tvalid
add_wave_divider {PFB output (phase tag must count 0,1,2,3 in every frame) -> circ_buffer}
add_wave /tb_pfb_stages/pfb_tvalid /tb_pfb_stages/pfb_tready /tb_pfb_stages/pfb_tlast
add_wave -radix unsigned /tb_pfb_stages/pfb_phase
add_wave -radix hex /tb_pfb_stages/pfb_tdata_s
add_wave_divider {circ_buffer output (where the FFT takes it)}
add_wave /tb_pfb_stages/circ_tvalid /tb_pfb_stages/circ_tlast
add_wave -radix unsigned /tb_pfb_stages/circ_phase
add_wave -radix hex /tb_pfb_stages/circ_tdata
add_wave -radix unsigned /tb_pfb_stages/sent /tb_pfb_stages/out_frames /tb_pfb_stages/bad_frames
run all
