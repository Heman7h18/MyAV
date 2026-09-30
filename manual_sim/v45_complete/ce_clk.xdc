# ce_clk = 214.286 MHz (period 4.667 ns) -- the channelizer core clock (C10)
create_clock -name ce_clk -period 4.667 [get_ports clk]
