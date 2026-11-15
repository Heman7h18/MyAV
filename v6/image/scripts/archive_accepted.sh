#!/usr/bin/env bash
# archive_accepted.sh -- archive build 3 (20261114, X310_RFNOC_XG + E10) as flashable AFTER HemP's acceptance of
# exactly the two XG-target deltas (record/XG_TARGET_DELTAS.txt). NEVER flashes. No Vivado, no rebuild: it re-uses
# the post-build verification of this very image and refuses unless every point below holds.
#  1 the image is the verified one: x300.bin md5 b3fc398a..., .bit 10bb94ed..., post_route.dcp 797695c2... (POST_BUILD.txt)
#  2 image sources still == SOURCES_MD5.txt (the gates of 2026-11-14/15 ran on these sources)
#  3 POST_BUILD.txt: every check PASS except "verify_image_v6.py (all checks)"
#  4 verify_image_result.txt: every check PASS except exactly the two accepted lines, with exactly the accepted detail
#    (check_timing: only no_output_delay 24 vs 23 = SFPP0_TxDisable; critical warnings: only the two 20-1280
#    axi64_8k_2clk_fifo XDC lines = 1 GbE MAC IP absent in XG)
#  5 copy to bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin (+ .md5), never overwriting; record ARCHIVED_ACCEPTED.txt
set -u
B=/home/avgarde-imsi-2/MyAV; R=$B/v6/image/record; O=$B/v6/image/final_20261114
F=$B/bitstream_archive/usrp_x310_4x4_v6_xg_20261114.bin; L=$R/ARCHIVED_ACCEPTED.txt
fail() { echo "REFUSED: $*" | tee -a $L; exit 1; }
echo "archive_accepted $(date '+%F %T')" > $L
[ "$(md5sum < $O/x300.bin.DO_NOT_FLASH | cut -c1-32)" = b3fc398a16e04da3120d443b3b2e8ca0 ] || fail "x300.bin md5"
[ "$(md5sum < $O/x300.bit.DO_NOT_FLASH | cut -c1-32)" = 10bb94edff5c1988568721436e998a94 ] || fail "x300.bit md5"
[ "$(md5sum < $O/post_route.dcp | cut -c1-32)" = 797695c2846cb8c73fed4ec00b78f071 ] || fail "post_route.dcp md5"
echo "  PASS  image = the verified build 3 image (bin b3fc398a, bit 10bb94ed, dcp 797695c2)" | tee -a $L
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
grep -q "IMAGE VERDICT: FAIL" $R/verify_image_result.txt || fail "verdict line"
echo "  PASS  verifier: $(grep -c '^  PASS' $R/verify_image_result.txt) PASS; the 2 FAIL lines == the accepted XG deltas, word for word" | tee -a $L
grep -q "^ACCEPTED by HemP 2026-11-15" $R/XG_TARGET_DELTAS.txt || fail "acceptance not recorded in XG_TARGET_DELTAS.txt"
[ -e $F ] && fail "$F exists (never overwrite an archive)"
cp -p $O/x300.bin.DO_NOT_FLASH $F.partial && cmp -s $O/x300.bin.DO_NOT_FLASH $F.partial && mv -n $F.partial $F || fail "copy"
( cd $(dirname $F) && md5sum $(basename $F) > $(basename $F).md5 )
echo "  PASS  archived $F md5 $(cut -c1-32 $F.md5)" | tee -a $L
echo "== IMAGE ARCHIVED AS FLASHABLE (HemP accepted the 2 XG deltas + block 7 items) -- NOT FLASHED: $F" | tee -a $L
echo "$(date '+%F %T') IMAGE VERIFIED (2 XG deltas accepted by HemP) -- NOT FLASHED (HemP decides): $F md5 $(cut -c1-32 $F.md5)" > $R/RESULT.txt
