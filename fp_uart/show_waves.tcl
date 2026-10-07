# show_waves.tcl -- open the fp_uart project in the Vivado GUI, run the system testbench and show
# the interesting signals in groups. Local work, never published.
#   vivado -mode gui -source fp_uart/show_waves.tcl
open_project /home/avgarde/MyAV/fp_uart/project/fp_uart.xpr
# start at time 0 so the signals below are recorded from the beginning
set_property -name {xsim.simulate.runtime} -value {0ns} -objects [get_filesets sim_1]
launch_simulation -simset sim_1 -mode behavioral
set_property -name {xsim.simulate.runtime} -value {all} -objects [get_filesets sim_1]

set T /tb_fp_gpio_system
add_wave_divider "HOST WRITES (settings bus, radio_clk 200 MHz)"
add_wave $T/radio_rst
add_wave $T/set_stb
add_wave -radix unsigned $T/set_addr
add_wave -radix hex $T/set_data
add_wave $T/run_rx

add_wave_divider "UART fp_uart_tx"
add_wave $T/uart/enable
add_wave $T/uart/txd
add_wave $T/uart/busy
add_wave $T/uart/second_pending
add_wave -radix unsigned $T/uart/qcnt
add_wave -radix unsigned $T/uart/cpb_l
add_wave -radix unsigned $T/uart/bits_left
add_wave -radix unsigned $T/uart/frames_sent

add_wave_divider "STOCK Ettus fp_gpio_atr (BASE 184)"
add_wave -radix bin $T/fp_gpio_atr/in_idle
add_wave -radix bin $T/fp_gpio_atr/ddr_reg
add_wave -radix bin $T/fp_gpio_atr/atr_disable
add_wave -radix bin $T/fp_gpio_atr/fabric_ctrl

add_wave_divider "FRONT-PANEL PINS (Data[1] = DB-15 pin 3 = LV8153 D, Data[3] = DB-15 pin 5 = LV8153 RESET)"
add_wave {{/tb_fp_gpio_system/pins[1]}}
add_wave {{/tb_fp_gpio_system/pins[3]}}

add_wave_divider "SN74LV8153 model"
add_wave -radix hex $T/chip/y
add_wave $T/chip/sout
add_wave $T/chip/half
add_wave -radix unsigned $T/chip/n_lat
add_wave -radix unsigned $T/chip/n_frames

run all
puts "show_waves: simulation finished -- see the Tcl console for SYSTEM VERDICT"
