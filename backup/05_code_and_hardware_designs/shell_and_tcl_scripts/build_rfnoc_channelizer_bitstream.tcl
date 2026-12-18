# Vivado 2022.2 Synthesis Script for RFNoC PFB Channelizer (theseus-cores architecture)
# Target Part: Kintex-7 410T (xc7k410tffg900-2) for NI USRP-2945 / Ettus X310

set proj_name "rfnoc_channelizer_synth"
set proj_dir "/home/avgarde/MyAV/rfnoc_channelizer_synth"
set part "xc7k410tffg900-2"

# Create/Overwrite Vivado project
create_project $proj_name $proj_dir -part $part -force

# Define paths
set src_dir "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog"
set rfnoc_dir "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer"
set ip_xci "/home/avgarde/MyAV/commutator_sim/commutator_sim.srcs/sources_1/ip/xfft_16/xfft_16.xci"

# Add Verilog sources
add_files [list \
  "${rfnoc_dir}/rfnoc_stubs.v" \
  "${rfnoc_dir}/noc_block_channelizer.v" \
  "${src_dir}/chan_top_2x_2048M_16iw_16ow_32tps.v" \
  "${src_dir}/input_buffer.v" \
  "${src_dir}/pfb_2x_2048Mmax_16iw_16ow_32tps.v" \
  "${src_dir}/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v" \
  "${src_dir}/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v" \
  "${src_dir}/dsp48_pfb_mac.v" \
  "${src_dir}/dsp48_pfb_mac_0.v" \
  "${src_dir}/dsp48_pfb_rnd.v" \
  "${src_dir}/circ_buffer.v" \
  "${src_dir}/exp_shifter_2048Mmax_16iw_256avg_len.v" \
  "${src_dir}/cic_M256_N1_R1_iw5_0.v" \
  "${src_dir}/cic_M256_N1_R1_iw5_0_correction_sp_rom.v" \
  "${src_dir}/cic_M256_N1_R1_iw5_0_offset_sp_rom.v" \
  "${src_dir}/comb_M256_N1_iw5_0.v" \
  "${src_dir}/dsp48_cic_M256_N1_R1_iw5_0.v" \
  "${src_dir}/dsp48_cic_M256_N1_R1_iw5_0_corr.v" \
  "${src_dir}/dsp48_comb_M256_N1_iw5_0.v" \
  "${src_dir}/downselect_2048.v" \
  "${src_dir}/pipe_mux_2048_1.v" \
  "${src_dir}/count_cycle_cw16_65.v" \
  "${src_dir}/count_cycle_cw16_18.v" \
  "${src_dir}/count_cycle_cw16_8.v" \
  "${src_dir}/dp_block_read_first_ram.v" \
  "${src_dir}/dp_block_write_first_ram.v" \
  "${src_dir}/slicer_48_13.v" \
  "${src_dir}/axi_fifo_2.v" \
  "${src_dir}/axi_fifo_3.v" \
  "${src_dir}/axi_fifo_18.v" \
  "${src_dir}/axi_fifo_19.v" \
  "${src_dir}/axi_fifo_51.v" \
  "${src_dir}/axi_fifo_64.v" \
]

# Add IP core (xfft_16)
add_files $ip_xci

# Set Top Module
set_property top noc_block_channelizer [current_fileset]

# Add Timing Constraints
set constr_file "${proj_dir}/rfnoc_timing.xdc"
set fp [open $constr_file w]
puts $fp "create_clock -period 5.000 -name bus_clk \[get_ports bus_clk\]"
puts $fp "create_clock -period 5.000 -name ce_clk \[get_ports ce_clk\]"
puts $fp "set_property CFGBVS VCCO \[current_design\]"
puts $fp "set_property CONFIG_VOLTAGE 3.3 \[current_design\]"
puts $fp "set_property BITSTREAM.General.UnconstrainedPins {Allow} \[current_design\]"
puts $fp "set_property SEVERITY {Warning} \[get_drc_checks NSTD-1\]"
puts $fp "set_property SEVERITY {Warning} \[get_drc_checks UCIO-1\]"
close $fp
add_files -fileset constrs_1 $constr_file

# Update IP & Compile Order
update_compile_order -fileset sources_1
upgrade_ip [get_ips xfft_16]
generate_target all [get_ips xfft_16]

# Run Synthesis
puts "--- STARTING RFNOC CHANNELIZER SYNTHESIS ---"
launch_runs synth_1 -jobs 4
wait_on_run synth_1

if {[get_property PROGRESS [get_runs synth_1]] != "100%"} {
    puts "ERROR: Synthesis failed!"
    exit 1
}

# Run Implementation (P&R)
puts "--- STARTING PLACE & ROUTE (IMPLEMENTATION) ---"
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1

if {[get_property PROGRESS [get_runs impl_1]] != "100%"} {
    puts "ERROR: Implementation failed!"
    exit 1
}

puts "--- RFNOC CHANNELIZER BITSTREAM GENERATION COMPLETE ---"
puts "Bitstream saved at: ${proj_dir}/${proj_name}.runs/impl_1/noc_block_channelizer.bit"
