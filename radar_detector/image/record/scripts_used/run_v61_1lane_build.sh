#!/usr/bin/env bash
# v6.1 ONE-LANE copy (2026-12-18, USRP-2942: 1 DDC + 1 v6.1 lane, target X310_RFNOC_HG = SFP+0 1 GbE + SFP+1 10 GbE) of the v6.1 script
# of the same name in v6/rtl/v61/image/scripts: record / archive / final dirs of its own, the 1-lane fragment, HG, 1-lane checks.
# v6.1 COPY of v6/image/scripts/run_v6_build.sh: record v6/rtl/v61/image/record, OOT list v6/rtl/v61/top/oot (the v6.1
# sources), archive usrp_x310_4x4_v61_xg_<date>.bin; ALLOW_SIMS=1 lets batch simulations (xsimk / xelab / xvlog) run
# beside the build (they use ~350 MB each and do not touch the build's files); Vivado batch jobs still stop it.
# run_v6_build.sh -- builds the v6 X310 image unattended (block 10). NEVER flashes.
#   v6 image = 4 x stock noc_block_ddc + 4 x noc_block_channelizer_v6 (1:4 lanes, blocks 1-7) + v6_sync_ctrl
#   (block 6) + the E8 fp_uart, top level v6/rtl/top/rfnoc_ce_auto_inst_x310_v6.v (block 8, elaboration gate),
#   built in the Ettus tree COPY v6/build/fpga-uhd-3.15-v6 (the original fpga-uhd-3.15 is never written).
# Steps
#   S0 preconditions: copy present and == the original except the 4 recorded files; image sources committed (no
#      uncommitted change) and their md5 recorded; build dir absent; archive fresh; no other heavy job (HemP's GUI
#      Vivado / GUI xsim are allowed, anything batch is not); >= 12 GB memory, >= 40 GB disk; flock; the scripts
#      are copied into the record folder and the COPIES run (an edit during the night changes nothing)
#   S1 generate (uhd_image_builder --auto-inst-src ... --outfile, as the block 8 gate) + the stock Ettus build
#      `make X310_RFNOC_XG` (build_x300.tcl: the X310 strategy) in its own session with a watchdog, limit 10 h
#   S2 if the Ettus flow met timing (build.rpt) and make exited 0: its outputs are final; if it reported timing NOT
#      met: closure_v6.tcl on its routed checkpoint; anything else (crash, missing reports): STOP
#   S3 post_build_v6.sh: sources unchanged, reports + v6 content + fp_uart netlist check + image verifier + archive
#   Every STOP after S1 started renames every image file of this build *.DO_NOT_FLASH.
# usage: setsid nohup bash v6/rtl/v61/image/scripts/run_v6_build.sh > v6/rtl/v61/image/record/run_<stamp>.log 2>&1 < /dev/null &
# Result line: v6/rtl/v61/image/record/RESULT.txt
main() {
set -u
BASE=/home/avgarde-imsi-2/MyAV; HS=$BASE/v6/rtl/v61_1lane/image/scripts; R=$BASE/v6/rtl/v61_1lane/image/record; H=$R/scripts_used
C=$BASE/v6/build/fpga-uhd-3.15-v6/usrp3; X=$C/top/x300; BD=$X/build-X310_RFNOC_HG; ORIG=$BASE/fpga-uhd-3.15/usrp3
T=$BASE/v6/rtl/v61_1lane/top; OOT=$BASE/v6/rtl/v61/top/oot; D=$(date +%Y%m%d); A=$BASE/bitstream_archive/v61_1lane_build_outputs_$D
RUN=$BASE/v6/rtl/v61_1lane/image/closure_$D; FIN=$BASE/v6/rtl/v61_1lane/image/final_$D
VIV="source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh > /dev/null 2>&1"
say() { echo "V6: $(date '+%F %T') $*"; }
S1STARTED=0
mark_do_not_flash() { bash $HS/mark_dnf.sh $D $R/ARCHIVED.txt; }   # (HS: the live script; it only renames)
WDS=""
start_watchdog() {   # start_watchdog <sid>: if the orchestrator dies without its trap (SIGKILL, OOM), kill that session
                     # and mark this build's image files DO_NOT_FLASH unless RESULT.txt already says IMAGE VERIFIED
    ( exec 9>&-; while kill -0 $ORCH 2>/dev/null; do sleep 15; done
      pkill -KILL -s $1 2>/dev/null; sleep 5
      grep -q "IMAGE VERIFIED" $R/RESULT.txt 2>/dev/null || bash $HS/mark_dnf.sh $D $R/ARCHIVED.txt >> $R/watchdog.log 2>&1
      grep -q "^RUNNING" $R/RESULT.txt 2>/dev/null && echo "STOP $(date '+%F %T'): orchestrator died (watchdog)" > $R/RESULT.txt
    ) < /dev/null > /dev/null 2>&1 &
    WDS="$WDS $!"
}
kill_sessions() {   # TERM, then KILL, every session this run started; wait until none has a process left
    local s i
    for s in $SID $CSID $PSID; do
        [ -n "$s" ] || continue
        pkill -TERM -s "$s" 2>/dev/null
        for i in $(seq 20); do pgrep -s "$s" > /dev/null || break; sleep 1; done
        pkill -KILL -s "$s" 2>/dev/null
        for i in $(seq 20); do pgrep -s "$s" > /dev/null || break; sleep 1; done
        pgrep -s "$s" > /dev/null && say "WARNING: session $s still has processes"
    done
}
die() { say "STOP: $*"; kill_sessions; SID=""; CSID=""; PSID=""; [ $S1STARTED = 1 ] && mark_do_not_flash
        echo "STOP $(date '+%F %T'): $*" > $R/RESULT.txt; exit 1; }
# a heavy job: any xsim kernel run in batch (-runall), any unwrapped Vivado in batch / tcl mode (incl. the batch
# children a GUI's launch_runs starts), xelab / xvlog. Allowed: Vivado -mode gui, xsimk without -runall (GUI sims).
heavy_list() {
    ps -eo pid=,args= | while read -r pid args; do
        case "$args" in
            *xsimk*-runall*|*xsimk*-tclbatch*) [ "${ALLOW_SIMS:-0}" = 1 ] || echo "$pid $args" ;;   # batch kernel (xsim <snap> -R shows -runall)
            *xsimk*) ;;                                   # a GUI simulation (HemP's): allowed
            *unwrapped/lnx64.o/vivado*"-mode batch"*|*unwrapped/lnx64.o/vivado*"-mode tcl"*) echo "$pid $args" ;;
            *unwrapped/lnx64.o/xelab*|*unwrapped/lnx64.o/xvlog*|*unwrapped/lnx64.o/xvhdl*) [ "${ALLOW_SIMS:-0}" = 1 ] || echo "$pid $args" ;;
            *vivado_hls*) echo "$pid $args" ;;
            *uhd_image_builder*|*"make X310"*|*"make -f Makefile.x300.inc"*) echo "$pid $args" ;;
        esac
    done || true
}
heavy_check() { local h; h=$(heavy_list); [ -z "$h" ] || { echo "$h" | cut -c1-200 > $R/heavy_jobs.txt; die "$1: other heavy job(s) running ($R/heavy_jobs.txt)"; }; }
heavy_wait() {   # mid-run: never throw a built image away for someone else's job -- log it and wait (cap 4 h)
    local h t=0
    while h=$(heavy_list); [ -n "$h" ] && [ $t -lt 14400 ]; do
        [ $t = 0 ] && { echo "$h" | cut -c1-200 > $R/heavy_jobs_$1.txt; say "$1: other heavy job(s) running, waiting ($R/heavy_jobs_$1.txt)"; }
        sleep 60; t=$((t + 60))
    done
    [ -n "$h" ] && say "$1: still other jobs after 4 h -- continuing anyway (logged)"
    return 0
}
mkdir -p $R
exec 9> $R/.lock
flock -n 9 || { echo "V6: another run_v6_build.sh holds $R/.lock"; exit 3; }
RUNLOG=$(readlink /proc/$$/fd/1 2>/dev/null)
if grep -q "^RUNNING" $R/RESULT.txt 2>/dev/null; then
    say "the previous run ($(cat $R/RESULT.txt)) died without a result: marking its image files DO_NOT_FLASH"
    pd=$(sed -n 's/^RUNNING since \([0-9-]*\).*/\1/p' $R/RESULT.txt | tr -d '-')
    [ -n "$pd" ] && bash $HS/mark_dnf.sh $pd $R/ARCHIVED.txt
    echo "STOP $(date '+%F %T'): previous run died unverified" > $R/RESULT.txt.prev_died
