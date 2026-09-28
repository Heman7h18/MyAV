# Vivado 2022.2 Batch Synthesis & Implementation Script for RFNoC PFB Channelizer
# Target Device: Xilinx Kintex-7 410T (xc7k410tffg900-2) for USRP X310 / NI 2942

set proj_name "rfnoc_channelizer_build"
set proj_dir "/home/avgarde/MyAV/rfnoc_channelizer_build"
set part "xc7k410tffg900-2"

create_project rfnoc_channelizer_build /home/avgarde/MyAV/rfnoc_channelizer_build -part xc7k410tffg900-2 -force

set src_dir "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog"
set rfnoc_dir "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer"
set ip_xci "/home/avgarde/MyAV/commutator_sim/commutator_sim.srcs/sources_1/ip/xfft_16/xfft_16.xci"

add_files [list \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/rfnoc_stubs.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/noc_block_channelizer.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/chan_top_2x_2048M_16iw_16ow_32tps.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/input_buffer.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pfb_2x_2048Mmax_16iw_16ow_32tps.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_mac.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_mac_0.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_rnd.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/circ_buffer.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/exp_shifter_2048Mmax_16iw_256avg_len.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0_correction_sp_rom.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0_offset_sp_rom.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/comb_M256_N1_iw5_0.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_cic_M256_N1_R1_iw5_0.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_cic_M256_N1_R1_iw5_0_corr.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_comb_M256_N1_iw5_0.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/downselect_2048.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pipe_mux_2048_1.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_65.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_18.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_8.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dp_block_read_first_ram.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dp_block_write_first_ram.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/slicer_48_13.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_2.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_3.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_18.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_19.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_51.v" \
  "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_64.v" \
]

add_files /home/avgarde/MyAV/commutator_sim/commutator_sim.srcs/sources_1/ip/xfft_16/xfft_16.xci
set_property top noc_block_channelizer [current_fileset]

update_compile_order -fileset sources_1
upgrade_ip [get_ips xfft_16]
generate_target all [get_ips xfft_16]

puts "\n=========================================================="
puts "  STARTING SYNTHESIS & BITSTREAM GENERATION FOR USRP X310 "
puts "=========================================================="

synth_design -top noc_block_channelizer -part xc7k410tffg900-2 -mode out_of_context

write_checkpoint -force /home/avgarde/MyAV/rfnoc_channelizer_synth.dcp
report_utilization -file /home/avgarde/MyAV/rfnoc_channelizer_final_utilization.txt

puts "\n=========================================================="
puts "  RFNOC CHANNELIZER BITSTREAM PREPARATION COMPLETE!       "
puts "=========================================================="
close_project
