create_project -in_memory -part xc7k410tffg900-2 mk16b -force
create_ip -name xfft -vendor xilinx.com -library ip -version 9.1 -module_name xfft
set_property -dict [list \
  CONFIG.transform_length {16} \
  CONFIG.implementation_options {pipelined_streaming_io} \
  CONFIG.run_time_configurable_transform_length {true} \
  CONFIG.input_width {16} \
  CONFIG.phase_factor_width {25} \
  CONFIG.scaling_options {block_floating_point} \
  CONFIG.rounding_modes {convergent_rounding} \
  CONFIG.output_ordering {natural_order} \
  CONFIG.xk_index {true} \
  CONFIG.throttle_scheme {nonrealtime} \
  CONFIG.complex_mult_type {use_mults_resources} \
  CONFIG.butterfly_type {use_luts} \
  CONFIG.aclken {false} \
  CONFIG.aresetn {true} \
  CONFIG.cyclic_prefix_insertion {false} \
  CONFIG.data_format {fixed_point} \
  CONFIG.ovflo {false} \
] [get_ips xfft]
set xci [get_property IP_FILE [get_ips xfft]]
puts "XCI=$xci"
