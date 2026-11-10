# Clock-by-clock trace of the whole v6 core (same run as the Vivado GUI: S2 stimulus, bursts 364/200), 70 clocks from
# T0. Samples 1 ns after each rising edge (= the value held during that clock cycle).
set D /tb_v6_core/dut
set sig [list /tb_v6_core/in_valid /tb_v6_core/in_ready /tb_v6_core/in_data \
  $D/buffer_tvalid $D/buffer_phase $D/buffer_tdata \
  $D/pfb_tvalid $D/pfb_phase $D/pfb_tdata_s $D/pfb_tdata \
  $D/circ_tvalid $D/circ_tlast $D/circ_phase $D/circ_tdata \
  $D/fft_tvalid $D/fft_tdata_s $D/fft_tuser_raw \
  $D/u_shifter/shift_val $D/shift_tvalid $D/shift_tdata $D/shift_tuser \
  /tb_v6_core/m_valid /tb_v6_core/m_data /tb_v6_core/m_user /tb_v6_core/m_last]
set names {in_valid in_ready in_data buf_valid buf_phase buf_data pfb_valid pfb_phase pfb_tdata_s pfb_tdata circ_valid circ_last circ_phase circ_data fft_valid fft_data fft_user shift_val shf_valid shf_data shf_user out_valid out_data out_user out_last}
set out [open $::env(TRACE_OUT) w]
puts $out "t_ns,[join $names ,]"
set T0 $::env(TRACE_T0)
run [expr {$T0 + 1.0}] ns
for {set n 0} {$n < 70} {incr n} {
  set row [format %.3f [expr {$T0 + 1.0 + $n * 4.667}]]
  foreach s $sig { lappend row [get_value -radix hex $s] }
  puts $out [join $row ,]
  run 4.667 ns
}
close $out
quit
