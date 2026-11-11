# v6 block 7 -- OOC constraints for noc_block_channelizer_v6: the X310's two clocks, asynchronous to each other
# (fpga-uhd-3.15/usrp3/top/x300/timing.xdc:78), every port timed against its own clock, half a period each side.
create_clock -period 4.667 -name ce_clk  [get_ports ce_clk]
create_clock -period 5.333 -name bus_clk [get_ports bus_clk]
set_clock_groups -asynchronous -group [get_clocks ce_clk] -group [get_clocks bus_clk]
# crossbar side (bus_clk)
set_input_delay  -clock bus_clk 2.666 [get_ports {i_tdata[*] i_tlast i_tvalid o_tready bus_rst}]
set_output_delay -clock bus_clk 2.666 [get_ports {i_tready o_tdata[*] o_tlast o_tvalid debug[*]}]
# top-level nets to the controller / other lanes (ce_clk)
set_input_delay  -clock ce_clk 2.333 [get_ports {ce_rst sync_cnt[*] sync_release sync_mask_err sync_member_missing tw_i_we tw_i_addr[*] tw_i_data[*]}]
set_output_delay -clock ce_clk 2.333 [get_ports {sync_arm_ok sync_armed sync_ready sync_fill sync_gmask[*] sync_k[*] sync_tmo[*] tw_o_we tw_o_addr[*] tw_o_data[*]}]
