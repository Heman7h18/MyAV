#!/bin/bash
# build_antsw_image.sh -- X310 image for live antenna selection (HemP 2026-10-07, CONSTRAINTS.md E8):
# the stock ddc + duc RFNoC blocks, NO channelizer, plus fp_uart in x300_core.v (front-panel UART
# for the SN74LV8153). BUILDS ONLY -- never flashes (flashing is HemP's decision, and it replaces
# the v4.5 channelizer image). Local work, never published.
# Before: fp_uart/sim/run_fp_uart_sims.sh (full) and fp_uart/host/run_antsw_tests.sh must have met
#         every expectation (CONSTRAINTS floor: no new RTL is built before its sims pass).
# After:  bash fp_uart/build/post_build_antsw.sh   (timing, fp_uart present, archive the .bin,
#         restore the two channelizer-build files the image builder rewrites).
set -e
BASE=/home/avgarde/MyAV
X=$BASE/fpga-uhd-3.15/usrp3/top/x300
LOG=$BASE/fp_uart/build/logs_$(date +%Y%m%d_%H%M%S)
mkdir -p $LOG
md5sum $X/x300_core.v $X/Makefile.x300.inc $X/x300_pcie_int.v $X/Makefile.OOT.inc $X/rfnoc_ce_auto_inst_x310.v \
       $BASE/fp_uart/rtl/fp_uart_tx.v $BASE/fp_uart/rtl/fp_uart_x300.v > $LOG/MD5_sources_before.txt
date '+%F %T' > $LOG/launched.txt
touch $LOG/launch.stamp
# the previous build dir = v4.5 build 2 synthesis, already in bitstream_archive/v45b2_build_outputs_20260929/synth
if [ -d $X/build-X310_RFNOC_HG ]; then
    [ -e $X/build-X310_RFNOC_HG.v45b2_dup_of_archive ] && { echo "move-aside target exists, stop"; exit 1; }
    mv $X/build-X310_RFNOC_HG $X/build-X310_RFNOC_HG.v45b2_dup_of_archive
fi
[ -z "$(ls -A $X/build 2>/dev/null)" ] || { echo "$X/build is not empty: archive it first"; exit 1; }
cd $X
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts
rc=0
python3 ./uhd_image_builder.py ddc duc -d x310 -t X310_RFNOC_HG > $LOG/builder_console.log 2>&1 || rc=$?
echo "builder exit $rc at $(date '+%F %T')" >> $LOG/launched.txt
exit $rc
