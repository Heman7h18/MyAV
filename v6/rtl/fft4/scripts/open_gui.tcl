# v6 block 1 -- open the fft4 project in the Vivado GUI and run the behavioural simulation with the waveform set.
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   cd ~/MyAV/v6/rtl/fft4/build && vivado -mode gui -source ../scripts/open_gui.tcl
# Design Runs tab: synth_1 / impl_1 results of the last gate (out-of-context, 214.286 MHz, every port timed).
set F [file normalize [file dirname [info script]]/..]
open_project $F/project/v6_fft4.xpr
launch_simulation
