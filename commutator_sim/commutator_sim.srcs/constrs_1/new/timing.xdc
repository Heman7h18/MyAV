# Timing Constraints for noc_block_channelizer (RFNoC PFB Channelizer Top Level)
# ce_clk  = 200 MHz Computation Engine Clock (5.000 ns period)
# bus_clk = 166 MHz Network Bus Clock (6.000 ns period)
create_clock -period 5.000 -name ce_clk  -waveform {0.000 2.500} [get_ports ce_clk]
create_clock -period 6.000 -name bus_clk -waveform {0.000 3.000} [get_ports bus_clk]

# Configuration Voltage & Bank Voltage Properties
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]

# Bitstream Unconstrained Pin Settings
set_property BITSTREAM.General.UnconstrainedPins {Allow} [current_design]

# DRC Severity Overrides for Core Logic Bitstream Build
set_property SEVERITY {Warning} [get_drc_checks NSTD-1]
set_property SEVERITY {Warning} [get_drc_checks UCIO-1]
