# v6.1 copy of v6/rtl/top/oot/Makefile.inc: the 4 changed sources from v6/rtl/v61/src + the raw packetiser + dBFS code.
# v6 block 8 -- RFNoC OOT makefile for the v6 image: every source of the four v6 lanes, the sync controller and the
# wrapper (the same files, by path, that the block 3-7 gates compiled; v6/rtl/sync/build/core_files.txt + block 5-7).
# Passed to uhd_image_builder with -I v6/rtl/top/oot (the builder writes OOT_DIR + include into Makefile.OOT.inc of
# the Ettus tree COPY v6/build/fpga-uhd-3.15-v6). No IP: fft4 replaces the theseus xfft.

RFNOC_SRCS += \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/input_buffer.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/circ_buffer.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dp_block_read_first_ram.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dp_block_write_first_ram.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_mac_0.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_mac.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_pfb_rnd.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_2.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_3.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_18.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_19.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_51.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/axi_fifo_64.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_8.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_18.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/count_cycle_cw16_65.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/exp_shifter_2048Mmax_16iw_256avg_len.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0_correction_sp_rom.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/cic_M256_N1_R1_iw5_0_offset_sp_rom.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/comb_M256_N1_iw5_0.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_cic_M256_N1_R1_iw5_0.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_cic_M256_N1_R1_iw5_0_corr.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/dsp48_comb_M256_N1_iw5_0.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/downselect_2048.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/pipe_mux_16_1.v \
/home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/slicer_48_13.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/pfb/src/v6_pfb_2x.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/pfb/src/v6_mem_ctrl_pfb.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/pfb/src/v6_tap_rom_m4.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/fft4/src/fft4.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/core/src/v6_chan_top.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/gate/src/v6_chan_activity_det.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_chan_pkt_gate.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_sync_lane.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_lane.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/sync/src/v6_sync_ctrl.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/resamp/src/v6_resampler.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/noc_block_channelizer_v6.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_raw_pkt.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_dbfs_code.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/top/v6_noc_block_ddc.v \

