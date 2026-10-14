# create_x310_v5.tcl -- the full X310 v5 image (4 x DDC + 4 x gated 1:16 PFB channelizer + fp_uart antenna
# switch on DB-15 pin 3) as a Vivado 2018.3 GUI project, for manual work and for showing the design.
# Local only (HemP / Avgarde Systems), 2026-10-14. Same pattern as ../x310_v45b2/create_x310_v45b2.tcl.
# Sources = exactly what the Ettus builder read for the v5 build (v5_sources.txt, extracted from
# bitstream_archive/v5_build_outputs_20261014/synth/build.log), same top (x300), same defines.
# Runs preset to the v5 flow: default synthesis; implementation incremental from build 2's routed
# checkpoint with impl_incr_v5.tcl's directives; .bin written with build_x300.tcl's properties.
# A fresh run makes a NEW image: flashable only if timing is met and v5/build/verify_image_v5.py passes.
# Simulation sets: sim_1 = tb_chan_multi (the four gated channelizers vs a lockstep reference),
#                  sim_fpuart = tb_fp_uart_x300 (the antenna-switch UART on Data[1] + SN74LV8153 model).
# usage (batch, project must not exist):  vivado -mode batch -source create_x310_v5.tcl

set P    /home/avgarde/MyAV/manual_sim/x310_v5
set B2   /home/avgarde/MyAV/optimization_scripts/v4_gating/v45_work_20260926/build2_20260929
set FPU  /home/avgarde/MyAV/fp_uart
set E    /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/lib
set REF  /home/avgarde/MyAV/bitstream_archive/v45b2_build_outputs_20260929/impl/post_route.dcp

create_project x310_v5 $P/project -part xc7k410tffg900-2

set fh [open $P/v5_sources.txt]; set lines [split [read $fh] \n]; close $fh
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

set_property verilog_define [list BUILD_1G=1 BUILD_10G=1 SFP0_1GBE=1 SFP1_10GBE=1 RFNOC=1 X310=1 GIT_HASH=32'hf9647d3c] [get_filesets sources_1]
set_property top x300 [get_filesets sources_1]
update_compile_order -fileset sources_1

# ---- implementation = impl_incr_v5.tcl (incremental from build 2's routed checkpoint)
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

# ---- sim_1: four gated channelizers (default)
add_files -fileset sim_1 -norecurse [list $B2/tb_chan_multi.v]
set_property file_type SystemVerilog [get_files $B2/tb_chan_multi.v]
set s [get_filesets sim_1]
set_property top tb_chan_multi $s
set_property top_lib xil_defaultlib $s
set_property -name {xsim.compile.xvlog.more_options}   -value {--relax} -objects $s
set_property -name {xsim.simulate.xsim.more_options} -value {-testplusarg BP0=3 -testplusarg BP1=3 -testplusarg BP2=3 -testplusarg BP3=3} -objects $s
set_property -name {xsim.simulate.runtime} -value {0ns} -objects $s
update_compile_order -fileset sim_1

# ---- sim_fpuart: the antenna-switch UART as wired in x300_core.v (Data[1] = DB-15 pin 3) + LV8153 model
create_fileset -simset sim_fpuart
set u [get_filesets sim_fpuart]
add_files -fileset sim_fpuart -norecurse [list $FPU/tb/lv8153_model.v $FPU/tb/fp_uart_x300_mut.v $FPU/tb/tb_fp_uart_x300.v $FPU/tb/demo_trace.txt]
set_property top tb_fp_uart_x300 $u
set_property top_lib xil_defaultlib $u
set_property generic "TRACE=\"$FPU/tb/demo_trace.txt\" TX_BIT=1" $u
set_property -name {xsim.compile.xvlog.more_options}   -value {--relax} -objects $u
set_property -name {xsim.simulate.runtime} -value {all} -objects $u
update_compile_order -fileset sim_fpuart
current_fileset -simset [get_filesets sim_1]

report_ip_status -file $P/project/ip_status_at_create.txt
puts "CREATE: top [get_property top [get_filesets sources_1]], sim tops [get_property top $s] / [get_property top $u]"
close_project
puts "CREATE DONE"
