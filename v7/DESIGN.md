# v7 -- the v6.1 design with 1:16 channelizers

2026-12-23, rev 1. HemP: "keep everything untouched, only change 1:4 to 1:16 like the older one ... name this as v7", and
"where to keep a decimator (divide by 2) ... so that 2x oversampling is processed but sent only in 1x".
Status: RTL + simulation. NOT built into an image, NOT on hardware, no v7 host yet. v6 / v6.1 files are not edited.

## 1. What a lane is

    Radio -> DDC /N -> time gate -> resampler x r -> hold FIFO -> sync release -> 512 zeros, then samples
      -> input_buffer -> PFB (32 taps x 16) -> circ_buffer -> 16-point FFT -> exp_shifter -> downselect -> packet gate -> switch -> 10 GbE
                                                                |                                     ^            ^
                                                                +--> activity detector (16 ch) -- mask +            raw packets (unchanged)

M = 16 channels, spacing D = lane BW / 16, each sent at 2 D (2x oversampled), as v5.

## 2. Files (`v7/rtl/src`; all but the gate are written by `scripts/derive.py` = exact, asserted text changes)

| v7 file | from | change |
|---|---|---|
| v7_tap_rom_m16 | v5 ROM | renamed; the 512 values are identical |
| v7_mem_ctrl_pfb, v7_pfb_2x | v6 | names only (keeps the v6 phase-tag fix, so the v5 defects C20 / C21 are not in v7) |
| v7_chan_top | v6_chan_top | fft4 -> the v5 `xfft` IP (16 points), M constants, 16-bit masks, HEAD_ROOM 2 -> 4 (section 4) |
| v7_sync_lane | v6.1 | 512 flush zeros instead of 128 (the PFB holds 32 x 16 = 512 samples) |
| v7_lane, v7_sync_group | v6.1 | port widths, module names |
| noc_block_channelizer_v7 | v6.1 | NOC_ID "V7CHAN16", VERSION 5637_0010_0000_0001, fcap reset 344, mask widths in RB_STATUS; same registers |
| v7_chan_pkt_gate | v6.1 gate | new text, 16 channels, new header (section 3) |
| top/rfnoc_ce_auto_inst_x310_v7, top/oot/Makefile.inc | v6.1 | four v7 blocks; the FFT IP hooked in as in v5 |

Used unchanged: v6_resampler, v6_sync_ctrl, v6_raw_pkt, v6_dbfs_code, v6_chan_activity_det (M = 16 = the v5 detector clock for
clock, block 4 gate), all theseus modules, the DDC.

## 3. Channelizer packet (<= 352 words)

| word | v7 | v6.1 |
|---|---|---|
| W0 | `{A8, ant, mask[15:0]}` (bit c = channel c sent) | `{A6, ant, 0}` |
| W1 | LO / 2 | same |
| W2 | `{8'd16, 8'd0, 16'd0}` = {M, decimation, 0} | 4 channel slots |
| W3 | frame index of the first frame | same |
| W4..W7 | dBFS code per channel number, ch 0 in W4[31:24], FF = not sent | W4: 4 slots |
| IQ | F frames x k channels, F k <= 344 | <= 347 |

Reason: 16 channels do not fit four one-byte slots. Raw packets (A7) are byte for byte v6.1. New magic + NOC_ID: a v6.1 host
refuses v7 instead of misreading it.

## 4. Level

exp_shifter HEAD_ROOM 4: output = X / 16 = unity gain, the level v6.1 has (X / 4 at M = 4). A full-scale tone stays full scale and
the W4 dBFS codes mean the same as in v6.1. v5 used HEAD_ROOM 2 = 12 dB more gain and WRAPPED for a tone above 25 % of full
scale (defect C19; block 3 v5 control run: a 50 % tone wrapped 964 words). Cost: a weak channel has 12 dB fewer output codes than v5.
It is one parameter (3 = +6 dB, wraps above 50 %).

## 5. Decimator by 2: where (PROPOSED, not in the RTL yet)

**Between downselect and the packet gate's payload write, i.e. after the detector has decided, before the packet is built.**
It is a frame dropper: send frames with an even frame index, skip the odd ones. No filter, no multiplier, no RAM.

