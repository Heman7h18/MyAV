#!/bin/bash
# Build: 4 dedicated single-chain DDCs + 4 channelizers, NO DUC.  NUM_CE = 8.
#
# WHY NUM_CHAINS=1 per DDC block:
#   noc_shell presents ONE 64-bit crossbar port regardless of NUM_CHAINS
#   (noc_shell.v:33-35).  One radio chain at 200 MS/s sc16 = 800 MB/s against
#   the 1,500 MB/s a bus_clk(187.5 MHz) x 64-bit port carries.  Two chains in
#   one block = 1,600 MB/s = 107% -> oversubscribed.  One chain per block = 53%.
#
# WHY the XML/FPGA port mismatch is safe:
#   noc_block_duc already ships NUM_CHAINS=1 while duc.xml declares 2 sinks,
#   2 sources and <port>1</port> args.  That has run in this image since
#   2026-09-08 with no control-bus hang.  noc_shell advertises the real count
#   via RB_GLOBAL_PARAMS (noc_shell.v:284) and UHD 3.15 clamps to it.
#
# WHY the DSP core is untouched:
#   The RAM_STYLE("distributed") BRAM optimisation is NOT in this build.
#   Resources already fit without it, and stacking an unvalidated RTL change
#   onto an architecture change would make a failure ambiguous.  Separate build.
set -e
BASE=/home/avgarde/MyAV
cd $BASE/fpga-uhd-3.15/usrp3/top/x300
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts
exec python3 ./uhd_image_builder.py \
  --auto-inst-src $BASE/rfnoc_ce_auto_inst_x310_4xddc.v \
  -d x310 -t X310_RFNOC_HG \
  -I $BASE/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer
