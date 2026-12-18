#!/bin/bash
set -e
export PATH=/home/avgarde/bin_shim:$PATH   # Makefile needs bare 'python'
T=/home/avgarde/MyAV/theseus-cores-master/theseus-cores-master
cd /home/avgarde/MyAV/fpga-uhd-3.15/usrp3/top/x300
source ./setupenv.sh --vivado-path=/home/avgarde/xilinx_shim/Vivado
cd ../../tools/scripts
echo "=== 4x BUILD START $(date) ==="
python3 ./uhd_image_builder.py ddc duc channelizer channelizer channelizer channelizer \
    -d x310 -t X310_RFNOC_HG \
    -I $T/fpga-rfnoc/m2_channelizer
echo "=== 4x BUILD END $(date) ==="
