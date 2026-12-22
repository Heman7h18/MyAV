#!/usr/bin/env bash
# The whole MAIN_APP_V6 on the USRP-2945 with the v6 channelizer image: the USRP owner rx_channelize_v6 --mainapp (MyAV/v6/host),
# core (MON + DF scheduler + MON dashboard, radio = V6Radio), modules, AoA bridge, and the main UI.
#   ./run_all.sh start      start everything that is not running yet (in this order), then the main UI
#   ./run_all.sh stop       stop everything, in reverse order, with SIGINT / SIGTERM only (never SIGKILL while the radio streams)
#   ./run_all.sh status     what is running
#   ./run_all.sh restart-core   only the core, with config/lanes.conf (the Operations tab's Apply); DF calibration needed again
#   ./run_all.sh check-config   check config/lanes.conf, print the core options
#   ./run_all.sh module NAME start|stop   one module (terrestrial | air_maritime | cellular | drone | terr_df | gnss_df | imsi_df)
# Options (environment):
#   AOA_BRIDGE_CFG=flowtest   the AoA bridge with config/aoa_bridge_flowtest.cfg: UNCALIBRATED angles (flow test only);
#                             default config/aoa_bridge.cfg: no angles until a phase calibration in this session
#   TERR_DF=1                 the terrestrial module asks DF for a direction when it DECODES a radio (terr_df_request, DMR by
#                             default; TERR_DF_BANDS=dmr,nxdn,... or all). Each request pauses ALL monitoring for ~42 s (10 DF cycles x ~4.1 s, measured 2026-11-28).
#   DRONE_DF=1 (default)      the drone module asks DF for a direction for every Drones-page row heard in enough coordinated cycles in a row
#                             (Confirmed: 1, other tiers: 3; GUI -> data/drone_df_ready.jsonl -> drone_df_req: one request per drone, refreshed every
#                             120 s while ready, kept while DF has the radio, 300 s after a DF run on it; MANUAL gate: waits for your Approve).
#                             DRONE_DF=0 turns it off. (Wi-Fi devices as a trigger: drone_df_req --wifi, not used here.)
#   GNSS_DF=1 (default)       the GNSS module (gnss_desktop, u-blox) asks DF for a direction when it detects jamming / spoofing
#                             (DF/gnss_df_req: GNSS TCP 5557 -> gate as src 1; bearings back to GNSS 5559). GNSS_DF=0 turns it off.
#                             One request per crossing of the jamming level threshold (GNSS_DF_LEVEL_DB, default 40 dB) per band.
#   TERR_MODE=search (default) the terrestrial module SEARCHES: its hardware service (backend/hw/securecom_hw.py, CoreLaneDevice) sweeps
#                             6 x 50 MHz looks (136-174 + 335-527 MHz) on lane 1 at 50 MSps by moving the lane LO (holds), locks a look
#                             with radios in it and the decoder's 8 slots identify + decode them (DMR / NXDN / P25 / D-STAR / TETRA ...).
#                             Needs config/lanes.conf lane1_rate=50000000 lane1_raw=1 lane1_schedule=module. Air-maritime is NOT
#                             started (lane 1 is the search's; HemP 2026-12-15: AIS / ADS-B come back on lane 1 later).
#                             TERR_MODE=receive = the band plan receivers (ingest on the core buffer, 200 kHz per band, carrier lock).
#   AGC=1                     (2026-12-21) the RFFE AGC (AGC/build/agc_service, the AGC team's agc_core) on the core's AGC port 5806, connected
#                             like the AoA: every monitoring look and DF capture then runs at its decision (2945 gain + RFFE LNA / DCA words)
#                             instead of the plan / P1 gain. Default 0 (off): the radio has no RFFE control yet (FPGA), so on hardware only
#                             the 2945 gain would follow the AGC. The core's AGC port is open either way; control lines AGC ON / OFF / RESET.
#                             2026-12-22 (HemP: "just show what the AGC is ready to send"): AGC=1 is the DEFAULT and the core starts in
#                             AGC SHOW mode (--agc-show): every look's IQ goes to the AGC, its decision (LNA / DCA / 2945 gain packets) is
#                             calculated and shown in the look lines / MON dashboard, NOT applied (plan gains, nothing to UHD / FPGA; the
#                             AGC is told the RFFE adds 0 dB). AGC_APPLY=1 = decisions applied (as 2nd cuts). AGC=0 = no AGC process.
#                             Control lines: AGC SHOW / AGC ON (apply) / AGC OFF.
#   IMSI_DF=1 (default)       the cellular / IMSI module's alerts (exposure ratio >= its Alert threshold) ask DF for a direction
#                             (list_monitor -> scheduler_address tcp://127.0.0.1:5700 -> DF/imsi_df_req -> gate as src 7). IMSI_DF=0 = off.
# Every program runs detached from the terminal (setsid) with its log in run_logs/, so closing a terminal (or the app it runs in)
# cannot kill the core while it streams. Logs of the module launchers' own processes stay where they always were (/tmp/securecom_*).
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOGS="$HERE/run_logs"
mkdir -p "$LOGS"

