# v6 build plan -- four 1:4 channelizers with exact bandwidth, synchronised start, new packet

Saved 2026-11-07, **revision 2** (same day): after an adversarial review of revision 1 (18 findings, all checked
against the source and folded in -- section I). **Status: blocks 1 (fft4), 2 (PFB fix), 3 (v6_chan_top, the 1:4 core) and
4 (M = 4 detector + packet gate) DONE offline 2026-11-10; nothing else built, nothing flashed.** Diagrams: `docs/diagrams/` (`python3 -I mk_diagrams.py`). Page: `docs/build_plan.html`
(`python3 -I docs/mk_build_plan_page.py`).

## Block diagrams

![v6 system](docs/diagrams/v6_system.svg)

![inside one lane](docs/diagrams/v6_lane.svg)

Coral = new in v6, purple = existing block copied into `v6/rtl/` and edited, grey = unchanged. Simplified in the
drawing: Radio -> DDC and DDC -> channelizer also pass the crossbar (as in v5); the sync controller lives in the top
level, wired into each block by new ports.

## A. Decisions

| topic | decision |
|---|---|
| structure | 4 lanes: Radio -> DDC (/N) -> resampler (x r) -> sync gate -> 1:4 PFB -> fft4 -> detector + gate -> 10 GbE |
| channel order | natural FFT order, same rule as v5: ch0 = 0, ch1 = +BW/4, ch2 = +/-BW/2, ch3 = -BW/4 |
| band edge | ch2 is centred on +/-BW/2 = the edge of the sampled band: half of it lies in the DDC/resampler transition band and its two halves come from the two band edges. Same physics as v5's ch8, but 1 channel in 4 instead of 1 in 16. The GUI marks ch2 "band edge" |
| bandwidth | N = largest DDC decimation the Ettus DDC can do (CIC 1..255 x halfbands 1/2/4/8) with 200/N >= BW; r = BW / (200/N), in (2/3, 1] for BW <= 100 MS/s. Range about 0.1 .. 100 MS/s |
| rate ceiling | fft4 takes 1 word/clk (block 1: proven) and the PFB 1 sample per 2 ce_clk (S2) -> 107.14 MS/s by sim. The v5 host limit 71.43 MS/s (`rx_channelize_v5.cpp:89-90`, ce_clk/3) came from the theseus TB's 2/3 duty, not from the RTL; no hardware has run above 66.67 MS/s. Block 3 sims the full core at 1 sample/2 clk; row 13 tests 80 and 100 MS/s |
| fft4 | inverse DFT4, BFP (BLK_EXP 0..3), convergent rounding; overflow corner = option A (as 1:16) |
| exp_shifter | unchanged, HEAD_ROOM 2 as in the 1:16 (HemP: do not touch the scaling). Effect at M=4: output = X/4, i.e. a tone comes out at about its input amplitude (12 dB fewer output codes than the 1:16 for the same input); wrap (C19) only at the e = 3 corner. **Measured (block 3):** a 50 % FS tone no longer wraps (v5 wraps 964 words); a weak tone (60 LSB in 6-LSB noise) gets 38.8 dB SNR against v5's 49.9 dB, same 16-bit output floor |
| input level | **the PFB output wraps without saturation** (theseus `dsp48_pfb_rnd.v:10`, v5 identical): a steady tone is safe to full scale (arm gain 1.0002); any input is guaranteed safe only below 14,205 = 43.4 % FS (-7.3 dBFS). 0.97 FS tone + noise: 8 of 3,925 frames destroyed in v6 (v5: all, with C19). Gain plans should keep peaks below -7.3 dBFS, or a saturating v6 copy (HemP decides). **Block 5 lowers it:** the resampler's worst-case gain (sum abs(h) up to 2.24 at r 0.99) moves the PFB's 43.4 % FS limit to the resampler output -> any input is guaranteed safe only below ~19 % FS (-14.2 dBFS) at r 0.99, 24.5 % FS (-12.2 dBFS) at r 0.70; a steady tone stays safe to full scale (passband gain 1.0); the resampler itself saturates, never wraps |
| sync | arm per lane, only after halt + drain + soft reset. ready = the lane's first resampled sample in its hold FIFO. A lane releases when every lane of its group is ready, K = 8 clocks later (register 5..10), one ce_clk edge for the whole group |
| sync timeout | **starts on the first ready report from ANY lane of the group** -- whichever lane it is, never a fixed lane, and never at arm (revision 1 started it at arm; the host schedules T 5..200 ms ahead, so every DF start would have timed out). Runs 65,536 ce_clk (306 us, register), or until any group lane's hold FIFO is half full (1024; was 3/4 -- block 6 review, H.10), whichever is first -> release the group anyway; a lane not ready by then is flagged late. All lanes ready first -> normal release K clocks later, timeout cleared |
| hold FIFO | 2048 samples per lane (2 x RAMB36). Never overflows while ARMED: the half-full release above fires first (then 1,024 free entries = 10.2 us of total stall at 100 MS/s before back-pressure reaches the radio) |
| restart flush | on every release the sync gate first feeds 128 zero samples (PFB history = 32 taps x 4 phases), the resampler delay line is cleared at arm. The core reset does NOT clear the PFB sample memory: the 64 frames the flush produces carry the old content as it drains; from frame 64 (the first with a new sample) the output is old-sample-free and identical in every lane (block 6 gate). The detector's integrator skips those 64 frames and warms up 256 frames after them (block 6 review) |
| groups | DF/COH: every active lane armed with the same group mask (0101 on 2942, 1111 on 2945). MON: a lane is its own group (mask = itself), so several MON lanes can arm at once without waiting for each other. MON -> DF = full coherent restart; DF -> MON = nothing in the FPGA. No mode bit in the FPGA |
| proof readback | per lane: 64-bit ce_clk count at first sample, count at release, late flag, and the vita_time of the lane's first input packet (the wrapper receives the CHDR header, `noc_block_channelizer.v:90,99`) = which ADC sample started it |
| frame counter | none in the packet (HemP). RB_FRAME_COUNT readback stays (v5 host silence pacing reads it, `rx_channelize_v5.cpp:257`) |

