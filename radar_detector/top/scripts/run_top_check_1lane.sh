#!/bin/bash
# v6.1 ONE-LANE copy (2026-12-18) of v6/rtl/top/scripts/run_top_check.sh: fragment rfnoc_ce_auto_inst_x310_v61_1lane.v, sources
# v6/rtl/v61/top/oot (v6.1), expected 1 DDC + 1 lane + sync_ctrl NL 1; negative control = the lane's sync_release removed.
# v6 block 8 -- gate: the v6 top level elaborates in the Ettus flow (make X310_RFNOC_HG CHECK=1 = full-design RTL
# elaboration with exactly the sources the image build reads), in the Ettus tree COPY v6/build/fpga-uhd-3.15-v6 only.
#   1  uhd_image_builder --auto-inst-src rfnoc_ce_auto_inst_x310_v6.v -I oot --outfile (generate only, no build)
#   2  make X310_RFNOC_HG CHECK=1: 0 errors; the elaborated modules include noc_block_channelizer_v6 for INST_ID
#      0..3, v6_sync_ctrl, v6_noc_block_ddc (E10), the v6 lane parts; no unconnected port on any v6 instance
#      (one exception, stated: axi_wrapper m_axis_config_tready in the DDC chains, left open exactly as stock
#      noc_block_ddc.v:163 does; it shows up only because the E10 copy's path contains "v6_")
#   3  negative control: the same with one lane port removed from the fragment (sync_release of lane 2) -> the
#      unconnected-port check FAILS
#   bash scripts/run_top_check.sh
set -u
T=$(cd "$(dirname "$0")/.." && pwd); M=/home/avgarde-imsi-2/MyAV; C=$M/v6/build/fpga-uhd-3.15-v6/usrp3
# the Ettus makefiles call "python"; this PC has python3 only: a private link, on this script's PATH only
export PATH=$M/v6/build/pybin:$PATH
# the Ettus copy is shared with the image build (v6/image/scripts/run_v6_build.sh holds this lock for its whole run)
mkdir -p $M/v6/image/record; exec 8> $M/v6/image/record/.lock
flock -n 8 || { echo "the image build holds v6/image/record/.lock: the Ettus copy is in use"; exit 3; }
OOT=$M/v6/rtl/v61/top/oot; FR=$T/rfnoc_ce_auto_inst_x310_v61_1lane.v
STAMP=$(date +%Y%m%d_%H%M%S); RES=$T/results/$STAMP; mkdir -p $RES; ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }; ok() { pass=$((pass+1)); note "PASS  $*"; }; bad() { fail=$((fail+1)); note "FAIL  $*"; }
note "v6.1 ONE-LANE top-level check $STAMP"
note "md5 rfnoc_ce_auto_inst_x310_v61_1lane.v $(md5sum < $FR | cut -c1-32)"
note "md5 v61 oot/Makefile.inc $(md5sum < $OOT/Makefile.inc | cut -c1-32)"
[ -d $C ] || { bad "Ettus tree copy $C missing"; exit 1; }
pgrep -x vivado > /dev/null && note "INFO  other Vivado processes run (HemP's GUI sessions are left alone)"
MK='make -f Makefile.x300.inc rtl NAME=X310_RFNOC_HG ARCH=kintex7 PART_ID=xc7k410t/ffg900/-2 BUILD_1G=1 BUILD_10G=1 SFP0_1GBE=1 SFP1_10GBE=1  RFNOC=1 X310=1 TOP_MODULE=x300 EXTRA_DEFS="BUILD_1G=1 BUILD_10G=1 SFP0_1GBE=1 SFP1_10GBE=1  RFNOC=1 X310=1"'
check() {   # check <fragment> <tag>: generate, stock Ettus check (make CHECK=1), then the same elaboration with the
            # message limits lifted + the hierarchy dump (scripts/check_elab.tcl, the exact command line make runs)
  local frag=$1 tag=$2
  ( set +u; cd $C/top/x300 && source ./setupenv.sh --vivado-path=$HOME/xilinx_shim/Vivado > /dev/null 2>&1 && \
    cd ../../tools/scripts && python3 ./uhd_image_builder.py --auto-inst-src $frag -I $OOT -d x310 -t X310_RFNOC_HG \
      --outfile $C/top/x300/rfnoc_ce_auto_inst_x310.v > $RES/$tag.builder.log 2>&1 && \
    cd $C/top/x300 && rm -rf build-X310_RFNOC_HG && make X310_RFNOC_HG CHECK=1 > $RES/$tag.make.log 2>&1 && \
    cp build-X310_RFNOC_HG/build.log $RES/$tag.build.log && \
    eval "$MK -n" 2>/dev/null | grep "viv_check_syntax.tcl" | tail -1 > $RES/$tag.cmd.txt && \
    [ -s $RES/$tag.cmd.txt ] && \
    sed -i "s#[^ ]*/viv_check_syntax.tcl#$T/scripts/check_elab.tcl#; s#-log build.log#-log elab.log#" $RES/$tag.cmd.txt && \
    grep -q check_elab.tcl $RES/$tag.cmd.txt && \
    V6_HIER_OUT=$RES/$tag.hier.txt bash -c "export V6_HIER_OUT=$RES/$tag.hier.txt; $(cat $RES/$tag.cmd.txt)" > $RES/$tag.elab.console 2>&1 && \
    cp build-X310_RFNOC_HG/elab.log $RES/$tag.elab.log )
  echo $? > $RES/$tag.rc
}
check $FR real
L=$RES/real.elab.log; H=$RES/real.hier.txt
nerr=$(grep -c "^ERROR" $L 2>/dev/null); ncw=$(grep -c "^CRITICAL WARNING" $L 2>/dev/null)
nerr0=$(grep -c "^ERROR" $RES/real.build.log 2>/dev/null)
# instances from the elaborated netlist (ORIG_REF_NAME = the module, whatever the parameter suffix)
cnt() { awk -v m="$1" '$2 == m || $1 == m' $H 2>/dev/null | wc -l; }
nch=$(cnt noc_block_channelizer_v6); nctl=$(cnt v6_sync_ctrl); nddc=$(cnt v6_noc_block_ddc); nlane=$(cnt v6_lane)
nfpu=$(cnt fp_uart_x300); nrs=$(cnt v6_resampler); nsl=$(cnt v6_sync_lane); nct=$(cnt v6_chan_top); nrad=$(cnt noc_block_radio_core)
chn=$(awk '$2 == "noc_block_channelizer_v6" || $1 == "noc_block_channelizer_v6" {print $NF}' $H 2>/dev/null | sort | tr '\n' ' ')
awk '{print $2}' $H 2>/dev/null | sort | uniq -c | sort -rn > $RES/real.modules.txt
unc=$(grep -E "Synth 8-350|Synth 8-7023|Synth 8-7071|Synth 8-3295" $L | grep -E "inst_channelizer|inst_v6_sync_ctrl|inst_ddc|noc_block_channelizer_v6|v6_sync_ctrl|v6_lane|v6_" \
  | grep -vE "tying undriven pin gen_ddc_chains\[[01]\]\.axi_wrapper:m_axis_config_tready\[0\] to constant 0 \[.*/v6_noc_block_ddc\.v:" | sort -u)
