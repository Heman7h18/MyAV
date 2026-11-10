# v6 block 3 -- open the core project in the Vivado GUI and run the burst simulation with the waveform set.
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   cd ~/MyAV/v6/rtl/core/build && vivado -mode gui -source ../scripts/open_gui.tcl
# Design Runs: synth_1 / impl_1 of the last gate (v6_chan_top out-of-context, 214.286 MHz, every port timed).
set F [file normalize [file dirname [info script]]/..]
open_project $F/project/v6_core.xpr
launch_simulation
