#!/bin/bash
# v6 block 6 -- gate: sync release (v6_sync_lane + v6_sync_ctrl, with v6_resampler and v6_chan_top in every lane).
# Contract: DESIGN.md rev 4. Bench: tb/tb_sync.v (4 lanes + controller, script driven); scenarios + checker:
# model/gen_sync.py (expected core input = 128 zeros + the bit-exact block 5 model of the samples the time gate must
# pass; release clocks from first principles; flags, guards, core reset count, packet headers).
#   1  compile: GATING 1 and GATING 0 snapshots + every mutant, no warning in a block 6 file
#   2  every scenario at GATING 1 (28) and at GATING 0 (26: pkt and bp need the gate); each RESULT PASS
#   3  cadence: df4 at 5 input cadences -> each run PASS; GATING 0 core output identical across all 5 (per lane);
#      GATING 1 identical across lanes inside each run where the lanes share a cadence. INFO: GATING 1 across
#      different cadences (the detector's clock-timed decisions, block 4 finding 3 -- README finding)
#   4  restart: old streams of 5 different lengths (seeds) at GATING 0 and 1 -> new runs identical across lanes;
#      the same restart at 3 cadences -> GATING 0 output identical across cadences
#   5  mutants: each must FAIL its scenario with a real check (not a crash, not only a timeout)
#   6  OOC at 214.286 MHz, every port timed: v6_sync_group (NL 4 lanes = sync lane + resampler + core, + controller)
#   7  DF arm skew (tb/tb_dfx.v, model/gen_dfx.py): arms 0 / 777 / 2,000 clocks apart -> identical packets; negative
#      control DET_START_AT_RELEASE 0 must fail (runs before the OOC step in the script)
#   bash scripts/run_sync.sh [noooc]
set -u
F=$(cd "$(dirname "$0")/.." && pwd)
PY=$HOME/miniforge3/envs/sdr_env/bin/python
source $HOME/xilinx_shim/Vivado/2018.3/settings64.sh >/dev/null 2>&1
command -v xvlog >/dev/null || { echo "xvlog not found (Vivado shim)"; exit 2; }
STAMP=$(date +%Y%m%d_%H%M%S); RES=$F/results/$STAMP; B=$F/build; mkdir -p $RES
ALL=$RES/ALL.txt; pass=0; fail=0
note() { echo "$*" | tee -a $ALL; }
ok()   { pass=$((pass+1)); note "PASS  $*"; }
bad()  { fail=$((fail+1)); note "FAIL  $*"; }
G="$PY -I $F/model/gen_sync.py"
note "v6 block 6 gate $STAMP"
for f in $B/runscn.sh $F/src/v6_sync_lane.v $F/src/v6_sync_ctrl.v $F/src/v6_lane.v $F/src/v6_sync_group.v $F/tb/tb_sync.v $F/model/gen_sync.py $F/tb/tb_dfx.v $F/model/gen_dfx.py \
         $F/../resamp/src/v6_resampler.v $F/../resamp/model/resamp_model.py $F/../core/src/v6_chan_top.v \
         $F/../gate/src/v6_chan_activity_det.v $F/../gate/src/v6_chan_pkt_gate.v $F/../pfb/src/v6_pfb_2x.v; do
  note "md5 $(basename $f) $(md5sum < $f | cut -c1-32)"; done

# ---------------------------------------------------------------- 1. compile + mutants
SL=$F/src/v6_sync_lane.v; SC=$F/src/v6_sync_ctrl.v; Q="'"
MD=$B/mut; mkdir -p $MD
mut() {  # name file sed-args...  -> $MD/<name>.v (the mutated copy of that file)
  local n=$1 f=$2; shift 2
  sed "$@" $f > $MD/$n.v; cmp -s $f $MD/$n.v && bad "mutant $n: sed did not apply"; }