**Consequence of no frame counter in the packet:** the host cannot time-fill silence exactly when all 4 channels
were closed, and after a lost packet in DF cannot re-match lane A and lane B frame by frame (CHDR seq only shows a
loss). Adding it later = one word in the gate + the host parser.

## B. Packet

Inside the CHDR payload: 3 header words, then IQ.

| word | bits | content |
|---|---|---|
| W0 | [31:24] / [23:16] / [15:0] | 0xA5 marker / antenna number (RF lane 0..3) / **0** (HemP 2026-11-10: kept empty) |
| W1 | [31:0] | LO frequency / 2, in Hz (0..8.59 GHz, +/-1 Hz). 446,105,006 Hz -> 223,052,503 = 0x0D4B82D7 |
| W2 | 4 x [7:0] | active channel numbers in order, 0xFF = empty slot (e.g. 01 03 FF FF) |
| IQ | [31:16] I, [15:0] Q | signed 16, frame-interleaved, as v5 |

Frames per packet = min(fcap, floor(349/k)) = 349 / 174 / 116 / 87 for k = 1..4 open channels: **the gate's fcap
register becomes 9 bit, reset 349** (v5: 5 bit, clamp 22, `chan_pkt_gate.v:73`, SR 138 reset 22 -- would give
22-frame packets). CHDR payload <= 352 words.

Wire (largest packet, 1482 bytes of wire time): preamble + SFD 8 | Ethernet 14 | IPv4 20 (length 1444, TTL 16,
protocol 17, `chdr_eth_framer.v:76,79`) | UDP 8 (length 1424, checksum 0, `:83,84`) | CHDR 8 (pkt_type 0 = data,
has_time 0, eob 0 -- `noc_block_channelizer.v:192`; seq 12 bit, length 1416; SID) | W0 W1 W2 12 | IQ <= 1396
(94.2 %) | FCS 4 | IFG 12. Smallest packet = 70-byte frame.

## C. Ground rules

1. v5 stays rebuildable: v6 code lives in `v6/`, every copied module is renamed `v6_*` (no name clash in a shared
   file list), the theseus tree, `v5/` and `fpga-uhd-3.15/` are never written. The image is built from a separate
   copy of the Ettus tree (`v6/build/fpga-uhd-3.15-v6/`, made once by `cp -a`).
