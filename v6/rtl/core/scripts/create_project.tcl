# v6 block 3 -- Vivado project for v6_chan_top (the whole 1:4 core).
# Creates v6/rtl/core/project/v6_core.xpr:
#   sources_1 : v6_chan_top (top), fft4, v6_pfb_2x + v6_mem_ctrl_pfb + v6_tap_rom_m4 (v6/rtl/pfb/src), and the UNCHANGED theseus modules in
#               scripts/files_theseus.txt (read in place); synthesis out-of-context, constr/v6_core_ooc.xdc
#   sim_1     : tb/tb_v6_core.v, S2 stimulus, input in 364-sample bursts with 200-clock gaps; waveform scripts/wave_core.tcl
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh ; vivado -mode gui -source ~/MyAV/v6/rtl/core/scripts/create_project.tcl
set F    [file normalize [file dirname [info script]]/..]
set MYAV [file normalize $F/../../..]
set R    $MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
# optional argument: target folder (the gates make a fresh private project per run, so an open GUI project is never touched)
if {$argc > 0} { set P [lindex $argv 0] } else { set P $F/project }
create_project v6_core $P -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]
set P6 $MYAV/v6/rtl/pfb/src
set src [list $F/src/v6_chan_top.v $P6/v6_pfb_2x.v $P6/v6_mem_ctrl_pfb.v $P6/v6_tap_rom_m4.v $MYAV/v6/rtl/fft4/src/fft4.v]
set fh [open $F/scripts/files_theseus.txt r]
foreach l [split [read $fh] "\n"] { if {$l ne "" && [string index $l 0] ne "#"} { lappend src $R/$l.v } }
close $fh
add_files -norecurse $src
set_property top v6_chan_top [get_filesets sources_1]
set_property generic {GATING=0} [get_filesets sources_1]   ;# block 3 = the count_cycle path (block 4 adds the gate)
add_files -fileset constrs_1 -norecurse $F/constr/v6_core_ooc.xdc
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} -objects [get_runs synth_1]
set fs [get_filesets sim_1]
add_files -fileset $fs -norecurse $F/tb/tb_v6_core.v
set_property top tb_v6_core $fs
set_property top_lib xil_defaultlib $fs
file mkdir $F/results/gui
set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
set_property -name {xsim.simulate.custom_tcl} -value $F/scripts/wave_core.tcl -objects $fs
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg STIM=$F/data/s2.hex -testplusarg OUT=$F/results/gui/out.txt -testplusarg NS=4000 -testplusarg BL=364 -testplusarg GL=200" \
    -objects $fs
update_compile_order -fileset sources_1
update_compile_order -fileset $fs
puts "v6_core project ready: sources_1 top = v6_chan_top, sim_1 = tb_v6_core (bursts 364/200)"
