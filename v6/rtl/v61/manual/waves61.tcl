# waves61.tcl (v6.1 manual bench, 2026-12-13): the signals to look at, per lane, then run to the end ($finish).
# Read a packet on m_data: the word after m_last (or the first) is W0: A6xx0000 = channelizer, A7xx0000 = raw;
# then W1 = LO / 2, W2 = slots (FF = empty; FEFFFFFF = raw), W3 = frame index (raw: sample index), W4 = dBFS codes.
add_wave_divider {COMMON}
add_wave /tb_sync/clk /tb_sync/cnt /tb_sync/gmask
for {set l 0} {$l < 4} {incr l} {
  add_wave_divider "LANE $l"
  add_wave -name "L${l} in_valid"      "/tb_sync/in_valid[$l]"
  add_wave -name "L${l} in_data"       -radix hex "/tb_sync/in_data[$l]"
  add_wave -name "L${l} armed"         "/tb_sync/armed[$l]"
  add_wave -name "L${l} ready"         "/tb_sync/ready[$l]"
  add_wave -name "L${l} RELEASE"       "/tb_sync/rel[$l]"
  add_wave -name "L${l} mode request (1 raw)" "/tb_sync/mode_r[$l]"
  add_wave -name "L${l} mode ACTIVE (1 raw)"  "/tb_sync/mact[$l]"
  add_wave -name "L${l} detector mask" -radix bin "/tb_sync/dmask[$l]"
  add_wave -name "L${l} frame count"   -radix unsigned "/tb_sync/fcount[$l]"
  add_wave -name "L${l} out valid"     "/tb_sync/m_valid[$l]"
  add_wave -name "L${l} out last"      "/tb_sync/m_last[$l]"
  add_wave -name "L${l} out data (W0..W4, IQ)" -radix hex "/tb_sync/m_data[$l]"
}
run all