# Lanes = the v6 FPGA lanes 0..3 (docs/NAMING.md; old names CH1, CH2, CH4, CH3). 2026-11-28 (user): lane 0 drone 20 MS/s (its Wi-Fi /
# BLE / DroneID decoders need it), lane 3 IMSI 1 MS/s (GSM still decodes, LTE does not; the old 1 GbE limit).
# 2026-12-07 (user): NO host DSP between the FPGA and the scheduler / modules: --v6-decim 1 (no FirDecimator in V6Radio),
# --lane1-module-rate 0 (no 200 kHz cut on lane 1), --lane3-module-rate 0 (lanes.conf), --dc-alpha 0 (no DC blocker): the IQ of
# pfbquad channel 0 (raw lane: the DDC output) reaches the modules sample for sample, at the FPGA rate.
CORE_BASE=(--v6-decim 1 --lane1-module-rate 0 --dc-alpha 0 --gain 25 --lane1-gain 10 --bands runtime/air_gain.csv --df ../DF/config/df_scheduler.cfg)
# 2026-12-01: the cellular module (LTESniffer + gr-gsm + tshark) runs in its own memory- and CPU-limited scope. At lane 3 (CH3) 20 MS/s LTESniffer's own queue grew
# 270 MB/s, to 8 GB, and the kernel's OOM killer then stalled the whole PC (the core restarted 3 times). Now a runaway is killed inside this scope only.
# CELL_MEM_MAX / CELL_CPU_QUOTA override the limits; CELL_MEM_MAX=infinity switches the guard's memory limit off.
CELL_GUARD=(systemd-run --user --scope -q -p MemoryMax="${CELL_MEM_MAX:-6G}" -p MemorySwapMax=0 -p CPUQuota="${CELL_CPU_QUOTA:-400%}" taskset -c "${CELL_CPUS:-0,5-8,16,21-24}")   # option B 2026-12-11: the module CPUs, never the host 10-15 / 26-31 (was)   # off this PC's network CPUs (NIC IRQ / RPS 0-9, 16-25): its real-time threads cannot starve the receive path
# MAIN_APP_V6 (2026-12-02): the USRP owner. Both 10 GbE links (link A enp101s0 -> 192.168.40.2, link B enp180s0 -> 192.168.30.2).
V6_HOST="${V6_HOST:-$HOME/MyAV/v61/host/rx_channelize_v6}"   # MAIN_APP_V61 (2026-12-14): the v6.1 host (reads the v6 and the v6.1 image)
V6_NICS=(enp101s0 enp180s0)
# 2026-12-15 (HemP "go with 1"): Ubuntu's AppArmor profile "tshark" refuses signals from a confined sender (e.g. a stack started from
# Claude's shell, label claude-desktop): list_monitor's stop of its GSM tshark capture was refused and it waited for it forever
# (lane 3 stuck at "STARTING", kernel: apparmor="DENIED" operation="signal" profile="tshark" comm="list_monitor"). The cellular
# module and its stop therefore always run under the plain "unconfined" label, whoever starts run_all.
TERR_MODE="${TERR_MODE:-search}"
TERR_HW_PID="$HOME/.cache/main_app_terr_hw.pid"     # the Search hardware service's supervisor (run_hw.sh)
AA_UNCONF=(); if command -v aa-exec > /dev/null && aa-exec -p unconfined -- true 2> /dev/null; then AA_UNCONF=(aa-exec -p unconfined --); fi
# Option B (HemP 2026-12-11): fixed CPU split so the modules never compete with the USRP receive path (2026-12-11 live test:
# modules on the NIC queue CPUs -> 32k NIC drops / min, lane deaths, host exit 6). Network: CPUs 1-4 / 17-20 (RSS + RPS set by
# MyAV/v6/runs/df_20261211/option_b_net.sh, sudo); host rx_channelize_v6: 10-15 / 26-31; everything else run_all.sh starts
# (core, modules, UIs; their children inherit it): 0, 5-9, 16, 21-25. V6_CPU_SPLIT=0 turns it off.
V6_HOST_CPUS="${V6_HOST_CPUS:-12-15,28-31}"   # 2026-12-17: 12-15,28-31 (was 10-15,26-31; the host used ~4.2 cores of 12)
V6_CORE_CPUS="${V6_CORE_CPUS:-9,10,11,25,26,27}"   # 2026-12-17 later: 6 (was 10,11,26,27: the core used ~3.2 of 4)   # 2026-12-17: the core on its own CPUs (it shared 0,5-9,16,21-25 with every module: lane
                                              # readers starved at load 45 -> index gaps in its entries)
V6_MOD_CPUS="${V6_MOD_CPUS:-0,5-8,16,21-24}"   # 2026-12-17: 9 / 25 went to the core
if [ "${V6_CPU_SPLIT:-1}" = 1 ]; then taskset -cp "$V6_MOD_CPUS" $$ > /dev/null || echo "[run_all] WARNING: taskset $V6_MOD_CPUS failed"; fi
LANE_CONF="${LANE_CONF:-$HERE/config/lanes.conf}"        # rates + lane on/off from the Operations tab (config/channels.conf before 2026-12-03)

say() { printf '[run_all] %s\n' "$*"; }
# MAIN_APP_V6 module runtime (2026-12-03): the libraries the modules were built against on the other PC and this PC lacks
# (runtime/env.sh, runtime/lib: GNU Radio 3.10.1 + boost 1.74 links, fmt 8, itpp 8, glfw 3, osmocore 22, gr-dsd, gr-gsm).
# Only missing libraries are in there, so the core, the Qt UIs and the AoA bridge keep this PC's own.
module_runtime() {
    [ -f "$HERE/runtime/env.sh" ] || { say "missing $HERE/runtime/env.sh: the module decoders will not start"; return 0; }
    # shellcheck disable=SC1091
    source "$HERE/runtime/env.sh"
}
running() { pgrep -x "$1" >/dev/null; }          # exact process name (15 characters at most)
bg() {                                            # bg LOG DIR CMD...   detached, own session, output to run_logs/LOG
    local log="$1" dir="$2"; shift 2
    # the whole subshell gets the log as its output (not only the program), and execs the program: no shell stays behind
    # holding the caller's terminal or pipe open
    (cd "$dir" && exec setsid nohup "$@") >"$LOGS/$log" 2>&1 < /dev/null &
    disown
}
wait_for() {                                      # wait_for SECONDS DESCRIPTION CMD...
    local t="$1" what="$2"; shift 2
    for ((i = 0; i < t * 2; i++)); do "$@" && return 0; sleep 0.5; done
    say "timeout: $what"
    return 1
}

