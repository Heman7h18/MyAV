# v6 block 4 -- open the gate project in the Vivado GUI and run the whole-core simulation with the waveform set.
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   cd ~/MyAV/v6/rtl/gate/build && vivado -mode gui -source ../scripts/open_gui.tcl
# Design Runs: synth_1 / impl_1 = v6_chan_top with GATING = 1, out-of-context, 214.286 MHz, every port timed.
set F [file normalize [file dirname [info script]]/..]
open_project $F/project/v6_gate.xpr
launch_simulation
