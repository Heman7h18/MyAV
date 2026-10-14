#!/usr/bin/env bash
# run_v5_build.sh -- builds the v5 X310 image unattended (HemP "go" 2026-10-14). NEVER flashes.
#   v5 image = the v4.5 build-2 sources (4 x DDC + 4 x gated 1:16 channelizer, E5) + the E8 fp_uart
#   antenna switch (DB-15 pin 3 = Data[1]). No new RTL (CONSTRAINTS floor holds: every RTL file has
#   its passing simulation record -- v5/build/SOURCES_MD5.txt).
# Steps
#   S0 preconditions (build dirs archived and empty, no Vivado, sources == SOURCES_MD5.txt,
#      reference checkpoint md5, >= 11 GB memory available, >= 20 GB disk, mains power, flock)
#   S1 Ettus synthesis = build_v4_gated.sh UNCHANGED, in its own session; stopped automatically once
#      post_synth.dcp and the post-synth reports are written and opt_design has started (build 2 was
#      stopped at the same point by hand)
#   S2 archive the synthesis outputs + presence checks (fp_uart_x300_i x1, u_det x4, u_gate x4)
#   S3 incremental implementation: impl_incr_v5.tcl against build 2's ROUTED checkpoint
#   S4 post_build_v5.sh: image verifier, routed-netlist pin check, archive, restore builder files
# usage: setsid nohup bash v5/build/run_v5_build.sh > v5/build/record/run_<stamp>.log 2>&1 < /dev/null &
# Result line: v5/build/record/RESULT.txt
set -u
BASE=/home/avgarde/MyAV; H=$BASE/v5/build; R=$H/record
X=$BASE/fpga-uhd-3.15/usrp3/top/x300; BD=$X/build-X310_RFNOC_HG
D=$(date +%Y%m%d); A=$BASE/bitstream_archive/v5_build_outputs_$D
REF=$BASE/bitstream_archive/v45b2_build_outputs_20260929/impl/post_route.dcp; REFMD5=01d856ca42f2909686e36db21b449fce
RUN=$BASE/v45_simbuild/impl_incr_v5
say() { echo "V5: $(date '+%F %T') $*"; }
die() { say "STOP: $*"; echo "STOP $(date '+%F %T'): $*" > $R/RESULT.txt; exit 1; }
vivado_running() { ps -eo comm | grep -qx vivado; }
mkdir -p $R
# review fix 6: one launch at a time
exec 9> $R/.lock
flock -n 9 || { echo "V5: another run_v5_build.sh holds $R/.lock"; exit 3; }
# review fix 3: old results never survive into this run
if ls $R/RESULT.txt $R/POST_BUILD.txt $R/netlist_check*.txt $R/verify_image_result.txt $R/builder.sid > /dev/null 2>&1; then
    O=$R/old_$(date +%Y%m%d_%H%M%S); mkdir -p $O
    mv $R/RESULT.txt $R/POST_BUILD.txt $R/netlist_check*.txt $R/verify_image_result.txt $R/builder.sid $O/ 2>/dev/null
fi
echo "RUNNING since $(date '+%F %T') pid $$" > $R/RESULT.txt
SID=""; S1DONE=0
cleanup() {   # review fix 5: never leave the builder running unsupervised
    kill $MEMPID 2>/dev/null
    if [ -n "$SID" ] && [ $S1DONE = 0 ] && pgrep -s "$SID" > /dev/null; then
        pkill -TERM -s "$SID"; sleep 20; pkill -KILL -s "$SID" 2>/dev/null
        echo "V5: $(date '+%F %T') orchestrator exiting during S1: builder session $SID killed"
    fi
}
MEMPID=""
trap cleanup EXIT
trap 'die "orchestrator received a signal"' TERM INT HUP

# ---------------- S0 preconditions ----------------
say "S0 preconditions"
[ -e $BD ] && die "$BD exists (B0 archive/move-aside not done)"
[ -z "$(ls -A $X/build 2>/dev/null)" ] || die "$X/build is not empty"
[ -e $A ] && die "$A exists (not a fresh archive)"
[ -e $RUN ] && die "$RUN exists (not a fresh run folder)"
vivado_running && die "another Vivado is running (one heavy job at a time)"
( cd $BASE && grep -v '^#' $H/SOURCES_MD5.txt | md5sum -c --quiet ) || die "sources differ from v5/build/SOURCES_MD5.txt"
[ "$(md5sum < $REF | cut -c1-32)" = $REFMD5 ] || die "reference checkpoint md5 is not build 2's"
avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
disk=$(df -BG --output=avail $BASE | tail -1 | tr -dc 0-9)
say "MemAvailable ${avail} GB, disk free ${disk} GB"
[ "$avail" -ge 11 ] || die "less than 11 GB memory available (build 2 used ~7 GB on top of its start; close browsers/apps)"
[ "$disk" -ge 20 ] || die "less than 20 GB disk free"
[ "$(cat /sys/class/power_supply/AC/online 2>/dev/null)" = 1 ] || die "not on mains power (AC/online != 1)"
md5sum $H/run_v5_build.sh $H/impl_incr_v5.tcl $H/post_build_v5.sh $H/verify_image_v5.py $BASE/fp_uart/build/check_netlist.tcl $REF > $R/inputs_md5.txt
{ echo "python3: $(command -v python3) $(python3 --version 2>&1)"; echo "python: $(command -v python) $(python --version 2>&1)"; } > $R/env.txt
( while true; do echo "$(date +%T) $(free -m | awk '/Mem:/{print "used",$3,"avail",$7} /Swap:/{print "swap",$3}' | tr '\n' ' ')$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1 | sed 's/^/cpu_mC /')"; sleep 30; done ) > $R/memory.log 2>&1 &
MEMPID=$!

