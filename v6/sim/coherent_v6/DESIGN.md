# v6 block 9 -- system simulation: radio -> frontend -> DDC -> crossbar -> v6 lane (design, revision 3)

BUILD_PLAN row 9: "DF all lanes, MON one lane retunes while others stream, timeout | same-edge release, same first
ADC sample (vita_time), proof latches agree". The v5 evidence (`manual_sim/coherent_start_sim/`) is not touched.
The v5 sim left out the DDC and the crossbar ("Not covered here"); this one puts both in.

## 1. What is simulated (all real RTL, unmodified)

| part | source | clock |
|---|---|---|
| 2 x `noc_block_radio_core` (NUM_CHANNELS 2, NOC_ID / FIFO sizes / MTU as `x300_core.v:689-747`) | Ettus copy `v6/build/fpga-uhd-3.15-v6` | radio_clk 200 MHz |
| 4 x `x300_db_fe_core` (rx frontend + db_control, `x300_core.v:756-770`) | same | radio_clk |
| ADC map `rx_data_in[0] = rx_data_in[1] = rx0`, `[2] = [3] = rx1` (`x300_core.v:777-778`) | testbench | radio_clk |
| the block 8 top-level file `v6/rtl/top/rfnoc_ce_auto_inst_x310_v6.v`, `include`d VERBATIM: 4 x `noc_block_ddc`, 4 x `noc_block_channelizer_v6` (INST_ID 0..3), `v6_sync_ctrl`, the tap broadcast | v6 | ce_clk 214.286 MHz, bus_clk 187.5 MHz |
| crossbar, CHDR streamer, config port | Ettus simulation library `sim_rfnoc_lib.svh` (as blocks 7) | bus_clk |
| Xilinx IP the DDC needs (`dds_sin_cos_lut_only`, `complex_multiplier_dds`, coregen `hbdec1-3`), FIFO IP | the sim netlists generated for the image (`build-ip/`, `coregen_dsp/`) | |

Only deviation from the image: the detector's SIMULATION-ONLY parameters are shortened with `defparam` on the four
fragment instances, identically: TICK_LOG2 10, HANG_TICKS 8 (as the block 6 / 7 benches). Everything else is the
image's default. Second simulation-only item (added after gate 20261111_211840): the frontend's two `rx_dcoffset`
round registers (`round_sd.out`, no reset in the RTL) get their FPGA power-up value 0 at time 1 ns; without it the
DC-offset feedback loop locks to X on its first sample in xsim (every radio sample X). Found with a stand-alone
x300_db_fe_core bench (input valid, `rx_dcoffset` output X after one sample; with the power-up value: valid from the
4th sample).

Crossbar ports: 0 = radio core 0, 1 = radio core 1, 2..9 = fragment CE 0..7, then the testbench streamer (4 streams)
and the config port. Graph (UHD's, `RFNOC_CONNECT_BLOCK_PORT`): Radio_0:0 -> DDC_0 (CE 0), Radio_0:1 -> DDC_1,
Radio_1:0 -> DDC_2, Radio_1:1 -> DDC_3; DDC_k:0 -> channelizer k (CE 4+k) -> testbench stream k.

## 2. Host sequence the testbench performs (the block 11 host must do the same)

1. Time sync: SR_TIME_HI / LO = T0 and SR_TIME_CTRL = 4 (sync) on both radio cores, written at different times, then
   ONE `sync_in` pulse (= `time_sync_r`).
2. DDC k: SR_N 4, SR_M 1, SR_DECIM {2 halfbands, CIC 1}, SR_CONFIG 1 (clear on EOB), SR_FREQ f_k, SR_SCALE_IQ 19,859
   (32,768 / 1.65 at CIC 1, the UHD scaling rule; any constant, identical on every lane).
3. Lane k: SR_N_TICK 4, SR_WIN_HALF / SR_THRESH_T / SR_FCAP as the scenario says, SR_RS_STEP, SR_GMASK, SR_T_START = T,
   SR_ARM (load 0: bitstream identity taps), K / TMO on lane 0 only (H7).
4. Radio channel k: SR_RX_CTRL_MAXLEN spp, then a timed START (continuous: chain 1 reload 1) at T:
   COMMAND, TIME_HI, TIME_LO.
5. Stop: untimed STOP command on the radio as COMMAND + TIME_HI + TIME_LO (rx_control_gen3 stores a command only on
   the TIME_LO write, `rx_control_gen3.v:75`; it is popped at the end of the running packet, lines_left == 1, without
   a time compare, `:206-219`) -> EOB through the DDC, which clears itself; lane SR_HALT; drain.
   **With a DDC frequency (SR_FREQ != 0) the end of every run's last DDC packet is un-mixed** (revision 3, gate
   20261112_034507): the stock DDC forces its NCO phase to 0 while the radio's EOB packet is at its rate changer input
   (`ddc.v:205`; `sample_in_eob` = tuser bit 124 at the axi_rate_change input, `noc_block_ddc.v:249`, not gated by
   tvalid). Measured: the last 70 of 364 samples at decimation 4 = the raw ADC tone (-9.70 MHz instead of -3.45 MHz).
   Host obligation: discard the last DDC packet of every stopped run (or keep the DDC frequency 0, as v5 does).

## 3. Scenarios

