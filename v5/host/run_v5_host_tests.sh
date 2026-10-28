#!/usr/bin/env bash
# run_v5_host_tests.sh -- offline gate for the v5 host + operator GUI (no USRP is ever opened).
# Local only (HemP / Avgarde Systems), 2026-10-14. Results: v5/host/results/<stamp>/SUMMARY.txt
#  1 rx_channelize_v5 builds with no warning outside the UHD headers (-Wall -Wextra)
#  2 test_v5_host: parser, coherent restart vs a fake device, antenna-switch register trace (-Werror),
#    and again under AddressSanitizer + UndefinedBehaviorSanitizer
#  3 bad command lines exit 2 BEFORE any device open (each must finish in < 2 s with exit 2); valid ones with
#    --check-args exit 0 without opening the device. EVERY host run here carries --check-args, so even a
#    parser regression can never reach uhd::device3::make (review S7)
#  4 a ZMQ port in use exits 4 before any device open (dummy listener on the LAST port bound, proven bound first)
#  5 the committed operator GRC == regenerated, and it compiles (grcc)
#  6 test_v5_gui.py: the real flowgraph (Qt offscreen) against a fake host
#  7 MON / DF window: regenerated == committed, delay self-test, test_mondf_gui.py (system GNU Radio 3.10.12)
#  8 40 MS/s data path (2026-10-28): v4 Recon unit tests (the shared v4_reconstruct.hpp), bench_v5_emit (2 chains x
#    40 MS/s in real time with halts, all-open packet path + P-line limit, old vs new drain) and its negative control
#    (--old: the pre-fix host path must fail to keep up). ~40 s of CPU: run nothing heavy alongside
set -u
# 2026-10-28 review B1: 'expect "...$(tail ...)" 0 $?' tested tail's exit status, not the test's -> always rc=$? first
BASE=$HOME/MyAV; H=$BASE/v5/host; G=$BASE/v5/grc
R=$HOME/miniforge3/envs/rfnoc3; S=$HOME/miniforge3/envs/sdr_env/bin
OUT=$H/results/$(date +%Y%m%d_%H%M%S); mkdir -p $OUT/work; bad=0
say() { echo "$*" | tee -a $OUT/SUMMARY.txt; }
expect() { if [ "$2" = "$3" ]; then say "  PASS  $1"; else say "  FAIL  $1 (want $2, got $3)"; bad=1; fi; }
say "v5 host + GUI offline tests $(date '+%F %T')"
md5sum $H/*.cpp $H/*.hpp $G/*.py $G/*.grc $BASE/v4_reconstruct.hpp $BASE/host_v4/test_v4_reconstruct.cpp $BASE/fp_uart/host/antsw.hpp > $OUT/SOURCES_MD5.txt

# 1
g++ -std=c++14 -O2 -Wall -Wextra $H/rx_channelize_v5.cpp -o $H/rx_channelize_v5 -I$R/include -L$R/lib -luhd -lboost_system \
    -lzmq -lpthread -Wl,-rpath,$R/lib > $OUT/s1_build.log 2>&1; expect "build rx_channelize_v5" 0 $?
w=$(grep -E "warning" $OUT/s1_build.log | grep -vc "envs/rfnoc3/include"); expect "no warnings outside the UHD headers" 0 $w
md5sum $H/rx_channelize_v5 >> $OUT/SOURCES_MD5.txt
# 2
g++ -std=c++14 -O2 -Wall -Wextra -Werror $H/test_v5_host.cpp -o $OUT/work/t > $OUT/s2_build.log 2>&1 && $OUT/work/t > $OUT/s2_unit.log 2>&1
rc=$?; expect "unit tests (-Werror): $(tail -1 $OUT/s2_unit.log)" 0 $rc
g++ -std=c++14 -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all $H/test_v5_host.cpp -o $OUT/work/t_san > $OUT/s2_san_build.log 2>&1 \
    && $OUT/work/t_san > $OUT/s2_san.log 2>&1
rc=$?; expect "unit tests under ASan + UBSan: $(tail -1 $OUT/s2_san.log)" 0 $rc
# 3
i=0
while IFS= read -r args; do
    [ -z "$args" ] && continue; i=$((i+1))
    t0=$(date +%s%N)
    timeout 5 $H/rx_channelize_v5 --check-args $args > $OUT/s3_cli_$i.log 2>&1; rc=$?
    ms=$(( ($(date +%s%N) - t0) / 1000000 ))
    if [ $rc = 2 ] && [ $ms -lt 2000 ] && ! grep -q "device args\|Opening\|X300" $OUT/s3_cli_$i.log; then say "  PASS  refused before device open (exit 2, $ms ms): $args"
    else say "  FAIL  '$args' -> exit $rc in $ms ms"; bad=1; fi
done <<'EOF'
--ant 1,1
--ant 5
--ant 0,2,1,3,0
--ant
--ant 0,x
--rate 50e3
--rate 5e6 --ant 0,1,2
--freq 1e3
--freq 7e9
--gain 40
--thresh-db 3
--fcap 0
--fcap 23
--win-half 5000
--lag-ms 5
--drain-ms 1
--margin-ms 0
--lo-min-ms 500
--secs -1
--zmq-base 5560
--sw-port 5555
--meta-port 5560
--zmq-base 80
--foo
--rate abc
--fcap 2.5
--fcap 1e12
--devargs master_clock_rate=184.32e6
--devargs num_recv_frames=256,addr=192.168.10.3
--sargs block_id=0/DDC_0
--x-port 5555
--x-port 99999
--lag-ms 1000 --max-gap-s 0.5
--addr 192.168.40
--addr 192.168.40.256
--addr usrp.local
--addr
--rate 70e6 --ant 0
--rate 6e6 --ant 0,2
--rate 50e6 --ant 0,2 --addr 192.168.40.2 --link 1g
--rate 66.67e6 --ant 0,2 --addr 192.168.40.2
--link 5g
--mode scan
--mode
--rate 57.2e6 --ant 0,2 --addr 192.168.40.2
--lag-ms -5
--devargs recv_frame_size=1000
EOF
for args in "" "--ant 0,2 --rate 1e6 --freq 2.4e9 --gain 10 --thresh-db 12" "--ant 0,1,2,3 --rate 2e6 --devargs num_recv_frames=512 --sargs spp=364" "--ant 0 --x-port 5555" "--ant 0,2 --addr 192.168.40.2" "--ant 0 --rate 66.67e6 --addr 192.168.40.2" "--ant 0,2 --rate 50e6 --addr 192.168.40.2" "--ant 0,2 --rate 50e6 --link 10g" "--ant 0,2 --mode mon" "--ant 0,2 --mode df --freq 446.10625e6 --rate 200e3" "--ant 0,2 --rate 40e6 --addr 192.168.40.2 --lag-ms 20 --devargs recv_frame_size=1472"; do
    # own ports (65xx): a live host on the default ports must not turn a valid case into exit 4
    timeout 5 $H/rx_channelize_v5 --check-args --zmq-base 6555 --meta-port 6561 --ctl-port 6560 --sw-port 6570 --x-port 6559 $args > $OUT/s3_ok.log 2>&1; rc=$?
    if [ $rc = 0 ] && grep -q "no device opened" $OUT/s3_ok.log; then say "  PASS  valid options accepted, no device opened: '$args'"
    else say "  FAIL  valid '$args' -> exit $rc"; bad=1; fi
done
# 4
rm -f $OUT/work/bound
( $S/python - "$OUT/work/bound" <<'PY' &
import sys, zmq, time
c = zmq.Context(); s = c.socket(zmq.REP); s.bind("tcp://127.0.0.1:7570"); open(sys.argv[1], "w").close(); time.sleep(6)
PY
)
for k in $(seq 50); do [ -e $OUT/work/bound ] && break; sleep 0.1; done
[ -e $OUT/work/bound ] || { say "  FAIL  dummy listener on 7570 not bound: clash test not run"; bad=1; }
timeout 5 $H/rx_channelize_v5 --check-args --zmq-base 7555 --meta-port 7561 --ctl-port 7560 --sw-port 7570 --x-port 7559 > $OUT/s4_clash.log 2>&1; rc=$?
expect "antenna port 7570 in use -> exit 4 before any device open" 4 $rc
grep -q "device args\|=== rx_channelize_v5" $OUT/s4_clash.log && { say "  FAIL  the clash run got past the binds"; bad=1; }
wait
# 5
cp $G/chan16_v5_operator.grc $OUT/work/committed.grc
$S/python $G/build_chan16_v5_operator.py > $OUT/s5_gen.log 2>&1
cmp -s $OUT/work/committed.grc $G/chan16_v5_operator.grc; expect "committed chan16_v5_operator.grc == regenerated" 0 $?
$S/grcc $G/chan16_v5_operator.grc -o $G > $OUT/s5_grcc.log 2>&1; expect "grcc compiles chan16_v5_operator.grc" 0 $?
# 6
( cd $G && timeout 180 $S/python test_v5_gui.py > $OUT/s6_gui.log 2>&1 ); rc=$?
grep -E "PASS|FAIL" $OUT/s6_gui.log | sed 's/^/      /' >> $OUT/SUMMARY.txt
expect "GUI test: $(tail -1 $OUT/s6_gui.log)" 0 $rc
# 7 (2026-10-28) MON / DF window, system GNU Radio 3.10.12: committed .grc == regenerated, delay self-test, GUI test
cp $G/chan16_v5_mondf.grc $OUT/work/mondf_committed.grc
/usr/bin/python3 $G/build_chan16_v5_mondf.py > $OUT/s7_gen.log 2>&1; expect "build_chan16_v5_mondf.py + grcc" 0 $?
cmp -s $OUT/work/mondf_committed.grc $G/chan16_v5_mondf.grc; expect "committed chan16_v5_mondf.grc == regenerated" 0 $?
/usr/bin/python3 $G/v5_tdelay_epy.py > $OUT/s7_tdelay.log 2>&1; rc=$?; expect "B vs A delay self-test: $(tail -1 $OUT/s7_tdelay.log)" 0 $rc
( cd $G && timeout 240 /usr/bin/python3 test_mondf_gui.py > $OUT/s7_gui.log 2>&1 ); rc=$?
grep -E "PASS|FAIL" $OUT/s7_gui.log | sed 's/^/      /' >> $OUT/SUMMARY.txt
expect "MON/DF GUI test: $(tail -1 $OUT/s7_gui.log)" 0 $rc
# 8 (2026-10-28) 40 MS/s data path
g++ -std=c++14 -O2 -Wall -Wextra -Werror $BASE/host_v4/test_v4_reconstruct.cpp -o $OUT/work/t4 > $OUT/s8_v4_build.log 2>&1 && $OUT/work/t4 > $OUT/s8_v4_unit.log 2>&1
rc=$?; expect "v4 Recon unit tests (shared header): $(tail -1 $OUT/s8_v4_unit.log)" 0 $rc
g++ -std=c++14 -O2 -Wall -Wextra -Werror $H/bench_v5_emit.cpp -o $OUT/work/bench -I$R/include -L$R/lib -lzmq -lpthread -Wl,-rpath,$R/lib > $OUT/s8_bench_build.log 2>&1
expect "bench_v5_emit builds (-Werror)" 0 $?
timeout 300 $OUT/work/bench --secs 10 --io 2 > $OUT/s8_bench.log 2>&1; rc=$?
grep -E "PASS|FAIL|frames:|chain [01]:|subscribers|metadata" $OUT/s8_bench.log | sed 's/^/      /' >> $OUT/SUMMARY.txt
expect "bench_v5_emit (2 x 40 MS/s): $(tail -1 $OUT/s8_bench.log)" 0 $rc
# negative control: the pre-2026-10-28 emit + unbounded tick under the same load must FAIL to keep up (exit 0 = it failed)
timeout 120 $OUT/work/bench --secs 5 --io 2 --old > $OUT/s8_bench_old.log 2>&1; rc=$?
grep -E "chain [01]:|negative control" $OUT/s8_bench_old.log | sed 's/^/      /' >> $OUT/SUMMARY.txt
expect "negative control: the old host path does not keep up at 40 MS/s" 0 $rc
say "== RESULT: $([ $bad = 0 ] && echo 'ALL EXPECTATIONS MET' || echo 'FAILED')"
exit $bad