# lane
mut noended  $SL -e 's/wire        dec    = gate_open | (~ended \& ge);/wire        dec    = gate_open | ge;/'
mut noflush  $SL -e 's/go <= 1.b1; zcnt <= 8.d128;/go <= 1'"$Q"'b1; zcnt <= 8'"$Q"'d0;/'
mut nosoft   $SL -e 's/    core_rst   <= arm_a | wr_soft | ce_rst;/    core_rst   <= arm_a | ce_rst;/'
mut settle0  $SL -e 's/wire       settled  = scnt\[SETTLE_LOG2\] \& ~in_reset;/wire       settled  = ~in_reset;/'
mut noldhold $SL -e 's/assign rs_valid = i_ne \& h_pass \& ~hold3 \& ~ldp;/assign rs_valid = i_ne \& h_pass \& ~hold3;/' \
                 -e 's/(h_pass ? (rs_ready \& ~ldp) : 1.b1)/(h_pass ? rs_ready : 1'"$Q"'b1)/'
mut noquiet  $SL -e 's/\& (state == IDLE) \& quiet;/\& (state == IDLE);/'
mut anystate $SL -e 's/\& (state == IDLE) \& quiet;/\& quiet;/'
mut nolate   $SL -e 's/late <= ~st_ready;/late <= 1'"$Q"'b0;/'
mut notimeerr $SL -e 's/end else if (!h_ht || h_time != t_exp) begin/end else if (1'"$Q"'b0) begin/'
mut tgt      $SL -e 's/wire        ge     = h_ht \& (h_time >= t_start_l);/wire        ge     = h_ht \& (h_time > t_start_l);/'
mut rdynoset $SL -e 's/assign st_ready = (state == ARMED) \& (lvl != 12.d0) \& settled;/assign st_ready = (state == ARMED) \& (lvl != 12'"$Q"'d0);/'
mut nostale  $SL -e 's/stale_pkts  <= stale_pkts  + 16.d1;/stale_pkts  <= stale_pkts;/'
mut nosclr   $SL -e 's/wire sclr_brk = in_sof_clr \& (state != IDLE);/wire sclr_brk = 1'"$Q"'b0;/'
mut nosof    $SL -e 's/    else if (i_pop)          sof <= h_last;/    else if (i_pop)          sof <= 1'"$Q"'b1;/'
mut nohflush $SL -e 's/    if (ce_rst | arm_a | halt_a | wr_any) begin/    if (ce_rst) begin/'
mut fullfill $SL -e 's/assign st_fill  = (state == ARMED) \& (lvl\[11:10\] != 2.b00);/assign st_fill  = (state == ARMED) \& lvl[11];/'
# lane: review cycle 1 negative controls
mut gatearmed $SL -e 's/wire        ge     = h_ht \& (h_time >= t_start_l);/wire        ge     = 1'"$Q"'b1;/'
mut noarmrst $SL -e 's/    core_rst   <= arm_a | wr_soft | ce_rst;/    core_rst   <= wr_soft | ce_rst;/'
mut armhalt  $SL -e 's/wire arm_a   = arm \& ~wr_any \& ~halt \& (state == IDLE) \& quiet;/wire arm_a   = arm \& ~wr_any \& (state == IDLE) \& quiet;/'
mut nodrain  $SL -e 's/    if (state != IDLE || core_out_valid || ce_rst) qcnt <= 0;/    if (state != IDLE || ce_rst) qcnt <= 0;/'
mut noghold  $SL -e 's/wire        feed_ok = go \& settled \& ~gate_hold \& (state == RUN)/wire        feed_ok = go \& settled \& (state == RUN)/'
mut nohtchk  $SL -e 's/end else if (!h_ht || h_time != t_exp) begin/end else if (h_time != t_exp) begin/'
mut nosofclr $SL -e 's/    if (ce_rst | in_sof_clr) sof <= 1.b1;/    if (ce_rst) sof <= 1'"$Q"'b1;/'
mut nosat    $SL -e 's/begin if (stale_pkts  != 16.hFFFF) stale_pkts  <= stale_pkts  + 16.d1; end/begin stale_pkts  <= stale_pkts  + 16'"$Q"'d1; end/'
mut noskip   $F/src/v6_lane.v -e 's/.SKIP_FRAMES(FLUSH_FRAMES),$/.SKIP_FRAMES(0),/'
# controller
mut tmoarm   $SC -e 's/if (!any_r\[i\] || !armed\[i\] || rel\[i\]) tc\[i\] <= 20.d0;/if (!armed[i] || rel[i]) tc[i] <= 20'"$Q"'d0;/' \
                 -e 's/(any_r\[ci\] \& (tc\[ci\] == tmo_m2))/(tc[ci] == tmo_m2)/'
