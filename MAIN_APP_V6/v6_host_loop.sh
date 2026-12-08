#!/usr/bin/env bash
# v6_host_loop.sh (MAIN_APP_V6, 2026-12-02): keeps rx_channelize_v6 --mainapp (the USRP owner, MyAV/v6/host) running.
# run_all.sh starts it before the core and stops it with SIGTERM (started in the background, this script ignores SIGINT
# from birth); the host then gets SIGINT, which its own handler takes: clean stop, VERDICT written, never SIGKILL while it streams. The host exits by itself with 6 when a UHD control path is lost (only a new UHD session
# clears that), with 5 when two lanes share one NIC queue (its own retry) and with 7 when a raw lane wedged (2026-12-08: only a
# new host start revived it): all are started again here after 2 s.
#   v6_host_loop.sh <rx_channelize_v6 binary> <its arguments...>
set -u
bin="$1"; shift
# run_all.sh finds this loop by the PID file (its process name is "bash", and rx_channelize_v6 re-executes itself as "exe")
[ -n "${V6_PIDFILE:-}" ] && echo $$ > "$V6_PIDFILE"
stop=0; child=0; fails=0
trap 'stop=1; [ "$child" -gt 0 ] && kill -INT "$child" 2>/dev/null' INT TERM
while [ "$stop" = 0 ]; do
    echo "[v6_host_loop] $(date '+%F %T') start: $bin $*"
    t_start=$SECONDS
    "$bin" "$@" &
    child=$!
    [ "$stop" = 1 ] && kill -INT "$child" 2>/dev/null       # a signal that came between the start and child=$!
    wait "$child"; rc=$?
    [ "$stop" = 1 ] && wait "$child" 2>/dev/null
    echo "[v6_host_loop] $(date '+%F %T') rx_channelize_v6 exit $rc"
    child=0
    [ "$stop" = 1 ] && break
    [ "$rc" = 2 ] && { echo "[v6_host_loop] bad arguments (exit 2): not restarted"; exit 2; }
    [ "$rc" = 3 ] && { echo "[v6_host_loop] wrong FPGA image or missing block (exit 3): flash v6 (b3fc398a) first; not restarted"; exit 3; }
    [ "$rc" = 4 ] && { echo "[v6_host_loop] a ZeroMQ port is in use (exit 4): another rx_channelize_v6? not restarted"; exit 4; }
    if [ "$rc" = 1 ] && [ $((SECONDS - t_start)) -lt 30 ]; then fails=$((fails + 1)); else fails=0; fi
    [ "$fails" -ge 3 ] && { echo "[v6_host_loop] 3 failed starts in a row: waiting 30 s"; sleep 30; fails=0; }
    sleep 2
done
[ -n "${V6_PIDFILE:-}" ] && rm -f "$V6_PIDFILE"