# ---------------- S1 synthesis (Ettus flow, stopped after post_synth) ----------------
touch $R/launch.stamp
say "S1 synthesis: build_v4_gated.sh (unchanged) in its own session"
rm -f $R/builder.sid
setsid bash -c "echo \$\$ > $R/builder.sid; exec bash $BASE/build_v4_gated.sh" > $R/builder_console.log 2>&1 < /dev/null &
for i in $(seq 30); do [ -s $R/builder.sid ] && break; sleep 1; done
SID=$(cat $R/builder.sid 2>/dev/null); [ -n "$SID" ] || die "builder did not start (no session id)"
say "builder session $SID"
t0=$(date +%s); stopped=0
while pgrep -s $SID > /dev/null; do
    if grep -q "^Command: opt_design" $BD/build.log 2>/dev/null && [ -f $BD/post_synth_util_hier.rpt ] && [ -f $BD/post_synth.dcp ]; then
        age=$(( $(date +%s) - $(stat -c %Y $BD/post_synth.dcp) ))
        if [ $age -ge 30 ]; then
            say "post_synth.dcp written ${age} s ago, post-synth reports present, opt_design started -> stopping the Ettus flow"
            pkill -TERM -s $SID; stopped=1; break
        fi
    fi
    [ $(( $(date +%s) - t0 )) -gt 9000 ] && { pkill -TERM -s $SID; sleep 30; pkill -KILL -s $SID; die "synthesis took longer than 2.5 h"; }
    sleep 15
done
[ $stopped = 1 ] || die "the builder ended before post_synth was complete -- synthesis FAILED (see $R/builder_console.log, $BD/build.log)"
for i in $(seq 24); do pgrep -s $SID > /dev/null || break; sleep 5; done
pgrep -s $SID > /dev/null && { say "builder still alive after 120 s -> KILL"; pkill -KILL -s $SID; sleep 10; }
pgrep -s $SID > /dev/null && die "builder session $SID still has processes after KILL"
S1DONE=1
vivado_running && die "a vivado process is running after the builder stopped (another Vivado was opened?)"
say "synthesis stopped cleanly after $(( ($(date +%s) - t0) / 60 )) min"

# ---------------- S2 archive synthesis + presence checks ----------------
mkdir -p $A/synth
cp -p $BD/post_synth.dcp $BD/post_synth_util.rpt $BD/post_synth_util_hier.rpt $BD/build.log $R/builder_console.log $A/synth/
cp -p $BD/methodology.rpt $BD/high_fanout_nets.rpt $A/synth/ 2>/dev/null
echo "Ettus flow stopped by run_v5_build.sh after post_synth (opt_design started); the build dir was moved aside" > $A/synth/NOTE.txt
( cd $A/synth && md5sum * > MD5.txt )
grep "Synthesis finished" $BD/build.log | tail -1 | sed 's/^/    /'
grep -q "Synthesis finished with 0 errors" $BD/build.log || die "synthesis did not finish with 0 errors"
U=$A/synth/post_synth_util_hier.rpt
n_fpu=$(grep -cE '^\|\s+fp_uart_x300_i\s' $U); n_det=$(grep -cE '^\|\s+u_det\s' $U); n_gate=$(grep -cE '^\|\s+g_gate\.u_gate\s' $U)
n_ddc=$(grep -cE '^\|\s+inst_ddc[0-9]*\s' $U); n_chan=$(grep -cE '^\|\s+inst_channelizer[0-9]*\s' $U)
say "post-synth hierarchy: fp_uart_x300_i $n_fpu, inst_ddc* $n_ddc, inst_channelizer* $n_chan, u_det $n_det, u_gate $n_gate"
[ "$n_fpu" = 1 ] && [ "$n_det" = 4 ] && [ "$n_gate" = 4 ] && [ "$n_ddc" = 4 ] && [ "$n_chan" = 4 ] || die "netlist content is not v4.5 x4 + fp_uart"
grep -E '^\|\s+(Slice LUTs|Slice Registers|Block RAM Tile|DSPs)\s' $A/synth/post_synth_util.rpt | sed 's/^/    /'
MV=$X/build-X310_RFNOC_HG.v5_synth_dup_of_archive_$(date +%H%M%S)
[ -e $MV ] && die "$MV exists"
mv $BD $MV || die "could not move the build dir aside"

# ---------------- S3 incremental implementation ----------------
avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
say "S3 incremental implementation vs build 2's routed checkpoint (~2h20m expected); MemAvailable ${avail} GB"
[ "$avail" -ge 10 ] || die "less than 10 GB memory available before implementation"
vivado_running && die "a Vivado is running before implementation"
mkdir -p $RUN
( cd $RUN && source /home/avgarde/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null 2>&1 &&
  timeout -k 60 18000 vivado -mode batch -nojournal -log $RUN/impl.log -source $H/impl_incr_v5.tcl -tclargs $A/synth/post_synth.dcp $RUN/out > $RUN/impl_console.log 2>&1 )
irc=$?
[ $irc = 124 ] && say "implementation killed by the 5 h time limit"
grep "INCR:" $RUN/impl.log | sed 's/^/    /'
say "implementation exit $irc"

# ---------------- S4 post-build (runs whatever S3 returned; it decides flashable or not) ----------------
bash $H/post_build_v5.sh $RUN/out $A $D $irc
prc=$?
say "post-build exit $prc"
say "DONE"
exit $prc