mut tmolane0 $SC -e 's/any_r\[i\]  <= ~arm_ok\[i\] \& ((G\[i\] \& ready) != {NL{1.b0}});/any_r[i]  <= ready[0];/'
mut relany   $SC -e 's/        rel\[ci\] = rel\[ci\] \& armed\[ci\] \& ~rel_r\[ci\];/        rel[ci] = rel[ci] \& ~rel_r[ci];/'
mut kwin1    $SC -e 's/(kc\[ci\] == kc_m2)/(kc[ci] == kc_m2 + 4'"$Q"'d1)/'
mut noclamp  $SC -e 's/wire \[3:0\]  kc_lim = (k_in < 4.d5) ? 4.d5 : (k_in > 4.d10) ? 4.d10 : k_in;/wire [3:0]  kc_lim = k_in;/'
mut nomiss   $SC -e 's/if (rel_r\[i\] \&\& armed\[i\] \&\& ((G\[i\] \& ~armed) != {NL{1.b0}})) member_missing\[i\] <= 1.b1;/if (1'"$Q"'b0) member_missing[i] <= 1'"$Q"'b1;/'
mut noasym   $SC -e 's/if (G\[i\]\[j\] \&\& armed\[j\] \&\& G\[j\] != G\[i\]) mask_err\[i\] <= 1.b1;/if (1'"$Q"'b0) mask_err[i] <= 1'"$Q"'b1;/'
mut nofill   $SC -e 's/ | fill_r\[ci\]);/);/'
mut noself   $SC -e 's/G\[i\] <= gmask\[4\*i +: NL\] | (1 << i);/G[i] <= gmask[4*i +: NL];/'
mut selfonly $SC -e 's/rel\[ci\] = rel\[ci\] | (trig\[cj\] \& G\[cj\]\[ci\]);/rel[ci] = rel[ci] | (trig[cj] \& (ci == cj));/'
mut nokrecheck $SC -e 's/((G\[ci\] \& ~armed) == {NL{1.b0}}) \& (kc\[ci\] == kc_m2)/(kc[ci] == kc_m2)/'
mut relcomb  $SC -e 's/assign release_out = rel_r;/assign release_out = rel;/'
mut missdec  $SC -e 's/if (rel_r\[i\] \&\& armed\[i\] \&\& ((G\[i\] \& ~armed)/if (rel[i] \&\& armed[i] \&\& ((G[i] \& ~armed)/'
mut nopend   $SC -e 's/trig\[ci\] = armed\[ci\] \& ~rel_r\[ci\] \& (/trig[ci] = armed[ci] \& (/' -e 's/rel\[ci\] = rel\[ci\] \& armed\[ci\] \& ~rel_r\[ci\];/rel[ci] = rel[ci] \& armed[ci];/'
mut tmoclamp1 $SC -e 's/wire \[19:0\] tmo    = (tmo_in < 20.d2) ? 20.d2 : tmo_in;/wire [19:0] tmo    = tmo_in;/'
mut noarmclr $SC -e 's/<= ~arm_ok\[i\] \& (/<= (/g'
# mutant -> the scenario that must catch it
declare -A MS=( [noended]=eob [noflush]=df [nosoft]=wsoft [settle0]=arms [noldhold]=early [noquiet]=arms
  [anystate]=arms [nolate]=tmo1 [notimeerr]=eob [tgt]=tedge [rdynoset]=arms [nostale]=monstale
  [nosclr]=sclr [nosof]=midpkt [nohflush]=restart [fullfill]=fill
  [gatearmed]=df [noarmrst]=restart [armhalt]=arms [nodrain]=qdrain [noghold]=bp [nohtchk]=eob [nosofclr]=sclr2
  [nosat]=sat [noskip]=restart
  [tmoarm]=idle [tmolane0]=tmo2 [relany]=monstale [kwin1]=df [noclamp]=kclamp [nomiss]=mmiss [noasym]=mask
  [nofill]=fill [noself]=mask [selfonly]=masym [nokrecheck]=khalt [noarmclr]=armfill
  [relcomb]=df [missdec]=khalt2 [nopend]=fill [tmoclamp1]=tmoclamp )
