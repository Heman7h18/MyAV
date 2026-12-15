#!/usr/bin/env bash
# archive_accepted_v61.sh -- v6.1 copy of v6/image/scripts/archive_accepted.sh: archive the v6.1 build (20261214,
# X310_RFNOC_XG) as flashable AFTER HemP's acceptance (2026-12-15) of exactly the two XG-target deltas
# (record/XG_TARGET_DELTAS.txt). NEVER flashes. Refuses unless: image md5s == the verified build; sources unchanged;
# POST_BUILD only FAIL = the verifier line; verifier FAILs == the two accepted lines word for word; never overwrites.
set -u
B=/home/avgarde-imsi-2/MyAV; I=$B/v6/rtl/v61/image; R=$I/record; O=$I/final_20261214
F=$B/bitstream_archive/usrp_x310_4x4_v61_xg_20261214.bin; L=$R/ARCHIVED_ACCEPTED.txt
fail() { echo "REFUSED: $*" | tee -a $L; exit 1; }
echo "archive_accepted_v61 $(date '+%F %T')" | tee $L
[ "$(md5sum < $O/x300.bin.DO_NOT_FLASH | cut -c1-32)" = c1d69fee716716f607ad1fa3a92de115 ] || fail "x300.bin md5"
[ "$(md5sum < $O/x300.bit.DO_NOT_FLASH | cut -c1-32)" = e6d8764b04125f3c5faa1b53d178533a ] || fail "x300.bit md5"
[ "$(md5sum < $O/post_route.dcp | cut -c1-32)" = cec9e52248dcc546935e7e117c588ab7 ] || fail "post_route.dcp md5"
echo "  PASS  image = the verified v6.1 build (bin c1d69fee, bit e6d8764b, dcp cec9e522)" | tee -a $L
( cd $B && md5sum -c --quiet $R/SOURCES_MD5.txt ) > /dev/null 2>&1 || fail "image sources changed since the build"
echo "  PASS  image sources unchanged (SOURCES_MD5.txt, $(wc -l < $R/SOURCES_MD5.txt) files)" | tee -a $L
pf=$(grep "^  FAIL" $R/POST_BUILD.txt)
[ "$pf" = "  FAIL  verify_image_v6.py (all checks)" ] || fail "POST_BUILD.txt has other failures: $pf"
[ "$(grep -c '^  PASS' $R/POST_BUILD.txt)" = 6 ] || fail "POST_BUILD.txt PASS count"
echo "  PASS  post-build: 6 PASS, the only FAIL is the verifier line" | tee -a $L
vf=$(grep "^  FAIL" $R/verify_image_result.txt)
A1="  FAIL  check_timing: every count <= the v5 image's (no clock / unconstrained / missing delay / loops)  16 lines; worse than v5: {('no_output_delay', 'port with no output delay but user ha a false path constraint (MEDIUM)'): (24, 23)}"
A2="  FAIL  constraint critical warnings (12-4739 / 12-180 / 12-508 / 17-55 / 18-* / 20-1280): none beyond the v5 / antsw builds'  34 here, baseline 35; new: [\"CRITICAL WARNING: [Designutils 20-1280] Could not find module 'axi64_8k_2clk_fifo'. The XDC file top/x300/build-ip/xc7k410tffg900-2/axi64_8k_2clk_fifo/axi64_8k_2clk_fifo.xdc will not be read for any cell of this module.\", \"CRITICAL WARNING: [Designutils 20-1280] Could not find module 'axi64_8k_2clk_fifo'. The XDC file top/x300/build-ip/xc7k410tffg900-2/axi64_8k_2clk_fifo/axi64_8k_2clk_fifo_clocks.xdc will not be read for any cell of this module.\"]"
[ "$vf" = "$A1"$'\n'"$A2" ] || fail "verifier failures are not exactly the two accepted deltas: $vf"
echo "  PASS  verifier: $(grep -c '^  PASS' $R/verify_image_result.txt) PASS; the 2 FAIL lines == the accepted XG deltas, word for word" | tee -a $L
grep -q "^ACCEPTED by HemP 2026-12-15" $R/XG_TARGET_DELTAS.txt || fail "acceptance not recorded in XG_TARGET_DELTAS.txt"
[ -e $F ] && fail "$F exists (never overwrite an archive)"
cp -p $O/x300.bin.DO_NOT_FLASH $F.partial && cmp -s $O/x300.bin.DO_NOT_FLASH $F.partial && mv -n $F.partial $F || fail "copy"
( cd $(dirname $F) && md5sum $(basename $F) > $(basename $F).md5 ); chmod a-w $F $F.md5
echo "  PASS  archived $F md5 $(cut -c1-32 $F.md5)" | tee -a $L
echo "== v6.1 IMAGE ARCHIVED AS FLASHABLE (HemP accepted the 2 XG deltas 2026-12-15): $F" | tee -a $L
echo "$(date '+%F %T') IMAGE VERIFIED (2 XG deltas accepted by HemP 2026-12-15) -- archived flashable: $F md5 $(cut -c1-32 $F.md5)" > $R/RESULT.txt
