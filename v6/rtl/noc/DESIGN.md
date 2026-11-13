# v6 block 7 -- `noc_block_channelizer_v6`: the RFNoC wrapper of one lane (design, revision 5: the RTL follows it)

One noc_block per lane (4 in the image, each on its own crossbar port -- the v3 finding of 2026-09-23: one port per
1,500 MB/s). Inside: stock Ettus `noc_shell` + `axi_wrapper` (UHD-3.15 tree, unmodified), the register map, and one
`v6_lane` (block 6: sync lane + resampler + 1:4 core). The group controller `v6_sync_ctrl` is NOT in the wrapper: it
sits at the top level (block 8) and is wired to the 4 wrappers exactly as `v6/rtl/sync/src/v6_sync_group.v` wires it
to 4 lanes (the verified reference). Plan row D.7; obligations of blocks 3-6 listed in section 5.
Everything the wrapper adds is on ce_clk (214.286 MHz); bus_clk only inside the Ettus modules.

## 1. Module

```
noc_block_channelizer_v6 #(NOC_ID = 64'h5636_4348_414E_3434,   // ASCII "V6CHAN44"; v5 was F2A3373CFBFB4BFA
                           STR_SINK_FIFOSIZE = 11, INST_ID = 0,
                           GATING = 1, TICK_LOG2 = 18, HANG_TICKS = 286, WARM_FRAMES = 256, SETTLE_LOG2 = 10)   // simulation only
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
(cmdout 0, ackin ready 1) -- as v5 (`noc_block_channelizer.v:77,167-170`). axi_wrapper: `SIMPLE_MODE 0`,
`RESIZE_OUTPUT_PACKET 0` (as v5 `:101-102`); `m_axis_config_tready` tied 1 (v5 left it open) and addresses 129 / 130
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
| `in_sof_clr` | `clr_hold` (below) | |

**Output** -- `v6_lane.m_axis_*` (the gate's packets: W0, W1, W2, IQ; tlast on the last word) straight to
`axi_wrapper.s_axis_data_*`; no FIFO between (v5 had one because its core output could not be stalled; the v6 gate's
reader honours tready and `gate_hold` holds the core input inside the lane -- blocks 4 and 6, proven with
back-pressure). Header: `cvita_hdr_encoder(pkt_type 0, eob 0, has_time 0, seqnum 0, payload_length 0,
src_sid, dst_sid = next_dst_sid, vita_time 0)`; the framer fills in the real length and its own sequence number
(`chdr_framer_2clk.v:67-74,131-140`, USE_SEQ_NUM 0). The v5 register SR_PKT_SIZE (135) is gone: it only fed the
header's length field, which the framer overwrites.

**Clear handling.** UHD's block clear writes SR_CLEAR_TX_FC (126) and SR_CLEAR_RX_FC (125), bit 0 = clear
(`noc_shell.v:307-337`). 126 gives the 1-clock `clear_tx_seqnum` (one clock after set_stb), which resets the deframer
and the framer; 125 empties noc_input_port's FIFO only (`noc_input_port.v:29-31`). Clock 0 = the clock
`clear_tx_seqnum` is 1:
- deframer (bus side): toggle synchroniser, reset acts at the 3rd bus edge, an 11-clock stretch, the FIFO's reset
  synchronisers 2 clocks later (`pulse_synchronizer.v:41-67`, `chdr_deframer_2clk.v:55-58,78-96`,
  `axi_fifo_2clk.v:42-44`): old beats can still leave the deframer until about clock 7, the FIFOs are out of reset by
  about clock 20 (25 with the FIFO IP's own recovery; `fifo_short_2clk` / `fifo_4k_2clk`, asynchronous reset).
- The wrapper gives the lane `in_sof_clr` = `clr_hold` = clock 0 and the 63 after it (a clear during the hold
  restarts the 64), and **takes no beat from the deframer during the hold** (deframer ready and lane valid both
  gated by clr_hold). Found by the gate (2026-11-11), Ettus behaviour: the deframer's half-line state `second_half`
  (which 32-bit half of a 64-bit line is output) is reset only on the clear's own clock
  (`chdr_deframer_2clk.v:104-113`), its FIFOs several clocks later (by their own reset path); every beat taken in
  between flips second_half, and an odd number of them makes the NEXT packet start at the low half: its first sample
  is lost and never seen (measured: 6 beats at clocks 0-5 after the clear, the first sample of the next timed packet
  missing, time_err). With no beat taken, second_half stays 0 and the deframer's FIFO reset discards the rest of the
  old packet. The lane's own start-of-packet reset (block 6 `sclr3`) is kept. Holding the axi_wrapper `reset` instead
  is NOT possible: it also resets the toggle of the pulse synchronizer that carries the clear to the bus clock
  (`pulse_synchronizer.v:41-43`), so the clear could be lost. The same Ettus behaviour applies to v5 and every 32-bit
  axi_wrapper block: a clear while data sits in the deframer costs the next packet's first sample. This is built for ONE case: a clear on an IDLE lane whose last old packet is
  completely inside the deframer, nothing arriving from the crossbar. A clear while the DDC still sends can leave the
  deframer inside a packet (Ettus behaviour, every block; UHD flushes first) -- host obligation H4.
- `in_sof_clr` on clock 0 is `clear_tx_seqnum` itself (combinational, a noc_shell register output); the hold counter
  is reset by ce_rst.
- **No output repair** (revision 2 had one; review cycle 2 B1 / S1-S3: the framer takes words for 3 more clocks and
  wipes them, its bus side cuts the packet on the wire, and neither can be fixed from the wrapper without holes). A
  clear while the lane is not quiet is a host error (H6); in ARMED / RUN it ends the run (block 6: IDLE + rst_seen)
  and it can put a cut or merged packet on the wire. The wrapper flags it: sticky **`clr_bad` = a clear_tx_seqnum
  while the lane's `arm_quiet` is 0** (arm_quiet = IDLE for 1,024 clocks with the core output idle; it covers
  ARMED / RUN, a halted lane still sending, and the words the framer takes just after the clear). clr_bad is cleared
  only by ce_rst or a write to SR_CLR_FLAGS (it must survive the next arm: the host reads it in the proof).
  What clr_bad cannot see: whole packets already inside the framer / output port on the bus side -- the drain
  rule H6 (out_pkts) covers those.
- Counters `clr_tx_cnt` (clear_tx_seqnum pulses) and `clr_rx_cnt` (settings writes to 125 with data bit 0), 4 bit
  each, saturating, ce_rst only; `flush_tx` / `flush_rx` = data bit 1 of the last write to 126 / 125 (a flush left on
  = a lane with no input / output and no other trace). A write to 125 does nothing else in the wrapper; in noc_shell
  it also resets the input port's expected sequence number (`noc_input_port.v:42`, `packet_error_responder.v:62-64`).
- An arm inside the hold is accepted by the lane and cancelled one clock later (IDLE + rst_seen): visible; the hold
  itself is readable (RB_SYNC2[9], for the simulation).

**Resets.** ce_rst resets the ce_clk side (lane, registers, the samp side of the deframer / framer); the bus_clk
side of the framer, deframer and noc_shell resets on bus_rst only (`chdr_framer_2clk.v:107-109,129-131`,
`chdr_deframer_2clk.v:56-58`). Obligation (block 8 / image): **ce_rst and bus_rst are asserted together** (the X310
does: `x300.v:404-426`); the gate's reset test asserts both. Block 4's "whatever follows the core is cleared by the
same reset" is met under that condition only.

## 3. Settings registers (write side; ce_clk, 8-bit address, 32-bit data; `setting_reg` except 147 / 148 / 154-156,
which have a second write source and are plain registers with the same strobe decode)

v5 addresses are kept for the registers v5 also had (137-140); everything else is new. `P` = pulse (1 clock on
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
| 147 | SR_T_START_LO | 32 | FFFF_FFFF | T [31:0]. The lane's `t_start` = {HI, LO} **only when both halves were written since the last accepted arm** (`t_lo_w & t_hi_w`), else all ones (cycle 3 S1: {HI, FFFF_FFFF} alone would open up to 21 s late) |
| 148 | SR_T_START_HI | 32 | FFFF_FFFF | T [63:32]. **Both halves go back to all ones and `t_lo_w` / `t_hi_w` to 0 on the clock after every accepted arm; ce_rst the same** (the lane latches T on the arm clock; a host write on that same clock loses to the reset, register and bit alike): an arm without a freshly written T opens for nothing; a stale half cannot be reused. Host order: T (both halves) BEFORE the arm, and far enough ahead for the tap load + checks + taps_done that follow the arm (~77 ms per lane) |
| 149 | SR_N_TICK | 16 | 0 | lane `n_tick` (DDC decimation N) |
| 150 | SR_GMASK | 4 | 1 << INST_ID | `sync_gmask` |
| 151 | SR_ARM | P + bit 0 | | lane `arm`, `load` = data[0] (the register output is valid on the pulse's clock) |
| 152 | SR_HALT | P | | lane `halt` |
| 153 | SR_TAPS_DONE | P | | lane `taps_done` |
| 154 | SR_TW_ADDR | 14 | 0 | tap write pointer := data |
| 155 | SR_TW_DATA | 25 | | tap write: taps[pointer] := data, then pointer + 1 |
| 156 | SR_TW_BCAST | 1 | 0 | 1 = this lane also takes the broadcast bus `tw_i_*`. **The bit can be 1 only while the lane's load is pending**: `bcast <= ld_pending & (write ? data[0] : bcast)` (`ld_pending`: from the clock after an accepted arm with load 1 until taps_done / halt / soft reset / in_sof_clr / ce_rst). A write while not pending is dropped (reads 0): written after the arm, for that load only |
| 157 | SR_K | 4 | 8 | `sync_k` (controller clamps 5..10) |
| 158 | SR_TMO | 20 | 65536 | `sync_tmo` (controller: 0 and 1 -> 2) |
| 159 | SR_CLR_FLAGS | P | | clears `clr_bad` |

Writes to any other address (the v5 reload / mask addresses 131-134 included) do nothing and cannot block: the v5
`axi_setting_reg` FIFOs behind them are not instantiated (core obligation "tie the settings-bus side of SR 131-134
ready").

**Tap write.** Pointer `tw_ptr` (14 bit): SR_TW_ADDR loads it; each SR_TW_DATA write gives one `tw_we` clock -- the
clock after set_stb (the register's `changed`) -- with `tw_addr = tw_ptr`, `tw_data = data[24:0]`, then `tw_ptr + 1`
(always, whether or not the resampler accepts the write). Address = row * 32 + tap (0..8223); the resampler
rejects rows above 256 and anything outside its loadable window (tw_err). Lane write = own write, OR, when
SR_TW_BCAST = 1 AND the lane's load is pending (review S5: a lane armed with load 0 is loadable until its first
sample and must not take another lane's taps), the broadcast bus registered once (`tw_i_*`); if both fall on one clock the own write wins and the
broadcast one is lost (the lane's tw_cnt shows it; host rule: never write a broadcast lane directly during a
broadcast load). `tw_o_we` = register of (own tw_we AND ld_pending), `tw_o_addr / data` registered with it (a lane that is not
loading broadcasts nothing); the receiving lane registers `tw_i_*` once and applies `bcast` after that register. Block 8: every lane's `tw_i_*` = lane 0's
`tw_o_*` (lane 0's own `tw_i_*` tied 0). A broadcast load = arm every lane of the group with load 1, write
SR_TW_BCAST 1 on lanes 1-3, load through lane 0, check tw_cnt / tw_sum / tw_err on EVERY lane (O2), taps_done on
every lane. MON lanes (own r) load through their own registers. The broadcast is usable only when lane 0 itself
loads the same taps (its own write is what is broadcast).

Assumption (review M3): one settings write per command packet, as UHD 3.15 and the sim library send them
(`cmd_pkt_proc.v:204-232`); a multi-write command packet would repeat pulses.

## 4. Readback (`rb_data` registered on ce_clk, selected by `rb_addr`; 64 bit; `rb_stb` 1)

v5 addresses kept for the readbacks v5 also had (128, 131, 134, 136, 137, 138, 141; 131 and 141 have a new layout).

| addr | name | content (bit ranges; everything else 0) |
|---|---|---|
| 128 | RB_NUM_TAPS | core constant, from `v6_lane.core_num_taps` |
| 131 | RB_STATUS | [55:48] gate_seq, [47:40] gate_flags, [34:32] det_occupancy, [19:16] gate_mask_open, [3:0] det_mask (v5 field positions; the v5 epoch byte [63:56] is 0) |
| 134 | RB_FRAME_COUNT | [31:0] gate frame counter |
| 136 | RB_INST_ID | INST_ID |
| 137 | RB_FFT_MAX | core constant, `core_fft_max` (4) |
| 138 | RB_PFB_MSB | core constant, `core_pfb_msb` |
| 141 | RB_FAULT | [0] any of [4:1]; [1] up_stall; [2] frame_err; [3] gate packet discarded (gate_flags[3]); [4] gate channel-order error (gate_flags[1]). All must stay 0. [1]-[3] are sticky until ce_rst (`v6_chan_top.v:385-401`, `v6_chan_pkt_gate.v:190`); [4] is cleared by every arm (core soft reset). No per-run view exists: the core gives levels, not events (review cycle 2 B2) -- once [1]-[3] is set, later runs cannot be certified for that flag until the FPGA is reloaded (H10) |
| 142 | RB_VERSION | 64'h5636_0004_0000_0001: "V6", M 4, register-map version 1 |
| 144 | RB_SYNC | [1:0] state (0 IDLE 1 ARMED 2 RUN); [2] gate_open; [3] vita_ok; [4] late; [5] early_data; [6] rst_seen; [7] arm_refused; [8] eob_seen; [9] time_err; [10] fifo_full_seen; [11] mask_err; [12] member_missing; [13] ready; [14] fill; [15] arm_quiet; [27:16] lvl_max; [28] ld_pending; [47:32] stale_pkts; [63:48] notime_pkts |
| 145 | RB_T_FIRST | lane t_first |
| 146 | RB_T_REL | lane t_rel |
| 147 | RB_T_GO | lane t_go |
| 148 | RB_VITA_FIRST | lane vita_first |
| 149 | RB_CNT | `sync_cnt` now (liveness; the unit of 145-147) |
| 150 | RB_RS | [13:0] tw_cnt; [31:16] sat_cnt; [32] sat; [33] tw_err; [61:48] tw_ptr |
| 151 | RB_TW_SUM | [31:0] resampler tw_sum |
| 152 | RB_CFG0 | [31:0] lo_half; [39:32] ant; [43:40] gmask; [47:44] K (the register: raw, and used by the controller on lane 0 only); [48] load (of the last SR_ARM write, accepted or not); [49] tw_bcast |
| 153 | RB_CFG1 | [31:0] step; [47:32] n_tick; [56:48] fcap |
| 154 | RB_T_USED | the `t_start` value on the clock of the last accepted arm (wrapper shadow of what the lane latched; all ones if a half was missing) |
| 155 | RB_CFG2 | [15:0] thr_t; [27:16] win_half; [51:32] tmo |
| 156 | RB_SYNC2 | [3:0] clr_tx_cnt; [7:4] clr_rx_cnt; [8] clr_bad; [9] clr_hold now; [10] t_lo_w; [11] t_hi_w; [12] flush_tx; [13] flush_rx; [31:16] out_pkts = packets handed to the framer (tlast beats accepted: valid AND ready; 16 bit, wraps; ce_rst only) |
| 157 | RB_USED | shadows latched on the last accepted arm: [31:0] lo_half; [39:32] ant; [43:40] gmask; [48] load; [63:49] 0 |
| 158 | RB_USED2 | same: [31:0] step (the register on the arm clock; the resampler samples it one clock later -- equal, one write per command); [47:32] n_tick |
| 159 | RB_T_START | the live SR_T_START registers {HI, LO} (all ones after an accepted arm) |
| other | | 64'h0BADC0DE0BADC0DE (v5 the same) |

All sources are ce_clk registers of the same domain as `rb_data` and noc_shell's command logic (`noc_shell.v:240-297`):
no crossing. A 64-bit value is read in one transaction (no torn read). A read is two commands (address, then read):
the answer is the state on the second command's set_stb clock; exactly one user register stage is allowed
(`noc_shell.v:277-298`, `cmd_pkt_proc.v:204-245`).

## 5. Obligations taken over, and where each is met

| from | obligation | met by |
|---|---|---|
| block 3 | settings-bus side of SR 131-134 can never block | section 3 (no FIFO behind them) |
| block 3 | the core needs one reset at start; never send in reset | inside v6_lane (block 6) |
| block 4 | `gate_hold` holds the core input | inside v6_lane (block 6, proven) |
| block 4 | whatever follows the core is cleared by hard_reset | ce_rst together with bus_rst (obligation on block 8, section 2 "Resets"); gate item 11 |
| block 4 | frame_err reported | RB_FAULT [2] |
| block 5 O2 | step before the clear; tw_cnt / tw_sum / tw_err readable | SR_RS_STEP, RB_RS, RB_TW_SUM (host order: block 11) |
| block 5 O3 | broadcast tap write | section 3 |
| block 6 W1 | per-beat data + per-packet has_time / eob / vita_time + in_sof_clr | section 2 |
| block 6 | host registers latched at arm; pulses arm / halt / taps_done; K / TMO; proof readback | sections 3, 4 |
| plan A | RB_FRAME_COUNT stays | RB 134 |

New obligations this block creates:
- **Block 8**: wire `sync_*` and `tw_*` as section 1 says; the controller's `gmask` input = {lane 3 .. lane 0}
  `sync_gmask`; `k_in` / `tmo_in` = lane 0's; ce_rst and bus_rst together. Timing: the controller's release is
  registered (block 6 revision 5), so lane -> controller and controller -> lane are separate register-to-register
  paths, one top-level route each; the image build (block 10) is where they are proven.
- **Host (block 11)**: H1-H5 of block 6 (H3 is made precise here: T is written BEFORE the arm and must lie beyond
  the tap load that follows it); plus
  **H6** a clear (UHD writes SR_CLEAR_TX_FC / RX_FC in its block clear) only while the lane is quiet (RB_SYNC[15])
  and its output has drained -- FPGA-side criterion: `out_pkts` minus its baseline == noc_shell's `dataout_pkt_cnt`
  (RB_GLOBAL_PARAMS, `noc_shell.v:284`) minus its baseline, modulo 2^16, baselines taken at start (a bad clear
  offsets the two for good: take new baselines); complete old-run packets still in the
  framer / output port leave after the next arm otherwise (plan H.1). At exit the host halts every lane before UHD's
  destructor sets the flush bit; at start it halts every lane first. `clr_bad` / `clr_tx_cnt` / `clr_rx_cnt` show
  what really happened. Also nothing may be in flight on the INPUT side at a clear: the deframer hold is built for
  a last old packet completely inside the deframer (512-line body FIFO). If part of an old packet still sits in
  noc_shell's input port when the deframer is reset (the bench writes 125 before 126 per lane; this design text
  takes UHD's order as 126 then 125, not verified against the UHD source here), its remaining lines can reach the
  freshly reset deframer after the hold and be taken as a header -> the next packet misframed (block 7 review
  2026-11-13, finding 5). UHD clears at connect time, before any stream runs; a restart with halt + drain (H1)
  leaves nothing in flight;
  **H7** K / TMO go to channelizer 0; **H8** read RB_VERSION and refuse anything else (a v5 image answers 0BADC0DE at
  142 and has another NOC_ID); **H9** broadcast load: arm every lane (load 1), write SR_TW_BCAST 1 on lanes 1-3, load
  through lane 0 (which must itself be loading), check tw_cnt / tw_sum / tw_err on EVERY lane, taps_done on every lane;
  **H10** RB_FAULT: baseline at start (as v5, `rx_channelize_v5.cpp:1125`); any change = fault; a set sticky bit means
  that flag can no longer certify later runs; **H11** validate W0 == {A5, ant, 0000} and the CHDR length on every
  received packet; **H12** the proof lines print RB_T_USED / RB_USED / RB_USED2 (what the run really latched) and
  RB_SYNC2 (clr_bad, counters, flush levels); **H13** frame_count wraps after 2^32 frames (86 s at 100 MS/s,
  `v6_chan_top.v:47`); **H14** the block XML must be installed in the UHD environment (`share/uhd/rfnoc/blocks`,
  HANDOFF 2026-10-27).

Naming: `noc_block_channelizer_v6` follows the Ettus `noc_block_<name>` convention the image builder needs; it is
the one v6 module without the `v6_` prefix (CONSTRAINTS floor: no clash, the v5 module is `noc_block_channelizer`).

## 6. Gate (planned)

Testbench: SystemVerilog with the Ettus simulation library (`usrp3/sim/rfnoc/sim_rfnoc_lib.svh`, read in place, never
written; compiled into `v6/rtl/noc/build`): real crossbar, real noc_shell, real axi_wrapper; CHDR command / response
/ data packets from the library's testbench block. Two wrappers (INST_ID 0 and 2) through `RFNOC_ADD_BLOCK_CUSTOM`
+ explicit instances (shell instance named `noc_shell`, as the library's connect macro expects) + `v6_sync_ctrl`
(NL 4; lanes 1 and 3 tied off), wired as block 8 will wire them. Limits of the library, stated (review S10): one
testbench block = one crossbar port, so the two lanes' input packets are serialised -- the inter-lane skew of
t_first is NOT a result of this bench (block 9 measures it with real DDCs on separate ports); it issues clear = 1 / 0
only (no flush, no UHD flow-control sequence); `send()` makes even-length packets with one has_time per call, odd
ones go through `push_pkt` with a hand-made header.

1. NOC_ID read through the shell == 5636_4348_414E_3434 on both; RB_VERSION; RB_INST_ID; RB 128 / 137 / 138 ==
   the core's constants (hierarchical).
2. Every settings register: reset value read back; then a walking pattern and all-ones -> the CFG readbacks show
   exactly the register's width, every field at its place, nothing else disturbed; and **the value at the lane's /
   core's / resampler's port** (hierarchical) == the value written (thr_t, fcap 9 bit, win_half, step, lo, ant,
   n_tick, gmask, K, TMO).
3. Unknown readback address -> 0BADC0DE0BADC0DE; writes to 129-135 and 200 change no readback and do not stall the
   command path (the next read answers).
4. Pulses and flags, each bit of RB_SYNC / RB_SYNC2 / RB_RS made 1 at least once and 0 again: arm -> ARMED, quiet,
   ld_pending; halt -> IDLE; second arm while ARMED -> arm_refused; soft reset while ARMED -> rst_seen; gmask without
   self -> mask_err; a group member never armed -> member_missing; lane not ready at a timeout -> late; a passing
   packet before taps_done -> early_data; a lost packet -> time_err (and n_tick wired); back-pressure to full ->
   fifo_full_seen, fill (st_fill lasts ~3 clocks: checked by a hierarchical probe of rb_data's source, not through a
   command); T not rewritten before the second arm -> nothing passes, t written bits 0; only one T
   half rewritten (LO only; HI only, with packet times above 2^32) -> nothing passes, RB_T_USED all ones; an arm that is REFUSED does not consume T (the next accepted arm uses it);
   after a halt rst_seen stays 0 (halt and soft reset not swapped); RB_T_USED / RB_USED / RB_USED2 == what was
   written before the arm, unchanged by later register writes.
5. RB_FAULT: each of up_stall / frame_err / gate discard / order error forced high at the lane's port (simulation
   force) -> the right bit and bit 0; released -> back to the port's value.
6. RB_STATUS fields and RB_FRAME_COUNT == the lane's ports during a run (hierarchical), frame count advancing.
7. Tap load through SR_TW_ADDR / SR_TW_DATA (8,224 writes, a real non-identity tap set, step != 0) on lane 0 with
   lane 2 on the broadcast and load pending: both lanes tw_cnt 8224, tw_err 0, tw_sum == the host's checksum.
   SR_TW_BCAST written before the arm, after a refused arm, or after an arm with load 0: reads 0, tw_cnt stays 0.
   SR_TW_BCAST 0: stays 0. It reads 0 after taps_done; a second load through lane 0 does not reach a lane that did
   not set it again.
   Lane 0 not loading: its writes are not broadcast. Pointer readback; row > 256 -> tw_err. Own write and broadcast
   write on one clock (simulation force on `tw_i_*`, the library cannot place two commands 2 clocks apart): the
   own one wins.
8. End to end, DF pair: stale timed packets, an untimed packet, then a timed burst (first time T + 1, an
   odd-length EOB packet at the end) into both lanes through the crossbar: vita_first == T + 1 and vita_ok,
   stale / notime counts, t_rel equal on both lanes, late 0, time_err 0; core input (hierarchical probe) == the
   block 6 model (128 zeros + resampler model of exactly the samples the time gate must pass); every packet the
   wrapper sends -- taken by a CHDR monitor on the wrapper's own `o_t*` (the library's testbench block drops
   out-of-sequence packets silently, `packet_error_responder.v:28,87`) AND as received by the testbench, at least
   10 packets -- == the core's output beats (payload words, packet boundaries, odd and even lengths), W0 ==
   A5 / SR_ANT, W1 == SR_LO_HALF, CHDR length == 8 + 4 x words, sequence numbers consecutive, no has_time / eob.
   K and TMO: a second run with K 10 on lane 0's register -> t_rel - last first-ready == 10 (sync_k wired).
9. Back-pressure: the testbench stops reading (flow control fills, the framer stalls, gate_hold rises): nothing lost,
   RB_FAULT 0.
10. Clear (counters checked as deltas; the testbench streamer's sequence number is reset with every clear, since
    125 resets the wrapper's expected one): (a) clear on a quiet IDLE lane with the last old packet completely
    inside the deframer (crossbar side idle, part of it not yet taken by the lane), then arm + timed burst ->
    vita_first == T + 1, clr_bad 0; the clock L of the last old beat after the clear is logged and the mutant is a
    hold of min(4, L) clocks; (b) clear in RUN -> IDLE + rst_seen + clr_bad; (c) halt with the output stalled, clear
    within 1,024 clocks -> clr_bad (state IDLE: the arm_quiet term); (d) SR_CLR_FLAGS clears it; an arm does not;
    (e) a write to 125 with bit 0 -> clr_rx_cnt + 1 exactly (the write of 0 does not count), lane state untouched;
    flush levels follow bit 1.
11. ce_rst + bus_rst in the middle of a run, reconnect, then a complete new run: works, counters cleared.
12. Negative controls (mutants, each must fail a real check): NOC_ID = the v5 value; has_time taken from bit 124;
    eob from bit 125; in_time from the header half; in_last tied 0; clr_hold = the bare pulse; clr_hold 4 clocks (mutant hold4);
    clr_bad from state only (no arm_quiet); clr_bad cleared by an arm; clr_rx_cnt without the bit-0 test; sync_tmo /
    sync_gmask not connected; mask_err / member_missing swapped; shadows latched on any SR_ARM write; out_pkts
    counting valid without ready; lvl_max / stale / notime / sat_cnt each shifted (value checks in items 4, 8);
    BCAST writable while not pending; T from one half; SR_HALT and SR_SOFT_RESET swapped; T
    cleared on any SR_ARM write; tw_o not gated; SR_ARM
    on another address; arm without the load bit; lo / ant swapped; one RB field shifted; fcap wire 5 bit with a
    9-bit readback; step not connected; n_tick not connected; tw pointer not incremented; broadcast not gated by
    ld_pending; broadcast enable ignored; release not connected; sync_cnt not connected; sync_k not connected; soft
    reset not connected; T_START halves swapped; T_START not cleared at arm; RB_FAULT bit stuck.
13. XML (`uhd/pfb_quad_v6.xml`, blockname `pfbquad` -- no trailing digit, UHD appends `_<n>`; no `<arg>` with a register action): every name / address ==
    the RTL's localparams (script), id == NOC_ID, parses.
14. OOC of `noc_block_channelizer_v6`: ce_clk 214.286 MHz + bus_clk 187.5 MHz asynchronous (`x300/timing.xdc:78`),
    X310 build strategy; ports: the crossbar side half a bus_clk period each; `sync_*` and `tw_*` are top-level
    nets: `sync_release`, `sync_cnt`, `tw_i_*` come from registers; `sync_armed / ready / fill / arm_ok` are a few
    LUTs behind lane registers and feed the controller's logic (logic -> route -> logic): half a ce_clk period each
    side here, the whole path is proven in the image build. The framer's ready goes combinationally into the gate's
    reader (v5 had a FIFO there): in this OOC run it is an internal path and is timed.
15. Vivado project `project/v6_noc.xpr` (sources, constraints, the simulation set).

## 7. Review record

Revision 1 -> 2 (cycle 1, fresh context, single model; cross-model skipped -- HemP's standing preference): 1 blocker
(a precondition: block 6 was not gated when the design was written -- RTL of block 7 starts only after block 6's gate
passes), 10 should-fix, 11 minor (`DESIGN.rev1.md` = the reviewed text). Acted on:

| # | finding | done |
|---|---|---|
| S1 | in_sof_clr pulse precedes the deframer's FIFO reset: next packet lost; SR 125 has no pulse at all | clr_hold 64 clocks, also from a write to 125; block 6 gate `sclr3` / `sclr3p` |
| S2 | a clear with a packet open on the output sends a fragment with a valid header | out_drop to tlast, out_cut, host rules H6 / H11 |
| S3 | "ce_rst resets everything" false for the bus_clk halves | obligation ce_rst + bus_rst together; gate item 11 |
| S4 | when UHD clears is unproven; flush bit ignored | clr_cnt readback (settles it on hardware); host halts before exit / at start (H6) |
| S5 | stale SR_TW_BCAST overwrites a load-0 lane's taps | broadcast only while ld_pending (lane export) |
| S6 | T_START stale after the first run | both halves back to all ones after every accepted arm; t_start_fresh |
| S7 | core constants not at v6_lane's ports | v6_lane exports them (block 6 revision 5) |
| S8 | release loop across 3 modules in one clock | controller release registered (block 6 revision 5); OOC port budgets stated |
| S9 | gate could not detect: load bit, core-side wiring, RB_FAULT stuck, unexercised flags, STATUS / FRAME_COUNT, K / TMO wiring, odd packets, length | gate items 2, 4-8, 12 |
| S10 | sim library limits | section 6 preamble; skew claim moved to block 9 |
| M1-M11 | K / TMO readback meaning, quiet / ld_pending readback, single-write assumption, GATING for simulation only, citations, wording, CONSTRAINTS row (at completion), XML name / no arg actions, framer residue (H6), sticky faults (since-arm bits, H10), broadcast needs lane 0 to load, sim parameters forwarded | in the text |

GATING = 0 in the wrapper is a simulation option only (an arm's core reset can cut a count_cycle packet; v5 guarded
its soft reset the same way, `noc_block_channelizer.v:255-257`): the image always builds GATING = 1.

Revision 2 -> 3 (cycle 2, `DESIGN.rev2.md` = the reviewed text): 2 blockers, 11 should-fix, 8 minor.

| # | finding | done |
|---|---|---|
| B1, S1-S3 | out_drop has a 3-clock hole, triggers wrongly on 125, cannot see the bus side, and the bench would hide the fragment | output repair REMOVED; a bad clear is a host error made visible (clr_bad, two counters); 125 only counted; CHDR monitor on o_t* in the gate |
| B2 | since-arm fault bits blind after the first fault; order error is cleared by every arm | bits removed; RB_FAULT semantics stated per flag; H10 |
| S4, S5, S11 | clear / collision cases not placeable or mis-specified | item 10 re-specified (the one case clr_hold is for; hold-8 mutant); collision by force |
| S6 | T order contradicts block 6 H3 | T before the arm, beyond the load; H3 made precise |
| S7 | values a run used not readable | RB_T_USED, RB_USED, RB_USED2 shadows |
| S8, S9 | stale BCAST on a load-1 MON lane; tw_o driven when lane 0 is not loading | BCAST one-shot; tw_o gated by ld_pending |
| S10 | surviving mutants | tests + mutants added (items 4, 12) |
| M1-M8 | hold derivation, arm inside the hold, register kinds, TMO clamp text, new broadcast path (tested here, item 7), port budget wording, out_pkts for the drain, readback timing | in the text |

Revision 4 -> 5 (the gate, 2026-11-11): the deframer second_half finding above -> no deframer beat during the
hold; gate item 10 (a) checks "no deframer beat taken within 64 clocks of a clear" (fixed window) and reports when the
deframer's FIFO reset emptied it, on the behavioural FIFO and on the real FIFO IP netlists; mutant dfready (the gate
removed) must FAIL. Also found by the gate (bench, not RTL): a reconnect of the testbench block while its packet is
still on the crossbar cuts that packet and the crossbar's packet-atomic output to the lane then waits forever --
Ettus behaviour (UHD clears only idle connections; H4 / H6); the bench clears only an idle connection.

Revision 3 -> 4 (cycle 3, the last design cycle; `DESIGN.rev3.md` = the reviewed text): no blocker, 9 should-fix,
13 minor; all acted on in the text: T valid only with both halves (S1); BCAST can be 1 only while the load is
pending (S2); clr_bad survives the arm, cleared by SR_CLR_FLAGS (S3); clr_bad = clear while not arm_quiet, one term,
testable (S4, S5); the hold mutant defined from the logged clock (S6); live T readback (S7); FPGA-side drain
criterion (S8); obligations row corrected (S9); exact clocks for the tap write, T bits, shadows; flush levels; more
mutants; H13 / H14; module-name exception; blockname without a trailing digit (M1-M13).

RTL + gate review (2026-11-13, fresh context, single model; cross-model skipped -- HemP's standing preference), on
the RTL / bench / checker / mutants / XML before the full gate: 0 blockers, 5 should-fix, 5 minor. No RTL change.
| # | finding | done |
|---|---|---|
| 1 | ce_rst -> lane -> sync_arm_ok / sync_ready is a port-to-port path; half a period each side leaves 0 ns in the OOC | `constr/v6_noc_ooc.xdc`: false path for exactly these two ports, with the reason: in the image the path is the reset_sync register (`x300.v:422-426`) -> lane -> controller registers, timed in the block 6 OOC (`v6/rtl/sync/results/20261113_095533`) and in block 10 |
| 2 | one-half T cases checked only the shadow RB_T_USED, not the lane's latched T | flags1: per half, the written bit read alone (RB_SYNC2) and a timed packet the half-written T would pass must be stale; mutants `tbypass` (lane port fed {t_hi, t_lo}), `tlohi` |
| 3 | fault forcing at the wrapper's own f_disc / f_order nets cannot catch a wrong bit selection | the bench forces `gate_flags[3]` / `[1]` at the lane's port; mutants `discbit`, `orderbit` |
| 4 | clr_fifo_reset could pass with the deframer already empty | noise: DFEMPTY is evaluated on the clear clock itself (since 0), so D > 0 already proves a beat was waiting (D = 6 in run 20261111_185643) |
| 5 | clear order 126 then 125 with an old packet still in noc_shell's input port | trade-off: H6 extended (nothing in flight on the input at a clear) |
| 6 | flush_tx never driven; T written bits only read together | clr: 126 <- 2 / 0 checks flush_tx (no clear); mutant `ftxbit`; flags1 single-half reads |
| 7 | RB_STATUS compared only at a quiet moment (fields 0) | accepted (minor): the fields come straight from the core ports, layout as section 4 |
| 8 | the testbench's received packets compared on header fields only | accepted (minor): the block's own o_t* lines are compared with the core beats word by word; the crossbar after it is Ettus code |
| 9 | K / TMO of lanes 1-3 accepted and read back | already in the text (RB_CFG0 "used by the controller on lane 0 only", H7) |
| 10 | revision / mutant-count drift | RTL header -> revision 5; run_noc.sh -> 45 mutants; item 12 hold mutant = 4 clocks |
