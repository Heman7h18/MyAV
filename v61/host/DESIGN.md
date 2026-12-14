# v6 block 11 -- host `rx_channelize_v6` (design, revision 2: review cycle 1 acted on, section 10)

Plan row D.11: "bw -> N (DDC-representable), r, taps; LO/2 after lock; arm order (halt, drain, soft reset, arm, timed
start); groups per mode; new parser; proof lines". Offline gate: unit, replay, CLI refusals, ASan/UBSan.
HemP 2026-11-16: "Start the host program & make sure i should be able to stream max from ethernet cable".
New files only (`v6/host/`); v5 host files untouched. UHD 3.15 (conda env rfnoc3), C++14, one process owns the USRP.

## 1. What "max from the cable" is (arithmetic, derived here)

- Packet (BUILD_PLAN B): CHDR 8 B + W0 W1 W2 + IQ <= 349 words; largest = 1,416 B CHDR, 1,482 B of wire time
  (preamble 8, Ethernet 14, IPv4 20, UDP 8, CHDR 1,416, FCS 4, IFG 12). IQ share of the wire: 349 x 4 / 1,482 = 94.2 %.
- One 10 GbE link = 1.25e9 B/s of wire time -> at most 843 k full packets/s = **294 M IQ words/s**.
- One lane at bandwidth BW (the resampler output rate) with k channels open sends k x BW/2 IQ words/s (1:4 PFB,
  2x oversampled: 2 words per input sample with all 4 open). All 4 open: 2 x BW words/s.
- So on ONE 10 GbE cable, everything open: sum over lanes of BW <= 147 MS/s at 100 % of line rate.
  One lane at 100 MS/s all open = 200 M words/s = 68 % of the link: fits. Two lanes (the 2942) all open: each
  BW <= 73.6 MS/s at 100 %, ~66 MS/s at 90 %. With the gate closing idle channels the real traffic is lower.
- **This PC has ONE 10 GbE port** (`enp3s0`, Aquantia AQC113; `enp4s0` is the 2.5 G internet port, checked
  2026-11-16 with `ip link` / `lspci`). The XG image has two 10 GbE ports on the USRP; a second link needs a second
  10 GbE port on the PC (a switch does not add host bandwidth). The host supports it (`--addr2` -> UHD
  `second_addr`; UHD 3.15 has the key, `strings libuhd.so.3.15.0`), the budget doubles, but it cannot be tested here.
- FPGA ceiling per lane: PFB 1 sample / 2 ce_clk = 107.14 MS/s (BUILD_PLAN A); the host refuses BW > 100 MS/s.
- Host CPU (i5-12400F, 12 threads, 30 GB, NVMe): the v5 host was proven to ~6.85 Gb/s on 10 GbE (2026-10-28).
  Line rate needs (a) the socket drained by a thread that does nothing else, (b) no per-sample work for data nobody
  reads, (c) large socket buffers. Section 5.

**Budget rule.** Worst case wire = sum over lanes of `lane_wire_Bps(bw, 4, fcap)` (every channel open, the packet
size the gate really uses at that fcap: 4 w + 86 B per packet of w IQ words; fcap >= 8 enforced). Refused above
`--link-pct` (default 90 %) of the links' line rate unless `--oversubscribe` is given (then the gate must keep the
real traffic below the link). When it does not, the link back-pressures the lanes until the radio overflows -- and
**the radio's overflow does NOT reach UHD** (review B1: the radio ends its burst with EOB, `rx_control_gen3.v:236-243`;
the DDC re-sends its error packet as data, `axi_rate_change.v:424`; the lane closes its gate for good on the EOB,
`v6_sync_lane.v:211`). The host's dead-lane watchdog (section 4) finds it instead. The per-second line prints the
measured Gb/s.

## 2. Image and blocks (checked against `v6/rtl/top/rfnoc_ce_auto_inst_x310_v6.v`)

Lane l (0..3): `0/Radio_<l/2>` port l%2 -> `0/DDC_<l>` (chain 0; E10: chain 1 has no DSP) -> `0/pfbquad_<l>` -> host.
The 2942 has lanes 0 and 2 (frontends A:0, B:0); lanes 1 / 3 need the 2945 (refused when the frontend is absent).
Identity checks before anything is written (H8): RB_VERSION (142) == 5636_0004_0000_0001, RB_INST_ID == l,
RB_FFT_MAX == 4; the block XML `v6/rtl/noc/uhd/pfb_quad_v6.xml` must be installed in rfnoc3 (H14) -- without it UHD
names the blocks Block_n and the host stops with that message.

