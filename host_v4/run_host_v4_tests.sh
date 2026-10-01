#!/bin/bash
# run_host_v4_tests.sh -- offline evidence for host v4 (rx_channelize_multi --v4). Local only.
# Touches NO hardware: never runs rx_channelize_multi_v4 against a device.
#   0  packet checker selftest (existing rx_v45_capture) on 13 simulation streams + 3 corrupted copies
#   1  unit tests of v4_reconstruct.hpp (plain and ASan/UBSan)
#   2  bit-exact replay, unpaced and paced (random latency < lag, 3 seeds), + negative controls
#   3  host build + argument validation (only command lines that are REJECTED before device open)
#   4  validation GRC: generate + grcc, committed files current, host-link unit tests, headless smoke,
#      status labels visible (Qt offscreen)
# Logs: host_v4/results/<stamp>/ ; summary in SUMMARY.txt. Exit 0 = every expectation met.
set -u
cd "$(dirname "$0")/.."
ROOT=$PWD; S=v45_simbuild; H=host_v4
OUT=$H/results/$(date +%Y%m%d_%H%M%S); mkdir -p $OUT/work
SUM=$OUT/SUMMARY.txt; bad=0
say() { echo "$*" | tee -a $SUM; }
expect() { # name rc_wanted rc_got
    if [ "$2" = "$3" ]; then say "  PASS  $1"; else say "  FAIL  $1 (exit $3, wanted $2)"; bad=1; fi; }
say "host v4 offline tests, $(date '+%F %T'), tree $(git rev-parse --short HEAD 2>/dev/null)"
say "md5 v4_reconstruct.hpp $(md5sum v4_reconstruct.hpp | cut -c1-8)  rx_channelize_multi.cpp $(md5sum rx_channelize_multi.cpp | cut -c1-8)"
STREAMS=""
for sc in same diff; do for k in 0 1 2 3; do STREAMS="$STREAMS $S/chan_multi/$sc/out$k.txt:$S/chan_multi/$sc/ds$k.txt:$k:"; done; done
for b in 0 1 2 3 4; do STREAMS="$STREAMS $S/lockstep/run_bp$b/gd_out.txt:$S/lockstep/run_bp$b/gd_ds.txt:1:--lenient-short"; done
# (lockstep ran an fcap=1 window, tb_v4_core.v:115; strict short needs a fixed fcap, as on hardware)

say "== 0  packet checker selftest (rx_v45_capture --selftest)"
for s in $STREAMS; do IFS=: read o d a x <<< "$s"
    ./rx_v45_capture --selftest $o --inst $a > $OUT/s0_$(echo $o | tr / _).log 2>&1; expect "selftest $o" 0 $?; done
python3 - $S/chan_multi/same/out0.txt $OUT/work <<'EOF'
import sys
L = open(sys.argv[1]).read().splitlines(); w = sys.argv[2]
open(w + '/neg_marker.txt', 'w').write('\n'.join([L[0].replace('a5', 'a4', 1)] + L[1:]) + '\n')
st = [0] + [i + 1 for i, l in enumerate(L) if l.split()[1] == '1']
open(w + '/neg_droppkt.txt', 'w').write('\n'.join(L[:st[2]] + L[st[3]:]) + '\n')
M = L[:]; del M[st[1] - 2]; open(w + '/neg_short.txt', 'w').write('\n'.join(M) + '\n')
EOF
for n in neg_marker neg_droppkt neg_short; do
    ./rx_v45_capture --selftest $OUT/work/$n.txt --inst 0 > $OUT/s0_$n.log 2>&1; expect "selftest negative control $n must FAIL" 1 $?; done

say "== 1  unit tests"
g++ -std=c++14 -O2 -Wall -Wextra -Werror $H/test_v4_reconstruct.cpp -o $H/test_v4_reconstruct > $OUT/s1_build.log 2>&1; expect "build test_v4_reconstruct (-Wall -Wextra -Werror)" 0 $?
$H/test_v4_reconstruct > $OUT/s1_unit.log 2>&1; expect "unit: $(tail -1 $OUT/s1_unit.log)" 0 $?
g++ -std=c++14 -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all $H/test_v4_reconstruct.cpp -o $OUT/work/t_san > $OUT/s1_san_build.log 2>&1 \
    && $OUT/work/t_san > $OUT/s1_unit_san.log 2>&1; expect "unit under ASan/UBSan: $(tail -1 $OUT/s1_unit_san.log)" 0 $?

say "== 2  bit-exact replay vs the ungated records (chk_host_v4.py)"
P="--lag-ms 4 --lat-max-ms 2.5 --recv-ms 0.5"
rp() { local o=$1 d=$2 a=$3 want=$4; shift 4; local t=$(echo "$o $*" | tr '/ ' '__')
    python3 $H/chk_host_v4.py $o $d $a $H/test_v4_reconstruct $OUT/work "$@" > $OUT/s2_$t.log 2>&1; local rc=$?
    expect "replay $o $* -> $(grep -o 'VERDICT: [A-Z]* ([0-9/]*)' $OUT/s2_$t.log)" $want $rc; }