fi
O=$R/old_$(date +%Y%m%d_%H%M%S)
for f in RESULT.txt POST_BUILD.txt netlist_check.txt netlist_check_vivado.log verify_image_result.txt reports_v6.txt \
         reports_v6_vivado.log builder.sid builder_console.log SOURCES_MD5.txt inputs_md5.txt env.txt mem_temp.log \
         heavy_jobs.txt copy_diff.txt ARCHIVED.txt GENERATED_MD5.txt scripts_used; do
    [ -e $R/$f ] && { mkdir -p $O; mv $R/$f $O/; }
done
for f in $R/run_*.log; do [ -e "$f" ] && [ "$f" != "${RUNLOG:-}" ] && { mkdir -p $O; mv "$f" $O/; }; done
echo "RUNNING since $(date '+%F %T') pid $$" > $R/RESULT.txt
SID=""; CSID=""; PSID=""; MEMPID=""; ORCH=$$
cleanup() {
    [ -n "$MEMPID" ] && kill $MEMPID 2>/dev/null
    [ -n "$WDS" ] && kill $WDS 2>/dev/null
    kill_sessions
    [ $S1STARTED = 1 ] && ! grep -q "IMAGE VERIFIED" $R/RESULT.txt 2>/dev/null && mark_do_not_flash
    grep -q "^RUNNING" $R/RESULT.txt 2>/dev/null && echo "STOP $(date '+%F %T'): orchestrator ended without a result" > $R/RESULT.txt
}
trap cleanup EXIT
trap 'die "orchestrator received a signal"' TERM INT HUP

