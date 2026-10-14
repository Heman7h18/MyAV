#!/usr/bin/env bash
# post_build_v5.sh -- after impl_incr_v5.tcl: verify, archive, restore. NEVER flashes.
# usage: post_build_v5.sh <impl out dir> <archive dir> <date YYYYMMDD> <implementation exit code>
#  1 implementation exit 0 and x300.bin present
#  2 verify_image_v5.py: size/header/IDCODE/.bin == .bit payload/new image/timing met incl. radio_clk,
#    bus_clk, ce_clk >= 0/fully routed/0 DRC errors/reports fresh
#  3 routed-netlist pin check (fp_uart/build/check_netlist.tcl): UART txd -> Data[1] -> DB-15 pin 3,
#    Data[1] a fixed output, other pins stock, status on radio 0's readback only
#  4 post-route hierarchy: fp_uart_x300_i x1, u_det x4, g_gate.u_gate x4
#  5 archive impl outputs (+ MD5.txt); if 1-4 all pass: bitstream_archive/usrp_x310_4x16_v5_fpuart_<date>.bin
#    (+ .md5); else the copies are renamed *.DO_NOT_FLASH
#  6 Makefile.OOT.inc + rfnoc_ce_auto_inst_x310.v (rewritten by the image builder) == the recorded
#    channelizer block list; restored from ettus_pre_fpuart_backup_20261007/ if not
set -u
O=$1; A=$2; D=$3; IRC=$4
BASE=/home/avgarde/MyAV; H=$BASE/v5/build; R=$H/record
X=$BASE/fpga-uhd-3.15/usrp3/top/x300; BK=$BASE/ettus_pre_fpuart_backup_20261007
P=$R/POST_BUILD.txt; bad=0
say() { echo "$*" | tee -a $P; }
ok()  { if [ "$2" = 0 ]; then say "  PASS  $1"; else say "  FAIL  $1"; bad=1; fi; }
say "post-build v5 $(date '+%F %T')  (impl out $O)"
rm -f $R/netlist_check.txt $R/verify_image_result.txt
# review fix 16: the checkers are the ones recorded at launch
( grep -E 'verify_image_v5.py|check_netlist.tcl' $R/inputs_md5.txt | md5sum -c --quiet ); ok "verify_image_v5.py + check_netlist.tcl unchanged since launch" $?
[ "$IRC" = 0 ] && [ -f $O/x300.bin ]; ok "implementation exit 0 and x300.bin written (exit $IRC)" $?
if [ -f $O/x300.bin ]; then
    python3 $H/verify_image_v5.py $O > $R/verify_image_result.txt 2>&1; v=$?
    sed 's/^/      /' $R/verify_image_result.txt | tee -a $P
    ok "verify_image_v5.py (all checks)" $v
else
    ok "verify_image_v5.py (no x300.bin)" 1
fi
if [ -f $O/post_route.dcp ]; then
    ( cd $R && source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null 2>&1 &&
      timeout -k 60 3600 vivado -mode batch -nojournal -nolog -source $BASE/fp_uart/build/check_netlist.tcl \
             -tclargs $O/post_route.dcp $R/netlist_check.txt > $R/netlist_check_vivado.log 2>&1 )
    sed 's/^/      /' $R/netlist_check.txt 2>/dev/null | tee -a $P
    [ "$(tail -1 $R/netlist_check.txt 2>/dev/null)" = "NETLIST PASS" ]; ok "routed-netlist wiring check (DB-15 pin 3 = UART)" $?
    U=$O/post_route_util_hier.rpt
    n_fpu=$(grep -cE '^\|\s+fp_uart_x300_i\s' $U); n_det=$(grep -cE '^\|\s+u_det\s' $U); n_gate=$(grep -cE '^\|\s+g_gate\.u_gate\s' $U)
    [ "$n_fpu" = 1 ] && [ "$n_det" = 4 ] && [ "$n_gate" = 4 ]; ok "post-route hierarchy: fp_uart_x300_i $n_fpu, u_det $n_det, u_gate $n_gate (want 1/4/4)" $?
    grep -E '^\|\s+(Slice LUTs|Slice Registers|Block RAM Tile|DSPs)\s' $O/post_route_util.rpt 2>/dev/null | sed 's/^/      /' | tee -a $P
else
    ok "post_route.dcp exists" 1
fi
for f in Makefile.OOT.inc rfnoc_ce_auto_inst_x310.v; do
    want=$(grep " $f\$" $BK/MD5SUMS | cut -c1-32)
    if [ "$(md5sum < $X/$f | cut -c1-32)" != "$want" ]; then
        cp -p $X/$f $R/$f.as_built; cp -p $BK/$f $X/$f; say "  restored $f (the builder had rewritten it)"
    fi
    [ "$(md5sum < $X/$f | cut -c1-32)" = "$want" ]; ok "$f == recorded channelizer block list" $?
done
mkdir -p $A/impl
cp -p $O/* $A/impl/ 2>/dev/null
cp -p $(dirname $O)/impl.log $(dirname $O)/impl_console.log $A/impl/ 2>/dev/null
cp -p $R/* $A/impl/ 2>/dev/null
F=$BASE/bitstream_archive/usrp_x310_4x16_v5_fpuart_$D.bin; IMG=""
if [ $bad -eq 0 ]; then
    if [ -e $F ]; then ok "$F does not exist yet (never overwrite an archive)" 1
    else
        # review fix 4: temp name, compare, then rename; the .md5 only after the compare
        cp -p $O/x300.bin $F.partial && cmp -s $O/x300.bin $F.partial && mv -n $F.partial $F
        if cmp -s $O/x300.bin $F; then
            ( cd $(dirname $F) && md5sum $(basename $F) > $(basename $F).md5 )
            IMG="$F md5 $(cut -c1-32 $F.md5)"; ok "archived $IMG" 0
        else rm -f $F.partial; ok "archive copy of x300.bin" 1; fi
    fi
fi
if [ $bad -ne 0 ]; then
    for f in $A/impl/*.bin $A/impl/*.bit $O/x300.bin $O/x300.bit; do [ -f "$f" ] && mv "$f" "$f.DO_NOT_FLASH"; done
    say "  NOT archived as flashable: a check failed"
fi
( cd $A/impl && md5sum $(ls | grep -v '^MD5.txt$') > MD5.txt )
RES="$([ $bad -eq 0 ] && echo "IMAGE VERIFIED -- NOT FLASHED (HemP decides): $IMG" || echo "FAILED -- do not flash: $(grep '  FAIL  ' $P | head -3 | tr -s ' ' | tr '\n' ';')")"
say "== RESULT: $RES"
echo "$(date '+%F %T') $RES" > $R/RESULT.txt
exit $bad