echo "$unc" > $RES/real.unconnected.txt
[ "$(cat $RES/real.rc)" = 0 ] && [ "$nerr" = 0 ] && [ "$nerr0" = 0 ] && [ "$nch" = 1 ] && [ "$nctl" = 1 ] && [ "$nddc" = 1 ] && [ "$nlane" = 1 ] \
  && [ "$nrs" = 1 ] && [ "$nsl" = 1 ] && [ "$nct" = 1 ] && [ "$nrad" = 2 ] && [ "$nfpu" = 1 ] && [ -z "$unc" ] \
  && ok "elaboration of x300 (X310_RFNOC_HG) with the v6 fragment: stock check + lifted-limit check rc 0, 0 errors, $ncw critical warnings; elaborated hierarchy: noc_block_channelizer_v6 x$nch ($chn), v6_sync_ctrl x$nctl, v6_noc_block_ddc x$nddc (E10; DDC config tready open as stock), v6_lane x$nlane, v6_resampler x$nrs, v6_sync_lane x$nsl, v6_chan_top x$nct, noc_block_radio_core x$nrad, fp_uart_x300 x$nfpu; no unconnected port on a v6 / DDC instance" \
  || bad "elaboration: rc $(cat $RES/real.rc) errors $nerr/$nerr0 chan $nch ctrl $nctl ddc $nddc lane $nlane rs $nrs sl $nsl core $nct radio $nrad fp_uart $nfpu unconnected: $(echo $unc | cut -c1-300)"
grep "^CRITICAL WARNING" $L 2>/dev/null | sort | uniq -c | sort -rn | head -10 > $RES/real.critical.txt
# negative control: lane 2's release not connected
sed 's/\.sync_release(v6_rel), //' $FR > $RES/neg_fragment.v
cmp -s $RES/neg_fragment.v $FR && bad "negative control fragment unchanged"
check $RES/neg_fragment.v neg
uneg=$(grep -E "Synth 8-350|Synth 8-7023|Synth 8-7071|Synth 8-3295" $RES/neg.elab.log 2>/dev/null | grep -E "inst_channelizer|noc_block_channelizer_v6|sync_release" | sort -u | head -3)
[ -n "$uneg" ] && ok "negative control: the lane's sync_release removed -> the unconnected-port check catches it: $(echo $uneg | cut -c1-200)" \
  || bad "negative control not caught (log $RES/neg.elab.log)"
# leave the copy's generated files as the real fragment's (the image build regenerates them anyway)
( set +u; cd $C/top/x300 && source ./setupenv.sh --vivado-path=$HOME/xilinx_shim/Vivado > /dev/null 2>&1 && cd ../../tools/scripts && \
  python3 ./uhd_image_builder.py --auto-inst-src $FR -I $OOT -d x310 -t X310_RFNOC_HG \
    --outfile $C/top/x300/rfnoc_ce_auto_inst_x310.v > /dev/null 2>&1; rm -rf $C/top/x300/build-X310_RFNOC_HG )
cmp -s $C/top/x300/rfnoc_ce_auto_inst_x310.v $FR && note "INFO  copy restored: generated inst file == the v6 fragment" || note "INFO  generated inst file differs from the fragment (builder adds a header?) -- see diff"
note "----"; note "PASS $pass  FAIL $fail"; [ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
