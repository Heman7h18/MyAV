#!/usr/bin/env bash
# Check the USRP-2945 (X310) FPGA image before launching ~/MyAV/v6/runs/live_test/start_live_test.sh.
# - If the v6 image (FPGA 36.0 + 4x DDC + 4x pfbquad, XG dual-10GbE) is already loaded, starts the live test directly.
# - If a wrong image is detected, verifies the v6 .bin MD5, flashes it ONCE via rfnoc3 uhd_image_loader,
#   waits for a power cycle, re-probes to confirm FPGA 36.0 + DDC_0..3 + pfbquad_0..3, then starts the live test.
#
# Usage:
#   bash ~/MyAV/v6/runs/live_test/start_live_test_checked.sh
set -uo pipefail

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    echo "Usage: bash ~/MyAV/v6/runs/live_test/start_live_test_checked.sh [start_live_test args]"
    echo "Checks v6 FPGA image (36.0 + DDC_0..3 + pfbquad_0..3); flashes $HOME/MyAV/bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin and waits for power cycle if wrong, re-verifies, then starts start_live_test.sh."
    exit 0
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
LIVE_TEST_SH="${LIVE_TEST_SH:-$HERE/start_live_test.sh}"
RFNOC3_BIN="${RFNOC3_BIN:-$HOME/miniforge3/envs/rfnoc3/bin}"
UHD_PROBE="${UHD_PROBE:-$RFNOC3_BIN/uhd_usrp_probe}"
UHD_LOADER="${UHD_LOADER:-$RFNOC3_BIN/uhd_image_loader}"
V6_BIN="${V6_BIN:-$HOME/MyAV/bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin}"
V6_MD5="${V6_MD5:-b3fc398a16e04da3120d443b3b2e8ca0}"
ADDR_A="${ADDR_A:-192.168.40.2}"
ADDR_B="${ADDR_B:-192.168.30.2}"
NIC_A="${NIC_A:-enp101s0}"
NIC_B="${NIC_B:-enp180s0}"
SYS_NET="${SYS_NET:-/sys/class/net}"

say() { printf '[live_check] %s\n' "$*"; }
die() { printf '[live_check] ERROR: %s\n' "$*" >&2; exit 1; }

nic_up() {
    [ "$(cat "$SYS_NET/$1/carrier" 2>/dev/null || echo 0)" = "1" ]
}

host_up() {
    ping -c1 -W1 "$1" >/dev/null 2>&1
}

check_device_free() {
    local busy exact
    exact="$(pgrep -a -x 'uhd_image_loader|rx_channelize_v6|mon_supervisor|mon_scheduler' || true)"
    busy="$(pgrep -af 'usrp_2945_.*uhd315_bridge\.py' | grep -v -E 'pgrep|tail ' || true)"
    [ -z "$exact$busy" ] || die "USRP is currently in use by running processes; stop them first:
$exact
$busy"
}

find_reachable_addr() {
    if host_up "$ADDR_A"; then
        echo "$ADDR_A"
        return 0
    fi
    if host_up "$ADDR_B"; then
        echo "$ADDR_B"
        return 0
    fi
    return 1
}

probe_has_v6() {
    local out="$1"
    grep -q 'FPGA Version: 36\.0' <<<"$out" || return 1
    grep -q '0x56364348414E3434' <<<"$out" || return 1
    for i in 0 1 2 3; do
        grep -q "0/DDC_${i}" <<<"$out" || return 1
        grep -q "0/pfbquad_${i}" <<<"$out" || return 1
    done
    return 0
}

run_probe() {
    local addr="$1"
    local out rc=0
    out="$("$UHD_PROBE" --args="type=x300,addr=${addr}" 2>&1)" || rc=$?
    PROBE_OUT="$out"
    PROBE_RC="$rc"
    [ "$rc" -eq 0 ] && probe_has_v6 "$out"
}

