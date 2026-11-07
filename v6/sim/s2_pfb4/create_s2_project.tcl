# v6 S2 -- Vivado project for the PFB-at-4-phases risk gate (GUI version of run_s2.sh).
# Creates v6/sim/s2_pfb4/project/v6_s2.xpr with two simulation sets and NO design sources:
#   sim_m4  (active) : the unmodified theseus input_buffer + pfb_2x + circ_buffer at M=4, ROM gen/rom_m4.v
#   sim_m16          : the same at M=16 with the v5 ROM -- the positive control
# Both run 4,000 input samples (about 1 minute of simulation) and write their capture to
# v6/sim/s2_pfb4/results/gui_m4/out.txt or gui_m16/out.txt for chk_s2.py.
# Start it from a terminal (a NEW Vivado, so nothing you have open is touched):
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   vivado -mode gui -source ~/MyAV/v6/sim/s2_pfb4/create_s2_project.tcl
set S    [file normalize [file dirname [info script]]]
set MYAV [file normalize $S/../../..]
set R    $MYAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog
set rtl  {}
foreach f {input_buffer circ_buffer pfb_2x_2048Mmax_16iw_16ow_32tps mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps
           dp_block_read_first_ram dp_block_write_first_ram dsp48_pfb_mac_0 dsp48_pfb_mac dsp48_pfb_rnd
           axi_fifo_3 axi_fifo_19 axi_fifo_18 count_cycle_cw16_8 count_cycle_cw16_18} { lappend rtl $R/$f.v }

if {![file exists $S/gen/rom_m4.v]} { error "gen/rom_m4.v missing: run gen_taps.py first" }
if {![file exists $S/gen/stim.hex]} { error "gen/stim.hex missing: run chk_s2.py stim first" }
create_project v6_s2 $S/project -part xc7k410tffg900-2 -force
set_property target_language Verilog [current_project]

foreach {name M rom} [list sim_m4 4 $S/gen/rom_m4.v \
                           sim_m16 16 $R/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v] {
  if {[llength [get_filesets -quiet $name]] == 0} { create_fileset -simset $name }
  set fs [get_filesets $name]
  add_files -fileset $fs -norecurse [concat $rtl [list $rom $S/tb_s2_pfb.v]]
  set_property top tb_s2_pfb $fs
  set_property top_lib xil_defaultlib $fs
  set_property generic "M=$M" $fs
  file mkdir $S/results/gui_m$M
  set_property -name {xsim.compile.xvlog.more_options} -value {--relax} -objects $fs
  set_property -name {xsim.simulate.runtime} -value {all} -objects $fs
  set_property -name {xsim.simulate.log_all_signals} -value {false} -objects $fs
  set_property -name {xsim.simulate.custom_tcl} -value $S/wave_s2.tcl -objects $fs
  set_property -name {xsim.simulate.xsim.more_options} \
      -value "-testplusarg STIM=$S/gen/stim.hex -testplusarg OUT=$S/results/gui_m$M/out.txt -testplusarg NS=4000 -testplusarg CAD=1" \
      -objects $fs
  update_compile_order -fileset $fs
}
current_fileset -simset [get_filesets sim_m4]
delete_fileset -quiet [get_filesets -quiet sim_1]
puts "v6_s2: sim_m4 (active) and sim_m16 ready. Next: Flow Navigator > SIMULATION > Run Simulation > Run Behavioral Simulation"
