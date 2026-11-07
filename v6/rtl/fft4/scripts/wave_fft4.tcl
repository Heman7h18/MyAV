# v6 block 1 waveform set (simulation tcl of the project): adds the signals in pipeline order, then runs.
add_wave_divider {clock / reset}
add_wave /tb_fft4/clk /tb_fft4/aresetn
add_wave_divider {input (circ_buffer side): re [15:0], im [31:16]}
add_wave /tb_fft4/s_valid /tb_fft4/s_ready /tb_fft4/s_last
add_wave -radix hex /tb_fft4/s_data
add_wave -radix unsigned /tb_fft4/dut/in_cnt /tb_fft4/dut/reserved
add_wave_divider {S2 butterflies A B C D (17 bit)}
add_wave /tb_fft4/dut/s2_v
add_wave -radix dec /tb_fft4/dut/ar /tb_fft4/dut/ai /tb_fft4/dut/br /tb_fft4/dut/bi /tb_fft4/dut/cr /tb_fft4/dut/ci /tb_fft4/dut/dr /tb_fft4/dut/di
add_wave_divider {S3 X0..X3 full precision (18 bit)}
add_wave /tb_fft4/dut/s3_v
add_wave -radix dec {/tb_fft4/dut/v[0]} {/tb_fft4/dut/v[1]} {/tb_fft4/dut/v[2]} {/tb_fft4/dut/v[3]} {/tb_fft4/dut/v[4]} {/tb_fft4/dut/v[5]} {/tb_fft4/dut/v[6]} {/tb_fft4/dut/v[7]}
add_wave_divider {S4/S5 block floating point: fit flags, chosen exponent}
add_wave /tb_fft4/dut/s4_v
add_wave -radix bin /tb_fft4/dut/f0 /tb_fft4/dut/f1 /tb_fft4/dut/f2
add_wave -radix unsigned /tb_fft4/dut/e_sel /tb_fft4/dut/wr_slot /tb_fft4/dut/full_cnt /tb_fft4/dut/rd_slot /tb_fft4/dut/rd_word
add_wave_divider {output (to exp_shifter): tuser [3:0] bin, [12:8] BLK_EXP}
add_wave /tb_fft4/m_valid /tb_fft4/m_ready /tb_fft4/m_last
add_wave -radix hex /tb_fft4/m_data /tb_fft4/m_user
add_wave_divider {testbench counters}
add_wave -radix unsigned /tb_fft4/sent /tb_fft4/got /tb_fft4/in_stall /tb_fft4/ev_u /tb_fft4/ev_m
run all
