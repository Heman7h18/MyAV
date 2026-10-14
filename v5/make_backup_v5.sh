#!/usr/bin/env bash
# make_backup_v5.sh -- local backup of the v5 work (run AFTER the commit). Local only, never published.
# Writes /home/avgarde/MyAV/backup_v5_<date>.tar.gz + .md5 + .manifest.txt, then test-extracts it.
# Holds: a git bundle of MyAV (every tracked file, full history), the v5 image + md5, the v5 synthesis and
# routed checkpoints + reports, the antenna-switch routed checkpoint (its only other copy is bitstream_archive),
# the v5 Vivado project scripts + built_image reports, Claude memory. NEVER install_vivado_2018_3.sh (password).
# Same disk as MyAV: copy the .tar.gz to a USB stick for a real second copy.
set -eu
BASE=/home/avgarde/MyAV; D=$(date +%Y%m%d)
OUT=$BASE/backup_v5_$D.tar.gz
[ -e $OUT ] && { echo "exists: $OUT"; exit 1; }
W=$(mktemp -d /tmp/claude-1000/backup_v5_XXXX); trap 'rm -rf $W' EXIT
cd $BASE
git bundle create $W/MyAV_main.bundle HEAD main > /dev/null 2>&1
A=bitstream_archive
LIST=$W/list.txt
{
  echo "$A/usrp_x310_4x16_v5_fpuart_20261014.bin"; echo "$A/usrp_x310_4x16_v5_fpuart_20261014.bin.md5"
  for f in post_synth.dcp post_synth_util.rpt post_synth_util_hier.rpt build.log builder_console.log MD5.txt NOTE.txt; do echo "$A/v5_build_outputs_20261014/synth/$f"; done
  for f in post_route.dcp x300.bit x300.bin build.rpt impl.log POST_BUILD.txt RESULT.txt post_route_timing_summary.rpt post_route_util.rpt \
           post_route_util_hier.rpt route_status.rpt post_imp_drc.rpt worst30_setup.rpt worst10_hold.rpt verify_image_result.txt netlist_check.txt MD5.txt; do
      echo "$A/v5_build_outputs_20261014/impl/$f"; done
  echo "$A/antsw_build_outputs_20261008/build-X310_RFNOC_HG/post_route.dcp"; echo "$A/antsw_build_outputs_20261008/build-X310_RFNOC_HG/MD5.txt"
  ls manual_sim/x310_v5/*.tcl manual_sim/x310_v5/*.sh manual_sim/x310_v5/*.txt
  ls manual_sim/x310_v5/built_image/*.rpt manual_sim/x310_v5/built_image/*.txt
  ls manual_sim/x310_v5/logs/*.log 2>/dev/null || true
} > $LIST
grep -q install_vivado $LIST && { echo "refusing: installer in list"; exit 1; }
mkdir -p $W/memory && cp -p /home/avgarde/.claude/projects/-home-avgarde-MyAV/memory/*.md $W/memory/
tar -czf $OUT -T $LIST -C $W MyAV_main.bundle memory
md5sum $OUT > $OUT.md5
tar -tzf $OUT > $BASE/backup_v5_$D.manifest.txt
# test: extract, bundle clones and fscks, image md5 matches
T=$W/test; mkdir -p $T; tar -xzf $OUT -C $T
git clone -q -b main $T/MyAV_main.bundle $T/clone && (cd $T/clone && git fsck --no-progress > /dev/null 2>&1) && [ "$(cd $T/clone && git rev-parse HEAD)" = "$(git rev-parse HEAD)" ] && echo "bundle clones + fsck OK: $(cd $T/clone && git log --oneline -1)"
(cd $T/$A && md5sum -c --quiet usrp_x310_4x16_v5_fpuart_20261014.bin.md5) && echo "image md5 OK"
(cd $T/$A/v5_build_outputs_20261014/impl && md5sum -c --quiet --ignore-missing MD5.txt) && echo "impl outputs md5 OK"
echo "backup: $OUT ($(du -h $OUT | cut -f1), $(wc -l < $BASE/backup_v5_$D.manifest.txt) entries) md5 $(cut -c1-32 $OUT.md5)"