MUTS="noended noflush nosoft settle0 noldhold noquiet anystate nolate notimeerr tgt rdynoset nostale nosclr nosof
      nohflush fullfill gatearmed noarmrst armhalt nodrain noghold nohtchk nosofclr nosat noskip
      tmoarm tmolane0 relany kwin1 noclamp nomiss noasym nofill noself selfonly nokrecheck noarmclr
      relcomb missdec nopend tmoclamp1"
DEF_L=$F/src/v6_sync_lane.v; DEF_C=$F/src/v6_sync_ctrl.v; DEF_V=$F/src/v6_lane.v; GRP=$F/src/v6_sync_group.v
RSV=$F/../resamp/src/v6_resampler.v; LANE="$DEF_V $GRP"
cerr=""
bash $B/comp.sh g1 1 || cerr="$cerr g1"
bash $B/comp.sh g0 0 || cerr="$cerr g0"
nm=0
for m in $MUTS; do
  if   grep -q "^module v6_sync_lane" $MD/$m.v; then src="$MD/$m.v $DEF_C $LANE $RSV"
  elif grep -q "^module v6_lane" $MD/$m.v;      then src="$DEF_L $DEF_C $MD/$m.v $GRP $RSV"
  else                                               src="$DEF_L $MD/$m.v $LANE $RSV"; fi
  bash $B/comp.sh m_$m 1 $src || cerr="$cerr m_$m"; nm=$((nm+1))
done
nw=$(grep -h "^WARNING" $B/xvlog_g1.log $B/xelab_g1.log | grep -c "v6_sync_lane\|v6_sync_ctrl\|v6_lane\|v6_sync_group\|tb_sync\|v6_chan_activity_det\|v6_chan_top")
[ -z "$cerr" ] && [ "$nw" = 0 ] && ok "compile: GATING 1 + GATING 0 benches and $nm mutants build, no warning in a block 6 file" \
  || bad "compile:$cerr; warnings in block 6 files $nw"

# run directory helpers: gen <dir> <scn> [gen args]; run <snapshot> <dir>
gen() { local d=$1 s=$2; shift 2; rm -rf $d; $G gen --scn $s --dir $d "$@" > /dev/null || bad "gen $s ($d)"; }
run() { bash $B/runscn.sh $1 $2; }
res() { grep -q "^RESULT PASS" $1/check.txt 2>/dev/null; }
par() { xargs -P 2 -I{} bash -c "$1" _ {}; }

# ---------------------------------------------------------------- 2. every scenario at GATING 1 and GATING 0
SCNS="df df4 fill idle mon monstale mon2 mask mmiss kcancel kintmo relhalt arms restart eob hard early bp midpkt pkt wsoft
      sclr tedge kclamp tmo0 tmo1 tmo2 tmo3 khalt khalt2 masym qdrain armfill sclr2 sclr3 tmoclamp sat"