2. Same tools as v5: Vivado 2018.3 via `~/xilinx_shim`, UHD 3.15 (rfnoc3), target X310_RFNOC_HG.
3. Every block passes one gate: HemP's Vivado project (sources, constraints, sim set, runs) + unit testbench with a
   bit-exact Python model + negative controls (deliberately broken copies must FAIL) + OOC synthesis and
   implementation at 214.286 MHz (WNS >= 0) + fresh-context review + local commit.
4. CONSTRAINTS.md v6 section: **approved by HemP 2026-11-10 and added to CONSTRAINTS.md**.
5. Vivado licence ends **04-Jan-2027** (58 days on 2026-11-07). Schedule in section G.

## D. Build order

| # | block | work | done when |
|---|---|---|---|
| 1 | **fft4** (new) -- **DONE 2026-11-07, gate `results/20261107_202728` ALL EXPECTATIONS MET 32/0** | `v6/rtl/fft4/`: 4-point inverse DFT, BFP, convergent rounding, 1 word/clk, back-pressure safe, registered s_tready, all xfft ports (config/status/events tied off) so the chan_top instance only changes its module name; Vivado project `project/v6_fft4.xpr` | 12 rate/stall cases (2 seeds) x 80,000 words bit-exact; 5 tlast-error cases; 4 mid-stream resets; AXI output stability; in_stall 0 + latency 6 clk at full rate; 8 negative controls caught; OOC with every port timed WNS +0.920 / WHS +0.111 ns, 888 LUT, 1,004 FF, 0 BRAM, 0 DSP; 2 fresh-context reviews (no RTL defect; evidence gaps closed). Note: the real xfft cannot be compared at 4 points (its smallest length is 8, `xfft.xml`) |
| 2 | **PFB gap fix** -- **DONE 2026-11-10, `v6/rtl/pfb/`, gate `results/20261110_112838` ALL EXPECTATIONS MET 65/0** | root cause: the output phase tag `phase_d[3..38]` shifted on `tvalid_d[5]` while the MAC data advances on `tvalid_d[6]` and the FIFO samples both after edge T+7 -- the last word before every input gap left with the previous word's phase (= C20 and C21, also in v5). Fix `v6_pfb_2x`: one token, shift on `tvalid_d[6]` (+ a second, name-only line: its tap controller is the renamed `v6_mem_ctrl_pfb` reading `v6_tap_rom_m4`; gate re-run 65/0) | full chain identical to back-to-back at 8 cadences x M=4/16; model 80.6 / 79.7 dB, 0 bad frames at every cadence; PFB alone with gaps inside frames + output stalls identical; original + d7 mutant caught; OOC WNS +0.104 ns (worst path = unchanged tap-load path) |
| 3 | **v6_chan_top** -- **DONE 2026-11-10, `v6/rtl/core/`, gate ALL EXPECTATIONS MET (README)** | input_buffer -> v6_pfb_2x -> circ_buffer -> fft4 -> exp_shifter (HEAD_ROOM 2) -> downselect -> count_cycle (temporary); every M=16 constant changed; new sticky `frame_err` | each stage bit-exact vs its model at 7 input rhythms, output data rhythm-invariant; independent scale check; output error vs filter model 0.49 LSB (v5 control 0.51-0.57); isolation agrees with the model, leakage at or below one output LSB (-84 dBc at 50 % FS); soft/hard reset and both flags proven; 3 negative controls; OOC WNS +0.151 ns, 2,100 LUT, 38 BRAM, 69 DSP. Findings in section F |
| 4 | **v6 detector + gate** -- **DONE 2026-11-10, `v6/rtl/gate/`, gate `results/20261110_185154` ALL EXPECTATIONS MET 50/0 (README)** | `v6_chan_activity_det` = the v5 detector with the channel count a parameter M (M = 16: cycle-for-cycle identical to v5); `v6_chan_pkt_gate` = the v5 gate at M = 4 with the v6 packet (W0 {A5, ant, 0}, W1 LO/2, W2 channel slots), exp_ch wraps at 4, fcap 9 bit clamp 1..349, lo / ant latched on `sync_release` and carried per packet; in `v6_chan_top` (GATING = 1, default; GATING = 0 = block 3 core), control inputs registered once | gate unit bit-exact vs a spec model at 12 rhythm / back-pressure runs (identical output, 12 different clock counts), header-queue and payload-buffer overload (whole packets only), hard reset under load, sampling clock pinned; DET16 0 mismatches vs v5 on H / L / Q; DET4 H4 / L4 / Q4 / P4 / I4; whole core lockstep word by word vs the model with the detector live at 5 rhythms, forced-mask output identical at every rhythm (tlast rhythm-invariant); 17 negative controls; OOC WNS +0.149 ns. Findings: hard-onset neighbour opens (v5 the same), fcap 349 onset loss, header-queue headroom (README) |
| 5 | **resampler** (new) -- **DONE 2026-11-10, `v6/rtl/resamp/`, gate `results/20261110_213206` ALL EXPECTATIONS MET 54/0 (README, DESIGN rev 3)** | polyphase 257 x 32 rows, 25-bit taps (unit 2^-22), linear interpolation between phases, 32-bit step latched at clear, 1 output / 2 clk, taps writable only from a clear until the first sample (tw_cnt / tw_sum / tw_err), bitstream INIT = identity; 70 DSP, 16 RAMB36, OOC WNS +0.569 ns. Obligations O1 (block 6: hold the input from arm to taps_done), O2 (host: step before clear, read the load counters), O3 (block 7: broadcast write) | bit-exact vs model for r = 0.70 / 0.765 / 0.8 / 0.9 / 1.0; two lanes fed the same input give identical output |
| 6 | **sync release** (new) -- **DONE 2026-11-11, `v6/rtl/sync/`, gate `results/20261111_150935` ALL EXPECTATIONS MET 11/0 (README, DESIGN rev 5); arm-skew fix (`DET_START_AT_RELEASE` 1) re-gated `results/20261113_095533` 13/0, OOC WNS +0.065 ns** | `v6_sync_lane` (time gate at start of packet, resampler input hold, 2048 hold FIFO, 128-zero flush, settle guard, proof latches), `v6_sync_ctrl` (group masks, registered all / any / fill, K window, timeout from the first ready of ANY member, half-full release, registered release edge, 64-bit counter), `v6_lane` (+ resampler + core; detector skips the flush frames), `v6_sync_group` (reference wiring) | 37 + 33 scenarios (2,104 checks) on 4 real lanes: core input bit-exact vs model, release edges to the clock, every flag, restart identical across lanes (packets + detector state) after old streams of 6 kinds, 5 cadences, N 2/3/7, r 0.70-1.0; 41 mutants + 2 named negative controls caught; OOC of the 4-lane group WNS +0.121 ns (X310 strategy; default directives fail at -1.45 ns -- block 10 warning). Finding for HemP: DF lanes at different input cadences can split their packet framing (H.11) |
| 7 | **noc_block_channelizer_v6** -- design rev 4 (3 review cycles), RTL + gate in progress (`v6/rtl/noc/`) | new register map (LO, antenna, resampler step + taps, arm/group/K/timeout, fcap, proof readbacks; up_stall + frame_err in a status readback), new NOC_ID, block XML; tie the settings-bus side of SR 131-134 ready (the v5 top's always-ready reload/select outputs are gone) | wrapper TB register write/readback; negative control: v5 NOC_ID / unknown register read gives the default |
| 8 | **top level** -- **DONE 2026-11-11, `v6/rtl/top/`, gate `results/20261111_193607` ALL EXPECTATIONS MET 2/0 (README)** | `rfnoc_ce_auto_inst_x310_v6.v`: 4 DDC + 4 channelizer_v6 + sync controller; fp_uart kept | elaborates; negative control: a missing lane port fails elaboration check |
| 9 | **system sims** -- **DONE 2026-11-13, `v6/sim/coherent_v6/`, gate `results/20261113_170442` ALL EXPECTATIONS MET 10/0 (README, DESIGN rev 3): df / dfnco / monre / monref / tmo PASS, neg1-3 caught, cap4 INFO; finding H.12** | copy `manual_sim/coherent_start_sim` to `v6/sim/coherent_v6/` (v5 evidence untouched) + v6 lanes: DF all lanes, MON one lane retunes while others stream, timeout | same-edge release, same first ADC sample (vita_time), proof latches agree |
| 10 | **image build** | separate Ettus tree copy; budget first (v5: 183k LUT, 578 BRAM, 739 DSP; v6 removes 4 x xfft, adds 4 x resampler + FIFOs); full implementation, closure re-route if needed (v5 needed it: -0.168 -> +0.016 ns); verify_image, netlist check, archive by md5 | timing met on every clock; .bin archived |
| 11 | **host v6** (new files) | `rx_channelize_v6`: bw -> N (DDC-representable), r, taps; LO/2 after lock; arm order (halt, drain, soft reset, arm, timed start); groups per mode; new parser; proof lines | offline gate: unit, replay, CLI refusals, ASan/UBSan |
| 12 | **GUI v6** | channel width = BW/4, labels ch0 / +1 / +-2 (band edge) / -1, LO from the packet | offscreen GUI test + visibility test |
| 13 | **hardware, 2942** | HemP flashes, one power cycle; one lane; DF two lanes + HackRF (same frame, proof latches, vita_time); MON two bands; 80 and 100 MS/s (digital path; RF flatness only if the boards are SBX-120); loss test | each v6 CONSTRAINTS row PASS |

2945 run (4 lanes, TwinRX) after row 13. Block 5 needs block 2.

**Why block 2 was not optional (S2):** the unmodified PFB is correct at M=4 only with gap-free input; at 3 or 4
clk/sample every frame is bad, with packet gaps it inserts frames and flips the parity. The resampler feeds it an
irregular cadence at almost every bandwidth. **Fixed 2026-11-10** (`v6/rtl/pfb/README.md`); the same fix would cure
C20/C21 in the v5 1:16 core (v5 not changed; HemP decides).

## E. Load and link budget

- FPGA: 2 records per input sample. 80 MS/s -> 160 M words/s into the gate = 75 % of ce_clk; 100 MS/s -> 93 %.
- Cable: one open channel = BW/2 records/s x 4 B: 1.36 Gb/s on the wire at 80 MS/s, 1.70 at 100 MS/s. The host is
  proven to about 6.85 Gb/s (2026-10-28) -> about 5 channels open at once at 80 MS/s, 4 at 100 MS/s on one 10G
  port (7 at 80 MS/s = 9.5 Gb/s = 95 % of line rate: not planned). 2945 all 16 open = 21.8 Gb/s: gating or the XG
  image (two ports), decide later.

## F. Will v6 behave like the 1:16?

- **Same where the blocks are the same:** input_buffer, circ_buffer, exp_shifter, downselect, detector and gate
  structure are v5's; taps from the same theseus generator and settings (it re-made the v5 M=16 ROM bit-identical).
- **Measured:** S2 at the circ_buffer output (before the FFT): M=4 80.7 dB vs model, M=16 79.7 dB, gap-free input.
  fft4 (block 1): bit-exact to its model under every rate and stall pattern tested.
- **Different by design:** output scale (A, exp_shifter row): same input tone -> 12 dB fewer output codes than the
  1:16; no C19 wrap except the e = 3 corner. Block 3 measures what this does to idle channels and weak signals.
- **Better than the 1:16 now in one place:** the PFB is bit-exact at any input cadence (block 2); v5 still loses one
  frame per input gap (C21). New code: fft4 (done), resampler, sync release.
- **Measured in block 3 (`v6/rtl/core/README.md`):** output error vs the filter model 0.49 LSB rms (v5 0.51-0.57);
  isolation = model, leakage at or below one output LSB (v6 -75 dBc at 12 % FS, -84 dBc at 50 % FS; v5 -87 dBc).
  **The old -31 dBc does not reproduce in today's cores** (it was measured 2026-09-07 on the old 2048-point core with
  run-time-loaded taps and avg_len 128 -- likely cause, not proven).
