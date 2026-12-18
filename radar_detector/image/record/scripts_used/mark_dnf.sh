#!/usr/bin/env bash
# v6.1 ONE-LANE copy (2026-12-18, USRP-2942: 1 DDC + 1 v6.1 lane, target X310_RFNOC_HG = SFP+0 1 GbE + SFP+1 10 GbE) of the v6.1 script
# of the same name in v6/rtl/v61/image/scripts: record / archive / final dirs of its own, the 1-lane fragment, HG, 1-lane checks.
# mark_dnf.sh <date YYYYMMDD> [archive bin list file]: rename every image file a v6 build of that date may have written
# to *.DO_NOT_FLASH (used by run_v6_build.sh on any STOP and by its watchdogs when the orchestrator dies untrapped).
D=$1; L=${2:-}
BASE=/home/avgarde-imsi-2/MyAV; X=$BASE/v6/build/fpga-uhd-3.15-v6/usrp3/top/x300; BD=$X/build-X310_RFNOC_HG
for f in $BD/x300.bin $BD/x300.bit $X/build/usrp_x310_fpga_RFNOC_HG.bin $X/build/usrp_x310_fpga_RFNOC_HG.bit \
         $X/build/usrp_x310_fpga_RFNOC_HG.lvbitx $BASE/v6/rtl/v61_1lane/image/closure_$D/out/x300.bin $BASE/v6/rtl/v61_1lane/image/closure_$D/out/x300.bit \
         $BASE/v6/rtl/v61_1lane/image/final_$D/x300.bin $BASE/v6/rtl/v61_1lane/image/final_$D/x300.bit \
         $BASE/bitstream_archive/v61_1lane_build_outputs_$D/impl/x300.bin $BASE/bitstream_archive/v61_1lane_build_outputs_$D/impl/x300.bit \
         $( [ -n "$L" ] && cat "$L" 2>/dev/null ); do
    [ -f "$f" ] && mv "$f" "$f.DO_NOT_FLASH" && echo "V6: $(date '+%F %T') renamed $f -> .DO_NOT_FLASH"
done
exit 0