for s in $SCNS; do gen $RES/s1/$s $s; done
# GATING 0 has no packet gate: the scenarios that need its back-pressure / packets are GATING 1 only (pkt, bp, qdrain);
# sat (65,600 packets, a counter test with nothing GATING-specific) runs once
for s in $SCNS; do case $s in pkt|bp|qdrain|sat) ;; *) gen $RES/s0/$s $s;; esac; done
ls -d $RES/s1/*/ | par "bash $B/runscn.sh g1 {}"
ls -d $RES/s0/*/ | par "bash $B/runscn.sh g0 {}"
for gt in 1 0; do
  n=0; nc=0; badl=""
  for d in $RES/s$gt/*/; do n=$((n+1)); nc=$((nc + $(grep -c '^PASS' $d/check.txt))); res $d || badl="$badl $(basename $d): $(grep '^FAIL' $d/check.txt | head -2 | cut -c1-160 | tr '\n' ';')"; done
  [ -z "$badl" ] && ok "GATING $gt: all $n scenarios PASS ($nc checks: core input exact or prefix, vita_first, drops, guards incl. no core input in reset / settle / PFB tap config, release clocks, flags, core reset count, tap load, timing, identical output across DF lanes$( [ $gt = 1 ] && echo ', packet headers'))" \
    || bad "GATING $gt:$badl"
done

# ---------------------------------------------------------------- 3. cadence
CADS="1,1,1,1 1,2,3,4 2,2,2,2 4,1,3,2 3,3,3,3"
for c in $CADS; do for gt in 0 1; do gen $RES/cad$gt/${c//,/} df4 --cad $c; done; done
ls -d $RES/cad0/*/ | par "bash $B/runscn.sh g0 {}"
ls -d $RES/cad1/*/ | par "bash $B/runscn.sh g1 {}"
cb=""; for d in $RES/cad0/*/; do res $d || cb="$cb $(basename $d)"; done
same=1; for l in 0 1 2 3; do $G cmp --lane $l $RES/cad0/*/ >> $RES/cad0_cmp.txt || same=0; done
# the cadence took effect per lane: the run length follows the slowest lane (1111 < 2222 < 3333 < 1234 = 4132) and
# inside 1234 / 4132 the hold FIFO's peak level falls strictly as the lane's cadence rises
cadok=$($PY -I - $RES/cad0 <<'PYEOF'
import sys, re
d = sys.argv[1]
def rd(c):
    t = open('%s/%s/sim.log' % (d, c)).read()
    end = int(re.search(r'SYNC END \S+ (\d+)', t).group(1)) if re.search(r'SYNC END \S+ (\d+)', t) else -1
    lm = {int(m.group(1)): int(m.group(2)) for m in re.finditer(r'SYNC LANE (\d) .*?lvl_max (\d+)', t)}
    return end, lm
e = {c: rd(c) for c in ('1111', '2222', '3333', '1234', '4132')}
ok = e['1111'][0] < e['2222'][0] < e['3333'][0] < e['1234'][0] == e['4132'][0]
for c in ('1234', '4132'):
    order = sorted(range(4), key=lambda l: int(c[l]))
    lv = [e[c][1].get(l, -1) for l in order]
    ok = ok and all(a > b for a, b in zip(lv, lv[1:]))
print('%d ends %s; lvl_max 1234 %s 4132 %s' % (ok, [e[c][0] for c in e], [e['1234'][1].get(l) for l in range(4)],
                                                [e['4132'][1].get(l) for l in range(4)]))
PYEOF
)
[ -z "$cb" ] && [ $same = 1 ] && [ "${cadok:0:1}" = 1 ] \
  && ok "cadence, GATING 0: df4 at 5 cadences ($CADS) all PASS; core output of every lane identical across the 5 runs ($(head -1 $RES/cad0_cmp.txt | grep -o '\[.*\]')); cadence effective per lane (${cadok:2})" \
  || bad "cadence GATING 0: failing runs '$cb', cross-run identical $same, cadence evidence '$cadok'"
c1=""; for c in 1111 2222 3333; do res $RES/cad1/$c || c1="$c1 $c"; done
[ -z "$c1" ] && ok "cadence, GATING 1: lanes sharing a cadence (1,1,1,1 / 2,2,2,2 / 3,3,3,3) give identical packets (data + tlast + tuser, headers per lane) in each run" \
  || bad "cadence GATING 1 equal-cadence runs failing:$c1"
note "INFO  GATING 1 across cadences (README finding): $(for c in 1234 4132; do printf '%s: %s; ' $c "$(grep -o 'same_out[^(]*([^)]*' $RES/cad1/$c/check.txt | head -1)"; done)"

# ---------------------------------------------------------------- 4. restart: old streams of different lengths, cadences
for sd in 1 2 3 4 5; do gen $RES/rs0/s$sd restart --seed $sd; gen $RES/rs1/s$sd restart --seed $sd; done
gen $RES/rs0/zero restart --seed 6 --old zero; gen $RES/rs1/zero restart --seed 6 --old zero
for c in 1,1,1,1 3,1,2,1 2,1,4,1 4,1,3,1 1,1,3,1; do gen $RES/rsc/${c//,/} restart --cad $c --seed 2; done
ls -d $RES/rs0/*/ $RES/rsc/*/ | par "bash $B/runscn.sh g0 {}"
ls -d $RES/rs1/*/ | par "bash $B/runscn.sh g1 {}"
rb=""; for d in $RES/rs0/*/ $RES/rs1/*/ $RES/rsc/*/; do res $d || rb="$rb ${d#$RES/}"; done
same=1; for l in 0 2; do $G cmp --lane $l $RES/rsc/*/ >> $RES/rsc_cmp.txt || same=0; done
[ -z "$rb" ] && [ $same = 1 ] \
  && ok "restart: halted mid-stream after old streams of 5 lengths (seeds 1-5; content and length differ per lane, mod 8 and mod 2048) and once with old zeros, drained, re-armed -> new run identical across lanes at GATING 0 (from the first frame with a new sample) and 1 (packets + detector state); the same restart at 5 cadences -> GATING 0 output identical across cadences (lanes 0, 2)" \
  || bad "restart: failing '$rb', cross-cadence identical $same"

