#!/usr/bin/env bash
# create the v5 GUI project, then verify it (batch). Logs in logs/. Local only, 2026-10-14.
set -u
P=/home/avgarde/MyAV/manual_sim/x310_v5
cd $P/logs
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null 2>&1
[ -e $P/project/x310_v5.xpr ] && { echo "project exists: not re-created"; } || \
    vivado -mode batch -nojournal -log create.log -source $P/create_x310_v5.tcl > create_console.log 2>&1
echo "create exit $?"
vivado -mode batch -nojournal -log verify.log -source $P/verify_x310_v5.tcl > verify_console.log 2>&1
echo "verify exit $?"
grep "CREATE:\|VERIFY:" create.log verify.log