## 3. Bandwidth -> N, r, step, taps (BUILD_PLAN A; resampler DESIGN 1-2)

- N = the largest DDC decimation with 200 MHz / N >= BW. The stock DDC realises N = CIC (1..255) x 2^h, h = 0..3
  halfbands. The host enumerates the representable N, takes the largest with 200e6 / N >= BW, sets the DDC
  `output_rate` = 200e6 / N and refuses unless the read-back rate equals it to 1 S/s.
- r = BW / (200e6 / N), in (2/3, 1] for every representable BW in 0.1 .. 100 MS/s (checked by a unit test over the
  whole range); step = round(2^32 (1/r - 1)) (r = 1 -> 0).
- Taps: `design_taps(r)` ported from `v6/rtl/resamp/model/resamp_model.py` (Kaiser 8.6, fc 0.485 r, D 16, rows scaled
  to 2^22 after round-half-even, residue to the first largest tap); r = 1 -> identity rows. The C++ table must equal
  the Python table exactly: unit test against tables written by the Python model for a set of r.
- Checksum: tw_sum = rotl1(sum) + ((row x 32 + j) << 18 ^ tap) per write, in write order (`v6_resampler.v:136-147`,
  `gen_noc.py:48`).
- Taps survive rst and every run (resamp DESIGN 2): the host loads on the FIRST arm of each lane in a program run
  (their content is unknown) and afterwards only when r changes. Identity (r = 1) is loaded like any other set.

## 4. Start, stop, modes (blocks 6 / 7 / 9 obligations H1-H14)

Lane registers are written only while the lane is IDLE. Order of one start of a group G (DF: all chosen lanes, gmask
= their mask; MON: one lane, gmask = itself):

1. Halt: untimed radio STOP through the lane's streamer, SR_HALT, drain (the rx thread keeps reading; drained = no
   packet for 10 ms, or `--drain-ms`), then wait for RB_SYNC[15] arm_quiet (<= 50 ms) -- H3.
   **Program start (review B2):** UHD clears a block in `get_rx_stream` (SR 126 = 1, 0; the reviewer disassembled
   `device3_impl::get_rx_stream` in libuhd.so.3.15.0) and `block_ctrl_base::_clear` writes 126 then 125. So before any
   streamer exists: STOP every radio channel directly (both radios, both channels), SR_HALT all four lanes, wait,
   check arm_quiet and the flush levels; after each `get_rx_stream` read RB_SYNC2 (clr_bad, clear counters) and
   report a connect-time clear on a busy lane, then SR_CLR_FLAGS.
2. Radio: LO (`set_rx_frequency`, wait for `lo_locked` when the sensor exists, at least `--lo-min-ms`), gain,
   antenna RX2. DDC: output_rate (section 3), DDC frequency 0 (block 9 finding 12: a non-zero DDC frequency un-mixes
   the end of every stopped run).
3. Lane: SR_THRESH_T, SR_FCAP, SR_WIN_HALF, SR_LO_HALF = round(achieved LO / 2), SR_ANT = l, SR_RS_STEP, SR_N_TICK = N,
   SR_GMASK; lane 0 only: SR_K, SR_TMO, written while no lane is ARMED (H5, H7). Same N and step on every DF lane.
4. T = Radio_0 time now + margin, margin = load time (8,224 writes x measured write time, ~77 ms when loading) +
   `--margin-ms`. SR_T_START_LO, SR_T_START_HI on every lane of G (both halves, BEFORE the arm -- block 7 S1).
5. SR_ARM (bit 0 = load); then RB_SYNC must show ARMED and no arm_refused on every lane (review S4). Load decision:
   DF = one decision for the whole group (any lane needs taps -> every lane loads); DF with lane 0 in G -> SR_TW_BCAST
   1 on the others, SR_TW_ADDR 0 and 8,224 x SR_TW_DATA through lane 0 only (H9); otherwise each loading lane writes
   SR_TW_ADDR 0 + its taps itself. Then on EVERY loading lane, lane 0 first: RB_RS tw_cnt == 8,224, tw_err 0,
   RB_TW_SUM == host checksum (each 25-bit tap sign-extended to 32 bit), then SR_TAPS_DONE. Any mismatch: halt G,
   forget the loaded r (mixed taps survive reset), report, no start. The margin in step 4 counts one load per writing
   lane.