# ---------------------------------------------------------------- 4b. other DDC N and resampler r (GATING 1)
gen $RES/var/n2 df --n 2; gen $RES/var/r070 df --r 0.70; gen $RES/var/r100 df --r 1.0; gen $RES/var/n7r090 df --n 7 --r 0.90
ls -d $RES/var/*/ | par "bash $B/runscn.sh g1 {}"
vb=""; for d in $RES/var/*/; do res $d || vb="$vb $(basename $d)"; done
[ -z "$vb" ] && ok "DF pair at DDC N 2 / 7 and resampler r 0.70 / 0.90 / 1.0 (default N 3, r 0.8137): all PASS" || bad "N / r variants failing:$vb"

# ---------------------------------------------------------------- 5. mutants must FAIL
for m in $MUTS; do gen $RES/mut/$m ${MS[$m]}; done
for m in $MUTS; do echo "m_$m $RES/mut/$m"; done | xargs -P 2 -L 1 bash -c 'bash '$B'/runscn.sh $0 $1'
missed=""; nmc=0
for m in $MUTS; do
  d=$RES/mut/$m
  # caught = the checker ran to its verdict, the verdict is FAIL, and at least one FAIL is a real check (not 'finish')
  if grep -q "^RESULT FAIL" $d/check.txt && grep "^FAIL" $d/check.txt | grep -vq "^FAIL finish"; then
    nmc=$((nmc+1)); note "      mutant $m (${MS[$m]}): $(grep '^FAIL' $d/check.txt | grep -v '^FAIL finish' | head -1 | cut -c1-150)"
  else missed="$missed $m"; fi
done
[ -z "$missed" ] && ok "mutants: all $nmc caught by a real check failure in their scenario" || bad "mutants NOT caught:$missed"
# a bare 1-clock in_sof_clr with a packet in flight must FAIL (why the wrapper holds it, block 7)
gen $RES/mut/sclr3p sclr3p; bash $B/runscn.sh g1 $RES/mut/sclr3p
grep -q "^RESULT FAIL" $RES/mut/sclr3p/check.txt && grep "^FAIL" $RES/mut/sclr3p/check.txt | grep -vq "^FAIL finish" \
  && ok "negative control: a 1-clock in_sof_clr while a packet is still arriving -> $(grep '^FAIL' $RES/mut/sclr3p/check.txt | head -1 | cut -c1-150)" \
  || bad "negative control sclr3p did NOT fail"
# the design's restart negative control: no flush, GATING 0 -> the new runs differ across lanes (same_out FAILS)
bash $B/comp.sh m0_noflush 0 $MD/noflush.v $DEF_C $LANE $RSV || bad "compile m0_noflush"
gen $RES/mut/noflush_rs0 restart --seed 3; bash $B/runscn.sh m0_noflush $RES/mut/noflush_rs0
grep -q "^FAIL same_out" $RES/mut/noflush_rs0/check.txt \
  && ok "negative control: no restart flush at GATING 0 -> new-run output differs across lanes ($(grep '^FAIL same_out' $RES/mut/noflush_rs0/check.txt | cut -c1-120))" \
  || bad "negative control: no restart flush at GATING 0 did NOT fail same_out"


# ---------------------------------------------------------------- 7. DF arm skew (identical input, arms apart)
# the host writes the four arms one after another: the lanes must still send identical packets (the detector and its
# tick start on the common release, DET_START_AT_RELEASE 1 in v6_lane). Detector hang 8 ticks (tb/tb_dfx.v) so a
# channel closes inside the run. Negative control: the detector started at the arm (parameter 0) must FAIL same_out.
bash $B/comp_dfx.sh dfx 1 || bad "compile dfx"
sed 's/\.DET_START_AT_RELEASE(1)/.DET_START_AT_RELEASE(0)/' $F/src/v6_lane.v > $RES/v6_lane_detarm.v
cmp -s $RES/v6_lane_detarm.v $F/src/v6_lane.v && bad "dfx negative control: v6_lane.v has no DET_START_AT_RELEASE(1)"
bash $B/comp_dfx.sh dfx_m 1 $F/src/v6_sync_lane.v $F/src/v6_sync_ctrl.v $RES/v6_lane_detarm.v $F/src/v6_sync_group.v \
  $F/../resamp/src/v6_resampler.v || bad "compile dfx_m"
