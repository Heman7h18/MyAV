# create_x310_v45b2.tcl -- full X310 v4.5 build-2 (E5) image as a Vivado 2018.3 project.
# Sources = exactly what the Ettus builder read for build 2 (build2_sources.txt, extracted from
# bitstream_archive/v45b2_build_outputs_20260929/synth/build.log), same top, same defines.
# Runs preset to build 2's flow: default synthesis; implementation incremental from build 1's
# routed checkpoint with impl_incr.tcl's directives; .bin written with build_x300's properties.
# A fresh run is a NEW image: flashable only if timing is met and verify_image.py passes 11/11.
# usage (batch, project must not exist): vivado -mode batch -source create_x310_v45b2.tcl

set P   /home/avgarde/MyAV/manual_sim/x310_v45b2
set B2  /home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926/build2_20260929
set REF /home/avgarde/MyAV/bitstream_archive/v45b1_build_outputs_20260928/build-X310_RFNOC_HG/post_route.dcp

# project in $P/project, IP copy in $P/ip: a block design may not sit inside the project directory
create_project x310_v45b2 $P/project -part xc7k410tffg900-2

set fh [open $P/build2_sources.txt]; set lines [split [read $fh] \n]; close $fh
foreach t {VERILOG VHDL XDC IP NETLIST BD} { set f($t) {} }
foreach l $lines {
    if {$l eq "" || [string index $l 0] eq "#"} continue
    lassign $l t p
    lappend f($t) $p
}
add_files -norecurse [concat $f(VERILOG) $f(VHDL) $f(NETLIST)]
add_files -norecurse $f(IP)
add_files -norecurse $f(BD)
add_files -fileset constrs_1 -norecurse $f(XDC)
add_files -fileset utils_1 -norecurse $P/bitstream_pre.tcl
puts "CREATE: in list VERILOG [llength $f(VERILOG)] VHDL [llength $f(VHDL)] NETLIST [llength $f(NETLIST)] IP [llength $f(IP)] BD [llength $f(BD)] XDC [llength $f(XDC)]"
puts "CREATE: in project IPs [llength [get_ips]], .bd [llength [get_files -quiet *.bd]], .bxml [llength [get_files -quiet *.bxml]], XDC [llength [get_files -of [get_filesets constrs_1]]], netlists [llength [get_files -quiet *.ngc]]"

set_property verilog_define [list BUILD_1G=1 BUILD_10G=1 SFP0_1GBE=1 SFP1_10GBE=1 RFNOC=1 X310=1 GIT_HASH=32'hf9647d3c] [get_filesets sources_1]
set_property top x300 [get_filesets sources_1]
update_compile_order -fileset sources_1

# ---- implementation = impl_incr.tcl (build 2) ----
set r [get_runs impl_1]
set_property incremental_checkpoint $REF $r
set_property STEPS.OPT_DESIGN.ARGS.DIRECTIVE NoBramPowerOpt $r
set_property STEPS.PLACE_DESIGN.ARGS.DIRECTIVE Explore $r
set_property STEPS.PHYS_OPT_DESIGN.IS_ENABLED true $r
set_property STEPS.PHYS_OPT_DESIGN.ARGS.DIRECTIVE AggressiveExplore $r
set_property STEPS.ROUTE_DESIGN.ARGS.DIRECTIVE Explore $r
set_property -name {STEPS.ROUTE_DESIGN.ARGS.MORE OPTIONS} -value {-tns_cleanup} -objects $r
set_property STEPS.POST_ROUTE_PHYS_OPT_DESIGN.IS_ENABLED true $r
set_property STEPS.POST_ROUTE_PHYS_OPT_DESIGN.ARGS.DIRECTIVE Explore $r
set_property STEPS.WRITE_BITSTREAM.TCL.PRE $P/bitstream_pre.tcl $r
set_property STEPS.WRITE_BITSTREAM.ARGS.BIN_FILE true $r

# ---- simulation: 4-channelizer testbench (default) and the E5 slice testbench ----
add_files -fileset sim_1 -norecurse [list $B2/tb_chan_multi.v $B2/tb_pcie_rx_pipe.v]
set_property file_type SystemVerilog [get_files [list $B2/tb_chan_multi.v $B2/tb_pcie_rx_pipe.v]]
set s [get_filesets sim_1]
set_property top tb_chan_multi $s
set_property top_lib xil_defaultlib $s
set_property -name {xsim.compile.xvlog.more_options}   -value {--relax} -objects $s
set_property -name {xsim.elaborate.xelab.more_options} -value {--relax} -objects $s
set_property -name {xsim.simulate.xsim.more_options} -value {-testplusarg BP0=3 -testplusarg BP1=3 -testplusarg BP2=3 -testplusarg BP3=3} -objects $s
set_property -name {xsim.simulate.runtime} -value {0ns} -objects $s
update_compile_order -fileset sim_1

report_ip_status -file $P/project/ip_status_at_create.txt
puts "CREATE: top [get_property top [get_filesets sources_1]], sim top [get_property top $s]"
close_project
puts "CREATE DONE"
