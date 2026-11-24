#!/bin/bash
# One worst-case step: host + B210 two-tone comb on the ch3/ch0 and ch1/ch2 boundaries (all 4 channels open).
# usage: step.sh <tag> <lanes> <bw_Hz> <burst_s> [secs]
tag=$1; lanes=$2; bw=$3; burst=$4; secs=${5:-50}
D=~/MyAV/v6/runs/fill_20261121; cd ~/MyAV
lo=446.106e6
fc=$(python3 -c "print($lo + $bw/8)"); off=$(python3 -c "print($bw/4)")
rate=50e6; python3 -c "import sys; sys.exit(0 if $bw/4 < 0.45*50e6 else 1)" || rate=56e6
nstat -n >/dev/null
ethtool -S enp101s0 > $D/$tag.eth0
./v6/host/rx_channelize_v6 --lanes $lanes --freq $lo --bw $bw --gain 20 --thr-db 9 --secs $secs --oversubscribe \
    --devargs recv_buff_size=100000000 > $D/$tag.host 2>&1 &
H=$!
sleep 8
/usr/bin/python3 v6/tools/b210_tx.py --mode tone --comb -$off,$off --freq $fc --rate $rate --otw sc8 --lo-offset 0 \
    --gain 40 --burst $burst > $D/$tag.b210 2>&1 &
B=$!
snap() { for t in /proc/$H/task/*; do echo "$(cat $t/comm) $(awk '{print $14+$15}' $t/stat)"; done; }
sleep 12; snap > $D/$tag.cpu1; grep -E '^cpu[0-9]' /proc/stat > $D/$tag.stat1; t1=$(date +%s.%N)
sleep 20; snap > $D/$tag.cpu2; grep -E '^cpu[0-9]' /proc/stat > $D/$tag.stat2; t2=$(date +%s.%N)
echo "$t1 $t2" > $D/$tag.tw
wait $H; kill -INT $B 2>/dev/null; wait $B 2>/dev/null
nstat -z UdpRcvbufErrors UdpInErrors UdpInDatagrams > $D/$tag.nstat
ethtool -S enp101s0 > $D/$tag.eth1
echo "step $tag done"
