# Clean-build throttled functional sim of the narrowed 1:16 core.
# DUT: current Step-7 RTL (fixed-16 xfft, baked M=16 taps, all-pass default).
# TB : Phase-0 faithful chan_top_2x_2048M_16iw_16ow_32tps_tb (flow_ctrl 2/3 duty
#      driving m_axis_tready -> genuine output backpressure).
# Goal: prove out/in ~= 2.0 and tones at +31.25 kHz UNDER backpressure.

set V /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
set IP /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip/xfft/xfft.xci
set PROJ /home/avgarde/MyAV/pfb_ver_bp4
set SCR  /tmp/claude-1000/-home-avgarde-MyAV/56dcc636-5da4-48c2-86bf-82d3094d087b/scratchpad

create_project -force pfb_ver_bp4 $PROJ -part xc7k410tffg900-2

# ---- RTL (same file set proven by elab7) ----
add_files -norecurse [list \
  $V/dp_block_read_first_ram.v $V/dp_block_write_first_ram.v \
  $V/axi_fifo_2.v $V/axi_fifo_3.v $V/axi_fifo_18.v $V/axi_fifo_19.v \
  $V/axi_fifo_51.v $V/axi_fifo_64.v \
  $V/count_cycle_cw16_8.v $V/count_cycle_cw16_18.v $V/count_cycle_cw16_65.v \
  $V/slicer_48_13.v \
  $V/dsp48_cic_M256_N1_R1_iw5_0_corr.v $V/dsp48_cic_M256_N1_R1_iw5_0.v \
  $V/dsp48_comb_M256_N1_iw5_0.v $V/dsp48_pfb_mac_0.v $V/dsp48_pfb_mac.v \
  $V/dsp48_pfb_rnd.v \
  $V/cic_M256_N1_R1_iw5_0_correction_sp_rom.v $V/cic_M256_N1_R1_iw5_0_offset_sp_rom.v \
  $V/comb_M256_N1_iw5_0.v $V/cic_M256_N1_R1_iw5_0.v \
  $V/circ_buffer.v $V/exp_shifter_2048Mmax_16iw_256avg_len.v $V/input_buffer.v \
  $V/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  $V/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v \
  $V/pfb_2x_2048Mmax_16iw_16ow_32tps.v \
  $V/pipe_mux_16_1.v $V/downselect_2048.v \
  $V/chan_top_2x_2048M_16iw_16ow_32tps.v ]

# ---- IP ----
add_files -norecurse [list /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog/chan_top_2x_gated.v]
add_files -norecurse $IP

# ---- TB + sim utilities ----
add_files -fileset sim_1 -norecurse [list \
  $V/grc_word_reader.sv $V/grc_word_writer.sv \
  /home/avgarde/MyAV/optimization_scripts/backpressure_fix/tb_ver_bp4.v ]

set_property top tb_stress_ver_bp4 [get_filesets sim_1]
set_property top_lib xil_defaultlib [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1

# IP behavioral sim model
generate_target simulation [get_ips xfft]

# run long enough for a full-frame capture under throttle
set_property -name {xsim.simulate.runtime} -value {400us} -objects [get_filesets sim_1]
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects [get_filesets sim_1]

puts "=== launching throttled simulation ==="
launch_simulation
puts "=== simulation finished ==="
