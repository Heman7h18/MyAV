# v6 block 7 -- `noc_block_channelizer_v6`: the RFNoC wrapper of one lane (design, revision 1)

One noc_block per lane (4 in the image, each on its own crossbar port -- the v3 finding of 2026-09-23: one port per
1,500 MB/s). Inside: stock Ettus `noc_shell` + `axi_wrapper` (UHD-3.15 tree, unmodified), the register map, and one
`v6_lane` (block 6: sync lane + resampler + 1:4 core). The group controller `v6_sync_ctrl` is NOT in the wrapper: it
sits at the top level (block 8) and is wired to the 4 wrappers exactly as `v6/rtl/sync/src/v6_sync_group.v` wires it
to 4 lanes (the verified reference). Plan row D.7; obligations of blocks 3-6 listed in section 5.
Everything the wrapper adds is on ce_clk (214.286 MHz); bus_clk only inside the Ettus modules.

## 1. Module

```
noc_block_channelizer_v6 #(NOC_ID = 64'h5636_4348_414E_3434,   // ASCII "V6CHAN44"; v5 was F2A3373CFBFB4BFA
                           STR_SINK_FIFOSIZE = 11, INST_ID = 0, GATING = 1, TICK_LOG2 = 18)
  bus_clk, bus_rst, ce_clk, ce_rst, i_t* (64), o_t* (64), debug          -- as every noc_block
  // to / from v6_sync_ctrl (top level, block 8)
  input  [63:0] sync_cnt           the controller's counter (every lane gets the same register)
  input         sync_release       this lane's release pulse
  input         sync_mask_err, sync_member_missing     this lane's controller flags (for the readback)
  output        sync_arm_ok, sync_armed, sync_ready, sync_fill
  output  [3:0] sync_gmask         SR_GMASK (the controller latches it on sync_arm_ok)
  output  [3:0] sync_k             SR_K   } block 8 connects the controller's k_in / tmo_in to lane 0's wrapper:
  output [19:0] sync_tmo           SR_TMO } K and TMO are written to channelizer 0 (always in the image)
  // broadcast tap-write bus (block 5 obligation O3)
  output        tw_o_we;  output [13:0] tw_o_addr;  output [24:0] tw_o_data     this lane's own tap writes, registered
  input         tw_i_we;  input  [13:0] tw_i_addr;  input  [24:0] tw_i_data     the broadcast bus (block 8: lane 0's tw_o)
```

