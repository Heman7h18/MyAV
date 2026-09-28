#!/usr/bin/env bash
# Decides DMR signal polarity, and whether the vocoder is ever reached.
#
# WHY: dsd/src/dmr_voice.c:187  ->  if (opts->inverted_dmr) dibit ^= 2;
# If our discriminator polarity is inverted relative to what DSD expects, sync
# patterns match only intermittently -- and dmr_voice.c:262 discards the FIRST
# voice frame after every sync acquisition, so brief syncs yield ZERO audio.
# Negating the quadrature-demod gain inverts the discriminator, which is
# equivalent to DSD's -xr (inverted DMR) option.
#
# HOLD PTT AND TALK FOR THE WHOLE TEST (about 40 seconds).
set -u
cd /home/avgarde/MyAV
source ~/miniconda3/etc/profile.d/conda.sh
conda activate sdr_env
CH=${1:-4}
echo "=================================================================="
echo " POLARITY TEST on channelizer ch $CH"
echo " >>> HOLD PTT AND KEEP TALKING FOR THE NEXT ~40 SECONDS <<<"
echo "=================================================================="
for G in 3.93 -3.93; do
  echo
  echo "--- testing gain $G  (18 s) ---"
  timeout 18 python3 -u dmr_decode_pub.py --ch "$CH" --gain "$G" > /tmp/pol_$G.log 2>&1
  MBE=$(grep -c 'processMbeFrame called' /tmp/pol_$G.log)
  CPY=$(grep -c 'INSTR. copy'          /tmp/pol_$G.log)
  VOI=$(grep -c 'VOICE'                /tmp/pol_$G.log)
  SNC=$(grep -c '+DMR'                 /tmp/pol_$G.log)
  printf "    sync acquisitions (+DMR) : %s\n" "$SNC"
  printf "    VOICE bursts             : %s\n" "$VOI"
  printf "    vocoder calls            : %s   <-- MUST BE > 0 FOR AUDIO\n" "$MBE"
  printf "    audio copies to GR       : %s\n" "$CPY"
done
echo
echo "=================================================================="
A=$(grep -c 'processMbeFrame called' /tmp/pol_3.93.log)
B=$(grep -c 'processMbeFrame called' /tmp/pol_-3.93.log)
if [ "$A" -eq 0 ] && [ "$B" -eq 0 ]; then
  echo " BOTH polarities: vocoder never reached."
  echo " -> sync is not being held long enough. Not a polarity problem."
elif [ "$A" -ge "$B" ]; then
  echo " WINNER: gain +3.93  (normal polarity, $A vocoder calls vs $B)"
  echo " -> run:  python3 -u dmr_decode_pub.py --ch $CH --gain 3.93"
else
  echo " WINNER: gain -3.93  (INVERTED polarity, $B vocoder calls vs $A)"
  echo " -> run:  python3 -u dmr_decode_pub.py --ch $CH --gain -3.93"
fi
echo "=================================================================="
