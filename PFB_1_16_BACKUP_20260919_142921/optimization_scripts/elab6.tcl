create_project -in_memory -part xc7k410tffg900-2 pfb_1_16
set v /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
read_verilog [list \
  $v/dp_block_read_first_ram.v \
  $v/dp_block_write_first_ram.v \
  $v/axi_fifo_2.v \
  $v/axi_fifo_3.v \
  $v/axi_fifo_18.v \
  $v/axi_fifo_19.v \
  $v/axi_fifo_51.v \
  $v/axi_fifo_64.v \
  $v/count_cycle_cw16_8.v \
  $v/count_cycle_cw16_18.v \
  $v/count_cycle_cw16_65.v \
  $v/slicer_48_13.v \
  $v/dsp48_cic_M256_N1_R1_iw5_0_corr.v \
  $v/dsp48_cic_M256_N1_R1_iw5_0.v \
  $v/dsp48_comb_M256_N1_iw5_0.v \
  $v/dsp48_pfb_mac_0.v \
  $v/dsp48_pfb_mac.v \
  $v/dsp48_pfb_rnd.v \
  $v/cic_M256_N1_R1_iw5_0_correction_sp_rom.v \
  $v/cic_M256_N1_R1_iw5_0_offset_sp_rom.v \
  $v/comb_M256_N1_iw5_0.v \
  $v/cic_M256_N1_R1_iw5_0.v \
  $v/circ_buffer.v \
  $v/exp_shifter_2048Mmax_16iw_256avg_len.v \
  $v/input_buffer.v \
  $v/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  $v/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v \
  $v/pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  $v/pipe_mux_16_1.v \
  $v/downselect_2048.v \
  $v/chan_top_2x_2048M_16iw_16ow_32tps.v \
  /tmp/claude-1000/-home-avgarde-MyAV/7c9cad04-afa9-43f5-a1a8-664ebf67f20c/scratchpad/xfft_stub.v ]
synth_design -top chan_top_2x_2048M_16iw_16ow_32tps -part xc7k410tffg900-2 -mode out_of_context
report_utilization -hierarchical -file /tmp/claude-1000/-home-avgarde-MyAV/7c9cad04-afa9-43f5-a1a8-664ebf67f20c/scratchpad/chantop_util_after.rpt
