# v6 block 8: the Ettus RTL elaboration (viv_check_syntax.tcl: initialize_project + check_design = synth_design -rtl)
# with the message limits lifted (Vivado prints each message id 100 times by default: the stock check log stops
# listing modules after 100) and the elaborated hierarchy written to $V6_HIER_OUT: one line per non-primitive cell,
# "REF_NAME ORIG_REF_NAME cell". Run by run_top_check.sh with the exact environment the Ettus make exports.
source $::env(VIV_TOOLS_DIR)/scripts/viv_utils.tcl
vivado_utils::initialize_project
foreach id {{Synth 8-6157} {Synth 8-6155} {Synth 8-350} {Synth 8-7023} {Synth 8-7071} {Synth 8-3295} {Synth 8-689} {Synth 8-3848}} {
  set_msg_config -id $id -limit 1000000
}
vivado_utils::check_design
set f [open $::env(V6_HIER_OUT) w]
foreach c [get_cells -hier -filter {IS_PRIMITIVE == 0}] {
  puts $f "[get_property REF_NAME $c] [get_property ORIG_REF_NAME $c] $c"
}
close $f
vivado_utils::close_batch_project
