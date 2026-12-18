# v4.4 FROZEN DESIGN -- per-antenna activity-gated streams (supersedes v4.0/4.2/4.3)

Frozen 2026-09-25 on HemP's decisions + review of v4.3. Local only; never published.
Changes need HemP's go-ahead. New FPGA logic on ce_clk only.

## Decisions
H1 Host P1: C++ host owns the USRP; GRC via ZMQ; control socket :5560.
H2 Host runtime controls: bandwidth PER ANTENNA (its DDC rate, LIVE change, no restart),
   detector threshold (dB above floor). GRC follows each antenna's rate:
   ch_rate = 2*bw/16, resampler 48000/ch_rate.
H3 One stream per antenna; metadata in front of the IQ in the same packet; nothing sent
   when no channel is active (no heartbeat).
H4 Windowed-minimum noise floor; threshold default 9 dB, keep = threshold - 3 dB.
H5 Minimal reset: one soft-reset register; lab Start/Reset buttons; host allows Reset
   only while stopped (Start = stop, drain, reset, start).
H6 exp_shifter stays the v3 baseline (mode 0, left shifts wrap: C19 accepted). avg_len
   tied to 0 in chan_top (D1). Live bandwidth change accepted consequences: floors settle
   within one window (<= 2 s, may stream extra channels meanwhile), the PFB mixes old/new
   rate for ~32 frames, the frame counter is not marked (host publishes bw-change events).

## B. chan_activity_det
Tap: xfft output (pre-exp_shifter) -- p_abs = (I*I+Q*Q) << 2e, e clamped <= 7.
P[k] 62-bit 46.16, first-sample init, A = 6. No decision and no floor update for 256
frames after reset (warm-up).
Floor: Min_cur[k], Min_prev[k] reset to all-ones; Floor = max(min(Min_cur, Min_prev),
FLOOR_MIN). Every win_half ticks (input, default 818 = 1.0 s): Min_prev <= Min_cur,
Min_cur <= all-ones; Min_cur[k] <= min(Min_cur[k], P[k]) at every evaluation.
Quantisation guard (as implemented): every sample's power gets + qnoise(e) =
round(2^(16+2e)/6), the expected BFP rounding-error power, so an idle bin in a
high-exponent frame reads at its true quantisation floor and a strong signal cannot
collapse the idle floors.
Threshold: thr_t input 16-bit 8.8 linear power ratio, clamped in RTL to
[T_MIN (6 dB, 1019 = round(10^0.6 x 256)), 0xFFFF]. on = P > Floor*T >> 8; keep = P > Floor*T >> 9.
Floor*T computed full width (78 bits).
Two-pass evaluation per trigger: pass 1 computes E_k = max(P-Floor,0) for all k and
Emax of THIS pass; pass 2 decides with it (no one-pass-old race at onset).
Guards (block turn-on only): leak E > Emax >> 9; image E > E_mirror >> 4.
DEBOUNCE 2; HANG 286 ticks (350 ms); keep refreshes hang; release when hang reaches 0.
Accepted trade-offs: gap-free signals (FM, repeater / dual-slot DMR, CW) are absorbed
after 1-2 s (win_half longer => detected longer); a signal present from reset or in all
16 channels at once is not detected; threshold is ~1-1.5 dB closer to the mean noise
than nominal (minimum statistics).

