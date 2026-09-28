open_project /home/avgarde/MyAV/commutator_sim/commutator_sim.xpr
reset_run synth_1
launch_runs synth_1 -jobs 4
wait_on_run synth_1
puts "STATUS: [get_property STATUS [get_runs synth_1]]"
puts "PROGRESS: [get_property PROGRESS [get_runs synth_1]]"
open_run synth_1
report_utilization -file /home/avgarde/MyAV/noc_block_channelizer_final_util.txt
puts "CRITICAL_WARNINGS: [get_property STATS.CRITICAL_WARNINGS [get_runs synth_1]]"
puts "ERRORS: [get_property STATS.ERRORS [get_runs synth_1]]"
puts "============================================================"
puts "FINAL RESULT COMPLETE"
puts "============================================================"
