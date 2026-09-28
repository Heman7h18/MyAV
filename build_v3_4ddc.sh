#!/bin/bash
# v3: FOUR stock DDC blocks + 4 channelizers, NO DUC.  NUM_CE = 8.
#
# THE ONLY CHANGE FROM v2: the #(.NUM_CHAINS(1)) override is gone.
#   v2 used 1-chain DDCs and would not enumerate -- UHD failed on CE_03
#   (= DDC_0, the FIRST DDC, at crossbar port 6).  That same port works in
#   v1 with a stock 2-chain DDC, which is why NUM_CHAINS is the suspect and
#   the CE count is not.  Here every block is stock-configured, so the
#   shipped ddc.xml matches the silicon exactly and nothing is left to blame
#   but the CE count if it still fails.
#
# WHY ONE DDC BLOCK PER ANTENNA:
#   noc_shell presents ONE 64-bit crossbar port regardless of NUM_CHAINS
#   (noc_shell.v:33-35).  The X310 radio has no decimation of its own, so
#   every active channel pushes 200 MS/s x 4 B = 800 MB/s into that port
#   against 1,500 MB/s available.  Two chains per block = 1,600 MB/s.
#   Chain 1 of each block sits idle; that is the price of the stock driver.
#
# DELIBERATELY NOT IN THIS BUILD:
#   RAM_STYLE("distributed") on the 64 shallow pfb_2x RAMs.  It frees 128
#   BRAM tiles but is unvalidated; stacking it on an architecture change
#   would make a timing failure ambiguous.  It is the mitigation for R1.
set -e
BASE=/home/avgarde/MyAV
cd $BASE/fpga-uhd-3.15/usrp3/top/x300
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts
exec python3 ./uhd_image_builder.py \
  --auto-inst-src $BASE/rfnoc_ce_auto_inst_x310_v3.v \
  -d x310 -t X310_RFNOC_HG \
  -I $BASE/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer
