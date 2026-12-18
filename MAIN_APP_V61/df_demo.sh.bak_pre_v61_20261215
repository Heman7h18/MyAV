#!/usr/bin/env bash
# df_demo.sh (2026-12-11, HemP): one command for the whole MON -> detection -> DF request -> DF -> tracking chain.
#   bash ~/MAIN_APP_V6/df_demo.sh start    checks, then starts everything and shows the live DF proof (Ctrl+C = close the view only)
#   bash ~/MAIN_APP_V6/df_demo.sh stop     stops everything (run_all.sh stop: core, modules, UIs, the USRP host)
#   bash ~/MAIN_APP_V6/df_demo.sh status   links, image, network layout, components
#   bash ~/MAIN_APP_V6/df_demo.sh watch    only the live DF proof view (the stack already running)
# start, in order (each step stops with a message if it fails):
#   1 both 10 GbE links to the USRP up (enp101s0 -> 192.168.40.2, enp180s0 -> 192.168.30.2)
#   2 USRP image = v6 (uhd_usrp_probe: FPGA 36.0 + pfbquad_0..3). Not v6 (the team shares the unit): the archived v6 image
#     (md5 b3fc398a) is flashed, then YOU power-cycle the USRP once and run start again
#   3 option B network layout (RSS + RPS on NIC queues 0-3, MyAV/v6/runs/df_20261211/option_b_net.sh): asks for sudo if missing
#     (after a reboot); run_all.sh then puts the USRP host on CPUs 10-15/26-31 and everything else on 0,5-9,16,21-25
#   4 run_all.sh start with DF requests from the DMR (terrestrial) and drone modules, the DF gate in AUTO (priority file
#     DF/config/df_priority.conf), the AoA bridge in flowtest mode (no phase calibration yet: angles UNCALIBRATED)
#   5 the live proof view: MODULE / GATE / USRP (lo_proof, start proof) / CORE (scan, P3, AZ-EL, lost, monitoring resumed)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MYAV="$HOME/MyAV"
IMAGE="$MYAV/bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin"; IMAGE_MD5=b3fc398a16e04da3120d443b3b2e8ca0
NETSCRIPT="$MYAV/v6/runs/df_20261211/option_b_net.sh"
ADDR=192.168.40.2
say() { echo "[df_demo] $*"; }
conda_rfnoc3() { source "$HOME/miniforge3/etc/profile.d/conda.sh" && conda activate rfnoc3; }

