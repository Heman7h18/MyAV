#!/usr/bin/env bash
# Launch impl_incr.tcl for v4.5 build 2 (2026-09-29). Local only. Refuses to reuse a run folder and
# refuses if the reference or input checkpoint is not the recorded one.
set -e
H=$(cd "$(dirname "$0")" && pwd)
REF=/home/avgarde/MyAV/bitstream_archive/v45b1_build_outputs_20260928/build-X310_RFNOC_HG/post_route.dcp
SRC=/home/avgarde/MyAV/bitstream_archive/v45b2_build_outputs_20260929/synth/post_synth.dcp
RUN=/home/avgarde/MyAV/v45_simbuild/impl_incr_b2
[ -e $RUN ] && { echo "refusing: $RUN exists"; exit 2; }
echo "53ee10bd9c5dd38049282581e326ce40  $REF" | md5sum -c --quiet
( cd $(dirname $SRC) && md5sum -c --quiet MD5.txt )
if ps -eo comm | grep -qx vivado; then echo "refusing: another Vivado is running (one heavy job at a time)"; exit 2; fi
mkdir -p $RUN; cd $RUN
md5sum $REF $SRC $H/impl_incr.tcl > inputs_md5.txt
source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
exec vivado -mode batch -nojournal -log $RUN/impl.log -source $H/impl_incr.tcl -tclargs $SRC $RUN/out
