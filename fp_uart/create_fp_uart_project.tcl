# create_fp_uart_project.tcl -- Vivado 2018.3 GUI project for fp_uart (simulation phase).
# Local work, never published. Builds nothing for the X310; the project only references files.
#   source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh
#   vivado -mode batch -source fp_uart/create_fp_uart_project.tcl     (once)
#   vivado fp_uart/project/fp_uart.xpr                                   (open the GUI)
# Simulation top: tb_fp_gpio_system (short: about 3 million clocks). To run the unit testbench,
# set the simulation top to tb_fp_uart_tx and the generic QUICK=1 (Simulation Settings).
set here [file normalize [file dirname [info script]]]
set E    /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib/control
create_project fp_uart $here/project -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]

add_files -norecurse $here/rtl/fp_uart_tx.v
set_property top fp_uart_tx [current_fileset]
add_files -fileset constrs_1 -norecurse $here/ooc/fp_uart_clk.xdc

add_files -fileset sim_1 -norecurse [list \
    $here/tb/lv8153_model.v $here/tb/tb_fp_uart_tx.v $here/tb/tb_fp_gpio_system.v $here/tb/exp_lv8153.vh \
    $E/setting_reg.v $E/gpio_atr.v $E/gpio_atr_io.v]
set_property file_type {Verilog Header} [get_files $here/tb/exp_lv8153.vh]
set_property include_dirs [list $here/tb] [get_filesets sim_1]
set_property top tb_fp_gpio_system [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
set_property -name {xsim.simulate.runtime} -value {all} -objects [get_filesets sim_1]
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
puts "fp_uart project: $here/project/fp_uart.xpr"
