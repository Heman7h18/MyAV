#!/bin/bash
# Full X310 bitstream build: 3 CEs (DDC + DUC + 1:16 channelizer w/ gated wrapper)
set -e
T=/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master
cd /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts
echo "=== build start $(date) ==="
python3 ./uhd_image_builder.py ddc duc channelizer \
    -d x310 -t X310_RFNOC_HG \
    -I $T/fpga-rfnoc/m2_channelizer
echo "=== build end $(date) ==="