flash_and_wait_power_cycle() {
    local flash_addr="$1"
    local flash_log="/tmp/v6_fpga_flash_$(date +%Y%m%d_%H%M%S).log"

    [ -x "$UHD_LOADER" ] || die "missing $UHD_LOADER"
    [ -f "$V6_BIN" ] || die "missing v6 FPGA image $V6_BIN"

    local got_md5
    got_md5="$(md5sum "$V6_BIN" | awk '{print $1}')"
    [ "$got_md5" = "$V6_MD5" ] || die "MD5 mismatch on $V6_BIN: got $got_md5, expected $V6_MD5"

    say "Flashing correct v6 FPGA image ($V6_BIN, md5 $got_md5) to $flash_addr ..."
    say "Log: $flash_log (ONE flash only — do not interrupt)"
    check_device_free
    if ! "$UHD_LOADER" --args="type=x300,addr=${flash_addr}" --fpga-path="$V6_BIN" 2>&1 | tee "$flash_log"; then
        die "uhd_image_loader failed on $flash_addr (see $flash_log). Do NOT blindly re-flash; inspect the log."
    fi

    echo
    say "================================================================="
    say "Flash succeeded. PLEASE POWER-CYCLE THE USRP-2945 NOW"
    say "(Switch OFF, wait ~3 seconds, then switch ON)."
    say "Waiting for link drop and reboot recovery..."
    say "================================================================="

    # Wait for USRP to go down (or Enter in interactive shell if already cycled)
    local off_deadline=$((SECONDS + 180)) saw_down=0
    while [ "$SECONDS" -lt "$off_deadline" ]; do
        if (! nic_up "$NIC_A" && ! nic_up "$NIC_B") || (! host_up "$ADDR_A" && ! host_up "$ADDR_B"); then
            saw_down=1
            break
        fi
        if [ -t 0 ] && read -r -t 0.3 _; then
            saw_down=1
            break
        fi
        [ -t 0 ] || sleep 0.3
    done
    [ "$saw_down" -eq 1 ] || die "Timed out waiting for USRP power-off."

    say "Power-off observed. Waiting for USRP links ($NIC_A/$ADDR_A and $NIC_B/$ADDR_B) to come back up..."
    local up_deadline=$((SECONDS + 180)) up_ok=0
    while [ "$SECONDS" -lt "$up_deadline" ]; do
        if nic_up "$NIC_A" && nic_up "$NIC_B" && host_up "$ADDR_A" && host_up "$ADDR_B"; then
            up_ok=1
            break
        fi
        sleep 0.5
    done
    [ "$up_ok" -eq 1 ] || die "Timed out waiting for both USRP links ($NIC_A/$ADDR_A, $NIC_B/$ADDR_B) to come back after power cycle."

    sleep "${POST_CYCLE_SETTLE_S:-3}"
    say "USRP network links are back up; re-probing FPGA image..."
}

[ -x "$UHD_PROBE" ] || die "missing $UHD_PROBE"
[ -f "$LIVE_TEST_SH" ] || die "missing $LIVE_TEST_SH"
check_device_free

PROBE_ADDR=""
if ! PROBE_ADDR="$(find_reachable_addr)"; then
    die "USRP does not answer on $ADDR_A or $ADDR_B (switch USRP on / check 10 GbE cables first)."
fi

say "Checking FPGA image via $UHD_PROBE on $PROBE_ADDR ..."
PROBE_OUT=""
PROBE_RC=0
if run_probe "$PROBE_ADDR" && nic_up "$NIC_A" && nic_up "$NIC_B" && host_up "$ADDR_A" && host_up "$ADDR_B"; then
    say "OK: correct v6 image confirmed (FPGA 36.0 + DDC_0..3 + pfbquad_0..3 on dual 10GbE)."
else
    say "Wrong/incompatible FPGA state on $PROBE_ADDR (rc=$PROBE_RC, nicA=$(nic_up "$NIC_A" && echo up || echo down), nicB=$(nic_up "$NIC_B" && echo up || echo down))."
    echo "$PROBE_OUT" | grep -E 'FPGA Version|Expected FPGA|0/DDC_|0/pfbquad_|0/DUC_|Error' | head -15 || true
    flash_and_wait_power_cycle "$PROBE_ADDR"

    if ! run_probe "$ADDR_A"; then
        echo "$PROBE_OUT" | tail -25 >&2
        die "Post-flash probe on $ADDR_A failed to confirm FPGA 36.0 + DDC_0..3 + pfbquad_0..3."
    fi
    if ! run_probe "$ADDR_B"; then
        echo "$PROBE_OUT" | tail -25 >&2
        die "Post-flash probe on $ADDR_B failed to confirm FPGA 36.0 + DDC_0..3 + pfbquad_0..3."
    fi
    say "Verified after power cycle: FPGA 36.0 + DDC_0..3 + pfbquad_0..3 confirmed on both $ADDR_A and $ADDR_B."
fi

say "Starting live test ($LIVE_TEST_SH) ..."
exec bash "$LIVE_TEST_SH" "$@"
