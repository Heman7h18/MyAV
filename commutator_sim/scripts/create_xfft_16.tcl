# ==============================================================================
# Tcl Script: Generate a 16-point FFT IP Core (xfft_16)
# Purpose: Drop-in replacement for xfft_2048 in the 1:16 PFB Channelizer
# 
# This creates an FFT IP with:
#   - 16-point MAX transform, Runtime Configurable NFFT (C_HAS_NFFT=1)
#     -> Matches original theseus-cores xfft.xci (except N=16 vs N=2048)
#   - Pipelined Streaming I/O architecture
#   - Block Floating Point scaling
#   - Target: 200 MHz USRP clock domain
#
# Config word format (when C_HAS_NFFT=1, NFFT_MAX=4):
#   s_axis_config_tdata[7:0]:
#     bit  [0]   = FWD_INV  (1=Forward FFT, 0=Inverse FFT)
#     bits [4:1] = NFFT     (value 4 -> 2^4 = 16-point)
#   So for 16-pt Forward FFT: 8'h09 (bit[0]=1, bits[4:1]=4 -> 0b00001001)
#
# Usage: Source this from Vivado Tcl Console:
#   source /home/avgarde/MyAV/commutator_sim/scripts/create_xfft_16.tcl
# ==============================================================================

# Create an in-memory project targeting the same Kintex-7 part
create_project -in_memory -part xc7k70tfbv676-2

# Set output directory for the generated IP
set ip_dir "/home/avgarde/MyAV/commutator_sim/commutator_sim.srcs/sources_1/ip"
file mkdir $ip_dir

# Create the FFT IP core named 'xfft_16'
create_ip -name xfft -vendor xilinx.com -library ip -version 9.1 -module_name xfft_16 -dir $ip_dir

# Configure the IP to match theseus-cores xfft.xci (scaled to N=16 for 1:16 channelizer)
set_property -dict [list \
  CONFIG.transform_length {16} \
  CONFIG.implementation_options {pipelined_streaming_io} \
  CONFIG.target_clock_frequency {200} \
  CONFIG.input_width {16} \
  CONFIG.phase_factor_width {16} \
  CONFIG.scaling_options {block_floating_point} \
  CONFIG.rounding_modes {convergent_rounding} \
  CONFIG.aresetn {true} \
  CONFIG.xk_index {true} \
  CONFIG.throttle_scheme {nonrealtime} \
  CONFIG.output_ordering {natural_order} \
  CONFIG.run_time_configurable_transform_length {true} \
  CONFIG.channels {1} \
  CONFIG.butterfly_type {use_luts} \
  CONFIG.complex_mult_type {use_mults_resources} \
  CONFIG.memory_options_data {block_ram} \
  CONFIG.memory_options_phase_factors {block_ram} \
  CONFIG.memory_options_reorder {block_ram} \
] [get_ips xfft_16]

# Generate all output targets (simulation, synthesis, instantiation template)
generate_target all [get_ips xfft_16]

puts "============================================================"
puts " xfft_16 IP (Runtime Configurable) generated successfully!"
puts " Location: $ip_dir/xfft_16/"
puts " Config: 8'h09 for 16-pt Forward FFT"
puts "============================================================"
