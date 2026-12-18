# v4.5 FROZEN DESIGN -- per-antenna activity-gated streams (supersedes v4.0/4.2/4.3/4.4)

Frozen 2026-09-25 on HemP's decisions + review of v4.3; section C revised to v4.5 (zero-stall
gate, HemP option (b), 2026-09-26; verified 2026-09-28). Local only; never published.
Changes need HemP's go-ahead. New FPGA logic on ce_clk only.
v4.4 text of section C: `FROZEN_DESIGN_v4.md.bak_pre_v45C_20260928`. Work record, reviews and
evidence: `v45_work_20260926/README.md`.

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

## C. chan_pkt_gate (v4.5 zero-stall)
Why v4.5: the v4.4 gate wrote its 3 header words through the payload RAM's single write port,
so it stalled its input 4+1 cycles per packet (capacity 16F/(16F+5) < 1 record/cycle). Any
full-rate burst longer than the ~84-slot slack (e.g. the ~4,000-sample input FIFO draining
after a wrapper input hold) reached circ_buffer (known theseus defect) at ANY fcap.
Input: downselect output DIRECTLY (select path tied off, select_reg stays FFFF; tap-reload path
tied off). **s_ready is the constant 1** -- the gate never back-pressures, exactly as v3's
count_cycle never did. The v4.4 64-deep skid in chan_top is removed.
Mask snapshot (1 cycle): mask_r, last_r = highest set bit, f_r = F, plus precomputed
mask_nz, f_r1 (F==1), f_r2 (F==2).
Per record (every s_valid accepted): not aligned and ch != 0 -> drop; aligned and ch != exp_ch
-> order error; else in order. A ch0 with no open packet: mask_r == 0 -> frame dropped
(f_drop); else OPEN (latch M, lastc, F_l, fdone = 0, pcnt = 0 and the header fields
{mask, fcnt, epoch, flags}; clear the event flags). The opening ch0 may also be payload and even
the packet's last word (k=1 mask=ch0 F=1): next-state values are used in that cycle.
Payload record (open and M[ch]): nat = (ch == lastc) & (fdone+1 == F_l), cap = (pcnt+1 >= 349);
written directly with tlast = nat|cap (registered write we/wa/wd, RAM stores it one edge later).
Timing precompute (OOC showed an 11-level path, +0.373 ns): lf = (fdone+1 == F_l), pcx =
(pcnt >= 348), fits_r = (wp - rp) < 1019 one cycle early (=> < 1020 now; wp grows <= 1/cycle),
hq_ok = (hq_cnt + cm) < 62 one cycle early; all exact or strictly conservative.
Close (on the last record, no extra cycle): if the packet is clean, fits and the header queue
has room -> COMMIT, else DISCARD (wp <= commit point incl. a pending commit; flags_sticky[3];
the lost packet's event flags are put back and W2 flag [3] is set in the next packet).
COMMIT is delayed one edge (cm, cm_p, cm_h) so it lands on the edge where the RAM stores the
last word: cp <= cm_p and the header is pushed into the header queue on that SAME edge
(invariant: a header-queue entry exists iff its payload is committed; the reader can never read a
word before it is written). seq is assigned at commit = packets DELIVERED in this epoch.
Order error with an open packet: if it has payload, CLOSE EARLY by re-writing the last payload
word with tlast (the write port is free that cycle -- the offending record is not stored) and
commit, exactly v4.4's short-packet behaviour (may end mid-frame; flag [1] in the next W2);
without payload it is dropped and its flags put back. Realign at the next ch0.
Payload buffer: 1024 x 33, (* ram_style = "block" *) = 1 RAMB36 (E3). Write and read in ONE
always block (Vivado 2018.3 Synth 8-6849 otherwise). Header queue: 64 x 68 bits
{mask16, fcnt32, seq8, epoch8, flags4}, distributed RAM, async read.
Reader: stage A = RAM read register (prefetches, may hold the next packet's first word);
stage B = output register: W0 from the queue head (pop), W1, W2, then payload until the word
with tlast. Up to 1 word/cycle including headers. Advances only when ~m_valid | m_ready;
m_valid <= 0 on an idle advance. m_ready = registered 'room' of chan_top_2x_gated's 512 FIFO
(count <= 508) and reaches ONLY the reader (safe back-pressure).
backlog_hold (to the wrapper's input hold) on COMMITTED occupancy only: set at cp - rp >= 448 or
header queue >= 40; clear at <= 256 and <= 16. Committed data drains without input, so the hold
always releases (counting the open packet deadlocked: review 2, 2026-09-26). Capacity: total <=
448 + 349 (open) + ~140 in-flight = 937 of 1019. Unit worst case (hold obeyed 200 cycles late,
output stopped 1500 of 3000 cycles): peak 940/1019, queue 52/62, 0 discards.
Resets: soft reset (rst) clears assembly and rewinds wp to the commit point (a pending commit
still completes); the reader and committed packets are untouched (drain whole). hard_rst
(ce_rst) clears everything incl. reader, header queue, cm, backlog_hold. Soft reset also clears
the pending W2 event flags (the epoch change marks it; flags_sticky[3] survives).
Frame counter: 32-bit, +1 at every accepted ch0 (in or out of order), zero at reset.
Packet: starts at a ch0 record, whole frames:
  W0 = {8'hA5, ant_id[3:0], mode[1:0]=0, ver[1:0]=2'b01, mask[15:0]}
  W1 = frame counter of the packet's first frame
  W2 = {seq[7:0], epoch[7:0], flags[7:0], 8'd0}
       flags (events since the previous DELIVERED packet): [0] hard cap hit, [1] channel-order
       error (packet closed early, gate realigned), [2] frames dropped because mask was 0,
       [3] a packet was discarded (buffer / header queue full -- must never happen)
  payload: F frames x k records, active channels ascending; tlast on the last word.
  k = popcount(mask); F = min(clamp(fcap,1,22), FMAX[k]), FMAX[k] = floor(349/k) (>= 21, so F
  is small only if the host writes a small fcap; SR 138 is 5 bits: 32 -> 0 -> F=1).
  mask/k/F latched at packet start. Hard cap 349 payload words: unreachable (k*F <= 336), a guard.
mask == 0: frames dropped (still counted), nothing sent.
ant_id = INST_ID parameter (top-level instantiation, CE order = UHD pfbchannelizer_N);
also readable (RB) so the host verifies the mapping at start.
Upstream-stall monitor (chan_top, v4.5): sticky up_stall = gate_flags[4], set if outside reset_int
circ_buffer's output, xfft's output or downselect's input is offered but refused; only ce_rst
clears it. Proven by a forced-stall control (+FSTALL). up_stall = 0 does NOT mean the core is
clean (C20/C21 corrupt with up_stall = 0).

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
RB 141 OVERFLOW (v4.5) = 0/1: output-FIFO overflow OR gate discard (flags[3]) OR up_stall
       (flags[4]); detail in RB 131 flags. Must read 0.
Wrapper input hold (chan_top_2x_gated): set at output-FIFO count >= 256 OR gate backlog_hold;
       released at count <= 64 AND not backlog_hold.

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
  fragment, no discard, input stall = 0, clean drained finish; BP 0/1/2 x HOLD 0/1
  (HOLD=0 BP=2 = designed discard demonstration); buggy-hold negative control must deadlock.
3 OOC synthesis of both modules at 214.286 MHz (gate v4.5: 1 RAMB36, WNS +0.552 ns).
4 full-core LOCKSTEP TB (tb_v4_core.v + chk_v4_core.py): BP 0-4 at max input rate, every record
  == the lockstep v3 reference, no transient excluded; forced-stall control must fail.
  PASS 2026-09-28.