# lane_conf_convert: an old config/channels.conf (CH1..CH4 keys) and no lanes.conf -> lanes.conf, once (ch1 -> lane0, ch2 -> lane1,
# ch3 -> lane3, ch4 -> lane2: CH3 / CH4 were crossed against the lanes). The old file is kept as channels.conf.converted.
lane_conf_convert() {
    local old="$HERE/config/channels.conf"
    [ -f "$LANE_CONF" ] || [ ! -f "$old" ] && return 0
    python3 - "$old" "$LANE_CONF" <<'PY' || { say "could not convert $old"; return 1; }
import sys
m = {"ch1": "lane0", "ch2": "lane1", "ch3": "lane3", "ch4": "lane2"}
out = ["# converted from config/channels.conf by run_all.sh (2026-12-03 lane naming, docs/NAMING.md)"]
for l in open(sys.argv[1]).read().splitlines():
    if l.strip() and not l.startswith("#") and "=" in l:
        k, v = l.split("=", 1)
        k = k.strip()
        if k[:3] in m and k[3:4] == "_": k = m[k[:3]] + k[3:]
        out.append(k + "=" + v.strip())
open(sys.argv[2], "w").write("\n".join(out) + "\n")
PY
    mv "$old" "$old.converted"
    say "converted $old -> $LANE_CONF (ch1 -> lane0, ch2 -> lane1, ch3 -> lane3, ch4 -> lane2); the old file is $old.converted"
}

# core_args: CORE_ARGS from config/lanes.conf, checked (refuses to start the core on a bad value; nothing is guessed)
core_args() {
    local -A c=()
    local k v l r en sum=0 raws=()
    lane_conf_convert || return 1
    [ -f "$LANE_CONF" ] || { say "missing $LANE_CONF"; return 1; }
    while IFS='=' read -r k v; do
        k="${k//[[:space:]]/}"; v="${v//[[:space:]]/}"
        [[ -z "$k" || "$k" == \#* ]] && continue
        [[ "$k" =~ ^ch[1-4]_ ]] && { say "lanes.conf: '$k' is an old CH key; the keys are laneL_... (lane 0..3, docs/NAMING.md)"; return 1; }
        c[$k]="$v"
    done < "$LANE_CONF"
    CORE_ARGS=("${CORE_BASE[@]}")
    [ "${AGC_APPLY:-0}" = 1 ] || CORE_ARGS+=(--agc-show)   # 2026-12-22: the AGC's decisions are calculated + shown, not applied (AGC_APPLY=1 applies)
    for l in 0 1 2 3; do
        en="${c[lane${l}_enabled]:-1}"
        r="${c[lane${l}_rate]:-}"
        [[ "$en" == 0 || "$en" == 1 ]] || { say "lanes.conf: lane${l}_enabled must be 0 or 1"; return 1; }
        local why
        local raw="${c[lane${l}_raw]:-0}"
        [[ "$raw" == 0 || "$raw" == 1 ]] || { say "lanes.conf: lane${l}_raw must be 0 or 1"; return 1; }
        why=$(python3 - "$r" "$l" "$raw" "${V61_RAW_DDC:-0}" <<'PY'
import math, sys
try:
    r = float(sys.argv[1]); lane = int(sys.argv[2]); raw = sys.argv[3] == "1"; ddc = sys.argv[4] == "1"
except ValueError:
    print("is not a number"); sys.exit()
# MAIN_APP_V61 (2026-12-15): a live MON bypass lane (v6.1) streams the lane band after the resampler: any lane BW 50 kHz .. 80 MHz
if raw and not ddc:
    if not (50e3 <= r <= 80e6): print("is not 50 kHz .. 80 MHz (MON bypass lane: rate = lane BW, the TwinRX analog band)")
    sys.exit()
# raw lane (2026-12-05): the host streams the DDC itself, rate = 100 MS/s (TwinRX radio) / whole N, delivered as is
if raw:
    n = 100e6 / r if r > 0 else 0
    if not (1 <= round(n) <= 1000) or abs(n - round(n)) > 1e-6: print("is not 100 MHz / N, N 1..1000 (raw lane: the DDC rate itself, e.g. 100000000 = N 1, 20000000 = N 5, 25000000 = N 4)")
    sys.exit()
# MAIN_APP_V6 (no host DSP, 2026-12-07): channel 0 of pfbquad goes to the modules untouched; lane BW = 2 x rate, up to the TwinRX
# analog band 80 MHz -> rate 50 kHz .. 40 MHz (lane BW 100 kS/s .. 80 MS/s). Lane 1 is no longer cut to 200 kHz.
if not (50e3 <= r <= 40e6): print("is not 50 kHz .. 40 MHz (no host DSP: lane BW = 2 x rate, 100 kS/s .. 80 MS/s)")
PY
)
        [ -z "$why" ] || { say "lanes.conf: lane${l}_rate '$r' $why"; return 1; }
        case "${c[lane${l}_schedule]:-core}" in
            core|module) ;;
            *) say "lanes.conf: lane${l}_schedule must be core or module"; return 1 ;;
        esac
        CORE_ARGS+=(--lane${l}-rate "$r")
        [ "$raw" = 1 ] && [ "$en" = 1 ] && raws+=("$l")
        if [ "$en" = 0 ]; then                                          # 2026-12-01 (user: "CH4 completely off"): no radio stream at all,
            CORE_ARGS+=(--off "$l"); continue                           # nothing on the link (DF still uses the input)
        fi
        [ "${c[lane${l}_schedule]:-core}" = module ] && CORE_ARGS+=(--module-driven "$l")   # the lane follows its module's own schedule
        [ -n "${c[lane${l}_entry_ms]:-}" ] && CORE_ARGS+=(--entry-ms "$l:${c[lane${l}_entry_ms]}")   # 2026-12-16: shorter module entries (lane 1 Search)
        sum=$(python3 -c "print(int($sum + float('$r')))")
    done
    CORE_ARGS+=(--lane3-module-rate "${c[lane3_module_rate]:-0}")
    python3 -c "import sys; sys.exit(0 if float('${c[module_idle_s]:-10}') > 0 else 1)" 2>/dev/null \
        || { say "lanes.conf: module_idle_s must be a number > 0"; return 1; }
    CORE_ARGS+=(--module-idle-s "${c[module_idle_s]:-10}")
    # MAIN_APP_V6: no 1 GbE link limit; rx_channelize_v6 checks every lane BW against its 2 x 10 GbE budget and refuses a "bw" over it
    # MAIN_APP_V61 (2026-12-15, HemP): laneL_raw=1 = the v6.1 LIVE bypass in MON (host --mon-raw-lanes: SR_MODE raw, the lane's whole
    # band at rate = lane BW) and the channelizer in DF (every lane, one shared LO; the host switches them back to raw at "mode mon"
    # in the same restart). The old DDC -> host bypass (host --raw-lanes, never in DF) is used only with V61_RAW_DDC=1.
    V6_RAW="$(IFS=,; echo "${raws[*]}")"
    if [ -n "$V6_RAW" ] && [ "${V61_RAW_DDC:-0}" = 1 ]; then CORE_ARGS+=(--v6-raw-lanes "$V6_RAW"); V6_MONRAW=""
    else V6_MONRAW="$V6_RAW"; V6_RAW=""; [ -n "$V6_MONRAW" ] && CORE_ARGS+=(--v6-mon-raw-lanes "$V6_MONRAW"); fi
    V6_THR="${c[thr_db]:-9}"
    [[ "${c[oversubscribe]:-0}" == 0 || "${c[oversubscribe]:-0}" == 1 ]] || { say "lanes.conf: oversubscribe must be 0 or 1"; return 1; }
    V6_OVERSUB="${c[oversubscribe]:-0}"                                 # 1: host --oversubscribe (link cap 100 % instead of 90 %)
    local lb=()
    for l in 0 1 2 3; do
        if [ "${c[lane${l}_enabled]:-1}" = 1 ] && [ "${c[lane${l}_raw]:-0}" = 1 ]; then lb+=("$(python3 -c "print(int(float('${c[lane${l}_rate]}')))")")
        elif [ "${c[lane${l}_enabled]:-1}" = 1 ]; then lb+=("$(python3 -c "print(int(2 * float('${c[lane${l}_rate]}')))")"); else lb+=(1000000); fi
    done
    # UHD 3.15 (x300_eth_mgr.cpp) assigns RX streamers round-robin k % 2 -> Link A (.40.2), Link B (.30.2).
    # Create streamers in order 0,2,1,3 so Link A carries lanes 0 (drone) + 1 (terrestrial/air) and Link B carries lanes 2 (radar) + 3 (cellular/IMSI).
    V6_LANES="0,2,1,3"
    V6_BW="${lb[0]},${lb[2]},${lb[1]},${lb[3]}"
    [ -n "${c[ant_mon]:-}" ] && CORE_ARGS+=(--v6-ant-mon "${c[ant_mon]}")
    [ -n "${c[ant_df]:-}" ] && CORE_ARGS+=(--v6-ant-df "${c[ant_df]}")
    say "lane settings (--v6-decim 1, no FirDecimator): ${CORE_ARGS[*]:${#CORE_BASE[@]}}  (sum of lane rates $((sum / 1000)) kS/s; lane BW = 2 x rate (raw: = rate): lanes 0..3 = ${lb[*]}; host --lanes $V6_LANES --bw $V6_BW; Link A = 0,1 / Link B = 2,3; raw lanes: MON bypass ${V6_MONRAW:-none}, DDC bypass ${V6_RAW:-none}; detector thr $V6_THR dB)"
}