links_ok() {
    local ok=0 i
    for i in enp101s0:192.168.40.2 enp180s0:192.168.30.2; do
        local nic=${i%:*} ip=${i#*:}
        if [ "$(cat /sys/class/net/$nic/carrier 2>/dev/null)" = 1 ] && ping -c1 -W1 "$ip" > /dev/null 2>&1; then say "link $nic -> $ip up ($(ethtool $nic 2>/dev/null | awk '/Speed/{print $2}'))"
        else say "link $nic -> $ip DOWN (USRP off? cable? the PC card seated? see lspci)"; ok=1; fi
    done
    return $ok
}
host_running() { pgrep -x rx_channelize_v > /dev/null || pgrep -x exe > /dev/null; }
image_ok() {                                   # 0 = v6, 1 = not v6, 2 = cannot tell
    if host_running; then say "USRP image: not probed (the USRP host is running, so it is v6 already)"; return 0; fi
    conda_rfnoc3 || { say "conda env rfnoc3 missing"; return 2; }
    local p; p=$(timeout 120 uhd_usrp_probe --args "addr=$ADDR" 2>&1)
    if echo "$p" | grep -q "FPGA Version: 36.0" && [ "$(echo "$p" | grep -c 'pfbquad_[0-3]')" -ge 4 ]; then say "USRP image: v6 (FPGA 36.0, pfbquad_0..3)"; return 0; fi
    if echo "$p" | grep -q -i "error\|no devices"; then say "USRP probe failed: $(echo "$p" | grep -i error | head -1)"; return 2; fi
    say "USRP image: NOT v6 ($(echo "$p" | grep -m1 'FPGA Version' | xargs))"; return 1
}
flash_v6() {
    [ "$(md5sum < "$IMAGE" | cut -c1-32)" = "$IMAGE_MD5" ] || { say "image file md5 wrong: $IMAGE -- not flashing"; return 1; }
    say "flashing the v6 image (about 4 min, do not power off) ..."
    conda_rfnoc3 && uhd_image_loader --args "type=x300,addr=$ADDR" --fpga-path "$IMAGE" 2>&1 | tail -2
    say "flashed. NOW power-cycle the USRP once, wait ~30 s, then run: bash $HERE/df_demo.sh start"
}
net_ok() {
    local q; q=$(ethtool -x enp101s0 2>/dev/null | awk '/^ *[0-9]+:/{for(i=2;i<=NF;i++) if ($i>3) bad=1} END{print bad?1:0}')
    [ "$q" = 0 ] && [ "$(cat /sys/class/net/enp101s0/queues/rx-0/rps_cpus)" = 0000001e ] && [ "$(cat /sys/class/net/enp180s0/queues/rx-0/rps_cpus)" = 001e0000 ]
}
watch() { exec bash "$HERE/tools/df_chain_watch.sh"; }

case "${1:-}" in
start)
    say "1/5 links"; links_ok || exit 1
    say "2/5 USRP image"; image_ok; r=$?
    if [ $r = 1 ]; then flash_v6; exit 1; elif [ $r = 2 ]; then say "cannot check the image: fix the USRP connection first"; exit 1; fi
    say "3/5 network layout (option B)"
    if net_ok; then say "option B active (NIC queues 0-3, RPS CPUs 1-4 / 17-20)"
    else say "option B not active (after a reboot): sudo asks for your password"; sudo sh "$NETSCRIPT" || exit 1
         net_ok || { say "option B still not active"; exit 1; }; fi
    # the DF flow needs EVERY lane on the channelizer (a raw lane keeps monitoring during DF, leaves the shared LO and makes
    # the DF start proof fail: 2026-12-11 12:42 t_first_skew with lanes=e). The FPGA UI's Bypass can set raw lanes: undo here.
    LC="$HERE/config/lanes.conf"; raw=$(grep -E '^lane[0-3]_raw=1' "$LC" | cut -c5 | tr '\n' ' ')
    if [ -n "$raw" ]; then
        cp -p "$LC" "$LC.bak_df_demo_$(date +%Y%m%d_%H%M%S)"
        for l in $raw; do
            sed -i "s/^lane${l}_raw=1$/lane${l}_raw=0/" "$LC"
            r=$(awk -F= -v k="lane${l}_rate" '$1==k{print $2}' "$LC"); [ -n "$r" ] && [ "${r%.*}" -gt 40000000 ] && sed -i "s/^lane${l}_rate=.*/lane${l}_rate=40000000/" "$LC"
        done
        say "lanes.conf: lane(s) $raw were RAW (bypass) -> set to the channelizer (DF needs all 4 lanes); backup kept"
        (cd "$HERE" && ./run_all.sh check-config > /dev/null 2>&1) || { say "lanes.conf refused by check-config after the change"; exit 1; }
    else say "lanes.conf: all 4 lanes on the channelizer"; fi
    PF="$HERE/DF/config/df_priority.conf"           # the gate's "Back to MON" button switches to MANUAL and saves it: AUTO again
    if grep -q '^mode = manual' "$PF" 2>/dev/null && ! pgrep -x df_gate > /dev/null; then sed -i 's/^mode = manual$/mode = auto/' "$PF"; fi
    say "DF gate: $(grep -E '^(mode|order)' "$PF" | tr '\n' ' ')"
    pgrep -x mon_scheduler > /dev/null && pgrep -x rx_channelize_v > /dev/null && say "NOTE the stack is already running: lanes.conf changes apply only after: bash $HERE/df_demo.sh stop, then start"
    say "4/5 starting the stack (DMR + drone DF requests, gate AUTO, AoA flowtest = UNCALIBRATED angles)"
    (cd "$HERE" && AOA_BRIDGE_CFG=flowtest TERR_DF=1 ./run_all.sh start) || { say "run_all.sh start failed (see run_logs/)"; exit 1; }
    say "5/5 live DF proof below. Key a DMR walkie on 446.118 MHz (or a DJI drone): MODULE -> GATE -> USRP -> CORE lines appear."
    say "    Ctrl+C closes this view only; stop everything with: bash $HERE/df_demo.sh stop"
    watch ;;
stop)
    (cd "$HERE" && ./run_all.sh stop)
    for p in $(pgrep -f "tools/df_chain_watch.sh" 2>/dev/null); do [ "$p" != $$ ] && kill "$p" 2>/dev/null; done
    say "stopped (option B stays until reboot; the USRP image stays v6)" ;;
status)
    links_ok; host_running && say "USRP host running" || say "USRP host not running"
    net_ok && say "option B active" || say "option B NOT active (start will ask for sudo)"
    (cd "$HERE" && ./run_all.sh status) ;;
watch) watch ;;
*) echo "usage: bash $0 start | stop | status | watch"; exit 2 ;;
esac
