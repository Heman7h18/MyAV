#!/usr/bin/env bash
# run_v6_host_tests.sh -- offline gate of the v6 host (v6/host/DESIGN.md 9). No USRP is opened. Run on a quiet PC: no
# host, build or other gate running (CONSTRAINTS / HANDOFF 2026-10-28 lesson), it loads all cores for ~30 s (bench).
#   1 build rx_channelize_v6 (-Werror), unit tests normal + ASan/UBSan
#   2 unit: plan, budget, taps == Python model tables (exact) + checksums, parser accept / reject
#   3 replay: every block 7 gate scenario with data (real RTL packets, received through the Ettus crossbar) through the
#     host parser + demux == independent reference on the received packets; also vs the core's own output
#   4 the tap file the block 7 RTL gate loaded == C++ design_taps(0.8137)
#   5 throughput bench (ring + parse + demux, ZMQ, record on NVMe)
#   3b (v6.1, 2026-12-14) replay of the v6.1 wrapper gate's real packets (A6 / A7) in the v6.1 format: none rejected,
#      every W4 dBFS code == the host's code, raw sample index continuous, frame index never back inside a run
#   6 CLI: bad options refused with exit 2 before any device open; good ones pass --check-args
# HOST_OUT=<path>: where step 1 writes rx_channelize_v6 (default: results/<stamp>/work; the deployed binary only when asked)
# Result: results/<stamp>/ALL.txt, last line "ALL EXPECTATIONS MET" or "EXPECTATIONS NOT MET".
set -u
H=$(cd "$(dirname "$0")" && pwd); B=$(cd "$H/../.." && pwd); R=$HOME/miniforge3/envs/rfnoc3
OUT=$H/results/$(date +%Y%m%d_%H%M%S); mkdir -p "$OUT/work"; ALL=$OUT/ALL.txt; np=0; nf=0
say() { echo "$*" | tee -a "$ALL"; }
expect() { if [ "$2" = "$3" ]; then np=$((np+1)); say "  PASS  $1"; else nf=$((nf+1)); say "  FAIL  $1 (exit $3, want $2)"; fi; }
say "v6 host offline gate $(date '+%F %T')  sources md5:"; (cd "$H" && md5sum *.hpp *.cpp tools/*.py) | tee -a "$ALL" > /dev/null
UHDF="-isystem $R/include -L$R/lib -luhd -lboost_system -lzmq -lpthread -Wl,-rpath,$R/lib"

say "1 build"
X=$(realpath -m "${HOST_OUT:-$OUT/work/rx_channelize_v6}"); say "  host binary -> $X (HOST_OUT=$H/rx_channelize_v6 to build the deployed one)"
g++ -std=c++14 -O2 -Wall -Wextra -Werror "$H/rx_channelize_v6.cpp" -o "$X" $UHDF > "$OUT/s1_host.log" 2>&1; expect "build rx_channelize_v6 -Werror" 0 $?
g++ -std=c++14 -O2 -Wall -Wextra -Werror "$H/test_v6_host.cpp" -o "$OUT/work/t" > "$OUT/s1_unit.log" 2>&1; expect "build unit tests -Werror" 0 $?
g++ -std=c++14 -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all "$H/test_v6_host.cpp" -o "$OUT/work/t_san" > "$OUT/s1_san.log" 2>&1; expect "build unit tests ASan + UBSan" 0 $?
g++ -std=c++14 -O2 -Wall -Wextra -Werror "$H/replay_v6.cpp" -o "$OUT/work/replay" > "$OUT/s1_replay.log" 2>&1; expect "build replay" 0 $?
g++ -std=c++14 -O2 -Wall -Wextra -Werror "$H/bench_v6_stream.cpp" -o "$OUT/work/bench" -isystem $R/include -L$R/lib -lzmq -lpthread -Wl,-rpath,$R/lib > "$OUT/s1_bench.log" 2>&1; expect "build bench" 0 $?

say "2 unit"
python3 -I "$H/tools/dump_dbfs.py" "$B" "$OUT/work/dbfs.txt" > "$OUT/s2_dbfs.log" 2>&1; expect "v6.1 dBFS model table written" 0 $?
python3 -I "$H/tools/dump_taps.py" "$B" "$OUT/work/taps.txt" 0.50000000001 0.505 0.51 0.55 0.6 0.66667 0.7 0.765 0.8 0.8137 0.9 0.95 0.99 0.999999 1.0 > "$OUT/s2_dump.log" 2>&1; expect "Python model tables written" 0 $?
"$OUT/work/t" "$OUT/work/taps.txt" "$OUT/work/dbfs.txt" > "$OUT/s2_unit.log" 2>&1; rc=$?; say "    $(tail -1 "$OUT/s2_unit.log")"; expect "unit tests" 0 $rc
"$OUT/work/t_san" "$OUT/work/taps.txt" "$OUT/work/dbfs.txt" > "$OUT/s2_san.log" 2>&1; rc=$?; say "    $(tail -1 "$OUT/s2_san.log")"; expect "unit tests under ASan + UBSan" 0 $rc
grep -q "  FAIL" "$OUT/s2_unit.log"; expect "no FAIL line in the unit log (grep)" 1 $?

say "3 replay of real RTL packets (block 7 gate 20261115_080313)"
D=$B/v6/rtl/noc/results/20261115_080313/s; nrep=0
for scn in $(ls "$D"); do for i in 0 1; do
    lane=$([ $i = 0 ] && echo 0 || echo 2); [ -s "$D/$scn/log_r$i.txt" ] || continue
    ant=$(awk -v l=$lane '$1==1 && $2==l && $3==145 {a=$4} END {print (a==""?l:a)}' "$D/$scn/script.txt")
    "$OUT/work/replay" "$D/$scn/log_r$i.txt" "$ant" 349 "$OUT/work/rp_${scn}_$i" > "$OUT/s3_${scn}_$i.log" 2>&1
    rej=$(sed -n 's/.* rejected \([0-9]*\).*/\1/p' "$OUT/s3_${scn}_$i.log"); acc=$(sed -n 's/.* accepted \([0-9]*\).*/\1/p' "$OUT/s3_${scn}_$i.log")
    [ "$rej" = 0 ] && [ "${acc:-0}" -gt 0 ]; expect "replay $scn lane $lane (antenna $ant): $acc packets accepted, $rej rejected" 0 $?
    python3 -I "$H/tools/replay_ref.py" "$D/$scn/log_r$i.txt" "$OUT/work/rp_${scn}_$i" > "$OUT/s3_${scn}_${i}_ref.log" 2>&1; expect "replay $scn lane $lane: host demux == reference on the received packets" 0 $?
    python3 -I "$H/tools/replay_ref.py" "$D/$scn/log_o$i.txt" "$OUT/work/rp_${scn}_$i" > "$OUT/s3_${scn}_${i}_core.log" 2>&1; rc=$?
    if [ "$scn" = rst ]; then say "  INFO  replay rst lane $lane vs the core's own output: exit $rc (a reset cuts the open packet on the bus side, block 7 DESIGN 2: expected to differ)"
    else expect "replay $scn lane $lane: host demux == reference on the core's own output (nothing lost core -> host)" 0 $rc; fi
    nrep=$((nrep+1))
done; done
[ $nrep -ge 9 ]; expect "replayed $nrep lane captures (block 7 has 9 with data: bp, df, rst, tap on lanes 0 + 2, clr on lane 0)" 0 $?

say "3b replay of real v6.1 RTL packets (v6.1 wrapper gate 20261213_102159, A6 / A7)"
D61=$B/v6/rtl/v61/noc/results/20261213_102159/s; n61=0; raw61=0
for scn in $(ls "$D61"); do for i in 0 1; do
    lane=$([ $i = 0 ] && echo 0 || echo 2); f=$D61/$scn/log_r$i.txt; [ -s "$f" ] || continue
    tot=$(grep -c "^P" "$f"); acc=0; bad=0; back=0; gap=0; rawp=0; chk=0
    # every antenna the script wrote for this lane (a re-arm can change it: scenario mode runs 1 / 2 = antennas 3 / 0)
    for ant in $(awk -v l=$lane '$1==1 && $2==l && $3==145 {print $4}' "$D61/$scn/script.txt" | sort -u) $([ -z "$(awk -v l=$lane '$1==1 && $2==l && $3==145' "$D61/$scn/script.txt")" ] && echo $lane); do
        "$OUT/work/replay" "$f" "$ant" 347 "$OUT/work/r61_${scn}_${i}_$ant" v61 > "$OUT/s3b_${scn}_${i}_$ant.log" 2>&1
        a=$(sed -n 's/.* accepted \([0-9]*\).*/\1/p' "$OUT/s3b_${scn}_${i}_$ant.log"); acc=$((acc + ${a:-0}))
        set -- $(sed -n 's/^V61 raw_pkts \([0-9]*\) raw_samples [0-9]* idx_back \([0-9]*\) raw_gap \([0-9]*\) dbfs_checked \([0-9]*\) dbfs_bad \([0-9]*\)/\1 \2 \3 \4 \5/p' "$OUT/s3b_${scn}_${i}_$ant.log")
        rawp=$((rawp + ${1:-0})); back=$((back + ${2:-0})); gap=$((gap + ${3:-0})); chk=$((chk + ${4:-0})); bad=$((bad + ${5:-0}))
    done
    runs=$(awk -v l=$lane '$1==1 && $2==l && $3==151' "$D61/$scn/script.txt" | wc -l)   # arms of this lane = runs (the index restarts)
    [ "$acc" = "$tot" ] && [ $bad = 0 ] && [ $gap = 0 ] && [ $chk -gt 0 ] && [ $back -le $(( runs > 0 ? runs - 1 : 0 )) ]
    expect "v6.1 replay $scn lane $lane: $acc of $tot packets accepted ($rawp raw), $chk dBFS codes == host ($bad differ), raw gaps $gap, index back $back (<= runs - 1 = $(( runs > 0 ? runs - 1 : 0 )))" 0 $?
    n61=$((n61+1)); raw61=$((raw61 + rawp))
done; done
[ $n61 -ge 9 ] && [ $raw61 -ge 12 ]; expect "v6.1 replay: $n61 lane captures, $raw61 raw packets (scenario mode has 12)" 0 $?

say "4 the RTL gate's tap file"
cat > "$OUT/work/tapcmp.cpp" <<'EOF'
#include "v6_taps.hpp"
#include <cstdio>
#include <cstdlib>
int main(int, char** argv) {
    const v6::Taps h = v6::design_taps(std::atof(argv[2]));
    FILE* f = std::fopen(argv[1], "r"); if (!f) return 2; char b[64]; size_t i = 0, d = 0;
    while (std::fgets(b, sizeof b, f)) { const unsigned v = unsigned(std::strtoul(b, nullptr, 16)); if (i < h.size() && v != (uint32_t(h[i]) & 0x1FFFFFFu)) ++d; ++i; }
    std::printf("RTL tap file %zu values, C++ %zu, %zu differ, checksum %08x\n", i, h.size(), d, v6::tw_checksum(h));
    return (d || i != h.size()) ? 1 : 0;
}
EOF
g++ -std=c++14 -O2 -I"$H" "$OUT/work/tapcmp.cpp" -o "$OUT/work/tapcmp" && "$OUT/work/tapcmp" "$D/tap/taps.hex" 0.8137 > "$OUT/s4_taps.log" 2>&1; rc=$?
say "    $(cat "$OUT/s4_taps.log")"; expect "block 7 RTL tap file == C++ design_taps(0.8137)" 0 $rc

say "5 throughput bench (2 s per case)"
BD=$H/bench_tmp_$$; mkdir -p "$BD"
"$OUT/work/bench" "$BD" 2 > "$OUT/s5_bench.log" 2>&1; rc=$?; rmdir "$BD" 2>/dev/null
sed 's/^/    /' "$OUT/s5_bench.log" | tee -a "$ALL" > /dev/null; expect "bench: every case at >= 1.2 x the need" 0 $rc

say "6 CLI"
i=0
while IFS= read -r a; do
    [ -z "$a" ] && continue; i=$((i+1))
    timeout 10 $X $a > "$OUT/s6_bad_$i.log" 2>&1; rc=$?
    if [ $rc = 2 ] && ! grep -q "device:" "$OUT/s6_bad_$i.log"; then np=$((np+1)); say "  PASS  refused (exit 2, no device): $a"
    else nf=$((nf+1)); say "  FAIL  not refused (exit $rc): $a"; fi
done <<'EOF'
--lanes 4
--lanes 0,0
--lanes x
--bw 99e3
--bw 101e6
--bw 1e6,2e6,3e6
--freq 5e6
--gain 94
--gain -1
--mode xyz
--mode df --lanes 0,2 --freq 446e6,447e6
--mode df --lanes 0,2 --bw 1e6,2e6
--lanes 0,2 --bw 80e6
--lanes 0,1,2,3 --bw 50e6
--fcap 7
--fcap 350
--thr-db 30
--k 4
--tmo 1
--addr 192.168.40
--addr2 192.168.40.2
--zfmt cf64
--zbase 80
--unknown 1
--bw
--pin maybe
--queue-check never
--uhd-defaults no
--restart-max-s 0
--restart-max-s 61
EOF
while IFS= read -r a; do
    [ -z "$a" ] && continue
    timeout 10 $X --check-args $a > "$OUT/s6_ok.log" 2>&1; rc=$?
    expect "accepted with --check-args: $a" 0 $rc
done <<'EOF'
--lanes 0,2 --bw 1e6
--lanes 0 --bw 100e6
--mode mon --lanes 0,2 --bw 72e6,72e6 --oversubscribe
--mode mon --lanes 0,2 --bw 80e6,72e6 --oversubscribe
--lanes 0,2 --bw 1e6 --pin off --queue-check exit --uhd-defaults off --restart-max-s 1
--lanes 0,2 --bw 1e6 --pin on --queue-check off --auto-max 10
--lanes 0,2 --bw 66e6
--lanes 0,2 --bw 80e6 --oversubscribe
--lanes 0,2 --bw 80e6 --addr2 192.168.30.2
--lanes 0,2 --mode mon --freq 446e6,2.4e9 --bw 2e6,20e6 --gain 10,20
--lanes 0,1,2,3 --bw 30e6 --zfmt sc16
--lanes 2 --bw 0.1e6 --fcap 8 --thr-db 0
EOF
python3 -I -c 'import socket,time; s=socket.socket(); s.bind(("127.0.0.1",5591)); s.listen(1); time.sleep(3)' &
sleep 0.5; timeout 10 $X --check-args > "$OUT/s6_clash.log" 2>&1; rc=$?; wait
expect "a ZMQ port in use -> exit 4" 4 $rc

say "RESULT: $np PASS $nf FAIL"
[ $nf = 0 ] && say "ALL EXPECTATIONS MET" || say "EXPECTATIONS NOT MET"
