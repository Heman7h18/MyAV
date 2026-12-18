# verify_x310_v5.tcl -- proves the v5 project opens and works without synthesising it:
#  1 IP status   2 full-chip RTL elaboration (top x300) + positive checks (4 DDC, 4 channelizers with their
#  detectors and gates, the E5 slices, fp_uart_x300 with its UART)
#  3 sim_1 (tb_chan_multi) compiles, elaborates and loads in xsim (runtime 0 ns; stimulus put in place first)
#  4 sim_fpuart (tb_fp_uart_x300) RUNS to the end and must print "X300 VERDICT: PASS"
# Batch: the project must be closed.  vivado -mode batch -source verify_x310_v5.tcl
set P /home/avgarde/MyAV/manual_sim/x310_v5
proc say {m} { puts "VERIFY: $m"; flush stdout }
open_project $P/project/x310_v5.xpr

set bad [get_ips -quiet -filter {UPGRADE_VERSIONS != "" || IS_LOCKED}]
say "IPs [llength [get_ips]], locked or upgradable: [llength $bad] $bad"

if {[catch {synth_design -rtl -name rtl_1} e]} { say "ELABORATION FAILED: $e" } else {
    set ddc [get_cells -hier -quiet -filter {REF_NAME =~ noc_block_ddc*}]
    set chn [get_cells -hier -quiet -filter {REF_NAME =~ noc_block_channelizer*}]
    set det [get_cells -hier -quiet -filter {REF_NAME =~ chan_activity_det*}]
    set gat [get_cells -hier -quiet -filter {REF_NAME =~ chan_pkt_gate*}]
    set e5  [get_cells -hier -quiet -filter {NAME =~ *rx_dma_clock_crossing_fifo*in_pipe_i*}]
    set fpu [get_cells -hier -quiet -filter {REF_NAME =~ fp_uart_x300*}]
    set utx [get_cells -hier -quiet -filter {REF_NAME =~ fp_uart_tx*}]
    say "ELABORATION OK: top [get_property TOP [current_design]]"
    say "  noc_block_ddc [llength $ddc]: [lsort $ddc]"
    say "  noc_block_channelizer [llength $chn]: [lsort $chn]"
    say "  chan_activity_det [llength $det], chan_pkt_gate [llength $gat], E5 in_pipe_i cells [llength $e5]"
    say "  fp_uart_x300 [llength $fpu]: $fpu ; fp_uart_tx [llength $utx]"
    close_design
}

set s [get_filesets sim_1]
set d $P/project/x310_v5.sim/sim_1/behav/xsim
file mkdir $d
if {[catch {exec python3 /home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926/build2_20260929/gen_chan_multi.py same $d} e]} { say "stimulus: $e" }
if {[catch {launch_simulation -simset sim_1 -mode behavioral} e]} { say "SIM tb_chan_multi FAILED: $e" } else {
    say "SIM tb_chan_multi compiled, elaborated and loaded at [current_time]"; close_sim
}
if {[catch {launch_simulation -simset sim_fpuart -mode behavioral} e]} { say "SIM tb_fp_uart_x300 FAILED: $e" } else {
    say "SIM tb_fp_uart_x300 ran to [current_time]"; close_sim
    set lf [glob -nocomplain $P/project/x310_v5.sim/sim_fpuart/behav/xsim/simulate.log]
    set v "no simulate.log"
    if {[llength $lf]} { set fh [open [lindex $lf 0]]; set t [read $fh]; close $fh
        if {[regexp {X300 VERDICT: (\w+)} $t -> v]} {} else { set v "no verdict line" } }
    say "SIM tb_fp_uart_x300 verdict: $v"
}
close_project
say "DONE"
