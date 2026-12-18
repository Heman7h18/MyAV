#!/usr/bin/env bash
# live_feed.sh <run log> <live log>: copies the build orchestrator's lines and, every 60 s, the Vivado stage of the HG build into the
# live log (the operator's terminal tails it). Read-only on the build; stops when the orchestrator writes "DONE" or "STOP".
RL=$1; L=$2; BD=/home/avgarde-imsi-2/MyAV/v6/build/fpga-uhd-3.15-v6/usrp3/top/x300/build-X310_RFNOC_HG/build.log
t0=$(date +%s); n=0; last=""
while true; do
    m=$(wc -l < "$RL" 2>/dev/null || echo 0)
    [ "$m" -gt "$n" ] && { sed -n "$((n+1)),${m}p" "$RL" | sed 's/^/   build: /' >> "$L"; n=$m; }
    if [ -f "$BD" ]; then
        s=$(grep -E "^(Starting [A-Za-z ]+Task|Phase [0-9.]+ [A-Za-z].*|Synthesis finished|Finished [A-Za-z ]+:|Command: (synth_design|opt_design|place_design|phys_opt_design|route_design|write_bitstream))" "$BD" | tail -1 | cut -c1-110)
        [ -n "$s" ] && [ "$s" != "$last" ] && { echo "$(date '+%F %T') [$(( ($(date +%s)-t0)/60 )) min] Vivado: $s" >> "$L"; last=$s; }
    fi
    grep -qE "V6: .* (DONE|STOP)" "$RL" 2>/dev/null && { sleep 2; m=$(wc -l < "$RL"); [ "$m" -gt "$n" ] && sed -n "$((n+1)),${m}p" "$RL" | sed 's/^/   build: /' >> "$L"; break; }
    sleep 60
done
