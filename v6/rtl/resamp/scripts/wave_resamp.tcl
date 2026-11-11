# v6 block 5 waveform set: tap load, clear, then lane A (1 sample / 2 clk) and lane B (1 / 3) on the same samples.
add_wave_divider {tap load (8,224 writes) and clear}
add_wave /tb_resamp/clk /tb_resamp/rst /tb_resamp/clr /tb_resamp/tw_we
add_wave -radix unsigned /tb_resamp/tw_addr
add_wave -radix hex /tb_resamp/tw_data /tb_resamp/step_r
foreach {n i} {A a B b} {
    add_wave_divider "lane $n: input handshake, output handshake, saturation"
    add_wave /tb_resamp/iv$i /tb_resamp/r$i
    add_wave -radix hex /tb_resamp/id$i
    add_wave /tb_resamp/v$i /tb_resamp/or$i
    add_wave -radix hex /tb_resamp/d$i
    add_wave /tb_resamp/s$i
    add_wave -radix unsigned /tb_resamp/$n/tw_cnt /tb_resamp/$n/sat_cnt
}
run all
