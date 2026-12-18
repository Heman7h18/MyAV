#!/usr/bin/env bash
# v6.1 ONE-LANE copy (2026-12-18, USRP-2942: 1 DDC + 1 v6.1 lane, target X310_RFNOC_HG = SFP+0 1 GbE + SFP+1 10 GbE) of the v6.1 script
# of the same name in v6/rtl/v61/image/scripts: record / archive / final dirs of its own, the 1-lane fragment, HG, 1-lane checks.
# post_build_v6.sh -- after the v6 implementation (Ettus flow, closure only if needed): verify, archive. NEVER flashes.
# usage: post_build_v6.sh <final out dir> <archive dir> <date> <impl exit code> <scripts dir (the copies run_v6_build made)> [closure log]
#  0 every earlier result file of the record folder is removed first (a stale PASS can never be reused)
#  1 sources unchanged since S0 (SOURCES_MD5.txt); checkers unchanged since launch; implementation exit 0 + x300.bin
#  2 reports_v6.tcl on the routed checkpoint (Vivado exit 0, result names the checkpoint path): route status, v6
#    instances by name AND module (ORIG_REF_NAME), per-clock slack
#  3 verify_image_v6.py: size/header/IDCODE/.bin == .bit payload/new image (vs every archived .bin)/timing met
#    (bus_clk, ce_clk, radio_clk)/check_timing no worse than v5/no XDC critical warning beyond v5's/fully routed/
#    0 DRC errors/reports fresh/v6 content incl. minimum DSP + BRAM per lane
#  4 routed-netlist fp_uart pin check (fp_uart/build/check_netlist.tcl, CONSTRAINTS E8), Vivado exit 0
#  5 archive: bitstream_archive/v61_build_outputs_<date>/impl (+ MD5.txt) -- only this run's files; if 1-4 pass:
#    bitstream_archive/usrp_x310_4x4_v61_xg_<date>.bin (+ .md5, never overwritten); else *.DO_NOT_FLASH
set -u
O=$1; A=$2; D=$3; IRC=$4; H=$5; CL=${6:-}
BASE=/home/avgarde-imsi-2/MyAV; R=$BASE/v6/rtl/v61_1lane/image/record
P=$R/POST_BUILD.txt; bad=0
VIV="source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null 2>&1"
rm -f $P $R/reports_v6.txt $R/reports_v6_vivado.log $R/netlist_check.txt $R/netlist_check_vivado.log $R/verify_image_result.txt
say() { echo "$*" | tee -a $P; }
ok()  { if [ "$2" = 0 ]; then say "  PASS  $1"; else say "  FAIL  $1"; bad=1; fi; }
say "post-build v6 $(date '+%F %T')  (final out $O, scripts $H)"
( cd $BASE && md5sum -c --quiet $R/SOURCES_MD5.txt ) > /dev/null 2>&1; ok "image sources unchanged since S0 (SOURCES_MD5.txt)" $?
( cd $H && md5sum -c --quiet $R/inputs_md5.txt ) > /dev/null 2>&1; ok "scripts / checkers unchanged since launch (inputs_md5.txt)" $?
md5sum -c --quiet $R/GENERATED_MD5.txt > /dev/null 2>&1; ok "generated top-level files of the copy unchanged since the build (GENERATED_MD5.txt)" $?
[ "$IRC" = 0 ] && [ -f $O/x300.bin ] && [ -f $O/x300.bit ]; ok "implementation exit 0 and x300.bin / x300.bit written (exit $IRC)" $?
DCPMD5=none
if [ -f $O/post_route.dcp ]; then
    DCPMD5=$(md5sum < $O/post_route.dcp | cut -c1-32)
    ( cd $R && eval $VIV && timeout -k 60 3600 vivado -mode batch -nojournal -nolog -source $H/reports_v6.tcl \
        -tclargs $O/post_route.dcp $O $R/reports_v6.txt > $R/reports_v6_vivado.log 2>&1 ); rv=$?
    sed 's/^/      /' $R/reports_v6.txt 2>/dev/null | cut -c1-300 | tee -a $P
    [ $rv = 0 ] && grep -q "^CHECKPOINT $O/post_route.dcp$" $R/reports_v6.txt 2>/dev/null && grep -q "^END" $R/reports_v6.txt
    ok "reports_v6.tcl ran on this routed checkpoint (Vivado exit $rv, md5 $DCPMD5)" $?
    ( cd $R && eval $VIV && timeout -k 60 3600 vivado -mode batch -nojournal -nolog -source $H/check_netlist.tcl \
        -tclargs $O/post_route.dcp $R/netlist_check.txt > $R/netlist_check_vivado.log 2>&1 ); nv=$?
    sed 's/^/      /' $R/netlist_check.txt 2>/dev/null | tee -a $P
    [ $nv = 0 ] && [ "$(tail -1 $R/netlist_check.txt 2>/dev/null)" = "NETLIST PASS" ]; ok "routed-netlist wiring check (DB-15 pin 3 = UART, E8; Vivado exit $nv)" $?
    grep -E '^\|\s+(Slice LUTs|Slice Registers|Block RAM Tile|DSPs)\s' $O/post_route_util.rpt 2>/dev/null | sed 's/^/      /' | tee -a $P