for g in 0 777 2000; do $PY -I $F/model/gen_dfx.py --dir $RES/dfx/g$g --gap $g > /dev/null; done
$PY -I $F/model/gen_dfx.py --dir $RES/dfx/m2000 --gap 2000 > /dev/null
( for g in 0 777 2000; do echo "dfx $RES/dfx/g$g"; done; echo "dfx_m $RES/dfx/m2000" ) | xargs -P 2 -L 1 bash -c 'bash '$B'/runscn.sh $0 $1'
db=""; for g in 0 777 2000; do
  grep -q "^RESULT PASS" $RES/dfx/g$g/check.txt && grep -q "^PASS same_out" $RES/dfx/g$g/check.txt && grep -q "^PASS det_" $RES/dfx/g$g/check.txt || db="$db g$g"
done
[ -z "$db" ] && ok "DF arm skew: arms 0 / 777 / 2,000 clocks apart, identical input -> each run PASS, core output and detector state identical on all 4 lanes ($(grep '^PASS same_out' $RES/dfx/g2000/check.txt | cut -c1-110))" \
  || bad "DF arm skew failing:$db"
grep -q "^FAIL same_out" $RES/dfx/m2000/check.txt \
  && ok "negative control: detector started at the arm (DET_START_AT_RELEASE 0), arms 2,000 apart -> $(grep '^FAIL same_out' $RES/dfx/m2000/check.txt | cut -c1-120)" \
  || bad "negative control: DET_START_AT_RELEASE 0 did NOT fail same_out"

# ---------------------------------------------------------------- 6. OOC
if [ "${1:-}" != noooc ]; then
  for top in v6_sync_group; do
    ( cd $B && vivado -mode batch -nojournal -log $RES/ooc_$top.log -source $F/scripts/run_ooc.tcl -tclargs $RES/ooc_$top $top > /dev/null 2>&1 )
    L=$(grep "^OOC_DONE wns=[-0-9]" $RES/ooc_$top.log | tail -1)
    wns=$(echo "$L" | sed -n 's/.*wns=\([-0-9.]*\).*/\1/p'); whs=$(echo "$L" | sed -n 's/.*whs=\([-0-9.]*\).*/\1/p')
    unc=$(grep -E "There are [1-9][0-9]* (input|output) ports with no (input|output) delay|There are [1-9][0-9]* register/latch pins with no clock|There are [1-9][0-9]* pins that are not constrained for maximum delay" $RES/ooc_$top/check_timing.rpt 2>/dev/null | head -2)
    [ -s $RES/ooc_$top/check_timing.rpt ] || unc="check_timing.rpt missing"
    util=$(grep -E "^\| (Slice LUTs|Slice Registers|Block RAM Tile|DSPs) " $RES/ooc_$top/utilization.rpt 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); gsub(/ /,"",$3)} !seen[$2]++ {printf "%s %s, ", $2, $3}')
    r6849=$(grep -c "Synth 8-6849" $RES/ooc_$top.log 2>/dev/null)
    if [ -n "$wns" ] && awk "BEGIN{exit !($wns >= 0 && $whs >= 0)}" && [ -z "$unc" ] && [ "${r6849:-1}" = 0 ]; then
      ok "OOC $top at 214.286 MHz, every port timed (half period each side): WNS $wns ns, WHS $whs ns; $util no Synth 8-6849"
    else bad "OOC $top: wns=$wns whs=$whs ${unc:-} 8-6849=$r6849 (results/$STAMP/ooc_$top)"; fi
  done
fi

for r in $(find $RES -name RETRY.txt | sort); do note "RETRY ${r#$RES/}: $(tr '\n' ' ' < $r | cut -c1-300)"; done
note "----"
note "PASS $pass  FAIL $fail"
[ $fail = 0 ] && note "ALL EXPECTATIONS MET" || note "EXPECTATIONS NOT MET"
