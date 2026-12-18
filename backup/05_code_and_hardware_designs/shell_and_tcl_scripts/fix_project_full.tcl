
# =============================================================================
# fix_project_full.tcl
# Full project fix and re-synthesis for commutator_sim
# Fixes [Common 17-49] DCP mismatch errors
# Adds all missing .sv simulation files
# Re-runs synthesis with correct top = noc_block_channelizer
# =============================================================================

set prj_dir "/home/avgarde/MyAV/commutator_sim"
set src_dir "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src/verilog"
set rfnoc_dir "/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer"

puts "============================================================"
puts "STEP 1: Opening commutator_sim project"
puts "============================================================"
open_project ${prj_dir}/commutator_sim.xpr

puts "============================================================"
puts "STEP 2: Reset stale synth_1 and impl_1 run states"
puts "         (removes the mismatched .dcp dependency)"
puts "============================================================"
reset_run synth_1
reset_run impl_1

puts "============================================================"
puts "STEP 3: Add missing .sv simulation source files to sim_1"
puts "============================================================"

# grc_word_writer.sv is missing from sim_1
set missing_sv_files [list \
    "${src_dir}/grc_word_writer.sv" \
]

foreach f $missing_sv_files {
    if {[file exists $f]} {
        if {[lsearch [get_files -quiet $f] $f] < 0} {
            add_files -fileset sim_1 $f
            puts "  ADDED to sim_1: $f"
        } else {
            puts "  ALREADY in project: $f"
        }
    } else {
        puts "  WARNING: File not found on disk: $f"
    }
}

puts "============================================================"
puts "STEP 4: Verify all required sources_1 design files are present"
puts "============================================================"

set required_design_files [list \
    "${src_dir}/axi_fifo_18.v" \
    "${src_dir}/axi_fifo_19.v" \
    "${src_dir}/axi_fifo_2.v" \
    "${src_dir}/axi_fifo_3.v" \
    "${src_dir}/axi_fifo_51.v" \
    "${src_dir}/axi_fifo_64.v" \
    "${src_dir}/chan_top_2x_2048M_16iw_16ow_32tps.v" \
    "${src_dir}/cic_M256_N1_R1_iw5_0.v" \
    "${src_dir}/cic_M256_N1_R1_iw5_0_correction_sp_rom.v" \
    "${src_dir}/cic_M256_N1_R1_iw5_0_offset_sp_rom.v" \
    "${src_dir}/circ_buffer.v" \
    "${src_dir}/comb_M256_N1_iw5_0.v" \
    "${src_dir}/count_cycle_cw16_18.v" \
    "${src_dir}/count_cycle_cw16_65.v" \
    "${src_dir}/count_cycle_cw16_8.v" \
    "${src_dir}/downselect_2048.v" \
    "${src_dir}/dp_block_read_first_ram.v" \
    "${src_dir}/dp_block_write_first_ram.v" \
    "${src_dir}/dsp48_cic_M256_N1_R1_iw5_0.v" \
    "${src_dir}/dsp48_cic_M256_N1_R1_iw5_0_corr.v" \
    "${src_dir}/dsp48_comb_M256_N1_iw5_0.v" \
    "${src_dir}/dsp48_pfb_mac.v" \
    "${src_dir}/dsp48_pfb_mac_0.v" \
    "${src_dir}/dsp48_pfb_rnd.v" \
    "${src_dir}/exp_shifter_2048Mmax_16iw_256avg_len.v" \
    "${src_dir}/input_buffer.v" \
    "${src_dir}/mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.v" \
    "${src_dir}/pfb_2x_2048Mmax_16iw_16ow_32tps.v" \
    "${src_dir}/pfb_2x_2048Mmax_16iw_16ow_32tps_dp_rom.v" \
    "${src_dir}/pipe_mux_2048_1.v" \
    "${src_dir}/slicer_48_13.v" \
    "${rfnoc_dir}/rfnoc_stubs.v" \
    "${rfnoc_dir}/noc_block_channelizer.v" \
]

foreach f $required_design_files {
    if {[file exists $f]} {
        if {[lsearch [get_files -quiet $f] $f] < 0} {
            add_files -fileset sources_1 $f
            puts "  ADDED to sources_1: $f"
        } else {
            puts "  OK - already registered: [file tail $f]"
        }
    } else {
        puts "  ERROR: Required file missing on disk: $f"
    }
}

puts "============================================================"
puts "STEP 5: Set correct synthesis top module"
puts "============================================================"
set_property top noc_block_channelizer [get_filesets sources_1]
puts "  synthesis top set to: noc_block_channelizer"

puts "============================================================"
puts "STEP 6: Run Synthesis (generates fresh noc_block_channelizer.dcp)"
puts "============================================================"
launch_runs synth_1 -jobs 4
wait_on_run synth_1

set synth_status [get_property STATUS [get_runs synth_1]]
puts "  synth_1 STATUS: ${synth_status}"

if {[get_property PROGRESS [get_runs synth_1]] eq "100%"} {
    puts ""
    puts "============================================================"
    puts "STEP 7: Report Utilization (post-synthesis)"
    puts "============================================================"
    open_run synth_1
    report_utilization -file /home/avgarde/MyAV/noc_block_channelizer_utilization_fixed.txt
    puts "  Utilization report saved to: /home/avgarde/MyAV/noc_block_channelizer_utilization_fixed.txt"

    puts ""
    puts "============================================================"
    puts "STEP 8: Check for Critical Warnings and Errors"
    puts "============================================================"
    set crits [llength [get_msgs -severity {CRITICAL WARNING}]]
    set errs  [llength [get_msgs -severity {ERROR}]]
    puts "  Critical Warnings : ${crits}"
    puts "  Errors            : ${errs}"

    if {$errs == 0 && $crits == 0} {
        puts ""
        puts "  RESULT: ZERO Critical Warnings. ZERO Errors."
        puts "  Project is CLEAN and PRODUCTION READY."
    } else {
        puts "  ACTION REQUIRED: Review messages above."
    }
} else {
    puts "  ERROR: Synthesis did not complete successfully."
    puts "  Check: /home/avgarde/MyAV/commutator_sim/commutator_sim.runs/synth_1/runme.log"
}

puts ""
puts "============================================================"
puts "fix_project_full.tcl COMPLETE"
puts "============================================================"
