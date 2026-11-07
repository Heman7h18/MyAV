# fft4 out-of-context timing: ce_clk of the X310 image = bus_clk_gen CLKOUT4 = 214.286 MHz (x300.v:290)
create_clock -period 4.667 -name ce_clk [get_ports aclk]
# Port paths: fft4 sits between circ_buffer and exp_shifter on the same clock. Give each port half the period
# to the neighbour (2.333 ns), so the paths through tready/tvalid and the clock enables of the output register
# are timed too (review 2026-11-07 #2: without these, 36 inputs / 41 outputs were unconstrained).
set_input_delay  -clock ce_clk 2.333 [get_ports -filter {DIRECTION == IN && NAME != aclk}]
set_output_delay -clock ce_clk 2.333 [get_ports -filter {DIRECTION == OUT}]
