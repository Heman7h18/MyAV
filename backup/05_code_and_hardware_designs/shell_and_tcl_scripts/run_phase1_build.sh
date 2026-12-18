#!/bin/bash
# Phase 1 X310 image build - 1:16 PFB channelizer as an RFNoC 3 OOT block
#
# NOTE ON ARGUMENT ORDER: -I is declared nargs='+' in uhd_image_builder.py:94,
# so it will swallow a following positional. The block name MUST come first,
# or you get "[GEN_RFNOC_INST ERROR] No blocks specified!".
#
# NOTE ON -d: get_device_dir maps both x300 and x310 -> directory 'x300',
# but the default target differs: x300 -> X300_RFNOC_HG (xc7k325t, WRONG CHIP)
#                                 x310 -> X310_RFNOC_HG (xc7k410t, correct)
set -o pipefail
cd /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/tools/scripts
python3 ./uhd_image_builder.py channelizer \
    -d x310 -t X310_RFNOC_HG \
    -I /home/avgarde/MyAV/theseus-cores-master/theseus-cores-master/fpga-rfnoc/m2_channelizer