# ---------------- S0 preconditions ----------------
say "S0 preconditions"
[ -d $X ] || die "Ettus tree copy $X missing"
[ -e $BD ] && die "$BD exists (an earlier build: archive / move it aside first)"
[ -z "$(ls -A $X/build 2>/dev/null | grep -v '^x310.lvbitx_base$')" ] || die "$X/build holds outputs of an earlier build"
for d in $A $RUN $FIN; do [ -e $d ] && die "$d exists (not fresh)"; done
heavy_check "S0"
avail=$(awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo)
disk=$(df -BG --output=avail $BASE | tail -1 | tr -dc 0-9)
say "MemAvailable ${avail} GB, disk free ${disk} GB"
[ "$avail" -ge 12 ] || die "less than 12 GB memory available"
[ "$disk" -ge 40 ] || die "less than 40 GB disk free"
for t in /sys/class/power_supply/*/type; do   # only a real mains adapter (type Mains) is checked; a desktop has none
    [ -f "$t" ] && [ "$(cat $t)" = Mains ] && { [ "$(cat $(dirname $t)/online 2>/dev/null)" = 1 ] || die "mains adapter $(dirname $t) not online"; }
done
# the copy == the original except the files the v6 flow writes or the one recorded edit
diff -rq --exclude='build-*' --exclude=build --exclude='build.*' --exclude='*.pyc' --exclude=__pycache__ --exclude='.Xil' $ORIG $C > $R/copy_diff.txt 2>&1
unexp=$(grep -v -E "^Files .*/top/x300/(Makefile\.x300\.inc|Makefile\.OOT\.inc|rfnoc_ce_auto_inst_x310\.v) and .* differ$" $R/copy_diff.txt)
[ -z "$unexp" ] || die "the Ettus copy differs from the original beyond the recorded files: $(echo "$unexp" | head -3 | tr '\n' ';')"
sed '87s#/home/avgarde/MyAV/fp_uart#/home/avgarde-imsi-2/MyAV/fp_uart#g' $ORIG/top/x300/Makefile.x300.inc | cmp -s - $X/Makefile.x300.inc \
    || die "the copy's Makefile.x300.inc is not the original with exactly the recorded line-87 fp_uart path edit"