**Which lanes (revision 2).** Each radio core sends BOTH its channels through ONE crossbar port (`noc_shell`: one
64-bit port per block; `x300_core.v:689-747`): 2 x 200 MS/s x 4 B = 1,600 MB/s > bus_clk 187.5 MHz x 8 B = 1,500 MB/s
(the v3 finding of 2026-09-23, there at the DDC input). The 2942 uses one channel per radio core (lanes 0 and 2,
DF mask 0101), so the gate runs lanes 0 and 2; scenario **cap4** streams all four (the 2945 case) and its radio packet
continuity is reported as INFO for HemP, not gated.

**DF** (gmask 0101, lanes 0 and 2, rx0 == rx1 = one antenna signal split, f_k identical):
run 1 timed start at T1; run 2 = stop, halt, re-arm, timed start at T2 (the RESYNC case), with a resampler step on
all lanes. Checks per run:
- D1 every radio channel's first output sample has timestamp T + 1 (revision 3: `rx_control_gen3` leaves IBS_IDLE
  on the edge where vita_time == T, `time_compare.v:49` combinational, `rx_control_gen3.v:178-186`; the first strobe
  in IBS_RUNNING is the next edge, start_time <= vita_time = T + 1, `:192-205`; the v5 RTL sim the same: T 1004001
  -> 1004002), on the same radio_clk edge, and the timestamp of every radio packet == previous + its length;
- D2 the release (`v6_rel`) is ONE ce_clk edge for the DF lanes; RB_T_REL equal on them;
- D3 RB_VITA_FIRST equal on the DF lanes and == the first DDC packet time >= the lane's armed T (SR_T_START);
- D4 core input (every word after the release) identical on the DF lanes;
- D5 core output and the CHDR packets at the testbench identical on the DF lanes, except W0 bits 23:16 (antenna
  = INST_ID) and W1 (LO / 2, set per lane: shown different on purpose); at least one packet per lane;
- D6 proof registers: RB_SYNC late 0, time_err 0, mask_err 0, member_missing 0, stale 0, notime 0, ffull 0;
  RB_T_USED == the lane's armed T; RB_FAULT 0 on all lanes; RB_SYNC2 clr_bad 0.

**DFNCO** (revision 3): DF as above with DDC frequency +6.25 MHz (0x08000000) on both lanes -- df runs at frequency 0,
where the NCO cannot show. The stops of both channels are stored inside one radio packet (tb task `pstop`: COMMAND +
TIME_HI of both first, then the two TIME_LO writes right after a channel 0 packet end; a write while streaming takes
~110-125 radio ticks, two fit in one 364-tick packet, four would not), check `runR_stop_aligned`. Because how many
samples the DDC leaves un-mixed at the end depends on its internal timing, D4 / D5 are required over everything the
core took in / gave out before the run's last 2 DDC packets reached the lane (cut = the lane-input tlast counter of the
third-last packet; a core word logged at a counter <= the cut cannot depend on a later lane-input beat); whole-run
equality is printed as INFO. The effective tuning is checked (`ddc_freq`: the EV DDC lines).

**MON** (gmask 1 << k each, rx0 and rx1 different signals, f_k different): lanes 0 and 2 run; lane 2 is retuned while
lane 0 streams: radio ch 2 STOP, lane 2 HALT, DDC_2 SR_FREQ new, lane 2 re-armed with T_new, timed START of radio ch 2.
The same scenario is run a second time WITHOUT the retune (reference). Checks:
- M1 lane 0: core input and output identical, word for word, to the reference run (the retune of lane 2
  does not touch them); no fault, ffull 0; lane 2's run 1 identical to the reference up to its EOB packet, the
  differences one contiguous tail inside it (the un-mixed end, section 2 item 5);
- M2 lane 2 run 2: vita_first == first DDC_2 packet time >= T_new; released alone (one release, lane 2's bit only);
  its run 2 core input differs from the reference (it is retuned);
- M3 each lane released on its own first-ready + K (no wait for the others).

**TMO** (DF mask 0101, TMO 3,000 clocks): lane 2's radio start command is timed BEFORE the radio's clock (late ->
rx_control_gen3 refuses it, ERR_LATECMD, no data). Checks:
- T1 lanes 0 and 2 released on one edge = first ready of the group + TMO (not K: lane 2 is ARMED but never ready);
- T2 lane 2: RB_SYNC late 1 and no core input; lane 0: late 0;
- T3 member_missing 0 (both were ARMED); negative control in the same run is not possible -> the block 6 gate
  covers the "TMO started at arm" mutant; here the release edge is checked against the logged first ready.

## 4. Checker and evidence

`model/gen_stim.py` writes the stimulus (ADC files), `model/check_sys.py` checks the logs; `scripts/run_sys.sh` =
compile once, run the scenarios (`build/runone.sh`: up to 3 attempts on an xsim kernel crash, each limited to 5 h),
`results/<stamp>/ALL.txt` with ALL EXPECTATIONS MET only if every check passes. Negative controls (the checker must
FAIL them): N1 one DF lane started one ADC sample late (radio ch 2 command T + 1): D1 / D3 / D4 fail; N2 radio core
1's time loaded 777 ticks off before the common sync pulse: D1 fails; N3 (revision 3) DFNCO with the plain sequential
stops: `run1_stop_aligned` fails and nothing else.