else
    ok "post_route.dcp exists" 1
fi
if [ -f $O/x300.bin ] && [ -s $R/reports_v6.txt ]; then
    python3 $H/verify_image_v6.py $O $R/reports_v6.txt $BASE/v6/build/fpga-uhd-3.15-v6/usrp3/top/x300/build-X310_RFNOC_HG/build.log $CL \
        > $R/verify_image_result.txt 2>&1; v=$?
    sed 's/^/      /' $R/verify_image_result.txt | tee -a $P
    ok "verify_image_v6.py (all checks)" $v
else
    ok "verify_image_v6.py (no x300.bin or no reports)" 1
fi
[ -e $A/impl ] && ok "$A/impl does not exist yet (fresh archive)" 1
mkdir -p $A/impl
cp -p $O/* $A/impl/ 2>/dev/null
for f in POST_BUILD.txt reports_v6.txt reports_v6_vivado.log netlist_check.txt netlist_check_vivado.log verify_image_result.txt \
         SOURCES_MD5.txt inputs_md5.txt env.txt copy_diff.txt builder_console.log mem_temp.log; do
    [ -f $R/$f ] && cp -p $R/$f $A/impl/
done
F=$BASE/bitstream_archive/usrp_x310_1x4_v61_hg_$D.bin; IMG=""
if [ $bad -eq 0 ]; then
    if [ -e $F ]; then ok "$F does not exist yet (never overwrite an archive)" 1
    else
        echo "$F $F.partial" > $R/ARCHIVED.txt
        cp -p $O/x300.bin $F.partial && cmp -s $O/x300.bin $F.partial && mv -n $F.partial $F
        if cmp -s $O/x300.bin $F; then
            ( cd $(dirname $F) && md5sum $(basename $F) > $(basename $F).md5 )
            IMG="$F md5 $(cut -c1-32 $F.md5)"; ok "archived $IMG" 0
        else rm -f $F.partial; ok "archive copy of x300.bin" 1; fi
    fi
fi
if [ $bad -ne 0 ]; then
    for f in $A/impl/x300.bin $A/impl/x300.bit $O/x300.bin $O/x300.bit; do [ -f "$f" ] && mv "$f" "$f.DO_NOT_FLASH"; done
    say "  NOT archived as flashable: a check failed"
fi
cp -p $P $A/impl/POST_BUILD.txt
( cd $A/impl && md5sum $(ls | grep -v '^MD5.txt$') > MD5.txt )
RES="$([ $bad -eq 0 ] && echo "IMAGE VERIFIED -- NOT FLASHED (HemP decides): $IMG" || echo "FAILED -- do not flash: $(grep '  FAIL  ' $P | head -3 | tr -s ' ' | tr '\n' ';')")"
say "== RESULT: $RES"
echo "$(date '+%F %T') $RES" > $R/RESULT.txt
exit $bad