links_up() {                                      # MAIN_APP_V6: both 10 GbE links to the USRP-2945
    local nic
    for nic in "${V6_NICS[@]}"; do
        if [ "$(cat /sys/class/net/$nic/carrier 2>/dev/null)" != "1" ]; then
            say "the USRP link $nic is down: switch the USRP on / check the cable first"; return 1
        fi
    done
}

# the USRP owner (MAIN_APP_V6): rx_channelize_v6 --mainapp under v6_host_loop.sh (restarted after exit 5 / 6). Found by its PID
# file, checked against /proc/<pid>/cmdline (process names do not work: the loop runs as "bash", and rx_channelize_v6 re-executes
# itself as "exe" for its NIC-queue retry)
V6_PIDFILE="$LOGS/v6_host_loop.pid"
v6_loop_pid() {
    local p
    p="$(cat "$V6_PIDFILE" 2>/dev/null)" || return 1
    [[ "$p" =~ ^[0-9]+$ ]] && tr '\0' ' ' < "/proc/$p/cmdline" 2>/dev/null | grep -q 'v6_host_loop.sh' && echo "$p"
}
start_v6_host() {
    if v6_loop_pid >/dev/null; then say "rx_channelize_v6 already running (loop pid $(v6_loop_pid))"; return 0; fi
    [ -x "$V6_HOST" ] || { say "missing $V6_HOST (build MyAV/v61/host first)"; return 1; }
    say "starting the USRP owner rx_channelize_v6 --mainapp ..."
    # lane BW = 2 x lane rate from lanes.conf (core --v6-decim 1, no FirDecimator), an off lane 1 MS/s: the host sizes its ZeroMQ messages
    # (~2 ms of samples) from the bandwidth it starts with, so start each lane at its MON bandwidth.
    # --lanes 0,2,1,3 puts lanes 0,1 (drone + terrestrial/air) on Link A (.40.2) and lanes 2,3 (radar + cellular/IMSI) on Link B (.30.2).
    : > "$LOGS/v6_host.log"                                   # this run only: the start check below counts its own proof lines
    bg v6_host.log "$HERE" taskset -c "$([ "${V6_CPU_SPLIT:-1}" = 1 ] && echo "$V6_HOST_CPUS" || echo 0-31)" env V6_PIDFILE="$V6_PIDFILE" ./v6_host_loop.sh "$V6_HOST" --mainapp --lanes "${V6_LANES:-0,2,1,3}" --mode mon --addr 192.168.40.2 --addr2 192.168.30.2 \
        --bw "$V6_BW" --thr-db "${V6_THR:-9}" --margin-ms "${V6_MARGIN_MS:-10}" ${V6_RAW:+--raw-lanes "$V6_RAW"} ${V6_MONRAW:+--mon-raw-lanes "$V6_MONRAW"} $([ "${V6_OVERSUB:-0}" = 1 ] && echo --oversubscribe) \
        --log "$LOGS/rx_channelize_v6_run.log"
    wait_for 120 "rx_channelize_v6 lanes started (see run_logs/v6_host.log)" \
        bash -c "[ \$(grep -c 'G start why=.*proof=PASS' '$LOGS/v6_host.log' 2>/dev/null) -ge 4 ]" || return 1
    say "rx_channelize_v6 up: every lane passed its start proof"
}
stop_v6_host() {
    local p
    # SIGTERM: the loop is started in the background, so it ignores SIGINT from birth (bash cannot trap a signal ignored on
    # entry); on SIGTERM it sends SIGINT to rx_channelize_v6 (whose own handler stops it cleanly with its VERDICT)
    if p="$(v6_loop_pid)"; then kill -TERM "$p"; say "rx_channelize_v6 stops (lanes halt, VERDICT in run_logs/v6_host.log) ..."
        wait_for 60 "rx_channelize_v6 exit" bash -c "[ ! -d /proc/$p ]" || return 1; fi
    return 0
}

