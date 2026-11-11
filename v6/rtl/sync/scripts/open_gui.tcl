# v6 block 6 -- open the sync project in the Vivado GUI and run the DF-pair simulation with the waveform set.
#   source ~/xilinx_shim/Vivado/2018.3/settings64.sh
#   cd ~/MyAV/v6/rtl/sync/build && vivado -mode gui -source ../scripts/open_gui.tcl
# Design Runs: synth_1 / impl_1 = v6_sync_group (4 lanes + controller), out-of-context, 214.286 MHz, X310 strategy.
set F [file normalize [file dirname [info script]]/..]
open_project $F/project/v6_sync.xpr
launch_simulation
