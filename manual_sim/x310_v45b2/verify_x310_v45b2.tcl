# verify_x310_v45b2.tcl -- proves the project opens and works without synthesising:
#  1 IP status   2 full-chip RTL elaboration (top x300) + positive checks (4 DDC, 4 channelizer, E5)
#  3 tb_chan_multi and tb_pcie_rx_pipe compile + elaborate + load in xsim (runtime 0 ns)
# Stimulus must already be in project/x310_v45b2.sim/sim_1/behav/xsim. Batch: project must be closed.
set P /home/avgarde/MyAV/manual_sim/x310_v45b2
proc say {m} { puts "VERIFY: $m"; flush stdout }
open_project $P/project/x310_v45b2.xpr

set bad [get_ips -quiet -filter {UPGRADE_VERSIONS != "" || IS_LOCKED}]
say "IPs [llength [get_ips]], locked or upgradable: [llength $bad] $bad"

if {[catch {synth_design -rtl -name rtl_1} e]} { say "ELABORATION FAILED: $e" } else {
    set ddc [get_cells -hier -quiet -filter {REF_NAME =~ noc_block_ddc*}]
    set chn [get_cells -hier -quiet -filter {REF_NAME =~ noc_block_channelizer*}]
    set det [get_cells -hier -quiet -filter {REF_NAME =~ chan_activity_det*}]
    set gat [get_cells -hier -quiet -filter {REF_NAME =~ chan_pkt_gate*}]
    set e5  [get_cells -hier -quiet -filter {NAME =~ *rx_dma_clock_crossing_fifo*in_pipe_i*}]
    say "ELABORATION OK: top [get_property TOP [current_design]]"
    say "  noc_block_ddc [llength $ddc]: [lsort $ddc]"
    say "  noc_block_channelizer [llength $chn]: [lsort $chn]"
    say "  chan_activity_det [llength $det], chan_pkt_gate [llength $gat], E5 in_pipe_i cells [llength $e5]"
    close_design
}

foreach tb {tb_pcie_rx_pipe tb_chan_multi} {
    set_property top $tb [get_filesets sim_1]
    update_compile_order -fileset sim_1
    if {[catch {launch_simulation -simset sim_1 -mode behavioral} e]} { say "SIM $tb FAILED: $e"; continue }
    say "SIM $tb compiled, elaborated and loaded at [current_time]"
    close_sim
}
# leave the 4-channelizer testbench as the default simulation top
set_property top tb_chan_multi [get_filesets sim_1]
update_compile_order -fileset sim_1
close_project
say "DONE"
