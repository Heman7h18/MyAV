#!/bin/bash
# Complete backup of the 1:16 PFB Channelizer project
# Creates a timestamped archive in /home/avgarde/MyAV/
set -e

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="/home/avgarde/MyAV/PFB_1_16_BACKUP_${TIMESTAMP}"

echo "============================================================"
echo "  1:16 PFB Channelizer — Complete Backup"
echo "  Destination: ${BACKUP_DIR}"
echo "============================================================"
echo ""

mkdir -p "${BACKUP_DIR}"

# ---- 1. FPGA RTL Sources (the modified Theseus cores) ----
echo "[1/10] FPGA RTL sources (axi_m2_channelizer)..."
mkdir -p "${BACKUP_DIR}/fpga_rtl"
cp -a /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/src \
      "${BACKUP_DIR}/fpga_rtl/"
cp -a /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-src/axi_m2_channelizer/ip \
      "${BACKUP_DIR}/fpga_rtl/"

# ---- 2. RFNoC Wrapper ----
echo "[2/10] RFNoC wrapper (noc_block_channelizer.v, Makefile.inc)..."
mkdir -p "${BACKUP_DIR}/rfnoc_wrapper"
cp -a /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer/* \
      "${BACKUP_DIR}/rfnoc_wrapper/"

# ---- 3. UHD XML Block Descriptions ----
echo "[3/10] UHD XML block descriptions..."
mkdir -p "${BACKUP_DIR}/uhd_xml"
cp -a /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/uhd-theseus/rfnoc-blocks/* \
      "${BACKUP_DIR}/uhd_xml/"

# ---- 4. Xilinx IP (xfft 16-point FFT) ----
echo "[4/10] Xilinx IP (xfft)..."
# Already copied as part of step 1 (ip/ directory)

# ---- 5. Host Software (C++ sources & binaries, Python scripts, GRC flowgraphs) ----
echo "[5/10] Host software (rx_channelize, chan_regs, stage3, GRC, scripts)..."
mkdir -p "${BACKUP_DIR}/host_software"
for f in \
    rx_channelize.cpp rx_channelize.cpp.bak rx_channelize \
    chan_regs.cpp chan_regs \
    stage3_loopback.cpp stage3_loopback \
    validate_stage3.py parse_chan_results.py \
    chan16_voice_decoder_dsd.grc chan16_voice_decoder_dsd.py \
    chan16_voice_decoder_dsd_auto_channel_selector_0.py \
    chan16_view.grc chan16_view.py \
    build_chan16_voice_decoder.py \
    build_1_16.sh build_1_16.log \
    run_all_tests.sh \
    analyse_channels.py compare_hw_sim.py \
    live_16ch.py demo_one_channel.py \
    auto_decode.py check_chain.py decode_file.py diag_eye.py \
    gen_synth_stim.py measure_isolation.py \
    ; do
    [ -f "/home/avgarde/MyAV/${f}" ] && cp "/home/avgarde/MyAV/${f}" "${BACKUP_DIR}/host_software/"
done

# ---- 6. Stimulus & Data Files ----
echo "[6/10] Stimulus and data files (taps, mask, test vectors)..."
mkdir -p "${BACKUP_DIR}/data_files"
for f in \
    sig_ch6_tb.bin M_2048_mask.bin M_16_taps.bin M_16_taps_max16.bin \
    ; do
    [ -f "/home/avgarde/MyAV/${f}" ] && cp "/home/avgarde/MyAV/${f}" "${BACKUP_DIR}/data_files/"
done

# ---- 7. Bitstreams (production + fallback) ----
echo "[7/10] Bitstreams (production + fallback + archive)..."
mkdir -p "${BACKUP_DIR}/bitstreams"
cp /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/build/usrp_x310_fpga_RFNOC_HG.bin \
   "${BACKUP_DIR}/bitstreams/"
cp -a /home/avgarde/MyAV/bitstream_archive/* "${BACKUP_DIR}/bitstreams/"

# ---- 8. Build Reports (Vivado utilization, timing, power) ----
echo "[8/10] Vivado build reports (utilization, timing, power)..."
mkdir -p "${BACKUP_DIR}/build_reports"
for f in \
    build.rpt post_route_util.rpt post_route_util_hier.rpt \
    post_route_timing.rpt post_route_timing_summary.rpt \
    post_route_power.rpt post_synth_util.rpt post_synth_util_hier.rpt \
    clock_util.rpt high_fanout_nets.rpt methodology.rpt post_imp_drc.rpt \
    ; do
    SRC="/home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300/build-X310_RFNOC_HG/${f}"
    [ -f "${SRC}" ] && cp "${SRC}" "${BACKUP_DIR}/build_reports/"
done

# ---- 9. Optimization Scripts (backpressure fix work) ----
echo "[9/10] Optimization scripts (backpressure fix)..."
mkdir -p "${BACKUP_DIR}/optimization_scripts"
cp -a /home/avgarde/MyAV/optimization_scripts/* "${BACKUP_DIR}/optimization_scripts/"

# ---- 10. Documentation (.md files + operations manual) ----
echo "[10/10] Documentation (all .md files)..."
mkdir -p "${BACKUP_DIR}/documentation"
for f in \
    PFB_1_16_OPERATIONS_MANUAL.md \
    HANDOFF.md \
    PFB_1_16_MASTER_TECHNICAL_BIBLE.md \
    VALIDATION_PROCEDURE.md \
    PFB_CHANNELIZATION_AND_FFT_EXPLAINED.md \
    STRATEGIC_MISSION_AND_STEP5_ROADMAP.md \
    SESSION_HANDOFF_2026-09-08.md \
    pfb_channelizer_roadmap.md \
    rfnoc_synthesis_and_waveform_guide.md \
    STRATEGIC_OPTIMIZATION_PLANNING_FULL_CHAT.md \
    master_project_memory_handover.md \
    daily_work_log.md \
    CLAUDE.md \
    ; do
    [ -f "/home/avgarde/MyAV/${f}" ] && cp "/home/avgarde/MyAV/${f}" "${BACKUP_DIR}/documentation/"
done

# ---- Generate checksums ----
echo ""
echo "Generating MD5 checksums..."
cd "${BACKUP_DIR}"
find . -type f -exec md5sum {} \; > checksums.md5
TOTAL_FILES=$(wc -l < checksums.md5)
TOTAL_SIZE=$(du -sh "${BACKUP_DIR}" | cut -f1)

echo ""
echo "============================================================"
echo "  BACKUP COMPLETE"
echo "============================================================"
echo "  Location  : ${BACKUP_DIR}"
echo "  Files     : ${TOTAL_FILES}"
echo "  Size      : ${TOTAL_SIZE}"
echo ""
echo "  Directory structure:"
echo "  ${BACKUP_DIR}/"
echo "    fpga_rtl/           - All Verilog RTL sources + IP"
echo "    rfnoc_wrapper/      - noc_block_channelizer.v, Makefile.inc"
echo "    uhd_xml/            - pfb_channelizer_m2.xml block definition"
echo "    host_software/      - C++ sources, binaries, Python, GRC"
echo "    data_files/         - Stimulus vectors, masks, taps"
echo "    bitstreams/         - Production .bin + fallback + archive"
echo "    build_reports/      - Vivado utilization, timing, power reports"
echo "    optimization_scripts/ - Backpressure fix verification work"
echo "    documentation/      - All .md files including operations manual"
echo "    checksums.md5       - MD5 of every file in this backup"
echo "============================================================"
