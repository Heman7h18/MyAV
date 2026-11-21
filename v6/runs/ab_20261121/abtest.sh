#!/bin/bash
# A/B test: one lane, same 2-channel B210 signal, different X310 bandwidth.
# usage: abtest.sh <tag> <bw_Hz> <noise_centre_Hz> <secs> [lanes]
tag=$1; bw=$2; fc=$3; secs=$4; lanes=${5:-0}
S=/tmp/claude-1000/-home-avgarde-imsi-2-MyAV/cf5f0b90-f12a-443f-a035-f3d5cb2f5258/scratchpad
cd ~/MyAV
./v6/host/rx_channelize_v6 --lanes $lanes --freq 446.106e6 --bw $bw --gain 20 --thr-db 9 --secs $secs --oversubscribe \
    --auto-max 100 --devargs recv_buff_size=100000000 > $S/ab_$tag.txt 2>&1 &
H=$!
sleep 6
n=0
while kill -0 $H 2>/dev/null; do
    n=$((n + 1))
    /usr/bin/python3 v6/tools/b210_tx.py --mode noise --freq $fc --bw 1.6e6 --rate 2e6 --otw sc16 --gain 40 \
        --lo-offset 8e6 --burst 0 >> $S/ab_b210_$tag.txt 2>&1 &
    B=$!
    while kill -0 $B 2>/dev/null && kill -0 $H 2>/dev/null; do sleep 1; done
    kill -INT $B 2>/dev/null; wait $B 2>/dev/null
    sleep 2
done
echo "b210 launches: $n" >> $S/ab_$tag.txt
