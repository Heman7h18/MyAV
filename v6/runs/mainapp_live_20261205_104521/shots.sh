#!/usr/bin/env bash
# every 5 min: the main UI's visible tab (XGetImage of its window), the quad GRC GUI window, and side renders (Qt vnc, 96 dpi) of
# the MON dashboard and the ops console on the live feeds (read-only second instances, nothing clicked)
R="$1"; A=~/MAIN_APP_V6
export DISPLAY=:0 XAUTHORITY=$(ls /run/user/1000/.mutter-Xwaylandauth.* | head -1)
n=0
while :; do
  t=$(date +%H%M%S)
  W=$(xwininfo -root -tree | grep '"MAIN_APP - Monitoring console": ("main_ui"' | awk '{print $1}' | head -1)
  [ -n "$W" ] && python3 "$R/xgrab.py" "$W" "$R/shots/${t}_mainui.png" >/dev/null 2>&1
  G=$(xwininfo -root -tree | grep '("quad_v6_operator"\|"v6 operator' | grep -v mutter | awk '{print $1}' | head -1)
  [ -n "$G" ] && python3 "$R/xgrab.py" "$G" "$R/shots/${t}_grc.png" >/dev/null 2>&1
  if [ $((n % 2)) = 0 ]; then
    for app in dash ops; do
      p=$((5990 + n % 8)); [ $app = ops ] && p=$((p + 10))
      if [ $app = dash ]; then cmd=("$A/cpp/build/mon_dashboard" --df-sub-port 15803 --df-module-port 15801); else cmd=("$A/ops_console/build/ops_console"); fi
      QT_QPA_PLATFORM="vnc:size=1682x1003:mmsize=445x265:port=$p" "${cmd[@]}" >/dev/null 2>&1 &
      pid=$!; sleep 9
      python3 "$R/vncgrab.py" $p "$R/shots/${t}_${app}.png" >/dev/null 2>&1
      kill $pid; sleep 1; kill -9 $pid 2>/dev/null
    done
  fi
  n=$((n + 1)); sleep 300
done
