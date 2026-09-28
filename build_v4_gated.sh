#!/bin/bash
# v4.5 (launched 2026-09-28; header was v4.4): activity-gated streaming, zero-stall gate. Same 8-CE image as v3 (4 DDC + 4 channelizer), plus
# chan_activity_det + chan_pkt_gate inside each channelizer (GATING=1, INST_ID 0..3).
#
# DO NOT RUN until the full-core simulation passes (CONSTRAINTS.md floor:
# "No new RTL is built before its simulation checks pass").
#
# Only difference from build_v3_4ddc.sh: --auto-inst-src points at the v4 copy, which
# sets #(.INST_ID(n)) on each noc_block_channelizer. The generated file is never edited.
# RTL changes live in the theseus tree; originals in theseus_pre_v4_backup_20260925/.
set -e
BASE=/home/avgarde/MyAV
cd $BASE/fpga-uhd-3.15/usrp3/top/x300
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts
exec python3 ./uhd_image_builder.py \
  --auto-inst-src $BASE/rfnoc_ce_auto_inst_x310_v4.v \
  -d x310 -t X310_RFNOC_HG \
  -I $BASE/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer
