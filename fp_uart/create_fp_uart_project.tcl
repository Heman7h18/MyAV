# create_fp_uart_project.tcl -- Vivado 2018.3 GUI project for fp_uart (simulation only).
# Local work, never published. Builds nothing for the X310; the project only references files.
#   source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh
#   vivado -mode batch -source fp_uart/create_fp_uart_project.tcl     (once)
#   vivado -mode gui -source fp_uart/show_waves.tcl                     (run + waveforms)
# Simulation top: tb_fp_uart_x300 = the X310 integration (UART on Data[1] = DB-15 pin 3, stock
# db_control + front-panel pins, LV8153 model) replaying tb/demo_trace.txt: ant 1, 2, 8, none.
set here [file normalize [file dirname [info script]]]
set E    /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib
create_project fp_uart $here/project -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]

add_files -norecurse [list $here/rtl/fp_uart_tx.v $here/rtl/fp_uart_x300.v]
set_property top fp_uart_x300 [current_fileset]

add_files -fileset sim_1 -norecurse [list \
    $here/tb/lv8153_model.v $here/tb/fp_uart_x300_mut.v $here/tb/tb_fp_uart_x300.v \
    $E/control/setting_reg.v $E/control/gpio_atr.v $E/control/gpio_atr_io.v \
    $E/radio/db_control.v $E/control/simple_spi_core.v]
set_property top tb_fp_uart_x300 [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
set_property generic "TRACE=\"$here/tb/demo_trace.txt\" TX_BIT=1" [get_filesets sim_1]
set_property -name {xsim.elaborate.xelab.more_options} -value {--relax} -objects [get_filesets sim_1]
set_property -name {xsim.simulate.runtime} -value {all} -objects [get_filesets sim_1]
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts "fp_uart project: $here/project/fp_uart.xpr"
