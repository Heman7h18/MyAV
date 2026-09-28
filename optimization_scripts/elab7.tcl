create_project -in_memory -part xc7k410tffg900-2 pfb_1_16 -force
read_ip /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip/xfft/xfft.xci
synth_ip [get_ips xfft]
read_verilog [list \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dp_block_read_first_ram.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dp_block_write_first_ram.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_2.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_3.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_18.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_19.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_51.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_64.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_8.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_18.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_65.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/slicer_48_13.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_cic_M256_N1_R1_iw5_0_corr.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_cic_M256_N1_R1_iw5_0.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_comb_M256_N1_iw5_0.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_mac_0.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_mac.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_rnd.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0_correction_sp_rom.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0_offset_sp_rom.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/comb_M256_N1_iw5_0.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/circ_buffer.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/exp_shifter_2048Mmax_16iw_256avg_len.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/input_buffer.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pipe_mux_16_1.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/downselect_2048.v \
  /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/chan_top_2x_2048M_16iw_16ow_32tps.v \
  ]
synth_design -top chan_top_2x_2048M_16iw_16ow_32tps -part xc7k410tffg900-2 -mode out_of_context
report_utilization -hierarchical -file /tmp/claude-1000/-home-avgarde-MyAV/7c9cad04-afa9-43f5-a1a8-664ebf67f20c/scratchpad/chantop7_util.rpt
