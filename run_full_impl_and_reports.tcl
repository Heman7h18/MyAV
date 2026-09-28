# =============================================================================
# run_full_impl_and_reports.tcl
# Runs Implementation (Place & Route) and generates all post-implementation
# reports (Timing, Power, DRC, Utilization) to populate Vivado GUI panels.
# =============================================================================

set prj_dir "/home/avgarde/MyAV/commutator_sim"

puts "============================================================"
puts "STEP 1: Opening commutator_sim project"
puts "============================================================"
open_project ${prj_dir}/commutator_sim.xpr

puts "============================================================"
puts "STEP 2: Reset impl_1 run and launch Implementation"
puts "============================================================"
reset_run impl_1
launch_runs impl_1 -jobs 4
wait_on_run impl_1

set impl_status [get_property STATUS [get_runs impl_1]]
puts "  impl_1 STATUS: ${impl_status}"

puts "============================================================"
puts "STEP 3: Open Implemented Design and Generate All Reports"
puts "============================================================"
open_run impl_1

# Report 1: Utilization
report_utilization -file ${prj_dir}/impl_utilization_report.txt
puts "  [OK] Utilization report generated: impl_utilization_report.txt"

# Report 2: Timing Summary
report_timing_summary -file ${prj_dir}/impl_timing_summary_report.txt
puts "  [OK] Timing Summary report generated: impl_timing_summary_report.txt"

# Report 3: DRC (Design Rule Check)
report_drc -file ${prj_dir}/impl_drc_report.txt
puts "  [OK] DRC report generated: impl_drc_report.txt"

# Report 4: Power Summary
report_power -file ${prj_dir}/impl_power_report.txt
puts "  [OK] Power report generated: impl_power_report.txt"

puts "============================================================"
puts "ALL IMPLEMENTATION REPORTS SUCCESSFULLY GENERATED!"
puts "============================================================"