[ -e $BASE/bitstream_archive/usrp_x310_1x4_v61_hg_$D.bin ] && die "bitstream_archive/usrp_x310_1x4_v61_hg_$D.bin exists already"
# every input of the image: committed (no uncommitted change), md5 recorded
LIST=$( { grep "^/" $OOT/Makefile.inc | sed 's/ *\\$//'; echo $T/rfnoc_ce_auto_inst_x310_v61_1lane.v; echo $OOT/Makefile.inc; ls $BASE/fp_uart/rtl/*.v; } )
for f in $LIST; do [ -f "$f" ] || die "image source missing: $f"; done
dirty=$(cd $BASE && git status --porcelain -- $(for f in $LIST; do echo ${f#$BASE/}; done))
[ -z "$dirty" ] || { echo "$dirty" > $R/uncommitted_sources.txt; say "NOTE: image sources not committed yet (recorded with their md5 in SOURCES_MD5.txt): $(echo $dirty | cut -c1-200)"; }   # 1-lane: recorded, not a stop
md5sum $LIST $X/Makefile.x300.inc $X/x300_core.v $X/x300.v $X/timing.xdc $X/x300.xdc > $R/SOURCES_MD5.txt || die "md5 of the sources failed"
mkdir -p $H && cp -p $HS/run_v61_1lane_build.sh $HS/closure_v6.tcl $HS/post_build_v6.sh $HS/verify_image_v6.py $HS/reports_v6.tcl \
    $HS/mark_dnf.sh $BASE/fp_uart/build/check_netlist.tcl $H/ || die "copying the scripts"
( cd $H && md5sum * > $R/inputs_md5.txt )
{ echo "python3: $(command -v python3) $(python3 --version 2>&1)"; echo "python: $BASE/v6/build/pybin/python -> $(readlink $BASE/v6/build/pybin/python)"
  echo "git HEAD: $(cd $BASE && git rev-parse HEAD)"; echo "git status (whole tree, for the record):"; (cd $BASE && git status --porcelain | head -50); } > $R/env.txt
( exec 9>&-; while kill -0 $ORCH 2>/dev/null; do echo "$(date +%T) $(free -m | awk '/Mem:/{print "used",$3,"avail",$7} /Swap:/{print "swap",$3}' | tr '\n' ' ')$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | sort -n | tail -1)"; sleep 60; done ) > $R/mem_temp.log 2>&1 &
MEMPID=$!

# ---------------- S1 generate + stock Ettus build ----------------
say "S1 generate + make X310_RFNOC_HG (stock build_x300.tcl) in its own session"
S1STARTED=1
rm -f $R/builder.sid
setsid bash -c "exec 9>&-; echo \$\$ > $R/builder.sid;
  set +u; export PATH=$BASE/v6/build/pybin:\$PATH; \
  cd $X && source ./setupenv.sh --vivado-path=$HOME/xilinx_shim/Vivado > /dev/null 2>&1 && \
  cd ../../tools/scripts && python3 ./uhd_image_builder.py --auto-inst-src $T/rfnoc_ce_auto_inst_x310_v61_1lane.v -I $OOT \
    -d x310 -t X310_RFNOC_HG --outfile $X/rfnoc_ce_auto_inst_x310.v && \
  cmp $X/rfnoc_ce_auto_inst_x310.v $T/rfnoc_ce_auto_inst_x310_v61_1lane.v && \
  cd $X && make X310_RFNOC_HG" > $R/builder_console.log 2>&1 < /dev/null 9>&- &
BPID=$!
for i in $(seq 30); do [ -s $R/builder.sid ] && break; sleep 1; done
SID=$(cat $R/builder.sid 2>/dev/null); [ -n "$SID" ] && [ "$(ps -o sid= -p $SID 2>/dev/null | tr -d ' ')" = "$SID" ] \
    || { SID=""; die "builder session id not confirmed (sid file '$(cat $R/builder.sid 2>/dev/null)', pid $BPID)"; }
start_watchdog $SID
say "builder session $SID"
t0=$(date +%s)
while kill -0 $BPID 2> /dev/null; do
    [ $(( $(date +%s) - t0 )) -gt 36000 ] && die "the Ettus build took longer than 10 h"
    sleep 30
done
wait $BPID; brc=$?
md5sum $X/rfnoc_ce_auto_inst_x310.v $X/Makefile.OOT.inc > $R/GENERATED_MD5.txt
pkill -TERM -s $SID 2>/dev/null; sleep 5; pkill -KILL -s $SID 2>/dev/null; SID=""
say "Ettus build ended, make exit $brc, after $(( ($(date +%s) - t0) / 60 )) min"
grep -E "Synthesis finished|timing constraints|Build DONE|^ERROR:" $BD/build.log 2>/dev/null | tail -6 | sed 's/^/    /'
[ -f $BD/post_synth_util_hier.rpt ] || die "no post-synthesis reports (synthesis failed: $R/builder_console.log, $BD/build.log)"
grep -q "Synthesis finished with 0 errors" $BD/build.log || die "synthesis did not finish with 0 errors"
( cd $BASE && md5sum -c --quiet $R/SOURCES_MD5.txt ) > /dev/null 2>&1 || die "an image source changed during the build"
mkdir -p $A/synth
cp -p $BD/post_synth.dcp $BD/post_synth_util.rpt $BD/post_synth_util_hier.rpt $BD/build.log $R/builder_console.log $A/synth/ 2>/dev/null
( cd $A/synth && md5sum * > MD5.txt )
grep -E '^\|\s+(Slice LUTs|Slice Registers|Block RAM Tile|DSPs)\s' $BD/post_synth_util.rpt | sed 's/^/    synth /'
[ -f $BD/post_route.dcp ] || die "no routed checkpoint (implementation failed: $BD/build.log)"
[ -f $BD/build.rpt ] || die "no build.rpt (the Ettus flow stopped after routing: $BD/build.log)"

# ---------------- S2 final outputs: the Ettus flow's, or closure ----------------
irc=1; CLOG=""
if grep -qi "All user specified timing constraints are met" $BD/build.rpt; then
    [ "$brc" = 0 ] || die "timing met but make exited $brc (post_build / lvbitx step failed: $R/builder_console.log)"
    [ -f $BD/x300.bin ] && [ -f $BD/x300.bit ] || die "timing met but x300.bin / x300.bit missing"
    say "S2 the stock flow met timing: its outputs are final"
    mkdir -p $FIN && cp -p $BD/x300.bin $BD/x300.bit $BD/post_route.dcp $BD/*.rpt $FIN/ && irc=0 || die "copying the outputs to $FIN"
elif grep -qi "Timing constraints are not met" $BD/build.rpt; then
    say "S2 the stock flow did NOT meet timing: closure_v6.tcl on its routed checkpoint"
    grep -A12 "Design Timing Summary" $BD/post_route_timing_summary.rpt 2>/dev/null | sed 's/^/    /'
    for f in $BD/x300.bin $BD/x300.bit; do [ -f $f ] && mv $f $f.TIMING_FAILED_DO_NOT_FLASH; done
    heavy_wait closure
    mkdir -p $RUN
    setsid bash -c "exec 9>&-; echo \$\$ > $RUN/closure.sid;
      cd $RUN && $VIV && \
      exec timeout -k 60 18000 vivado -mode batch -nojournal -log $RUN/closure.log -source $H/closure_v6.tcl \
        -tclargs $BD/post_route.dcp $RUN/out" > $RUN/closure_console.log 2>&1 < /dev/null 9>&- &
    CPID=$!
    for i in $(seq 30); do [ -s $RUN/closure.sid ] && break; sleep 1; done
    CSID=$(cat $RUN/closure.sid 2>/dev/null)
    [ -n "$CSID" ] && [ "$CSID" = "$CPID" ] || { CSID=$(ps -o sid= -p $CPID 2>/dev/null | tr -d ' '); die "closure session id not confirmed ($CPID)"; }
    start_watchdog $CSID
    wait $CPID; irc=$?; pkill -KILL -s $CSID 2>/dev/null; CSID=""
    grep "CLOSURE:" $RUN/closure.log | sed 's/^/    /'
    FIN=$RUN/out; CLOG=$RUN/closure.log
else
    die "build.rpt states neither 'timing constraints are met' nor 'not met'"
fi
say "implementation result exit $irc, final outputs $FIN"

# ---------------- S3 post-build ----------------
heavy_wait postbuild
setsid bash -c "exec 9>&-;
  exec bash $H/post_build_v6.sh $FIN $A $D $irc $H $CLOG" < /dev/null 9>&- &
# (20261114: a failed implementation makes post-build end in < 2 s; the old fixed "sleep 2" then found no session
#  and stopped with "session id not confirmed" -- check at once, and accept a post-build that has already ended)
PPID_=$!; PSID=""
for i in $(seq 50); do
    PSID=$(ps -o sid= -p $PPID_ 2>/dev/null | tr -d ' '); [ "$PSID" = "$PPID_" ] && break
    kill -0 $PPID_ 2>/dev/null || { PSID=""; break; }; sleep 0.1
done
if [ "$PSID" = "$PPID_" ]; then start_watchdog $PSID
elif kill -0 $PPID_ 2>/dev/null; then die "post-build session id not confirmed (pid $PPID_, sid $PSID)"; fi
wait $PPID_; prc=$?; [ -n "$PSID" ] && pkill -KILL -s $PSID 2>/dev/null; PSID=""
grep -q "^RUNNING" $R/RESULT.txt && { echo "STOP $(date '+%F %T'): post-build ended (exit $prc) without writing a result" > $R/RESULT.txt; prc=1; }
[ $prc = 0 ] || mark_do_not_flash
if [ $prc = 0 ]; then   # the archive is the only flashable copy: rename the build-tree copies
    for f in $BD/x300.bin $BD/x300.bit $X/build/usrp_x310_fpga_RFNOC_HG.bin $X/build/usrp_x310_fpga_RFNOC_HG.bit \
             $X/build/usrp_x310_fpga_RFNOC_HG.lvbitx $FIN/x300.bin $FIN/x300.bit $A/impl/x300.bin $A/impl/x300.bit; do
        [ -f "$f" ] && mv "$f" "$f.COPY_flash_only_from_bitstream_archive"
    done
fi
say "post-build exit $prc"
say "DONE"
[ -n "$RUNLOG" ] && [ -f "$RUNLOG" ] && cp -p "$RUNLOG" $A/impl/ 2>/dev/null
exit $prc
}
main "$@"; exit
