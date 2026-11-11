#!/bin/bash
# runscn.sh <snapshot> <dir>: run one block 7 scenario directory with the given compiled snapshot, then its checker
S=$1; D=$2
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
B=$(cd "$(dirname "$0")" && pwd)
cd $D && rm -rf xsim.dir && mkdir xsim.dir && cp -r $B/xsim.dir/$S xsim.dir/ && xsim $S -R $(cat plusargs.txt) > sim.log 2>&1
$HOME/miniforge3/envs/sdr_env/bin/python -I $B/../model/gen_noc.py check --dir . > check.txt 2>&1
rm -rf xsim.dir