6. Timed START_CONTINUOUS at T (stream_now false) on every lane's streamer (UHD forwards it through the DDC to the
   radio); the radio stamps the first sample T + 1 (block 9 D1). Late check as v5: after the last command the device
   time is read back through every radio of G (each read waits for that radio's earlier commands); at or past T - 1 ms
   -> halt, new T with 2x margin, at most 3 tries. Known gap (review S1): a STOP queued behind a timed START that has
   not fired is popped after one chunk; that short burst can leave the DDC with stale time state -- caught by the
   proof / watchdog, recovered by the edge clear below.
7. Proof, read after T + 20 ms (DF and MON): RB_SYNC state RUN, gate_open, vita_ok; late, time_err, mask_err,
   member_missing, rst_seen, arm_refused, early_data, fifo_full_seen, eob_seen all 0; RB_T_USED == T;
   RB_USED / RB_USED2 == the values written; DF also: RB_VITA_FIRST equal on every lane (== T + 1), RB_T_REL equal,
   |t_first_i - t_first_j| <= TSKEW (64 ce_clk, provisional: block 9 gives no value). Printed as a "T" line
   (H12, with RB_SYNC2: clr_bad, clear counters, flush levels). Any failure: VERDICT FAIL for that start (the stream
   keeps running, flagged).
8. RB_FAULT baseline at program start; a bit newly SET in [4:1] = fault (H10; [4] is cleared by every arm, so 1 -> 0
   is not a fault).
9. **Dead-lane watchdog (review B1).** Every 100 ms for every running lane: RB_SYNC eob_seen, fifo_full_seen,
   time_err or gate closed -> the lane is dead; every second: RB_FRAME_COUNT not advancing -> dead (v5's stall
   watchdog). A dead lane's group is restarted automatically -- since 2026-11-24 at once, then with a backoff of at most
   `--restart-max-s` (default 2 s) between restarts; a start that fails is retried the same way (`--auto-max N` = the
   old rule: at most N per 60 s, then held) -- with a recovery step
   first: radio stopped, lane IDLE and drained, then SR 126 (1, 0) on the DDC and SR 125 (1, 0) on the pfbquad -- the
   clear UHD itself does on a connection, here for the DDC -> pfbquad edge only, to reset the DDC's rate changer
   (`v6_noc_block_ddc.v:247,281`). Not yet verified on hardware. Every dead lane is counted; VERDICT FAIL.

Stop: untimed STOP, SR_HALT, drain. Exit: halt every lane before UHD's destructor (H6).
Modes: DF (default) = one LO and one BW for all lanes, one group; MON = each lane its own LO / BW and its own group,
a change restarts that lane only; MON -> DF = full group restart; DF -> MON = nothing in the FPGA.
Never set the radio time (H2). No SR_SOFT_RESET in the normal sequence (the arm soft-resets the core itself).

## 5. Receive path (built for line rate)

Per lane, three stages, connected by bounded lock-free single-producer / single-consumer rings:

- **rx thread** (one per lane, nothing else): `recv(one_packet = true)` into a slot of a packet ring (2^16 slots x
  1,416 B = 93 MB per lane), never blocks on anything downstream: a full ring = the packet is counted `host_drop` and
  discarded (visible, never silent). UHD metadata: overflow, out_of_sequence (CHDR sequence gap = a lost packet),
  late, timeout, other -- each counted.
- **work thread** (one per lane): parse + validate (section 6), per-channel statistics (power, frames open), and for
  each channel that has a ZMQ subscriber (XPUB subscription count) convert and publish; channels nobody subscribes
  to cost nothing beyond the parse and the statistics; with `--record <dir>` it also appends every packet to
  `<dir>/lane<l>.v6pk` (8 MB buffered writes). A slow disk therefore stalls the work thread, never the rx thread: the
  ring fills and the rx thread counts host_drop (visible). Offline bench (step 4): one lane recorded at 1.41 x its
  maximum need, two lanes at 1.74 x one link.
- Only the rx thread calls `recv`; the control plane never reads the streamer (it watches the rx thread's last-packet
  time to know the lane is drained). Every control call goes through one mutex (`g_ctl`, as v5); starts and stops
  through a second one (one group operation at a time).

UHD transport: `recv_frame_size=1472` (1,416 B packets fit; v5 measured 1472 better than 8000 on 10 GbE,
`v5_emit.hpp:44-57`). Since 2026-11-24 (v6/runs/cores_20261123/PERMFIX_PROPOSAL.md) the host adds
`num_recv_frames=256` (UHD's own receive thread hands each packet over through a queue of this depth; UHD's default 2
limited one lane to ~365k pkt/s = the BW 80 lane deaths) and `recv_buff_size=100000000` (the kernel caps it at
net.core.rmem_max and reports the doubled value; UHD's flow-control window = 0.8 x that) unless given; `--uhd-defaults
off` drops both. It also pins the lane threads (`--pin`), predicts each lane's NIC RSS queue (`--queue-check`) and
checks the root tuning at start. MTU 1500 suffices (1,452 B IP packets); jumbo frames give nothing for 1,416 B packets.
Host tuning that needs root (HemP runs it, printed by `--tuning`): NIC ring `ethtool -G enp3s0 rx <max>`, IRQ
affinity off the rx threads' cores, rmem_max 64 MB.

## 6. Parser and per-channel streams

recv gives sc16 items; word = (I << 16) | Q with the v5 mapping detection (`v4_reconstruct.hpp` `detect_mapping` on
W0 / W2 of the first packet, H11). Per packet of n words:
- n >= 4; W0 == A5 << 24 | l << 16 (W0[15:0] == 0, HemP 2026-11-10); W1 == the lane's LO / 2 (warning counter, not a
  reject: a packet of the previous run can carry the old LO only if the drain failed); W2 = k channel numbers
  ascending (each 0..3), then 0xFF in every remaining slot, 1 <= k <= 4; (n - 3) % k == 0; F = (n - 3) / k <=
  min(fcap, floor(349 / k)). Anything else: `rejected`, counted per reason, packet dropped.
- Frames: frame f holds k words in slot order. Channel c's stream = its words; every packet also advances the closed
  channels by F frames, published as zeros (only to subscribed channels). This keeps the four channels of one lane
  frame-aligned across consecutive packets; it is NOT a time-exact stream (review S3): when every channel is closed
  between two packets, or after a lost packet (sequence gap) or a host_drop, the gap is invisible (no frame counter in
  the packet, BUILD_PLAN A) and the stream simply continues -- a consumer sees time compressed, and two lanes in DF
  can lose frame alignment (also after the H.11 cadence split). The ZMQ messages carry no frame index; an A-B pair
  stream like v5's needs the frame counter in the packet (HemP's option (a), BUILD_PLAN H.11) -- not in this image.
- ZMQ: one XPUB per (lane, channel), port `--zbase` + 4 l + c (default 5600..5615), fc32 interleaved I/Q scaled
  1/32768 (`--zfmt fc32`, default) or raw sc16 (`--zfmt sc16`, half the bytes), messages of up to 2 ms of samples,
  ZMQ_SNDHWM 64, ZMQ_DONTWAIT (a slow subscriber loses messages, counted `zdrop` = send refusals; ZMQ's own
  subscriber-side drops are invisible, as in v5). Metadata PUB `--meta-port` (5591): text lines P (rate-limited
  packet summary), S (per lane per second), T (start proof), E (errors), G (group). Control REP `--ctl-port` (5590):
  `status`, `start`, `stop`, `freq <Hz> [lane]`, `bw <S/s> [lane]`, `gain <dB> [lane]`, `thr <dB>`, `mode df|mon`.

## 7. Record file `lane<l>.v6pk`

File header 64 B: "V6PK0001", lane, fcap, LO Hz (double), BW (double), N, step, start unix ms. Then per packet:
u32 magic 0x56365050 ("V6PP"), u32 words n, u64 host receive time (ns, steady clock), u32 CHDR seq (from UHD
metadata when available, else counter), u32 flags, then n words (little-endian u32, W0..IQ as received).
A reader tool (`v6pk_read.py`, still to be written) prints / extracts channels. The record flags carry the start
number in [31:8] (bit 0 = sequence gap before this packet), so a reader can split runs; LO / BW changes after the
start are in the run log, not in the file header.

## 8. Per-second line and summary

S per lane: state, packets/s, IQ words/s, Gb/s on the wire (packets x their wire bytes), open-channel mask now,
per-channel open %, rejected (by reason), ovf, seq gaps, late, host_drop, zdrop, rec_drop, RB_FAULT change,
RB_SYNC2 out_pkts minus received. Link line: total Gb/s, % of the links' line rate. SUMMARY + VERDICT (PASS = no
reject, no overflow, no sequence gap, no host_drop, no fault change, every start's proof clean).

## 9. Offline gate (`v6/host/run_v6_host_tests.sh`, no USRP opened)

1. Build with -Wall -Wextra -Werror, and an ASan + UBSan build of the unit tests.
2. Unit: bandwidth plan over 0.1 .. 100 MS/s (N representable, r in (2/3, 1], step formula, refusals); taps ==
   Python tables (exact, several r incl. 2/3+, 0.8137, 0.99, 1.0) and checksum == `gen_noc.py` `tw_checksum`;
   parser accepts every packet the block 4 / 7 / 9 gates produced and rejects mutated ones (each reason); frame demux
   == a straightforward reference; budget arithmetic.
3. Replay: real RTL packets (block 7 / 9 gate outputs) through the parser + demux == the gate's own model output.
4. Throughput bench: synthetic packets at >= 1.2x line rate through ring + parse + demux (+ publish with one
   subscriber, + record to NVMe): sustained rate and CPU printed; PASS only above line rate with no host_drop.
5. CLI refusals (each bad option -> exit 2, nothing opened); `--check-args` binds every port and exits 0.

Not in revision 2: the antenna switch (fp_uart is in the image; v5 served it on :5570), silence pacing from
RB_FRAME_COUNT, the record reader, `check_device_free.sh` knowing ports 5590 / 5591 / 5600-5615.

Hardware rows (after HemP flashes the image): probe (4 x pfbquad, 4 x DDC), DF start on lanes 0 + 2 with a clean
proof, a throughput run at rising BW with as many channels open as possible (broadband input, low threshold; the
v6 RTL has no force-open register, so the S line's per-channel open % states what was really open) until the first
loss, the host keeping up at the measured link limit.

## 10. Review record

Cycle 1 (fresh context, single model; cross-model skipped -- HemP's standing preference), on revision 1 of this text,
2026-11-16: 2 blockers, 9 should-fix, 14 minor. Classified against the RTL / code:

| # | finding | class | done |
|---|---|---|---|
| B1 | radio overflow / late error never reaches UHD (DDC re-sends it as data; lane ends on EOB): a lane dies silently | valid, actionable -- confirmed in `rx_control_gen3.v:236-243`, `axi_rate_change.v:424`, `v6_sync_lane.v:211` | dead-lane watchdog + automatic restart with edge clear (4.9); section 1 text corrected |
| B2 | `get_rx_stream` clears the block before any halt | valid, actionable | start order: radios stopped directly, lanes halted, quiet checked, then streamers; clr_bad reported (4.1) |
| S1 | DDC keeps stale time state after a short EOB burst; the late-retry STOP causes one | valid; not simulated | recovery edge clear (4.9), text in 4.6; hardware check pending |
| S2 | late check weaker than v5 | contract misread (the code reads time back through every radio, as v5); text was unclear | 4.6 reworded |
| S3 | zero-fill not exact; no frame index | valid trade-off (no frame counter in the image) | section 6 states it |
| S4 | tap-load gaps: TW_ADDR, arm acceptance, read order, group decision, failed load, margin, sign extension | partly code-already-done (TW_ADDR 0 written, loaded r forgotten on failure); rest actionable | arm check, DF group decision, lane 0 read first, text |
| S5 | budget ignores fcap | contract misread (code uses the fcap packet size); text fixed | section 1 |
| S6 | bench does not test UHD recv / kernel / NIC | valid trade-off (needs the device) | tuning list extended (ring 8184, backlog, RPS); hardware row |
| S7 | 2945 4 lanes oversubscribe a radio crossbar port | valid | warning printed; watchdog covers the overflow |
| S8 | threading / record / run boundaries | actionable | section 5 text; run number in the record flags |
| S9 | flush levels, exit path, K / TMO once, IDLE wording | actionable / already in code | flush check at start; K / TMO once at start (code); exit halts every lane (code) |
| M1-M14 | IP size 1,444, 348 words at k 4, rmem cap, mapping detect, fcap clamp, seq field, power cost, antenna switch, fault bit 4, TSKEW, args placement, timestamps reset value, stale / notime, port check | M1, M9 fixed; M4, M5, M11 already right in the code; M8, M14 listed as not in revision 2; M10 TSKEW stays provisional (block 9 logs to be read); others noted |

## 2026-11-26 addendum (HemP: "51 BW should work", "72 + 72 in MON refused")
- Plan: r in (1/2, 1] (was (2/3, 1]); the 2^31 -> 2^31 - 1 coercion near r 2/3 is removed (the model and the RTL accept
  every 32-bit step). Below r 0.65 one NOTE per lane and bandwidth (N meta line, not an E line) gives the measured
  alias rejection and ripple (v6_plan.hpp filter_q, read pessimistically). See rtl/resamp/DESIGN.md addendum.
- Runtime `bw` / `mode df` link budget: each link on its own may rise only while <= the limit; the limit is the line
  rate with --oversubscribe (as at start), else max(90 %, the load accepted at start, now computed at the real radio rate).
- Open (pre-existing, not changed): configure_lane writes L.plan outside C.grp while the main loop reads it.
