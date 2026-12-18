#!/usr/bin/env bash
# Stop the live test started by start_live_test.sh: final screenshot + host status lines, recorders and GRC GUI stopped by their
# PID files (never by name: pgrep -f also matches the shell running this), stack stopped (the USRP host prints its VERDICT),
# logs copied, analysis run (summary.json, minute.csv).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
A=~/MAIN_APP_V6
R="$(cat "$HERE/current_run" 2>/dev/null)" || { echo "no current run"; exit 1; }
export DISPLAY="${DISPLAY:-:0}"
[ -r "${XAUTHORITY:-/nonexistent}" ] || export XAUTHORITY=$(ls /run/user/$(id -u)/.mutter-Xwaylandauth.* 2>/dev/null | head -1)
date +%T > "$R/end_time.txt"
W=$(xwininfo -root -tree | grep '"MAIN_APP - Monitoring console": ("main_ui"' | awk '{print $1}' | head -1)
[ -n "$W" ] && python3 "$R/xgrab.py" "$W" "$R/shots/$(date +%H%M%S)_mainui_final.png"
timeout 6 python3 - "$R/logs/host_S_lines_final.txt" <<'EOF'
import sys, time, zmq
s = zmq.Context().socket(zmq.SUB); s.connect("tcp://127.0.0.1:5591"); s.setsockopt_string(zmq.SUBSCRIBE, "")
seen = {}; t = time.time()
while time.time() - t < 4:
    m = s.recv_string()
    if m.startswith("S "): seen[m[:3]] = m
open(sys.argv[1], "w").write("\n".join(seen[k] for k in sorted(seen)) + "\n")
EOF
p=$(pgrep -x mon_scheduler) && top -b -H -n1 -p "$p" | head -14 > "$R/logs/core_threads_final.txt"
for f in "$R"/pids/*; do kill "$(cat "$f")" 2>/dev/null; done
(cd "$A" && ./run_all.sh stop) > "$R/logs/run_all_stop.txt" 2>&1
cp "$A"/run_logs/{v6_host.log,rx_channelize_v6_run.log,core.log,drone.log,cellular.log,main_ui.log,df_gate.log,aoa_bridge.log,imsi_dashboard.log} "$R/logs/" 2>/dev/null
cp "$A/cpp/mon_scheduler.log" "$A/config/lanes.conf" "$R/logs/"
grep -A8 "=== SUMMARY" "$R/logs/v6_host.log" | tail -9
(cd "$R" && python3 analyze.py > /dev/null && echo "analysis: $R/summary.json, $R/minute.csv")