for s in $STREAMS; do IFS=: read o d a x <<< "$s"; rp $o $d $a 0 $x; done
for seed in 1 2 3; do for s in $STREAMS; do IFS=: read o d a x <<< "$s"; rp $o $d $a 0 $x --paced $seed $P; done; done
say "   negative controls (must FAIL)"
rp $S/chan_multi/same/out0.txt $S/chan_multi/same/ds0.txt 0 1 --paced 1 --lag-ms 4 --lat-max-ms 8 --recv-ms 0.5
rp $S/lockstep/run_bp1/gd_out.txt $S/lockstep/run_bp1/gd_ds.txt 1 1 --lenient-short --paced 1 --lag-ms 4 --lat-max-ms 8 --recv-ms 0.5
rp $S/lockstep/run_bp1/gd_out.txt $S/lockstep/run_bp1/gd_ds.txt 1 1          # strict on an fcap-changing run
python3 - $S/chan_multi/same/out0.txt $OUT/work/w1shift_out0.txt <<'EOF'
import sys
L = open(sys.argv[1]).read().splitlines(); st = [0] + [i + 1 for i, l in enumerate(L) if l.split()[1] == '1']
h, t = L[st[5] + 1].split(); L[st[5] + 1] = format(int(h, 16) + 1, '08x') + ' ' + t
open(sys.argv[2], 'w').write('\n'.join(L) + '\n')
EOF
python3 $H/chk_host_v4.py $OUT/work/w1shift_out0.txt $S/chan_multi/same/ds0.txt 0 $H/test_v4_reconstruct $OUT/work > $OUT/s2_neg_w1shift.log 2>&1
expect "replay negative control: one packet's W1 off by one must FAIL" 1 $?

say "== 3  host build + argument validation (rejected command lines only: exit 2, no device open)"
R=/home/avgarde/miniconda3/envs/rfnoc3
g++ -std=c++14 -O2 -Wall -Wextra rx_channelize_multi.cpp -o rx_channelize_multi_v4 -I$R/include -L$R/lib \
    -luhd -lboost_system -lzmq -lpthread -Wl,-rpath,$R/lib > $OUT/s3_build.log 2>&1; expect "build rx_channelize_multi_v4" 0 $?
grep -E "warning" $OUT/s3_build.log | grep -v "envs/rfnoc3/include" > /dev/null && { say "  FAIL  host build has warnings"; bad=1; }
while IFS= read -r args; do
    [ -z "$args" ] && continue
    ./rx_channelize_multi_v4 $args > $OUT/work/arg.log 2>&1; rc=$?
    grep -q "UHD\|device args" $OUT/work/arg.log && { say "  FAIL  [$args] reached UHD -- must be rejected first"; bad=1; continue; }
    expect "rejected: $args -> $(grep -v '^$' $OUT/work/arg.log | head -1 | sed 's/^ *//' | cut -c1-70)" 2 $rc
done <<'EOF'
--v4 --inst 0,1 --ant 0,2
--v4 --fcap 40
--v4 --fcap 0
--v4 --thresh-db 3
--v4 --thresh-db 30
--v4 --bypass
--v4 --rate 50e3
--v4 --rate 5e6 --ant 0,2,1
--v4 --win-half 5000
--v4 --lag-ms 5
--v4 --meta-port 5556
--v4 --meta-port 5560
--v4 --ant 0,0
--v4 --ant 0,5
--v4 --fcap
--fcap 8
--thresh-db 12 --ant 0,2
--ant 0,2 --inst 0
EOF
say "== 4  validation GRC (chan16_v45_validate): generate, compile, host link + headless flowgraph"
E=/home/avgarde/miniconda3/envs/sdr_env/bin
G=$OUT/work/grc; mkdir -p $G
cp build_chan16_v45_validate.py soak_2stream.grc chan16_voice_decoder_dsd.grc $G/ && mkdir -p $G/host_v4 && cp $H/v45_link_epy.py $G/host_v4/
( cd $G && $E/python build_chan16_v45_validate.py && $E/grcc chan16_v45_validate.grc -o . ) > $OUT/s4_build.log 2>&1
expect "generate + grcc compile" 0 $?
# grcc writes self.connect() lines in a random order each run: compare with those lines sorted
for f in chan16_v45_validate.grc chan16_v45_validate.py chan16_v45_validate_v45_a.py chan16_v45_validate_v45_b.py; do
    python3 - $G/$f $f <<'EOF'
import sys
def norm(p):
    L = open(p).read().splitlines(); c = sorted(l for l in L if l.strip().startswith("self.connect(("))
    return [l for l in L if not l.strip().startswith("self.connect((")] + c
sys.exit(0 if norm(sys.argv[1]) == norm(sys.argv[2]) else 1)
EOF
    expect "committed $f == freshly generated (connection order ignored; else rerun the build script + grcc)" 0 $?; done
$E/python $H/test_v45_link.py > $OUT/s4_link_unit.log 2>&1; expect "host link: $(tail -1 $OUT/s4_link_unit.log)" 0 $?
$E/python $H/test_v45_link.py --smoke $G/chan16_v45_validate.py > $OUT/s4_smoke.log 2>&1; expect "flowgraph headless: $(tail -1 $OUT/s4_smoke.log)" 0 $?
$E/python $H/test_v45_link.py --qt $G/chan16_v45_validate.py > $OUT/s4_qt.log 2>&1; expect "status labels stay visible (Qt offscreen, 1366/1920 px): $(tail -1 $OUT/s4_qt.log)" 0 $?

say "== RESULT: $([ $bad -eq 0 ] && echo 'ALL EXPECTATIONS MET' || echo 'FAILURES -- see above')"
rm -rf $OUT/work
exit $bad