## C. chan_pkt_gate
Input: downselect output (select path tied off, select_reg stays FFFF) THROUGH a 64-deep
skid buffer (registered output) in chan_top. Tap-reload path tied off.
Skid buffer (full-core sim 2026-09-25, round 1): without it, at the core's max input rate the
gate's 4+1 stall cycles per packet piled up in downselect's 32-deep FIFO, almost_full rose
(~340 cycles per run, every back-pressure mode, even bp0) and circ_buffer's known defect
corrupted whole frames upstream (every 44 frames in epoch 3; frames smeared over all 16
channels). The gate's worst long-run capacity (16 records / 21 cycles, fcap=1) exceeds the
core's max average (16 / 24), so the skid only absorbs bursts; the TB reports its peak. May stall input 4 cycles at a packet start (3 header words + the held ch0 record) and
1 close cycle = 5 per packet; downselect FIFO (32 deep, almost_full 20) absorbs it; TB
asserts downselect almost_full never rises (worst case fcap=1: 16 records in 21 cycles).
Packet buffer: 1024 x 33 per instance, (* ram_style = "block" *) = 1 RAMB36 (HemP 2026-09-25,
CONSTRAINTS E3; the unforced inference was 704 LUTs of LUT memory, judged a timing/routing risk). A packet is written (header first)
and COMMITTED only when complete; only committed packets are read out. Reset REWINDS the
write pointer to the last commit (discarding only the uncommitted packet); the reader is never
reset, so committed packets always leave whole. No fragment ever reaches the CHDR framer.
One-word hold register: every word is written one step late, so tlast lands on the true last
word even when a packet must close early (channel-order error). Output is always ready
Output ready = registered 'room' of the 512-deep FIFO in chan_top_2x_gated (count <=
508). That ready reaches ONLY the gate's reader (s_ready depends on the gate phase alone),
so downselect/circ_buffer are never back-pressured. Review 2026-09-25: a tied-high ready
overflowed the FIFO on a downstream stall (256 + a 339-word committed packet > 512).
Frame counter: 32-bit, +1 at every ch0 record at the gate input, zero at reset.
Packet: starts at a ch0 record, whole frames only:
  W0 = {8'hA5, ant_id[3:0], mode[1:0]=0, ver[1:0]=2'b01, mask[15:0]}
  W1 = frame counter of the packet's first frame
  W2 = {seq[7:0], epoch[7:0], flags[7:0], 8'd0}
       flags: [0] hard cap hit, [1] channel-order error seen (packet closed early),
              [2] frames were dropped since the last packet because mask was 0
  payload: F frames x k records, active channels ascending; tlast on the last word.
  k = popcount(mask); F = min(clamp(fcap,1,22), FMAX[k]), FMAX[k] = floor(349/k).
  mask/k/F latched at packet start. Hard cap: tlast forced at 352 words + flag.
  Frame counter: every LIVE ch0 counts, including one arriving out of order, so a lost
  record never shifts the count; only a lost ch0 does (the host sees it as a W1 gap + flag).
  Channel-order check: a record whose channel is not the expected next one closes the
  open packet early (flag) and the gate realigns at the next ch0.
mask == 0: frames dropped (still counted), nothing sent.
ant_id = INST_ID parameter (top-level instantiation, CE order = UHD pfbchannelizer_N);
also readable (RB) so the host verifies the mapping at start.

## D. Registers (ce_clk; every one with an explicit reset value)
SR 137 THRESH_T [15:0] reset 2033 (9.0 dB)    SR 138 FCAP [4:0] reset 22
SR 140 WIN_HALF [11:0] reset 818 (1.0 s)      SR 139 SOFT_RESET (any write pulses reset of
       core + detector + gate ASSEMBLY only; epoch +1. NOT the gate's committed packets, NOT the
       gated output FIFO, NOT the framer: those only ever hold complete packets and drain whole.
       Found in the gate unit TB 2026-09-25: resetting the reader cut a committed packet mid-readout.
       ce_rst DOES clear the gate buffer + reader (FIFO/framer are cleared too; review 2026-09-25).
       Input valid+ready blocked for the core reset + 40 cycles. Gate flag [3] (buffer
       overflow) survives soft resets; only ce_rst clears it.)
RB 131 STATUS {epoch[63:56], seq[55:48], flags[47:40], 0[39:37], occupancy[36:32],
       mask_open[31:16] (packet being assembled), det_mask[15:0]}   RB 134 FRAME_COUNT
RB 136 INST_ID    RB 130 AVG_LEN reads the effective 0

## E. Host v4
inst = ant always; checks W0 marker/ant_id/ver, W2, length = 3 + F*k (F integral);
zero-fill paced by wall clock, bounded, using W1 and FRAME_COUNT; aggregates several
packets per ZMQ message; metadata on a SEPARATE socket; bw slider = live DDC rate change
+ published event; Reset refused while streaming.

## F. Gates
1 detector scenario TBs: high-noise (spur, strong tone, leakage/image, DMR through gaps,
  weak, release model) and low-noise quantisation (idle 1-5 LSB, strong bursty signal
  raising BLK_EXP: no false channels after), onset race (sharp off-centre onset with
  -30 dBc leakage: no adjacent channel), threshold change + clamp.
2 gate unit TB + Python checker: every packet parsed, bit-exact records, contiguous
  frames, F/k arithmetic for every k, no packet when mask 0, reset mid-packet leaves no
  fragment, buffer never full, input stall bound.
3 OOC synthesis of both modules at 214.286 MHz.
