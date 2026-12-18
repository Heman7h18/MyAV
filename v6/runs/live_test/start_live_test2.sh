#!/usr/bin/env bash
# Start a MAIN_APP_V6 live test the way the 2026-12-04 run was done: checks both USRP links, starts the whole stack (USRP host,
# core, modules, main UI), opens the IMSI dashboard if list_monitor did not, starts the GRC GUI, and records from the first second:
# the core's dashboard feed, NIC / UDP loss counters (1 s), CPU + heartbeat (30 s), kernel link events, screenshots (5 min).
#   bash ~/MyAV/v6/runs/live_test/start_live_test2.sh  (NO software decimation: core --v6-decim 1, lane BW = 2 x rate)            # run folder ~/MyAV/v6/runs/mainapp_live_<date_time>
# Start it from a terminal you keep open (not from a tool whose process tree may be ended): every process inherits that session.
# Stop with stop_live_test.sh (it stops the stack, the recorders and the GRC GUI, copies the logs and runs the analysis).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
A=~/MAIN_APP_V6
R=~/MyAV/v6/runs/mainapp_live_$(date +%Y%m%d_%H%M%S)
mkdir -p "$R/shots" "$R/logs"
echo "$R" > "$HERE/current_run"
export DISPLAY="${DISPLAY:-:0}"
[ -r "${XAUTHORITY:-/nonexistent}" ] || export XAUTHORITY=$(ls /run/user/$(id -u)/.mutter-Xwaylandauth.* 2>/dev/null | head -1)

for nic in enp101s0 enp180s0; do
  [ "$(cat /sys/class/net/$nic/carrier 2>/dev/null)" = 1 ] || { echo "USRP link $nic has no carrier: power-cycle the USRP / check the cable, then run again"; exit 1; }
done
ping -c1 -W1 192.168.40.2 >/dev/null || { echo "USRP 192.168.40.2 does not answer"; exit 1; }

for f in feed_rec.py sampler.sh shots.sh xgrab.py vncgrab.py analyze.py drone_watch.sh; do cp "$HERE/$f" "$R/"; done
start_bg() {   # start_bg NAME CMD...   detached, PID in $R/pids/NAME (stop_live_test.sh kills exactly these)
  local n="$1"; shift
  mkdir -p "$R/pids"
  setsid nohup "$@" > "$R/logs/$n.out" 2>&1 < /dev/null &
  echo $! > "$R/pids/$n"
}
date +%T > "$R/start_time.txt"
start_bg net_counters python3 "$A/tools/net_counters.py" --out "$R/net_counters.csv"
start_bg feed_rec python3 "$R/feed_rec.py" "$R/feed.jsonl"
start_bg sampler bash "$R/sampler.sh" "$R"
start_bg kernel journalctl -k --since now -f --no-pager

(cd "$A" && ./run_all2.sh start) > "$R/logs/run_all_start.txt" 2>&1 < /dev/null   # to a file: daemons started by run_all keep
tail -25 "$R/logs/run_all_start.txt"                                                     # its output open, a pipe would never end

sleep 10
if ! pgrep -x imsi_dashboard_ >/dev/null; then                  # list_monitor did not open it (seen 2026-12-04)
  echo "IMSI dashboard not running: starting it"
  (cd "$A/modules/cellular/build" && start_bg imsi_dashboard env QT_QPA_PLATFORM=xcb QT_PLUGIN_PATH="$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins" LD_LIBRARY_PATH="$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu:$A/runtime/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" ./imsi_dashboard_qt)
fi
start_bg grc_gui env QT_QPA_PLATFORM=xcb /usr/bin/python3 ~/MyAV/v6/grc/quad_v6_operator.py --mode mon --lanes 0,1,2,3 --thr-db 9
sleep 8
start_bg shots bash "$R/shots.sh" "$R"
echo
echo "live test 2 running (NO software decimation: --v6-decim 1), recording to $R"
echo "terminals to watch (one per tab):"
echo "  tail -F $A/cpp/mon_scheduler.log | grep --line-buffered -v '^\\[look\\]'"
echo "  tail -F $A/run_logs/v6_host.log"
echo "  tail -F $A/run_logs/cellular.log $A/run_logs/drone.log"
echo "  bash $R/drone_watch.sh"
echo "stop: bash $HERE/stop_live_test.sh"