CORE_STARTED_FRESH=0
start_core() {
    if running mon_supervisor; then say "core already running"; return 0; fi
    CORE_STARTED_FRESH=1
    links_up || return 1
    core_args || return 1
    start_v6_host || return 1
    say "starting the core (V6Radio -> rx_channelize_v6) ..."
    [ -f "$HERE/cpp/mon_scheduler.log" ] && mv -f "$HERE/cpp/mon_scheduler.log" "$HERE/cpp/mon_scheduler.prev.log"   # keep the last run's log; the wait below reads only this run's
    # QT_QPA_PLATFORM=xcb (2026-12-04): the supervisor starts the MON dashboard (Qt5); without it Qt5 opened a native Wayland window
    # on this desktop, which the main UI cannot embed (X11 only), like every other module UI here
    bg core.log "$HERE/cpp" taskset -c "$([ "${V6_CPU_SPLIT:-1}" = 1 ] && echo "$V6_CORE_CPUS" || echo 0-31)" env QT_QPA_PLATFORM=xcb build/mon_supervisor --with-dashboard -- "${CORE_ARGS[@]}"
    sleep 3
    wait_for 90 "core heartbeat (see cpp/mon_scheduler.log)" \
        bash -c "grep -q '^\[hb\]' '$HERE/cpp/mon_scheduler.log' 2>/dev/null && grep -q 'DF Freq Scheduler running' '$HERE/cpp/mon_scheduler.log'" \
        || return 1
    say "core up: $(grep '^\[hb\]' "$HERE/cpp/mon_scheduler.log" | tail -1)"
}

stop_core() {
    if running mon_supervisor; then pkill -INT -x mon_supervisor; say "core stops (radio streams end cleanly) ..."
        wait_for 60 "core exit" bash -c '! pgrep -x mon_supervisor >/dev/null && ! pgrep -x mon_scheduler >/dev/null' || return 1; fi
    stop_v6_host
}

# restart-core: only the core (new lane settings). The modules stay and reconnect to the buffers by themselves.
# A core restart re-opens the X310: the TwinRX phases are new, so the DF phase calibration must be done again.
restart_core() {
    core_args || return 1                     # check the new settings BEFORE stopping a working core
    stop_core || return 1
    start_core
}

