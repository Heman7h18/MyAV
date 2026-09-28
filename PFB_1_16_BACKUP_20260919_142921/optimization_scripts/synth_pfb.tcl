set src /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
create_project -in_memory -part xc7k410tffg900-2 pfb_1_16
read_verilog [list \
  $src/pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  $src/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  $src/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v \
  $src/dp_block_read_first_ram.v \
  $src/dp_block_write_first_ram.v \
  $src/dsp48_pfb_mac.v $src/dsp48_pfb_mac_0.v $src/dsp48_pfb_rnd.v \
  $src/axi_fifo_3.v]
synth_design -top pfb_2x_2048Mmax_16iw_16ow_32tps -part xc7k410tffg900-2
report_utilization -hierarchical -file [pwd]/pfb_util_after.rpt
