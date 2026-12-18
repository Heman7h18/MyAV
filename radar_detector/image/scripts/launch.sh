#!/usr/bin/env bash
# launch.sh: starts the one-lane build orchestrator + the live feeder detached (a launching shell whose command line names the
# make target would be seen as a heavy job by the orchestrator's own S0 check).
B=/home/avgarde-imsi-2/MyAV; R=$B/radar_detector/image/record; S=$B/radar_detector/image/scripts; L=$R/LIVE.log
RL=$R/run_$(date +%Y%m%d_%H%M%S).log
echo "$(date '+%F %T') STEP 2/4  image build started (Ettus HG build + checks), expect ~1.5-2.5 h; run log $RL" >> $L
cd $B && setsid nohup bash $S/run_v61_1lane_build.sh > $RL 2>&1 < /dev/null &
sleep 2
setsid nohup bash $S/live_feed.sh $RL $L > /dev/null 2>&1 < /dev/null &
