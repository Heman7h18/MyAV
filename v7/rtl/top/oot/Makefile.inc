# v7 -- RFNoC OOT makefile: the four 1:16 lanes (v7 sources + unchanged v6 / v6.1 / theseus ones) and the theseus 16-point xfft IP,
# hooked in exactly as the v5 image did (fpga-rfnoc/m2_channelizer/Makefile.inc). For uhd_image_builder -I v7/rtl/top/oot.
CHAN_IP_DIR := /home/avgarde-imsi-2/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip
include $(CHAN_IP_DIR)/xfft/Makefile.inc
LIB_OOT_IP_XCI_SRCS = $(LIB_IP_CHANNELIZER_XFFT_SRCS)
LIB_OOT_IP_SYNTH_OUTPUTS = $(LIB_IP_CHANNELIZER_XFFT_OUTS)
LIB_IP_XCI_SRCS += $(LIB_IP_CHANNELIZER_XFFT_SRCS)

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
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_pfb_2x.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_mem_ctrl_pfb.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_tap_rom_m16.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_chan_top.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/gate/src/v6_chan_activity_det.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_chan_pkt_gate.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_sync_lane.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/v7_lane.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/sync/src/v6_sync_ctrl.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/resamp/src/v6_resampler.v \
/home/avgarde-imsi-2/MyAV/v7/rtl/src/noc_block_channelizer_v7.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_raw_pkt.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/v61/src/v6_dbfs_code.v \
/home/avgarde-imsi-2/MyAV/v6/rtl/top/v6_noc_block_ddc.v \