- **Still open from the 1:16:** detector floor absorption on continuous carriers (FROZEN_DESIGN_v4.md:42).

## G. Schedule (licence ends 04-Jan-2027)

| week of | blocks |
|---|---|
| 2026-11-07 | 1 (done 11-07), CONSTRAINTS v6 approval (11-10), 2 (done 11-10) |
| 2026-11-14 | 3 (done 11-10), 4 |
| 2026-11-21 | 5, 6 |
| 2026-11-28 | 7, 8, 9 |
| 2026-12-05 | 10 (image build, closure) |
| 2026-12-12 | 11, 12 (host + GUI, written during 10 where possible) |
| 2026-12-19 | 13 hardware; slack to 04-Jan for a second build |

## H. Decided (HemP 2026-11-10) and still open

1. **W0[15:0] = 0 (empty), decided.** Accepted consequences: after a MON bandwidth-only change (same LO), old-bandwidth
   packets still in flight cannot be told apart in-band (v5 dropped them by epoch, `rx_channelize_v5.cpp:286`) -- the
   host must drain the lane (halt + drain, as v5 does) before it re-arms; gate faults (overflow / order / up_stall)
   reach the host only through the readback registers, not in-band.
2. Antenna number in W0 = RF lane (0..3) (assumed, not contradicted).
3. **Hardware for now: the 2942** (2 x SBX, lanes 0 and 2). Board variant not checked: `uhd_usrp_probe` names
   "SBX/CBX RX" (40 MHz SBX) or "SBX-120 RX"; with the 40 MHz SBX, 80/100 MS/s on the 2942 tests the digital path only.
