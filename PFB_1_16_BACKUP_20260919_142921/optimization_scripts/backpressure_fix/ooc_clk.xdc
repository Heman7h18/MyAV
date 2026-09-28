# ce_clk on the X310 is 214.286 MHz (x300.v:290 -> bus_clk_gen CLKOUT4),
# NOT 200 MHz.  Constraining at 200 MHz would under-constrain the design.
create_clock -period 4.667 -name ce_clk [get_ports clk]
