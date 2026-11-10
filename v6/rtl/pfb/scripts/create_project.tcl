# v6 block 2 -- Vivado project for v6_pfb_2x (the PFB with the phase-tag fix).
# Creates v6/rtl/pfb/project/v6_pfb.xpr:
#   sources_1 : v6_pfb_2x.v (top) + v6_mem_ctrl_pfb.v + v6_tap_rom_m4.v + the UNCHANGED theseus modules it uses (in place)
#   constrs_1 : v6_pfb_ooc.xdc (214.286 MHz, every port timed), synthesis out-of-context
#   sim_1     : diag/tb_pfb_stages.v with input_buffer + v6_pfb_2x + circ_buffer at M=4, 364-sample bursts
#               (the case that broke the original); waveform set scripts/wave_pfb.tcl
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh ; vivado -mode gui -source ~/MyAV/v6/rtl/pfb/scripts/create_project.tcl
set F    [file normalize [file dirname [info script]]/..]
set MYAV [file normalize $F/../../..]
set R    $MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
set S2   $MYAV/v6/sim/s2_pfb4
# optional argument: target folder (the gates make a fresh private project per run, so an open GUI project is never touched)
if {$argc > 0} { set P [lindex $argv 0] } else { set P $F/project }
create_project v6_pfb $P -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]
set deps {}
foreach f {dp_block_read_first_ram dp_block_write_first_ram
           dsp48_pfb_mac_0 dsp48_pfb_mac dsp48_pfb_rnd axi_fifo_3} { lappend deps $R/$f.v }
add_files -norecurse [concat [list $F/src/v6_pfb_2x.v $F/src/v6_mem_ctrl_pfb.v $F/src/v6_tap_rom_m4.v] $deps]
set_property top v6_pfb_2x [get_filesets sources_1]
add_files -fileset constrs_1 -norecurse $F/constr/v6_pfb_ooc.xdc
set_property -name {STEPS.SYNTH_DESIGN.ARGS.MORE OPTIONS} -value {-mode out_of_context} -objects [get_runs synth_1]

set fs [get_filesets sim_1]
set simsrc {}
foreach f {input_buffer circ_buffer axi_fifo_19 axi_fifo_18 count_cycle_cw16_8 count_cycle_cw16_18} { lappend simsrc $R/$f.v }
add_files -fileset $fs -norecurse [concat $simsrc [list $F/diag/tb_pfb_stages.v]]
set_property top tb_pfb_stages $fs
set_property top_lib xil_defaultlib $fs
set_property generic "M=4" $fs
set_property verilog_define {V6_PFB} $fs
file mkdir $F/results/gui
set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
set_property -name {xsim.simulate.custom_tcl} -value $F/scripts/wave_pfb.tcl -objects $fs
set_property -name {xsim.simulate.xsim.more_options} \
    -value "-testplusarg STIM=$S2/gen/stim.hex -testplusarg OUT=$F/results/gui/out.txt -testplusarg NS=4000 -testplusarg BL=364 -testplusarg GL=200" \
    -objects $fs
update_compile_order -fileset sources_1
update_compile_order -fileset $fs
puts "v6_pfb project ready: sources_1 top = v6_pfb_2x, sim_1 = tb_pfb_stages (M=4, bursts 364/200, V6_PFB)"
