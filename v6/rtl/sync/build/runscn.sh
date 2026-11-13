#!/bin/bash
# runscn.sh <snapshot> <dir>: run one scenario directory with the given compiled snapshot, then its checker
# Simulator-kernel crash (xsim 2018.3 "FATAL_ERROR: ... exceptional condition" / "Simulation engine not responding";
# gate 20261111_212005: 4 runs, 3 of them with < 650 MB free while two gates ran together): the attempt's files are
# kept in <dir>/crash_<n>/ and the scenario is run again, at most 3 attempts; RETRY.txt records it (the gate prints it). A third crash
# is not retried: the checker then FAILs the scenario ("finish cycles None"), and a mutant run counts as NOT caught.
S=$1; D=$2
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
B=$(cd "$(dirname "$0")" && pwd)
crashed() { grep -q -E 'FATAL_ERROR|Simulation engine not responding' $D/sim.log 2>/dev/null; }
sim() { cd $D && rm -rf xsim.dir && mkdir xsim.dir && cp -r $B/xsim.dir/$S xsim.dir/ && xsim $S -R $(cat plusargs.txt) > sim.log 2>&1; }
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
cd $D && $HOME/miniforge3/envs/sdr_env/bin/python -I $B/../model/gen_sync.py check --dir . > check.txt 2>&1
rm -rf $D/xsim.dir