noc_shell: `NOC_ID`, `STR_SINK_FIFOSIZE`, defaults otherwise (1 input, 1 output port, USE_TIMED_CMDS 0, MTU 10 =
1,024 lines; the largest v6 packet is 352 words = 176 lines + header). `vita_time` tied 0, control source unused
(cmdout 0, ackin ready 1) -- as v5 (`noc_block_channelizer.v:71,165-168`). axi_wrapper: `SIMPLE_MODE 0`,
`RESIZE_OUTPUT_PACKET 0` (as v5 `:98-100`); `m_axis_config_tready` tied 1 (v5 left it open) and addresses 129 / 130
are not used by v6 (axi_wrapper's own config bus sits there, `axi_wrapper.v:33`).

## 2. Data path

**Input (block 6 obligation W1)** -- from `axi_wrapper` to `v6_lane`:

| lane port | source | Ettus evidence |
|---|---|---|
| `in_valid` / `in_ready` | `m_axis_data_tvalid` / `m_axis_data_tready` | |
| `in_data[31:0]` | `m_axis_data_tdata` (sc16: I [31:16], Q [15:0], as v5) | |
| `in_last` | `m_axis_data_tlast` = CHDR packet end | `chdr_deframer_2clk.v:118` |
| `in_has_time` | `m_axis_data_tuser[125]` | header layout `cvita_hdr_encoder.v`: {type 2, has_time, eob, seq 12, len 16, src 16, dst 16, time 64} |
| `in_eob` | `m_axis_data_tuser[124]` | same |
| `in_time[63:0]` | `m_axis_data_tuser[63:0]` | held for the whole packet (`chdr_deframer_2clk.v:119`) |
| `in_sof_clr` | `clear_tx_seqnum` (noc_shell, on ce_clk, `noc_shell.v:322-337`) | it resets the deframer and the framer (`axi_wrapper.v:80-84,190-194`) |

**Output** -- `v6_lane.m_axis_*` (the gate's packets: W0, W1, W2, IQ; tlast on the last word) straight to
`axi_wrapper.s_axis_data_*`; no FIFO between (v5 had one because its core output could not be stalled; the v6 gate's
reader honours tready and `gate_hold` holds the core input inside the lane -- blocks 4 and 6, proven with
back-pressure). Header: `cvita_hdr_encoder(pkt_type 0, eob 0, has_time 0, seqnum 0, payload_length 0,
src_sid, dst_sid = next_dst_sid, vita_time 0)`; the framer fills in the real length and its own sequence number
(`chdr_framer_2clk.v:67-74,131-140`, USE_SEQ_NUM 0). The v5 register SR_PKT_SIZE (135) is gone: it only fed the
header's length field, which the framer overwrites.

`ce_rst` resets noc_shell, axi_wrapper and the lane together (block 4 obligation: whatever follows the core is
cleared by the same reset).

## 3. Settings registers (write side; `setting_reg`, ce_clk, 8-bit address, 32-bit data)

v5 addresses are kept where the meaning is unchanged (137-140); everything else is new. `P` = pulse (1 clock on
every write, whatever the data: `setting_reg.changed`).

| addr | name | bits | reset | to |
|---|---|---|---|---|
| 137 | SR_THRESH_T | 16 | 2033 | core `thr_t` (v5 the same) |
| 138 | SR_FCAP | 9 | 349 | core `fcap` (v5: 5 bit, 22) |
| 139 | SR_SOFT_RESET | P | | lane `wr_soft`: lane -> IDLE (+ rst_seen if it was ARMED / RUN), core reset |
| 140 | SR_WIN_HALF | 12 | 818 | core `win_half` (v5 the same) |
| 144 | SR_LO_HALF | 32 | 0 | lane `lo_half` (LO / 2 in Hz -> packet W1) |
| 145 | SR_ANT | 8 | INST_ID | lane `ant` (-> packet W0[23:16]) |
| 146 | SR_RS_STEP | 32 | 0 | resampler `step` (0 = r 1.0); sampled by the resampler on the arm's clear |
| 147 | SR_T_START_LO | 32 | FFFF_FFFF | lane `t_start[31:0]` |
| 148 | SR_T_START_HI | 32 | FFFF_FFFF | lane `t_start[63:32]` (reset all ones: an arm without a T opens for nothing) |
| 149 | SR_N_TICK | 16 | 0 | lane `n_tick` (DDC decimation N) |
| 150 | SR_GMASK | 4 | 1 << INST_ID | `sync_gmask` |
| 151 | SR_ARM | P + bit 0 | | lane `arm`, `load` = data[0] (the register output is valid on the pulse's clock) |
| 152 | SR_HALT | P | | lane `halt` |
| 153 | SR_TAPS_DONE | P | | lane `taps_done` |
| 154 | SR_TW_ADDR | 14 | 0 | tap write pointer := data |
| 155 | SR_TW_DATA | 25 | | tap write: taps[pointer] := data, then pointer + 1 |
| 156 | SR_TW_BCAST | 1 | 0 | 1 = this lane also takes the broadcast bus `tw_i_*` |
| 157 | SR_K | 4 | 8 | `sync_k` (controller clamps 5..10) |
| 158 | SR_TMO | 20 | 65536 | `sync_tmo` (controller: 0 -> 1) |

Writes to any other address (the v5 reload / mask addresses 131-134 included) do nothing and cannot block: the v5
`axi_setting_reg` FIFOs behind them are not instantiated (core obligation "tie the settings-bus side of SR 131-134
ready").

**Tap write.** Pointer `tw_ptr` (14 bit): SR_TW_ADDR loads it; each SR_TW_DATA write gives one `tw_we` clock with
`tw_addr = tw_ptr`, `tw_data = data[24:0]`, then `tw_ptr + 1`. Address = row * 32 + tap (0..8223); the resampler
rejects rows above 256 and anything outside its loadable window (tw_err). Lane write = own write, OR, when
SR_TW_BCAST = 1, the broadcast bus registered once (`tw_i_*`); if both fall on one clock the own write wins and the
broadcast one is lost (the lane's tw_cnt shows it; host rule: never write a broadcast lane directly during a
broadcast load). `tw_o_*` = this lane's own write, registered once. Block 8: every lane's `tw_i_*` = lane 0's
`tw_o_*` (lane 0's own `tw_i_*` tied 0). A broadcast load = arm every lane of the group with load 1, write
SR_TW_BCAST 1 on lanes 1-3, load through lane 0, check tw_cnt / tw_sum / tw_err on EVERY lane (O2), taps_done on
every lane. MON lanes (own r) load through their own registers, SR_TW_BCAST 0.

## 4. Readback (`rb_data` registered on ce_clk, selected by `rb_addr`; 64 bit; `rb_stb` 1)

v5 addresses kept where the meaning is unchanged (128, 131, 134, 136, 137, 138, 141).

| addr | name | content (bit ranges; everything else 0) |
|---|---|---|
| 128 | RB_NUM_TAPS | core constant (M = 4: 128) |
| 131 | RB_STATUS | [55:48] gate_seq, [47:40] gate_flags, [34:32] det_occupancy, [19:16] gate_mask_open, [3:0] det_mask (v5 field positions; no epoch) |
| 134 | RB_FRAME_COUNT | [31:0] gate frame counter |
| 136 | RB_INST_ID | INST_ID |
| 137 | RB_FFT_MAX | core constant (4) |
| 138 | RB_PFB_MSB | core constant |
| 141 | RB_FAULT | [0] any of [4:1]; [1] up_stall; [2] frame_err; [3] gate packet discarded (gate_flags[3]); [4] gate channel-order error (gate_flags[1]). All must stay 0 (v5: bit 0 only) |
| 142 | RB_VERSION | 64'h5636_0004_0000_0001: "V6", M 4, register-map version 1 |
| 144 | RB_SYNC | [1:0] state (0 IDLE 1 ARMED 2 RUN); [2] gate_open; [3] vita_ok; [4] late; [5] early_data; [6] rst_seen; [7] arm_refused; [8] eob_seen; [9] time_err; [10] fifo_full_seen; [11] mask_err; [12] member_missing; [13] ready; [14] fill; [27:16] lvl_max; [47:32] stale_pkts; [63:48] notime_pkts |
| 145 | RB_T_FIRST | lane t_first |
| 146 | RB_T_REL | lane t_rel |
| 147 | RB_T_GO | lane t_go |
| 148 | RB_VITA_FIRST | lane vita_first |
| 149 | RB_CNT | `sync_cnt` now (liveness; the unit of 145-147) |
| 150 | RB_RS | [13:0] tw_cnt; [31:16] sat_cnt; [32] sat; [33] tw_err; [61:48] tw_ptr |
| 151 | RB_TW_SUM | [31:0] resampler tw_sum |
| 152 | RB_CFG0 | [31:0] lo_half; [39:32] ant; [43:40] gmask; [47:44] K; [48] load (of the last SR_ARM write); [49] tw_bcast |
| 153 | RB_CFG1 | [31:0] step; [47:32] n_tick; [56:48] fcap |
| 154 | RB_T_START | t_start |
| 155 | RB_CFG2 | [15:0] thr_t; [27:16] win_half; [51:32] tmo |
| other | | 64'h0BADC0DE0BADC0DE (v5 the same) |

All sources are ce_clk registers of the same domain as `rb_data` and noc_shell's command logic (`noc_shell.v:240-297`):
no crossing. A 64-bit value is read in one transaction (no torn read).

## 5. Obligations taken over, and where each is met

| from | obligation | met by |
|---|---|---|
| block 3 | settings-bus side of SR 131-134 can never block | section 3 (no FIFO behind them) |
| block 3 | the core needs one reset at start; never send in reset | inside v6_lane (block 6) |
| block 4 | `gate_hold` holds the core input | inside v6_lane (block 6, proven) |
| block 4 | whatever follows the core is cleared by hard_reset | ce_rst resets axi_wrapper + noc_shell (section 2) |
| block 4 | frame_err reported | RB_FAULT [2] |
| block 5 O2 | step before the clear; tw_cnt / tw_sum / tw_err readable | SR_RS_STEP, RB_RS, RB_TW_SUM (host order: block 11) |
| block 5 O3 | broadcast tap write | section 3 |
| block 6 W1 | per-beat data + per-packet has_time / eob / vita_time + in_sof_clr | section 2 |
| block 6 | host registers latched at arm; pulses arm / halt / taps_done; K / TMO; proof readback | sections 3, 4 |
| plan A | RB_FRAME_COUNT stays | RB 134 |

New obligations this block creates:
- **Block 8**: wire `sync_*` and `tw_*` as section 1 says; the controller's `gmask` input = {lane 3 .. lane 0}
  `sync_gmask`; `k_in` / `tmo_in` = lane 0's.
- **Host (block 11)**: H1-H5 of block 6; plus **H6** `clear_tx_seqnum` (UHD writes SR_CLEAR_TX_FC when it sets up a
  stream) resets the CHDR framer: only while the lane is IDLE **and its output has drained**, or the packet in the
  framer is cut (v5 the same); **H7** K / TMO go to channelizer 0; **H8** read RB_VERSION and refuse anything else
  (a v5 image answers 0BADC0DE at 142, and has another NOC_ID); **H9** after a broadcast load check every lane.

## 6. Gate (planned)

Testbench: SystemVerilog with the Ettus simulation library (`usrp3/sim/rfnoc/sim_rfnoc_lib.svh`: real crossbar, real
noc_shell, real axi_wrapper, CHDR command / response / data packets from a testbench streamer) -- the wrapper is
driven exactly as UHD drives it. Two wrappers (INST_ID 0 and 2) + `v6_sync_ctrl` (NL 4; lanes 1 and 3 tied off),
wired as block 8 will wire them.

1. NOC_ID read through the shell == 5636_4348_414E_3434 on both; RB_VERSION; RB_INST_ID.
2. Every settings register: reset value read back; then a walking pattern and all-ones -> the CFG readbacks show
   exactly the register's width, every field at its place, nothing else disturbed.
3. Unknown readback address -> 0BADC0DE0BADC0DE; writes to 129-135 and 200 change no readback and do not stall the
   command path (the next read answers).
4. Pulses: arm -> RB_SYNC state ARMED; halt -> IDLE; second arm while ARMED -> arm_refused; soft reset while ARMED ->
   IDLE + rst_seen; gmask without self -> mask_err; SR_CLEAR_TX_FC while RUN -> IDLE + rst_seen (in_sof_clr wired).
5. Tap load through SR_TW_ADDR / SR_TW_DATA (8,224 writes) on lane 0 with lane 2 on the broadcast: both lanes
   tw_cnt 8224, tw_err 0, tw_sum == the host's checksum; with SR_TW_BCAST 0 lane 2 stays at tw_cnt 0; pointer
   readback; a write with row > 256 -> tw_err.
6. End to end, DF pair: stale timed packets, an untimed packet, then a timed burst (first time T + 1, EOB at the
   end) into both lanes through the crossbar: vita_first == T + 1 and vita_ok, stale / notime counts, t_rel equal on
   both lanes, t_first inside the skew bound, late 0; core input (hierarchical probe) == the block 6 model
   (128 zeros + resampler model of exactly the samples the time gate must pass); every packet the testbench receives
   from the crossbar == the core's output beats (payload words and packet boundaries), W0 == A5 / SR_ANT, W1 ==
   SR_LO_HALF, CHDR sequence numbers consecutive, no has_time / eob in the output header.
7. Back-pressure: the testbench stops reading for a while (flow control fills, the framer stalls, gate_hold rises):
   nothing lost, RB_FAULT 0.
8. ce_rst in the middle of a run, then a complete new run: works, counters cleared.
9. Negative controls (mutants, each must fail a real check): NOC_ID = the v5 value; has_time taken from bit 124;
   eob from bit 125; in_time from the header half; in_last tied 0; in_sof_clr tied 0; SR_ARM on another address; arm
   without the load bit; lo / ant swapped; one RB field shifted; tw pointer not incremented; broadcast enable
   ignored; release not connected; sync_cnt not connected; soft reset not connected; fcap 5 bit; T_START halves
   swapped.
10. XML (`uhd/pfb_chan4_v6.xml`): every name / address == the RTL's localparams (script), id == NOC_ID, parses.
11. OOC of `noc_block_channelizer_v6` at ce_clk 214.286 MHz + bus_clk 187.5 MHz (asynchronous to each other, as the
    X310 constrains them), X310 build strategy, every port timed.
12. Vivado project `project/v6_noc.xpr` (sources, constraints, the simulation set).

## 7. Review record

(revision 1 -- to be reviewed before any RTL)
