# v6 block 9 -- system simulation: radio -> frontend -> DDC -> crossbar -> v6 lane

Design and contract: `DESIGN.md` (revision 3). Run: `bash scripts/run_sys.sh` (compile once, 9 scenarios, at most 2
in parallel, `results/<stamp>/ALL.txt`). OFFLINE ONLY: nothing here touches the device.

## Results -- gate `results/20261113_170442`: ALL EXPECTATIONS MET, 10 PASS / 0 FAIL

| item | result |
|---|---|
| compile | xvlog + xelab, no ERROR (120 elaboration warnings, all in Ettus files: timescale / width notes) |
| **df** (DF pair = the 2942: lanes 0 / 2, mask 0101; run 1 at r 1.0, run 2 = RESYNC at r 0.8) | **PASS 23/0** (125 min): first radio sample timestamp T + 1 on the SAME radio_clk edge on both channels, no packet gap; release on ONE ce_clk edge, RB_T_REL equal; RB_VITA_FIRST equal and == the first DDC packet time >= T; core input identical word for word; core output and the testbench packets identical except W0[23:16] (antenna) and W1 (LO / 2); proof registers clean (late / time_err / mask_err / member_missing / stale / notime / ffull 0, RB_T_USED == T, RB_FAULT 0, clr_bad 0); both runs |
| **dfnco** (df with DDC frequency +6.25 MHz, 0x08000000, on both lanes; paired stops) | **PASS 25/0** (126 min); effective config checked by the gate (frequency word on both lanes, paired stops in runs 1 and 2, cut comparison used) |
| **monref** (MON reference, no retune) | **PASS 8/0** (47 min) |
| **monre** (MON: lane 2 stopped, retuned, re-armed and restarted while lane 0 streams) | **PASS 12/0** (56 min): lane 0 core input (8,500 words) and output (5,969 words) identical to the reference run; lane 2 run 1 == reference up to its EOB packet, the 70 differing words one contiguous tail inside it (the un-mixed end, H.12); lane 2 after the retune: RB_VITA_FIRST 1037451 == first DDC_2 packet time >= T_new 1037450; each lane released on its own ready + K 8 |
| **tmo** (lane 2's radio start timed in the past -> ERR_LATECMD, no data) | **PASS 10/0** (42 min): lanes 0 / 2 released on clock 23309 = lane 0's first ready 20309 + TMO 3000; lane 2 never ready; lane 2 core input = the 128-zero flush only; radio ch 2 sent only the ERR_LATECMD packet |
| negative control **neg1** (radio ch 2 started one ADC sample late, T + 1) | caught: run1_radio_start, run1_vita_first (1006592 vs 1006593), core_in, core_out, packets FAIL |
| negative control **neg2** (radio core 1's time loaded 777 ticks off before the common sync pulse) | caught: run1_radio_start, core_in, core_out FAIL |
| negative control **neg3** (dfnco with plain sequential stops) | caught by run1_stop_aligned ONLY, as designed (last radio packet 1039716 vs 1040080) |
| cap4 (both channels of each radio core = the 2945 case), INFO, not gated | 14/0: all 4 channels first sample at 1007207 on radio_clk 17695, no packet gap over the run, release on one edge (21495), RB_VITA_FIRST equal, core input identical over 5,588 words, all proof registers clean. Short run only: see finding 4 |

Simulator-kernel crashes in this run: none (no RETRY.txt). Machine idle otherwise (2 xsim at a time, nothing else).

Sources of this result (md5, first 8): `tb/tb_sys.sv` 8ff69911, `model/check_sys.py` d93f2fab, `model/gen_stim.py`
5bedbf6f, `scripts/run_sys.sh` 6979cb5a, `build/runone.sh` 1e370399, `v6/rtl/top/rfnoc_ce_auto_inst_x310_v6.v`
d66c77ae; every v6 and Ettus source md5 is printed at the top of `build/gate_run.out` / `results/<stamp>/comp.out`
(v6_chan_top d650cc46, v6_lane f56d773e = the block 6 re-gated versions, noc_block_channelizer_v6 fce901fd).

## Findings

1. **First sample is T + 1, not T** (stock Ettus, `rx_control_gen3.v:178-205`, `time_compare.v:49`): the command pops
   on the edge where vita_time == T, the first strobe in RUNNING is the next edge. Every lane shows the same
   vita_first = T + 1; the block 6 time gate (>= T) is correct for it. Host proof: equal vita_first on all DF lanes.
2. **Frontend X in xsim** (simulation only): `x300_db_fe_core`'s `rx_dcoffset` round registers (`round_sd.out`) have
   no reset; their FPGA power-up value 0 is forced at 1 ns in the bench (DESIGN section 1). Without it every radio
   sample is X (gate 20261111_211840, INVALID).
3. **H.12 -- with a DDC frequency the end of every stopped run is un-mixed** (stock Ettus DDC, v5 the same):
   `ddc.v:205` forces the NCO phase to 0 while the radio's EOB packet is at the rate changer input
   (`noc_block_ddc.v:249`, not gated by tvalid). Measured: last 70 of 364 samples at decimation 4 = the raw ADC tone.
   On hardware the stops of DF lanes cannot be paired inside one radio packet (a stop pops at `lines_left == 1`
   without a time compare, `rx_control_gen3.v:206-219`), so DF lanes may differ in their last DDC packet.
   Host obligation (block 11): discard the last DDC packet of every stopped run, or keep the DDC frequency 0 (v5).
4. **2945 capacity (open for HemP):** each radio core sends both its channels through ONE crossbar port: 2 x 200 MS/s
   x 4 B = 1,600 MB/s > 1,500 MB/s (bus_clk 187.5 MHz x 8 B; the v3 finding of 2026-09-23). cap4 showed no packet gap,
   but the run is ~22,000 radio samples per channel, short enough for the radio and crossbar FIFOs to absorb a 6.7 %
   deficit. Not a proof for a sustained 4-channel stream. The 2942 (one channel per radio core) is not affected.
5. **pstop is a bench device only:** the paired stop (both TIME_LO writes inside one 364-tick radio packet) needs
   ~110-250 ticks per write while streaming, fits 2 channels, not 4; a host cannot do it. It exists to make the end
   of a dfnco run comparable; the DF identity before the last 2 DDC packets does not depend on it.

## Earlier result folders (all kept, none counts)

| folder | why it does not count |
|---|---|
| `20261111_211840_INVALID_X_frontend` | every radio sample X (finding 2) |
| `20261111_234954_ABORTED_tone_at_start` | stimulus phase 0: the run started inside the tone, the detector floor learnt it (documented floor absorption); phase 12,696 since |
| `20261112_002131_ABORTED_kernel_crash_restart` | xsim kernel crash, restarted with the retry policy |
| `20261112_002402_INVALID_checker_parse` | checker crashed on the has_time-0 timestamp field and had 3 wrong expectations (T vs T + 1, proof T, W0 / W1 mask); fixed, re-run |
| `20261112_034507_SUPERSEDED_monre_eob_nco` | 6/1: monre failed on the un-mixed EOB tail -> finding 3, DESIGN revision 3, dfnco + neg3 added |
| `20261112_072636_INTERRUPTED_crashes_poweroff` | 9 xsim kernel crashes in ~2 h at 4 parallel runs, then the PC went off at 09:54 (no shutdown sequence); re-run at 2 parallel (HemP: "2 parallel") |

Crash policy (`build/runone.sh`): up to 3 attempts per scenario on "FATAL_ERROR ... exceptional condition" /
"Simulation engine not responding", each attempt limited to 5 h (a hung control write ends as a run without SYS END =
FAIL, not a hung gate). Earlier crashed attempts' log lines were identical to the completed reruns' (46 files
compared): the crashes are the simulator kernel, not the design.

## Review record

Fresh-context adversarial review (single model; cross-model skipped -- HemP's preference) of the dfnco change
(`tb_sys.sv`, `check_sys.py`, `run_sys.sh`), 9 findings, all acted on:

| # | finding | action |
|---|---|---|
| 1 | dfnco could PASS without the NCO (plusarg not checked) | gate checks the effective config (frequency word on both lanes, paired stops, cut used) |
| 2 | no negative control for the new checks | neg3 (unpaired stops) must FAIL run1_stop_aligned and nothing else; monre requires one contiguous tail |
| 3 | pstop margin smaller than assumed (110-250 ticks / write streaming) | recorded (finding 5); pstop only in dfnco / neg3 (2 channels); cap4 / tmo run at DDC frequency 0 |
| 4 | core output / packets compared over the common prefix only | trade-off: dfnco compares up to the cut (third-last lane-input packet); whole-run equality printed as INFO |
| 5 | mechanism described loosely | DESIGN revision 3 section 2 item 5 states it exactly (rate-changer input, not gated by tvalid) |
| 6 | stop pairing impossible on hardware; un-mixed tail not a host obligation | H.12 in BUILD_PLAN, host obligation for block 11 |
| 7 | a hung control write hangs xsim | each attempt `timeout` 5 h; a run without SYS END FAILs |
| 8 | monre tolerance too broad | differing words must be ONE contiguous suffix inside the EOB packet (ndiff == n - first) |
| 9 | minor: stop_aligned EOB term trivially true; dfnco tone near a channel edge; cap4 / tmo with DDCF | equality of the last packet times is the real check (neg3 proves it); dfnco ran and its packet checks passed; cap4 / tmo use frequency 0 |
