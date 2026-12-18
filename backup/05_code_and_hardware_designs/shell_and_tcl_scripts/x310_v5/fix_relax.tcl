# fix_relax.tcl -- one-off (2026-10-15): remove the duplicate --relax from xelab (2018.3 adds it itself;
# xelab refuses it twice). create_x310_v5.tcl no longer sets it.
open_project /home/avgarde/MyAV/manual_sim/x310_v5/project/x310_v5.xpr
foreach s {sim_1 sim_fpuart} { set_property -name {xsim.elaborate.xelab.more_options} -value {} -objects [get_filesets $s] }
close_project
