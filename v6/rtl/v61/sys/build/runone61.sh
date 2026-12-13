#!/bin/bash
# v6.1 copy of v6/sim/coherent_v6/build/runone.sh.
# runone.sh <snapshot> <dir> [--ref <dir>]: run one block 9 scenario directory (plusargs.txt inside) and its checker
# Simulator-kernel crash (xsim 2018.3 "FATAL_ERROR: ... exceptional condition" / "Simulation engine not responding";
# seen at time 0, 244 us and after 1 h 50 on this deterministic bench, gates 20261111_211840 / 20261112_002131): the
# attempt's files are kept in <dir>/crash_<n>/ and the scenario is run again, at most 3 attempts; RETRY.txt records it (the gate prints
# it). A third crash is not retried: the checker then FAILs the scenario ("no SYS END").
# Each attempt is limited to 5 h (timeout; longest run so far df 2 h 02): a hung control write (the Ettus sim library's
# push_cmd waits for its response without a limit) ends as a run without SYS END = FAIL, not a hung gate.
S=$1; D=$2; shift 2
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
B=$(cd "$(dirname "$0")" && pwd)
crashed() { grep -q -E 'FATAL_ERROR|Simulation engine not responding' $D/sim.log 2>/dev/null; }
sim() {
  cd $D && rm -rf xsim.dir && mkdir xsim.dir && cp -r $B/xsim.dir/$S xsim.dir/ && \
    ( time timeout -k 60 18000 xsim $S -R $(cat plusargs.txt) > sim.log 2>&1 ) 2> time.txt
}
# up to 3 attempts (gate 20261112_002402: monre crashed in attempts 1 AND 2; every crashed attempt's log lines were
# identical to the completed rerun's, 46 files compared -> the crash is the simulator kernel, not the design)
sim
for att in 1 2; do
  crashed || break
  mkdir -p $D/crash_$att && mv $D/sim.log $D/time.txt $D/log_*.txt $D/crash_$att/ 2>/dev/null
  echo "$(date '+%F %T') simulator kernel crash in attempt $att: $(grep -m1 -E 'FATAL_ERROR|not responding' $D/crash_$att/sim.log | cut -c1-120) | $(grep -m1 '^Time:' $D/crash_$att/sim.log | cut -c1-200); rerun" >> $D/RETRY.txt
  sleep 20
  sim
done
crashed && echo "attempt 3 crashed too: not retried" >> $D/RETRY.txt
$HOME/miniforge3/envs/sdr_env/bin/python -I $B/../model/check_sys.py --dir $D "$@" > $D/check.txt 2>&1
rm -rf $D/xsim.dir
