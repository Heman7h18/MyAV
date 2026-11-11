# v6 block 5 -- open the resampler project in the Vivado GUI and run the simulation with the waveform set.
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   cd ~/MyAV/v6/rtl/resamp/build && vivado -mode gui -source ../scripts/open_gui.tcl
set F [file normalize [file dirname [info script]]/..]
open_project $F/project/v6_resamp.xpr
launch_simulation
