#!/usr/bin/env bash
# flash_1lane.sh (2026-12-18, copy of v6/rtl/v61/image/scripts/flash_v61.sh for the 1-lane HG image on the USRP-2942 over 1 GbE)
#   bash flash_v61.sh          1 links  2 nothing holds the USRP  3 probe the image now on it  4 md5 of the archived image
#                              5 10 s to abort (Ctrl+C)  6 uhd_image_loader (~4 min, never power off)  7 tells you to power-cycle
#   bash flash_v61.sh probe    after the ONE power cycle: wait for the USRP, probe, show FPGA version / git hash / blocks
# ONE flash, ONE power cycle, nothing in between. Logs: v6/rtl/v61/image/record/flash_<stamp>.log, probe_*_<stamp>.txt
set -u
F=/home/avgarde-imsi-2/MyAV/bitstream_archive/usrp_x310_1x4_v61_hg_20261218.bin; MD5=2965c8bf7d18eba453202628029b4936
ADDR=192.168.10.2; NIC=eno2; REC=/home/avgarde-imsi-2/MyAV/radar_detector/image/record; ST=$(date +%Y%m%d_%H%M%S)
LOG=$REC/flash_$ST.log
say() { echo "[flash_1lane $(date +%T)] $*" | tee -a $LOG; }
die() { say "STOP: $*"; exit 1; }
source "$HOME/miniforge3/etc/profile.d/conda.sh" && conda activate rfnoc3 || die "conda env rfnoc3 missing"
probe() {  # probe <tag>
    local out=$REC/probe_${1}_$ST.txt
    say "uhd_usrp_probe --args addr=$ADDR  (full output -> $out)"
    timeout 180 uhd_usrp_probe --args "addr=$ADDR" > $out 2>&1; local r=$?
    grep -E "FPGA Version|FPGA git hash|Serial|^\| +\| +\* (pfbquad|DDC|Radio|DmaFIFO)|Error|ERROR|No devices" $out | sed 's/^/    /' | tee -a $LOG
    say "probe exit $r; pfbquad blocks: $(grep -c 'pfbquad_0' $out), DDC blocks: $(grep -c 'DDC_0' $out)"
    return $r
}
if [ "${1:-}" = probe ]; then
    say "== waiting for the power cycle: $ADDR must go DOWN first (up to 15 min; power the USRP off now)"
    for i in $(seq 900); do ping -c1 -W1 $ADDR > /dev/null 2>&1 || break; sleep 1; done
    ping -c1 -W1 $ADDR > /dev/null 2>&1 && die "$ADDR never went down: the USRP was not power-cycled"
    say "$ADDR down (USRP off). Power it on; waiting for it to answer again (up to 180 s)"
    for i in $(seq 180); do ping -c1 -W1 $ADDR > /dev/null 2>&1 && break; sleep 1; done
    ping -c1 -W1 $ADDR > /dev/null 2>&1 || die "$ADDR does not answer"
    say "$ADDR answers after ~${i} s"; sleep 5
    probe after_flash; exit $?
fi
say "== 1/6 link ($NIC 1 GbE -> USRP SFP+ 0)"
c=$(cat /sys/class/net/$NIC/carrier 2>/dev/null); sp=$(ethtool $NIC 2>/dev/null | awk '/Speed/{print $2}')
ping -c2 -W1 $ADDR > /dev/null 2>&1 && pg=answers || pg="NO ANSWER"
say "  $NIC carrier=$c speed=$sp -> $ADDR $pg"
[ "$c" = 1 ] && [ "$pg" = answers ] || die "link $NIC -> $ADDR not usable (cable / SFP+ 0 / USRP power / IP 192.168.10.1 on $NIC)"
[ "$sp" = 1000Mb/s ] || die "link speed $sp, want 1000Mb/s (re-seat the cable / SFP module)"
say "== 2/6 nothing may hold the USRP"
busy=$(for p in rx_channelize_v mon_scheduler df_gate uhd_usrp_probe; do pgrep -x $p; done | tr '\n' ' ')
[ -z "${busy// /}" ] || die "USRP in use by pid(s) $busy (stop it first)"
bash /home/avgarde-imsi-2/MyAV/check_device_free.sh 2>&1 | tee -a $LOG; [ ${PIPESTATUS[0]} = 0 ] || die "device not free"
say "== 3/6 image on the USRP now"
probe before_flash || say "  WARNING probe failed (a stock UHD 4.x image is refused by UHD 3.15: expected on a teammate image); the ping answered, so flashing goes on"
say "== 4/6 archived image"
[ -f $F ] || die "$F missing (run archive_accepted_v61.sh first)"
m=$(md5sum < $F | cut -c1-32); say "  $F  md5 $m"; [ "$m" = $MD5 ] || die "md5 is not $MD5"
say "== 5/6 flashing in 10 s -- Ctrl+C now to abort"
for s in 10 9 8 7 6 5 4 3 2 1; do printf '\r  %2d s ' $s; sleep 1; done; echo
say "== 6/6 uhd_image_loader (about 4 min: DO NOT power off or unplug)"
uhd_image_loader --args "type=x300,addr=$ADDR" --fpga-path "$F" 2>&1 | tee -a $LOG; r=${PIPESTATUS[0]}
[ $r = 0 ] || die "uhd_image_loader exit $r -- do NOT power-cycle yet; tell Claude (log $LOG)"
say "== FLASH DONE (exit 0). NOW: power-cycle the USRP ONCE (off, wait 5 s, on), then run:"
say "   bash $0 probe"