# 2026-12-16 live: a full sweep takes ~3 s on lane 1 (B210 ~0.2 s) and the first in-lock look result ~1 s, so the walkie was dropped
# after ~1 s as 'absent' / 'stopped' (4 locks while keyed 40 s): confirm 3 s, hang 6 s (TERR_WIDE_CONFIRM_S / TERR_LOCK_HANG_S).
# TERR_MODE=search (2026-12-15): hardware service on lane 1 (50 MSps, CoreLaneDevice) + the terrestrial module with its Receive-mode
# ingest parked on a port nobody serves (it would otherwise pull the whole 50 MSps stream) + scan_start through the bridge
start_terr_search() {
    mkdir -p "$(dirname "$TERR_HW_PID")"
    local lc="$HERE/config/lanes.conf"
    if ! grep -q '^lane1_rate=50000000$' "$lc" || ! grep -q '^lane1_raw=1$' "$lc" || ! grep -q '^lane1_schedule=module$' "$lc"; then
        say "WARNING terrestrial Search needs lane1_rate=50000000, lane1_raw=1, lane1_schedule=module in $lc (the core restart applies it)"
    fi
    if [ -f "$TERR_HW_PID" ] && kill -0 "$(cat "$TERR_HW_PID")" 2>/dev/null; then say "terrestrial Search hardware service already running"
    else
        bg terr_hw.log "$HERE/modules/terrestrial/backend/hw" env SECURECOM_HW_DEVICE=core SECURECOM_CORE_BUFFER_ADDR=127.0.0.1:5302 \
            SECURECOM_HW_CMD_ADDR=tcp://127.0.0.1:5594 SECURECOM_RTOS_ADDR=tcp://127.0.0.1:5595 \
            SECURECOM_HW_WIDE_CONFIRM_S="${TERR_WIDE_CONFIRM_S:-3}" SECURECOM_HW_LOCK_HANG_S="${TERR_LOCK_HANG_S:-6}" \
            SECURECOM_HW_AIR_EVERY_PASSES="${TERR_AIR_EVERY_PASSES:-10}" bash ./run_hw.sh
        echo $! > "$TERR_HW_PID"
        wait_for 20 "terrestrial Search hardware service (port 5594)" bash -c "ss -ltn | grep -q ':5594 '" || return 1
    fi
    # 2026-12-16: the Ingest reads the hardware service's PUB (Receive mode streams there, as in the module's own design)
    say "terrestrial: $(SECURECOM_INPUT=zmq SECURECOM_RTOS_ADDR=tcp://127.0.0.1:5595 SECURECOM_MODULE_DIR="$HERE/modules/terrestrial" "$HERE/modules/terrestrial/tools/build/terrestrial_ctl" start 2>&1 | tail -1)"
    say "terrestrial Search: $(python3 - <<'PY'
import json, zmq
s = zmq.Context().socket(zmq.REQ); s.setsockopt(zmq.RCVTIMEO, 120000); s.setsockopt(zmq.LINGER, 0); s.connect("tcp://127.0.0.1:5561")
s.send_string(json.dumps({"cmd": "scan_stop"})); s.recv_multipart()    # the bridge answers "already scanning" without asking a restarted service
s.send_string(json.dumps({"cmd": "scan_start", "gain_db": 50}))           # (its replies can be multi-frame: read them whole)
try: r = json.loads(s.recv_multipart()[0]); print("scanning" if r.get("scanning") else "NOT scanning: " + json.dumps(r)[:200])
except Exception as e: print("no answer from the bridge to scan_start (%s)" % e)
PY
)"
}
stop_terr_search() {
    if [ -f "$TERR_HW_PID" ]; then kill "$(cat "$TERR_HW_PID")" 2>/dev/null; rm -f "$TERR_HW_PID"; fi   # run_hw.sh stops its service on TERM
}

stop_cellular() {
    local wait_s="${1:-20}"
    if running list_monitor; then
        "${AA_UNCONF[@]}" pkill -INT -x list_monitor
        say "cellular finishes its current channel (up to ${wait_s}s) ..."
        wait_for "$wait_s" "list_monitor exit" bash -c '! pgrep -x list_monitor >/dev/null' || true
    fi
    if running list_monitor; then
        say "list_monitor still running; escalating SIGTERM/SIGKILL to cellular helpers ..."
        local p
        for p in $(pgrep -x list_monitor); do "${AA_UNCONF[@]}" pkill -TERM -P "$p" 2>/dev/null || true; done
        "${AA_UNCONF[@]}" pkill -TERM -x list_monitor 2>/dev/null || true
        sleep 2
        for p in $(pgrep -x list_monitor); do "${AA_UNCONF[@]}" pkill -KILL -P "$p" 2>/dev/null || true; done
        "${AA_UNCONF[@]}" pkill -KILL -x list_monitor 2>/dev/null || true
    fi
    "${AA_UNCONF[@]}" pkill -TERM -f 'tshark.*gsmtap_arfcn_' 2>/dev/null || true
    pkill -TERM -x imsi_dashboard_ 2>/dev/null || true
}

# module NAME start|stop: one module (the Operations tab's module switches)
module() {
    local name="${1:-}" act="${2:-}"
    module_runtime
    case "$name/$act" in
        terrestrial/start) if [ "$TERR_MODE" = search ]; then start_terr_search
                           else SECURECOM_MODULE_DIR="$HERE/modules/terrestrial" "$HERE/modules/terrestrial/tools/build/terrestrial_ctl" start 2>&1 | tail -1; fi ;;
        terrestrial/stop) SECURECOM_MODULE_DIR="$HERE/modules/terrestrial" "$HERE/modules/terrestrial/tools/build/terrestrial_ctl" stop 2>&1 | tail -1; stop_terr_search; pkill -TERM -x terr_ui; pkill -TERM -x simple_terrestr ;;
        air_maritime/start) SECURECOM_MODULE_DIR="$HERE/modules/air_maritime" "$HERE/modules/air_maritime/tools/build/air_maritime_ctl" start 2>&1 | tail -1 ;;
        air_maritime/stop) SECURECOM_MODULE_DIR="$HERE/modules/air_maritime" "$HERE/modules/air_maritime/tools/build/air_maritime_ctl" stop 2>&1 | tail -1; pkill -TERM -x air_ui ;;
        cellular/start) if running list_monitor; then say "cellular already running"
                        else bg cellular.log "$HERE/modules/cellular/build" "${CELL_GUARD[@]}" "${AA_UNCONF[@]}" env QT_QPA_PLATFORM=xcb QT_PLUGIN_PATH="$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins" ./list_monitor --config ../config/app_config.json; say "cellular started"; fi ;;
        cellular/stop) stop_cellular 60; say "cellular stopped" ;;
        drone/start) if running rf_monitor_gui; then say "drone already running"; else bg drone.log "$HERE/modules/drone" ./run_drone.sh; say "drone started"; fi ;;
        drone/stop) pkill -TERM -x rf_monitor_gui; say "drone stopped" ;;
        terr_df/start) if running terr_df_request; then say "terrestrial DF requests already running"
                       else bg terr_df_request.log "$HERE/modules/terrestrial" backend/build/terr_df_request/terr_df_request --bands "${TERR_DF_BANDS:-dmr}" --df 127.0.0.1:5811; say "terrestrial DF requests started"; fi ;;
        terr_df/stop) pkill -TERM -x terr_df_request; say "terrestrial DF requests stopped" ;;
        gnss_df/start) if running gnss_df_req; then say "GNSS DF requests already running"
                       else bg gnss_df_req.log "$HERE/DF" ./build/gnss_df_req --gnss 127.0.0.1:5557 --angles 127.0.0.1:5559 --df 127.0.0.1:5811; say "GNSS DF requests started"; fi ;;
        gnss_df/stop) pkill -TERM -x gnss_df_req; say "GNSS DF requests stopped" ;;
        imsi_df/start) if running imsi_df_req; then say "IMSI DF requests already running"
                       else bg imsi_df_req.log "$HERE/DF" ./build/imsi_df_req --listen 127.0.0.1:5700 --df 127.0.0.1:5811; say "IMSI DF requests started"; fi ;;
        imsi_df/stop) pkill -TERM -x imsi_df_req; say "IMSI DF requests stopped" ;;
        *) say "module: terrestrial | air_maritime | cellular | drone | terr_df | gnss_df | imsi_df  start|stop"; return 2 ;;
    esac
}

