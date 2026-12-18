#!/usr/bin/env bash
# re-run verify_x310_v5.tcl on the existing project (batch). Logs in logs/.
P=/home/avgarde/MyAV/manual_sim/x310_v5; cd $P/logs
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null 2>&1
vivado -mode batch -nojournal -log fix.log -source $P/fix_relax.tcl > fix_console.log 2>&1; echo "fix exit $?"
vivado -mode batch -nojournal -log verify2.log -source $P/verify_x310_v5.tcl > verify2_console.log 2>&1; echo "verify exit $?"
grep "^VERIFY:" verify2.log
