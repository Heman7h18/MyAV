# jtag_load.tcl (2026-12-18): load the 1-lane v6.1 HG .bit into the X310 FPGA over the front USB JTAG (volatile: lost at power-off)
# vivado -mode batch -source jtag_load.tcl -tclargs <bit> [list]
set bit [lindex $argv 0]
set mode [lindex $argv 1]
open_hw
connect_hw_server -url localhost:3121
set t [get_hw_targets]
puts "JTAG targets: $t"
if {[llength $t] == 0} { puts "STOP: no JTAG target"; exit 2 }
current_hw_target [lindex $t 0]
open_hw_target
set d [get_hw_devices]
puts "JTAG devices: $d"
set fpga [lindex [get_hw_devices xc7k410t*] 0]
if {$fpga eq ""} { puts "STOP: no xc7k410t on the chain"; exit 3 }
current_hw_device $fpga
refresh_hw_device -update_hw_probes false $fpga
puts "DONE pin (before): [get_property REGISTER.CONFIG_STATUS.BIT14_DONE_PIN $fpga]"
if {$mode eq "list"} { close_hw_target; exit 0 }
set_property PROGRAM.FILE $bit $fpga
puts "programming $bit ..."
program_hw_devices $fpga
refresh_hw_device -update_hw_probes false $fpga
puts "DONE pin (after): [get_property REGISTER.CONFIG_STATUS.BIT14_DONE_PIN $fpga]"
close_hw_target
disconnect_hw_server
puts "JTAG LOAD OK"