4. **CONSTRAINTS.md v6 section approved and added (2026-11-10).**
5. **Open (block 3): HEAD_ROOM** -- keep 2 (no wrap to full scale, weak signals 12 dB closer to the 16-bit floor),
   1 (+6 dB codes, wraps above ~50 % FS) or 0 (v5's level, wraps above ~25 % FS = C19).
6. **Open (block 3): PFB output saturation** -- keep theseus (wraps when an arm output passes 16 bits: guaranteed safe
   below -7.3 dBFS) or a saturating v6 copy of `dsp48_pfb_rnd` (a third changed PFB file; v5 not affected).
7. **Open: v5 rebuild with `v6_pfb_2x`** (removes C21 from the flashed 1:16 image).
8. **Open (block 4): fcap** -- 349 (plan; one packet per 349 / k frames, 3 header words) makes a channel that opens
   while a 1-channel packet is open wait up to 348 frames (696 input samples) and loses the open packet at a halt;
   v5 used 22. A smaller default costs header overhead (fcap 22, k = 4: 91 words on the wire per 88 payload words, +3.4 %; fcap 349: +0.9 %). Host should also
   keep fcap well above 1 (header-queue headroom, `v6/rtl/gate/README.md` finding 1).
9. **Open (block 4): hard-onset neighbour opens** -- a hard switch-on opens the spectral neighbours for one hang
   (350 ms on hardware); v5 does the same (worse: 6 of 15 channels). Keep, or add an onset rule to the detector.
10. **Open (block 6, changed by Claude, HemP may revert): hold-FIFO release at half full (1024), not 3/4 (1536).** A fill
   release only happens when a group lane is missing or late; at 3/4 the 512 free entries after it last 5.1 us of
   output stall at 100 MS/s before the radio is back-pressured, at 1/2 10.2 us. Also decided in block 6 (design
   rev 3, `v6/rtl/sync/DESIGN.md`): a vita_time gate before the resampler (x[0] = first packet with time >= T; the
   stock radio stamps T + 1), arm accepted only in IDLE, EOB ends a run (eob_seen), the arm itself soft-resets the core.
11. **Open (block 6 finding 1, HemP decides): DF lanes can split their packet framing.** With the detector live,
   two DF lanes fed bit-identical core input at different input cadences sent different packets (one opened only the
   tone's channel, the others also its neighbours): the detector's decisions are clock-timed (tick 2^18 ce_clk). Equal
   cadence -> identical packets. With no frame counter in the packet the host cannot re-match lanes frame by frame
   after such a split. Options: (a) a frame counter back in the packet (one word, gate + host parser); (b)
   frame-counted detector timing (changes the v5 algorithm); (c) one open / close decision for the whole DF group.
   The same split from ARM timing at equal cadence (each lane's detector tick started at its own arm) is FIXED:
   the detector restarts on the common release (`DET_START_AT_RELEASE` 1 in `v6_lane`; gate `v6/rtl/sync/results/
   20261113_095533`, arms 0 / 777 / 2,000 clocks apart identical, negative control caught). The cadence split stays open.
12. **Open (block 9 finding, stock Ettus DDC, v5 the same): with a DDC frequency, the end of every stopped run is
   un-mixed.** The DDC forces its NCO phase to 0 while the radio's EOB packet is at its rate changer input
   (`ddc.v:205`, `sample_in_eob` = `noc_block_ddc.v:249`). Measured in the block 9 system sim: the last 70 of 364
   samples at decimation 4 are the raw ADC tone (-9.70 MHz) instead of the tuned signal (-3.45 MHz). These samples
   enter the channelizer and can appear in the last packets of a run, or open a channel at the very end. How many
   samples depends on the DDC's internal timing, so DF lanes may differ there. Host obligation (block 11): discard the
   last DDC packet's worth of output of every stopped run, or keep the DDC frequency 0 (v5 does:
   `v5/host/rx_channelize_v5.cpp:1130`, `rx_channelize.cpp:148`). With frequency 0 the reset is harmless (block 9 df).

## I. Review record

Revision 1 -> 2: fresh-context adversarial review (single model; cross-model offered, skipped per HemP's standing
preference). 18 findings, each checked against the source: 13 changed the plan (timeout start, fcap, 16 -> 4 edit
list, rate ceiling wording, quality wording, band edge, vita_time proof, per-lane groups, hold FIFO size + fill
release, restart flush, separate build tree + module rename + budget + schedule, r range, CHDR fields),
1 is HemP's decision (W0 epoch/flags), 4 minor notes folded in (link 95 %, SBX check, block-order stubs, frame
counter readback kept). Block 1 started before the CONSTRAINTS v6 section existed (rule C4 of revision 1): the
draft now exists and gates block 2 instead. HemP 2026-11-07: the sync timeout starts on the first ready of ANY
group lane, never a fixed lane and never at arm (section A, block 6 tests).

fft4 (block 1): fresh-context review, no RTL defect; 11 findings on evidence. Fixed: port-level drop-in (xfft
config/status/event ports), every port timed in OOC (this exposed a real -1.151 ns input-to-output path
aresetn -> s_axis_data_tready; s_tready is now a register, +0.920 ns), OOC inside the gate, AXI stability check,
mid-stream reset cases, more tlast cases, second seed, warning = FAIL, mutant labels corrected, a mutant that
proves the in_stall check can fail (3 slots was not a fault: a slot is held 11 clocks). Moved to block 3:
back-pressure reaching circ_buffer, chan_top M=16 constants, detector thresholds at M=4 levels. Not doable: a
4-point comparison with the real xfft (smallest length 8).

Block 2 (PFB, 2026-11-10): fresh-context review of the fix (single model; cross-model skipped per HemP's standing
preference): no defect in the change; 11 findings on the evidence, all fixed in the gate or moved to the block that
owns them (block 6: restart flush, tap-load wait, input tail; block 3: circ_buffer never stalled; block 10: fanout of
tvalid_d[6]) -- `v6/rtl/pfb/README.md`.

Block 3 (core, 2026-11-10): 2 fresh-context review cycles (single model; cross-model skipped per HemP's preference).
Cycle 1: 3 blockers -- count_cycle's rhythm-dependent tlast (accepted as temporary, excluded from the rhythm comparison,
block 4 must make the gate's tlast invariant), an origpfb negative control that could not build yet "passed" (fixed), the
tap ROM kept a theseus name (fixed: v6_mem_ctrl_pfb + v6_tap_rom_m4, block 2 re-run 65/0) -- and 8 should-fix items, all
fixed. Cycle 2: 0 blockers; loud-input wrap was hidden behind PASS lines (now an explicit limit + a gated steady-tone
case), frame_err never proven to fire (forced misframe/stall test added), checks passing on empty files (guard added),
stale GUI projects (regenerated), v5 comparison not gated (relative bar added), weak reset/isolation/control tests
(strengthened); BLK_EXP 3 is reachable only at the corner (fft4 unit gate covers it). Stopped after cycle 2 (bounded).

Block 4 (detector + gate, 2026-11-10): 2 fresh-context cycles (single model; cross-model skipped per HemP's
preference). Cycle 1 (RTL): the block 3 regression no longer built (fixed: GATING(0) in block 3's testbench / project),
5 should-fix (header-queue headroom, gate_hold / hard-reset / frame_err obligations, rhythm invariance only per mask
sequence, fcap onset loss, detector absolute terms: recorded / written into the headers). Cycle 2 (evidence): the
core lockstep took its mask from the gate's own register, and the buffer-full discard path was never reached (both
fixed, with negative controls); plusargs had silently not taken effect in the first run (declaration initialisers),
now read back and checked; sampling clock, hard reset under load, full rate, mirror map, short frames added. The
gate's own OOC then found win_half -> detector (8 logic levels) failing with every port timed (-0.525 ns): the core now
registers its control inputs. Stopped after cycle 2 (bounded).