start() {
    if ! links_up; then
        return 1
    fi
    start_core || return 1
    module_runtime
    # 2. modules on the core's buffers
    if [ "$TERR_MODE" = search ]; then
        start_terr_search
        # 2026-12-16 (HemP): lane 1 cycle = 10 Search passes, then an air-maritime visit (AIS 1 s at 200 kHz, ADS-B 1 s at 2 MHz) run by
        # the terrestrial hardware service; the air-maritime module receives those entries from the core like any lane 1 module
        say "air-maritime: $(SECURECOM_MODULE_DIR="$HERE/modules/air_maritime" "$HERE/modules/air_maritime/tools/build/air_maritime_ctl" start 2>&1 | tail -1)"
    else
        say "terrestrial: $(SECURECOM_MODULE_DIR="$HERE/modules/terrestrial" "$HERE/modules/terrestrial/tools/build/terrestrial_ctl" start 2>&1 | tail -1)"      # says so if already running
        say "air-maritime: $(SECURECOM_MODULE_DIR="$HERE/modules/air_maritime" "$HERE/modules/air_maritime/tools/build/air_maritime_ctl" start 2>&1 | tail -1)"
    fi
    if [ "$CORE_STARTED_FRESH" = 1 ] && { running list_monitor || running imsi_dashboard_; }; then
        say "clearing orphaned cellular / IMSI processes from an earlier run ..."
        stop_cellular 5
    fi
    if running list_monitor; then say "cellular / IMSI already running"
    else say "starting cellular / IMSI (list_monitor, opens its dashboard)"; bg cellular.log "$HERE/modules/cellular/build" "${CELL_GUARD[@]}" "${AA_UNCONF[@]}" env QT_QPA_PLATFORM=xcb QT_PLUGIN_PATH="$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins" ./list_monitor --config ../config/app_config.json; fi
    # QT_PLUGIN_PATH: list_monitor opens imsi_dashboard_qt (private Qt6), which aborts at start without it ("Could not find the Qt
    # platform plugin xcb", 2026-11-30: the dashboard that "exited silently" before)   # xcb: its dashboard must be an X11 window to be embedded
    if running rf_monitor_gui; then say "drone already running"
    else say "starting drone (rf_monitor_gui on lane 0)"; bg drone.log "$HERE/modules/drone" ./run_drone.sh; fi
    # 3. AoA bridge (DF angles; no angles until a phase calibration in this session)
    if running aoa_bridge; then say "AoA bridge already running"
    else
        local cfg=config/aoa_bridge.cfg
        [ "${AOA_BRIDGE_CFG:-}" = flowtest ] && cfg=config/aoa_bridge_flowtest.cfg
        say "starting the AoA bridge ($cfg)"; bg aoa_bridge.log "$HERE/AOA/aoa_bridge" ./build/aoa_bridge --config "$cfg"
    fi
    # 3b. AGC (2026-12-21): connects to the core's AGC port (5806) like the AoA to its port; opt-in, AGC=1 (see the header)
    if [ "${AGC:-1}" = 1 ]; then                            # 2026-12-22: on by default (the core runs it in SHOW mode unless AGC_APPLY=1)
        if running agc_service; then say "AGC already running"
        elif [ -x "$HERE/AGC/build/agc_service" ]; then say "starting the AGC (agc_service -> core AGC port 5806)"
            bg agc_service.log "$HERE/AGC" ./build/agc_service --core 127.0.0.1:5806 --comp-is-lane 2   # measured table (RF1 RX1) = lane 2 (host lane map)
        else say "AGC=1 but AGC/build/agc_service is not built (cmake -S AGC -B AGC/build && cmake --build AGC/build)"; fi
    fi
    # DF request gate (2026-11-30, user): every module request waits in its window for the user's Approve; only the terrestrial
    # module may ask (user: "not for AIRMARIN, only for Terrestrial"); 2026-12-01 user: the DRONE too (its decoded DroneID) -> --allow 2,4; DF plan 2026-12-21: drone + GNSS + IMSI -> --allow 1,4,7. The module requesters below send to it (5811), never straight to the DF scheduler (5801).
    if running df_gate; then say "DF request gate already running"
    else say "starting the DF request gate (approve before DF)"
        bg df_gate.log "$HERE/DF/df_gate" env QT_QPA_PLATFORM=xcb QT_PLUGIN_PATH="$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins" ./build/df_gate --allow 1,4,7; fi   # DF plan 2026-12-21: only the two groups, drone (4) and other = GNSS (1) + IMSI (7); terrestrial (2) and radar (6) are refused. Mode, priority, 5-cycle switch, order, looks: DF/config/df_priority.conf; order + looks go to the core's DF scheduler status port 5804 (--df-status)
    # DF console (DF plan 2026-12-21): the operator's one DF window (switch mode, priority, queue, current run, STOP). It only talks to the
    # gate (5812), the DF scheduler's status (5804) and the core feed (5310); the main UI embeds it (entry "DF console").
    if [ -x "$HERE/DF/df_console/build/df_console" ]; then
        if running df_console; then say "DF console already running"
        else say "starting the DF console"
            bg df_console.log "$HERE/DF/df_console" env QT_QPA_PLATFORM=xcb QT_PLUGIN_PATH="$HOME/Downloads/tutorials/cpp_ui_devroot6/prefix/usr/lib/x86_64-linux-gnu/qt6/plugins" ./build/df_console; fi
    fi
    if [ "${TERR_DF:-0}" = 1 ]; then                                       # DF plan 2026-12-21: terrestrial is out of DF; the gate refuses src 2 anyway
        if running terr_df_request; then say "terrestrial DF requests already running"
        else say "starting terrestrial DF requests (decoded ${TERR_DF_BANDS:-dmr} -> DF)"
            bg terr_df_request.log "$HERE/modules/terrestrial" backend/build/terr_df_request/terr_df_request --bands "${TERR_DF_BANDS:-dmr}" --df 127.0.0.1:5811; fi
    fi
    if [ "${DRONE_DF:-1}" = 1 ]; then                                      # 2026-12-01: on by default (the user approves each request in the gate)
        if running drone_df_req; then say "drone DF requests already running"
        else say "starting drone DF requests (drones heard 1 cycle (Confirmed) / 3 cycles (other tiers) -> gate -> DF)"
            bg drone_df_req.log "$HERE/modules/drone/df_request" ./build/drone_df_req --data "$HERE/modules/drone/data" --df 127.0.0.1:5811; fi   # the gate allows drone + GNSS + IMSI (--allow 1,4,7)
    fi
    if [ "${GNSS_DF:-1}" = 1 ]; then                                       # 2026-12-15 (HemP): GNSS jamming / spoofing -> gate (src 1) -> DF; bearings back to GNSS :5559
        if running gnss_df_req; then say "GNSS DF requests already running"
        else say "starting GNSS DF requests (GNSS :5557 jamming / spoofing -> gate; bearings -> GNSS :5559)"
            bg gnss_df_req.log "$HERE/DF" ./build/gnss_df_req --gnss 127.0.0.1:5557 --angles 127.0.0.1:5559 --df 127.0.0.1:5811 --level-db "${GNSS_DF_LEVEL_DB:-40}"; fi
    fi
    if [ "${IMSI_DF:-1}" = 1 ]; then                                       # 2026-12-15 (HemP): IMSI alerts (list_monitor JSON :5700) -> gate (src 7) -> DF
        if running imsi_df_req; then say "IMSI DF requests already running"
        else say "starting IMSI DF requests (list_monitor alerts :5700 -> gate)"
            bg imsi_df_req.log "$HERE/DF" ./build/imsi_df_req --listen 127.0.0.1:5700 --df 127.0.0.1:5811; fi
    fi
    # 4. the main UI (embeds the MON dashboard, drone, IMSI; opens the terrestrial and air-maritime consoles itself)
    if running main_ui; then say "main UI already running"
    else say "starting the main UI"; bg main_ui.log "$HERE/main_ui" ./run.sh; fi
    sleep 2
    status
}

