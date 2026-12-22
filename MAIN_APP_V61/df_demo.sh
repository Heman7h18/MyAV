#!/usr/bin/env bash
# df_demo.sh (2026-12-11, HemP; v6.1 version 2026-12-15): one command for the whole MON -> detection -> DF request -> DF -> tracking chain
#   on the v6.1 FPGA image (v6.1 host MyAV/v61/host, W3 index DF alignment). The v6 version is ~/MAIN_APP_V6/df_demo.sh.
#   bash ~/MAIN_APP_V6/df_demo.sh start    checks, then starts everything and shows the live DF proof (Ctrl+C = close the view only)
#   bash ~/MAIN_APP_V6/df_demo.sh stop     stops everything (run_all.sh stop: core, modules, UIs, the USRP host)
#   bash ~/MAIN_APP_V6/df_demo.sh status   links, image, network layout, components
#   bash ~/MAIN_APP_V6/df_demo.sh watch    only the live DF proof view (the stack already running)
#   bash ~/MAIN_APP_V61/df_demo.sh image   (v6.1 only) read-only: is the v6.1 image on the USRP (exit 0)?
# start, in order (each step stops with a message if it fails):
#   1 both 10 GbE links to the USRP up (enp101s0 -> 192.168.40.2, enp180s0 -> 192.168.30.2)
#   2 USRP image = v6.1 (MyAV/v61/host/tools/v61_image_id: RB_VERSION ...0002 on all 4 lanes). Not v6.1 (the team shares the unit,
#     or v6 is on it): the archived v6.1 image (md5 c1d69fee) is flashed, then YOU power-cycle the USRP once, replug the
#     SFP+ 0 module if link B stays at 1 GbE, and run start again
#   (lanes.conf laneL_raw=1: bypass in MON, channelizer in DF; switched by the host in one restart, nothing to change before DF)
#   3 option B network layout (RSS + RPS on NIC queues 0-3, MyAV/v6/runs/df_20261211/option_b_net.sh): asks for sudo if missing
#     (after a reboot); run_all.sh then puts the USRP host on CPUs 10-15/26-31 and everything else on 0,5-9,16,21-25
#   4 run_all.sh start with DF requests from the DMR (terrestrial) and drone modules, the DF gate in AUTO (priority file
#     DF/config/df_priority.conf), the AoA bridge in flowtest mode (no phase calibration yet: angles UNCALIBRATED)
#   5 the live proof view: MODULE / GATE / USRP (lo_proof, start proof) / CORE (scan, P3, AZ-EL, lost, monitoring resumed)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MYAV="$HOME/MyAV"
IMAGE="$MYAV/bitstream_archive/usrp_x310_4x4_v61_xg_20261214.bin"; IMAGE_MD5=c1d69fee716716f607ad1fa3a92de115
IMAGE_ID="$MYAV/v61/host/tools/v61_image_id"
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
image_ok() {                                   # 0 = v6.1 on all 4 lanes, 1 = v6.0 / other image, 2 = cannot tell
    if host_running; then say "USRP image: not read (the USRP host is running, so it is v6.1 already)"; return 0; fi
    conda_rfnoc3 || { say "conda env rfnoc3 missing"; return 2; }
    [ -x "$IMAGE_ID" ] || { say "missing $IMAGE_ID (read-only image check)"; return 2; }
    local p rc; p=$(timeout 120 "$IMAGE_ID" "$ADDR,second_addr=192.168.30.2" 2>&1); rc=$?
    echo "$p" | grep -E "^pfbquad|^IMAGE" | sed 's/^/[df_demo]   /'
    if [ $rc = 0 ]; then say "USRP image: v6.1 (RB_VERSION 5636000400000002 on lanes 0..3)"; return 0; fi
    if [ $rc = 1 ]; then say "USRP image: v6.0 (not v6.1)"; return 1; fi
    if echo "$p" | grep -q "pfbquad\|RB_VERSION"; then say "USRP image: NOT a consistent v6 / v6.1 image"; return 1; fi
    if echo "$p" | grep -q -i "error\|no devices\|not the v6\|Block ctrl\|no response\|Failed\|exception\|terminate"; then
        # a stock image has no pfbquad blocks: the tool throws; fpga type + blocks tell stock from a connection problem
        local f; f=$(timeout 60 uhd_find_devices --args "addr=$ADDR" 2>&1)
        if echo "$f" | grep -q "serial"; then say "USRP image: no v6 / v6.1 channelizer blocks on it (stock image?)"; return 1; fi
        say "USRP read failed: $(echo "$p" | grep -i -m1 'error\|exception')"; return 2
    fi
    return 2
}
flash_v61() {
    [ "$(md5sum < "$IMAGE" | cut -c1-32)" = "$IMAGE_MD5" ] || { say "image file md5 wrong: $IMAGE -- not flashing"; return 1; }
    say "flashing the v6.1 image (about 4 min, do not power off) ..."
    conda_rfnoc3 && uhd_image_loader --args "type=x300,addr=$ADDR" --fpga-path "$IMAGE" 2>&1 | tail -2
    say "flashed. NOW power-cycle the USRP once, wait ~30 s; if link B (192.168.30.2) stays at 1 GbE replug the SFP+ 0 module; then run: bash $HERE/df_demo.sh start"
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
    if [ $r = 1 ]; then flash_v61; exit 1; elif [ $r = 2 ]; then say "cannot check the image: fix the USRP connection first"; exit 1; fi
    say "3/5 network layout (option B)"
    if net_ok; then say "option B active (NIC queues 0-3, RPS CPUs 1-4 / 17-20)"
    else say "option B not active (after a reboot): sudo asks for your password"; sudo sh "$NETSCRIPT" || exit 1
         net_ok || { say "option B still not active"; exit 1; }; fi
    # MAIN_APP_V61 (2026-12-15): laneL_raw=1 = bypass in MON only; the host puts every lane on the channelizer for DF and back to
    # bypass at the return to MON (one restart, no host / core restart), so raw lanes are NOT changed here any more (v6: they were)
    LC="$HERE/config/lanes.conf"; raw=$(grep -E '^lane[0-3]_raw=1' "$LC" | cut -c5 | tr '\n' ' ')
    if [ -n "$raw" ]; then say "lanes.conf: lane(s) ${raw}in BYPASS while monitoring, every lane on the channelizer in DF"
    else say "lanes.conf: all 4 lanes on the channelizer (MON and DF)"; fi
    PF="$HERE/DF/config/df_priority.conf"           # the gate's "Back to MON" button switches to MANUAL and saves it: AUTO again
    if grep -q '^mode = manual' "$PF" 2>/dev/null && ! pgrep -x df_gate > /dev/null; then sed -i 's/^mode = manual$/mode = auto/' "$PF"; fi
    say "DF gate: $(grep -E '^(mode|order|looks_drone|looks_other)' "$PF" | tr '\n' ' ')"
    pgrep -x mon_scheduler > /dev/null && pgrep -x rx_channelize_v > /dev/null && say "NOTE the stack is already running: lanes.conf changes apply only after: bash $HERE/df_demo.sh stop, then start"
    say "4/5 starting the stack (drone + GNSS + IMSI DF requests, gate AUTO, AoA flowtest = UNCALIBRATED angles)"
    # DF plan 2026-12-21: terrestrial is out of DF (no TERR_DF=1 here any more; the gate refuses src 2)
    (cd "$HERE" && AOA_BRIDGE_CFG=flowtest ./run_all.sh start) || { say "run_all.sh start failed (see run_logs/)"; exit 1; }
    say "5/5 live DF proof below. Key a DMR walkie on 446.118 MHz (or a DJI drone): MODULE -> GATE -> USRP -> CORE lines appear."
    say "    Ctrl+C closes this view only; stop everything with: bash $HERE/df_demo.sh stop"
    watch ;;
stop)
    (cd "$HERE" && ./run_all.sh stop)
    for p in $(pgrep -f "tools/df_chain_watch.sh" 2>/dev/null); do [ "$p" != $$ ] && kill "$p" 2>/dev/null; done
    say "stopped (option B stays until reboot; the USRP image stays v6.1)" ;;
status)
    links_ok; host_running && say "USRP host running" || say "USRP host not running"
    net_ok && say "option B active" || say "option B NOT active (start will ask for sudo)"
    (cd "$HERE" && ./run_all.sh status) ;;
watch) watch ;;
image) image_ok; exit $? ;;                     # read-only: which channelizer image is on the USRP (0 = v6.1)
*) echo "usage: bash $0 start | stop | status | watch | image"; exit 2 ;;
esac
