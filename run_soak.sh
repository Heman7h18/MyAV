#!/bin/bash
# run_soak.sh -- 24-48 h soak of two simultaneous channelizer streams.
#
# The publisher's own per-second line is the AUTHORITATIVE backpressure record:
# it reads RB_OVERFLOW straight out of the FPGA's gated output FIFO, which
# nothing on the GNU Radio side can see.  This wrapper tees that to a log and,
# in parallel, samples the NIC every 60 s so a link event can be correlated
# against a rate dip afterwards.
#
#   ./run_soak.sh                 # runs until Ctrl-C
#   ./run_soak.sh 0,1  0,2        # --inst  --ant
#
set -u
INST="${1:-0,1}"
ANT="${2:-0,2}"
RATE="${3:-200e3}"
FREQ="${4:-446.10625e6}"
GAIN="${5:-30}"

cd /home/avgarde/MyAV
mkdir -p soak_logs
STAMP=$(date +%Y%m%d_%H%M%S)
RATELOG=soak_logs/soak_${STAMP}_rate.log
NICLOG=soak_logs/soak_${STAMP}_nic.log

# --- refuse to start if something already owns the device -----------------
if ! ./check_device_free.sh >/dev/null; then
    echo "ABORT -- something is holding the USRP:"; ./check_device_free.sh; exit 1
fi
SPEED=$(ethtool enp0s25 2>/dev/null | awk '/Speed:/{print $2}')
if [ "$SPEED" != "1000Mb/s" ]; then
    echo "ABORT -- link is '$SPEED', not 1000Mb/s.  Reseat before a long soak."; exit 1
fi

echo "soak start $(date -Is)"            | tee -a "$RATELOG"
echo "  inst=$INST ant=$ANT rate=$RATE freq=$FREQ gain=$GAIN" | tee -a "$RATELOG"
echo "  rate log : $RATELOG"
echo "  nic  log : $NICLOG"
echo

# --- NIC sampler: link state + the counters that matter -------------------
(
  echo "# iso_time link speed rx_packets rx_errors rx_dropped rx_length_errors link_transitions"
  while true; do
      L=$(cat /sys/class/net/enp0s25/operstate 2>/dev/null)
      S=$(ethtool enp0s25 2>/dev/null | awk '/Speed:/{print $2}')
      read RXP RXE RXD < <(awk '/^ *enp0s25:/{gsub(/.*:/,"");print $2,$3,$4}' /proc/net/dev)
      RXL=$(ethtool -S enp0s25 2>/dev/null | awk '/rx_length_errors:/{print $2}')
      TRN=$(ip -s -s link show enp0s25 | awk '/transns/{getline; print $NF}')
      echo "$(date -Is) ${L:-?} ${S:-?} ${RXP:-?} ${RXE:-?} ${RXD:-?} ${RXL:-?} ${TRN:-?}"
      sleep 60
  done
) >> "$NICLOG" 2>&1 &
NICPID=$!
trap 'kill $NICPID 2>/dev/null; echo; echo "soak end $(date -Is)" | tee -a "$RATELOG"' EXIT INT TERM

# --- the publisher.  --secs 0 = run forever.  NO --taps / --mask. ---------
source ~/miniconda3/etc/profile.d/conda.sh
conda activate rfnoc3
stdbuf -oL ./rx_channelize_multi_v3 \
    --inst "$INST" --ant "$ANT" --rate "$RATE" --freq "$FREQ" --gain "$GAIN" --secs 0 \
    2>&1 | stdbuf -oL awk '{ print strftime("%Y-%m-%dT%H:%M:%S"), $0; fflush() }' | tee -a "$RATELOG"