stop() {
    say "stopping (SIGINT / SIGTERM only) ..."
    pkill -TERM -x main_ui; sleep 1                                     # hands the embedded UIs back first
    pkill -TERM -x rf_monitor_gui
    pkill -TERM -x df_desktop                                          # the AoA team UI (opened by the main UI)
    pkill -TERM -x df_desktop_live                                     # the AoA team view on live data
    stop_cellular 60
    pkill -TERM -x terr_df_request                                     # terrestrial DF requests (terr_df_request)
    pkill -TERM -x drone_df_req                                        # drone DF requests (drone_df_req)
    pkill -TERM -x gnss_df_req                                         # GNSS DF requests (gnss_df_req)
    pkill -TERM -x imsi_df_req                                         # IMSI DF requests (imsi_df_req)
    pkill -TERM -x df_console                                          # the DF console (DF plan 2026-12-21)
    pkill -TERM -x df_gate                                             # the DF request gate (its window)
    pkill -INT -x aoa_bridge
    pkill -TERM -x agc_service                                         # the AGC (2026-12-21); the core keeps its last decisions until it stops
    SECURECOM_MODULE_DIR="$HERE/modules/air_maritime" "$HERE/modules/air_maritime/tools/build/air_maritime_ctl" stop >/dev/null 2>&1
    SECURECOM_MODULE_DIR="$HERE/modules/terrestrial" "$HERE/modules/terrestrial/tools/build/terrestrial_ctl" stop >/dev/null 2>&1
    stop_terr_search
    pkill -TERM -x terr_ui; pkill -TERM -x simple_terrestr; pkill -TERM -x air_ui
    stop_core
    status
}

status() {
    local p
    for p in mon_supervisor mon_scheduler mon_dashboard securecom_inges securecom_terr_ securecom_air_b securecom_air_d list_monitor \
             imsi_dashboard_ rf_monitor_gui aoa_bridge agc_service terr_df_request drone_df_req gnss_df_req imsi_df_req df_gate df_console main_ui terr_ui simple_terrestr air_ui df_desktop df_desktop_live; do
        printf '  %-16s %s\n' "$p" "$(running "$p" && echo "running ($(pgrep -x "$p" | tr '\n' ' '))" || echo -)"
    done
    grep '^\[hb\]' "$HERE/cpp/mon_scheduler.log" 2>/dev/null | tail -1 | sed 's/^/  core: /'
}

case "${1:-}" in
    start) start ;;
    stop) stop ;;
    status) status ;;
    restart-core) restart_core ;;
    check-config) core_args ;;
    module) shift; module "$@" ;;
    *) echo "usage: $0 start | stop | status"; exit 2 ;;
esac
