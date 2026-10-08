#!/bin/bash
# post_build_antsw.sh -- after build_antsw_image.sh: verify, archive, restore. Never flashes.
#  1 timing report fresh + "All user specified timing constraints are met"
#  2 fp_uart_x300_i present in the post-route utilisation, and the ROUTED NETLIST wiring
#    (check_netlist.tcl: txd -> Data[1] IOB -> FrontPanelGpio[1] = DB-15 pin 3, Data[1] a fixed
#    output, status -> radio 0 readback only)
#  3 build/usrp_x310_fpga_RFNOC_HG.bin fresh, raw bitstream (ffffffff, not the .bit header), size
#  4 archive: bitstream_archive/usrp_x310_antsw_fpuart_<date>.bin (+ .md5) and the reports
#  5 restore Makefile.OOT.inc + rfnoc_ce_auto_inst_x310.v (rewritten by the builder) from
#    ettus_pre_fpuart_backup_20261007/, md5-checked
# A failing check renames the outputs *_DO_NOT_FLASH and archives nothing as flashable.
set -u
BASE=/home/avgarde/MyAV
X=$BASE/fpga-uhd-3.15/usrp3/top/x300; B=$X/build-X310_RFNOC_HG
BK=$BASE/ettus_pre_fpuart_backup_20261007
LOG=$(ls -d $BASE/fp_uart/build/logs_* | tail -1); bad=0
say() { echo "$*" | tee -a $LOG/POST_BUILD.txt; }
ok()  { if [ "$2" = 0 ]; then say "  PASS  $1"; else say "  FAIL  $1"; bad=1; fi; }
say "post-build $(date '+%F %T'), launch $(head -1 $LOG/launched.txt), $(tail -1 $LOG/launched.txt)"
T=$B/post_route_timing_summary.rpt
[ -f $T ] && [ $T -nt $LOG/launch.stamp ]; ok "timing report exists and is newer than the launch" $?
grep -q "All user specified timing constraints are met" $T 2>/dev/null; ok "All user specified timing constraints are met" $?
grep -A6 "Design Timing Summary" $T 2>/dev/null | tail -2 | sed 's/^/        /' | tee -a $LOG/POST_BUILD.txt
awk '/Intra Clock Table/{f=1} f&&/^ *(radio_clk|bus_clk|ce_clk) /{print "        " $1, "WNS", $2, "WHS", $6} /Inter Clock Table/{f=0}' $T 2>/dev/null | tee -a $LOG/POST_BUILD.txt
U=$B/post_route_util_hier.rpt
grep -q "fp_uart_x300_i" $U 2>/dev/null; ok "fp_uart_x300_i in the post-route utilisation" $?
grep "fp_uart_x300_i\|u_uart " $U 2>/dev/null | head -3 | sed 's/^/        /' | tee -a $LOG/POST_BUILD.txt
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null
( cd $LOG && vivado -mode batch -nojournal -nolog -source $BASE/fp_uart/build/check_netlist.tcl \
      -tclargs $B/post_route.dcp $LOG/netlist_check.txt > $LOG/netlist_check_vivado.log 2>&1 )
sed 's/^/      /' $LOG/netlist_check.txt 2>/dev/null | tee -a $LOG/POST_BUILD.txt
[ "$(tail -1 $LOG/netlist_check.txt 2>/dev/null)" = "NETLIST PASS" ]; ok "routed-netlist wiring check" $?
F=$X/build/usrp_x310_fpga_RFNOC_HG.bin
[ -f $F ] && [ $F -nt $LOG/launch.stamp ]; ok "fresh $F" $?
[ "$(xxd -p -l 4 $F 2>/dev/null)" = ffffffff ]; ok "raw bitstream (starts ffffffff, not the .bit header)" $?
[ "$(stat -c %s $F 2>/dev/null)" = 15877916 ]; ok "size 15,877,916 bytes (as every X310 .bin so far)" $?
D=$(date +%Y%m%d); A=$BASE/bitstream_archive
mkdir -p $A/antsw_build_outputs_$D
cp -p $B/*.rpt $B/build.log $LOG/* $A/antsw_build_outputs_$D/ 2>/dev/null
cp -p $X/build/* $A/antsw_build_outputs_$D/ 2>/dev/null
if [ $bad -eq 0 ]; then
    cp -p $F $A/usrp_x310_antsw_fpuart_$D.bin
    (cd $A && md5sum usrp_x310_antsw_fpuart_$D.bin > usrp_x310_antsw_fpuart_$D.bin.md5)
    say "  archived $A/usrp_x310_antsw_fpuart_$D.bin  md5 $(cut -c1-32 $A/usrp_x310_antsw_fpuart_$D.bin.md5)"
else
    for f in $A/antsw_build_outputs_$D/*.bin $A/antsw_build_outputs_$D/*.bit; do [ -f "$f" ] && mv "$f" "$f.DO_NOT_FLASH"; done
    say "  NOT archived as flashable: a check failed"
fi
for f in Makefile.OOT.inc rfnoc_ce_auto_inst_x310.v; do
    cp -p $X/$f $LOG/$f.as_built
    cp -p $BK/$f $X/$f
    [ "$(md5sum < $X/$f | cut -c1-32)" = "$(grep " $f\$" $BK/MD5SUMS | cut -c1-32)" ]; ok "restored $f (the channelizer block list; E5 + E8 -- fp_uart on Data[1] -- stay in the tree)" $?
done
say "== RESULT: $([ $bad -eq 0 ] && echo 'IMAGE VERIFIED -- NOT FLASHED (HemP decides)' || echo 'FAILED -- do not flash')"
exit $bad
