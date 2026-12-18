#!/usr/bin/env bash
# Live 16-channel channelizer display.
#   terminal A (this script) starts BOTH:
#     1. rx_channelize  -- owns the USRP, configures the channelizer, publishes ZMQ
#     2. live_16ch.py   -- GNU Radio Qt, 16 frequency sinks
# Ctrl+C (or ./run_live.sh stop) shuts both down.
set -u
cd /home/avgarde/MyAV
source ~/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3

FREQ=${FREQ:-445.5e6}
GAIN=${GAIN:-30}
EP=tcp://127.0.0.1:5555

if [ "${1:-start}" = "stop" ]; then
  pkill -f 'rx_channelize .*--zmq' ; pkill -f live_16ch.py
  echo "stopped"; exit 0
fi

pkill -f 'rx_channelize .*--zmq' 2>/dev/null; pkill -f live_16ch.py 2>/dev/null
sleep 1

echo "starting publisher (continuous)..."
setsid nohup ./rx_channelize --freq "$FREQ" --gain "$GAIN" --rate 2e6 --secs 0 \
    --taps M_16_taps.bin --mask M_2048_mask.bin --zmq "$EP" \
    > /home/avgarde/MyAV/live_pub.log 2>&1 < /dev/null &
sleep 6
grep -qE 'zmq PUB bound' /home/avgarde/MyAV/live_pub.log \
  && echo "  publisher up" || { echo "  PUBLISHER FAILED:"; tail -20 /home/avgarde/MyAV/live_pub.log; exit 1; }

echo "starting GNU Radio display..."
setsid nohup python3 live_16ch.py "$EP" 445498575 \
    > /home/avgarde/MyAV/live_gui.log 2>&1 < /dev/null &
sleep 6
pgrep -f live_16ch.py >/dev/null && echo "  GUI up -- window should be on your screen" \
  || { echo "  GUI FAILED:"; tail -25 /home/avgarde/MyAV/live_gui.log; exit 1; }
