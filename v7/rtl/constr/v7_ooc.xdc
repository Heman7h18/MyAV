# v7 out-of-context timing (as v6 block 6): ce_clk = 214.286 MHz (x300.v:290), every port given half the period
create_clock -period 4.667 -name ce_clk [get_ports clk]
set_input_delay  -clock ce_clk 2.333 [get_ports -filter {DIRECTION == IN && NAME != clk}]
set_output_delay -clock ce_clk 2.333 [get_ports -filter {DIRECTION == OUT}]
