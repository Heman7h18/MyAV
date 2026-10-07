# show_waves.tcl -- open the fp_uart project in the Vivado GUI, run the X310 integration testbench
# (demo trace: ant 1, ant 2, ant 8, none) and show the interesting signals in groups.
# Local work, never published.
#   vivado -mode gui -source fp_uart/show_waves.tcl
open_project /home/avgarde/MyAV/fp_uart/project/fp_uart.xpr
# start at time 0 so the signals below are recorded from the beginning
set_property -name {xsim.simulate.runtime} -value {0ns} -objects [get_filesets sim_1]
launch_simulation -simset sim_1 -mode behavioral
set_property -name {xsim.simulate.runtime} -value {all} -objects [get_filesets sim_1]

set T /tb_fp_uart_x300
add_wave_divider "HOST WRITES (settings bus, radio_clk 200 MHz): 248 CTRL, 250 PAIR, 251 CLEAR"
add_wave $T/set_stb
add_wave -radix unsigned $T/set_addr
add_wave -radix hex $T/set_data

add_wave_divider "UART fp_uart_tx"
add_wave $T/g/dut/u_uart/enable
add_wave $T/g/dut/u_uart/txd
add_wave $T/g/dut/u_uart/busy
add_wave -radix unsigned $T/g/dut/u_uart/frames_sent

add_wave_divider "FRONT PANEL: Data[1] = DB-15 pin 3 = serial data to LV8153 D (chip pin 5)"
add_wave {{/tb_fp_uart_x300/pins[1]}}

add_wave_divider "SN74LV8153 model: Y0 = ant 1 ... Y7 = ant 8"
add_wave -radix hex $T/chip/y
add_wave $T/chip/sout
add_wave -radix unsigned $T/chip/n_lat

run all
puts "show_waves: simulation finished -- see the Tcl console for X300 VERDICT"