Measured with the FPGA's own taps (`decimator/decim_study.py`, output in `decim_study.txt`):
1. No extra filter: the 1:16 prototype is already the anti-alias filter. At 1x the usable +-0.40 D has 0.01 dB droop and
   aliases 62 dB down; +-0.42 D 44 dB; +-0.45 D 24 dB; at the channel edge (0.50 D) 0 dB.
2. Dropping every second frame gives exactly the 1x channelizer (difference 0.0).
3. Whole FRAMES must be dropped. The stream is ch 0, 1, .. 15 in turn: dropping every second WORD deletes the 8 odd channels.

Why not elsewhere:
| place | problem |
|---|---|
| before the detector (after FFT) | the detector would see half the frames: its averaging (64 frames), warm-up and debounce take twice as long |
| **gate input (proposed)** | detector sees 2x; payload RAM, packets/s and wire halve; dBFS is of what is sent; still zero-stall |
| after the gate (on packets) | packets already have length, tlast, dBFS and a varying channel count: needs a re-packetiser; same packets/s and headers, half full |
| in the host | nothing saved on the link or in the receive thread |

DF: the frame index restarts at 0 on the common release, so "even" is the same samples on all four lanes. W3 keeps counting 2x
frames (steps of 2 between sent frames), W2[23:16] = 1 tells the host.

**The price:** signals on a channel edge. At 2x every signal is whole in at least one channel and the 16 channels can be put back
together exactly (conditioning 1.000). At 1x a signal within about 0.05 D of an edge folds onto itself and cannot be recovered
(conditioning 0.245 at 0.49 D, 0.000 at 0.50 D). That is a property of 1x sampling, not of this filter. So: make it a register
(per lane, `SR_DECIM`), not hard-wired -- 1x for load, 2x when a wide or edge signal matters.

Wire, one lane, all 16 channels open:
| lane BW | 2x | 1x |
|---|---|---|
| 40 MHz | 2.76 Gb/s, 238 k packets/s | 1.38 Gb/s, 119 k |
| 80 MHz | 5.52 Gb/s, 476 k | 2.76 Gb/s, 238 k |
| 100 MHz | 6.90 Gb/s, 595 k | 3.45 Gb/s, 298 k |

At 1x four lanes of 100 MHz fit two 10 GbE links (6.9 Gb/s each); at 2x they do not (13.8). The host's one-core-per-lane limit
(576 k packets/s, 2026-11-25) also stops being the limit.

## 6. What changes for users of the stream

Channel width = lane BW / 16. DF today: lane BW 20 MHz -> 5 MHz channels with 1:4, **1.25 MHz with 1:16**; 5 MHz channels need
lane BW 80 MHz. MON raw mode is not affected.

## 7. Evidence (2026-12-23, `rtl/results`)

| bench | result |
|---|---|
| gate_20261223_184745 | 27 / 0: bit-exact at 9 rhythms, 4 overload cases, 12 mutants caught |
| core_20261223_193158 (real FFT IP) | 22 / 0: 7 input rhythms identical, error <= 0.56 LSB, no wrap, 2 negative controls |
| lane_20261223_192810 (FFT stand-in) | 46 scenarios, 1,269 checks; 2 mutants caught; hold FIFO peak 1,529 of 2,048 |
| lane_20261223_194236 (real FFT IP) | df4 + sw, 70 checks |
| noc_20261223_194610 (FFT stand-in) | 11 scenarios, 228 checks; block XML == RTL |
| ooc_20261223_190411 | 4 lanes + controller: timing met, WNS +0.034 / WHS +0.048 ns; 48,499 LUT, 85,281 FF, 246 BRAM, 628 DSP |

Not covered: the system bench (radio -> DDC -> crossbar -> 4 lanes), the image, any hardware. Image estimate = v6.1 + 4 x (2,265 LUT,
5,420 FF, 2.5 BRAM, 6 DSP) = ~190,000 LUT (75 %), 646 BRAM (81 %), 895 DSP (58 %); v6.1 closed with +0.013 ns at 71 %.
DF lanes fed at different clock cadences can close packets on different frames (detector is clock-timed; known from v6, block 6).
