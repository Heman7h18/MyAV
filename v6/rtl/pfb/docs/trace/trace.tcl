# Clock-by-clock trace around the FIRST input gap at the PFB (same run as the Vivado GUI: M=4, bursts 364/200).
# Samples every signal 1 ns after each rising clock edge (= the value held during that clock cycle).
set P /tb_pfb_stages/u_pfb
set sig [list /tb_pfb_stages/buffer_tvalid /tb_pfb_stages/buffer_tready /tb_pfb_stages/buffer_phase \
  $P/tvalid_d $P/rd_addr "$P/phase_d\[2\]" "$P/phase_d\[3\]" "$P/phase_d\[38\]" $P/fifo_tvalid $P/pouti \
  /tb_pfb_stages/pfb_tvalid /tb_pfb_stages/pfb_phase]
set out [open $::env(TRACE_OUT) w]
puts $out "t_ns,buf_valid,buf_ready,buf_phase,tvalid_d,rd_addr,phase_d2,phase_d3,phase_d38,fifo_tvalid,pouti,pfb_valid,pfb_phase"
run 7002.333 ns
set hist {}; set seen 0; set low 0; set after -1; set n 0
while {$n < 20000} {
  run 4.666 ns
  incr n
  set row [format %.3f [expr {7002.333 + $n * 4.666}]]
  foreach s $sig { lappend row [get_value -radix unsigned $s] }
  set line [join $row ,]
  if {[lindex $row 1] == 1 && [lindex $row 2] == 1} { set seen 1; set low 0 } elseif {$seen} { incr low }
  if {$after < 0} {
    lappend hist $line
    if {[llength $hist] > 14} { set hist [lrange $hist 1 end] }
    if {$seen && $low == 1} { set after 0 }
  } else {
    lappend hist $line; incr after
    if {$after >= 12} { break }
  }
}
foreach l $hist { puts $out $l }
close $out
quit
