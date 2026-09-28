set src /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
create_project -in_memory -part xc7k410tffg900-2 pfb_1_16
read_verilog [list $src/downselect_2048.v $src/pipe_mux_16_1.v $src/axi_fifo_51.v]
synth_design -top downselect_2048 -part xc7k410tffg900-2
report_utilization -hierarchical -file [pwd]/ds_util_after.rpt
