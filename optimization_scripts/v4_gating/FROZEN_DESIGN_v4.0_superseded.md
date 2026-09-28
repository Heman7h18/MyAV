# v4 FROZEN DESIGN -- activity-gated streaming + lossless/saturating output

Frozen 2026-09-25 11:xx by Claude Code on HemP's decisions. Changes need HemP's go-ahead.
Scope: the 1:16 channelizer on the X310 (4 instances). Everything new is ce_clk
(214.286 MHz). No change to noc_shell, axi_wrapper, the CHDR header path or bus_clk.

## Decisions (HemP)
D1  avg_len = 0 permanently; host v4 writes SR_AVG_LEN(130)=0 explicitly every session.
D2  EXP_MODE: v4 implements mode 1 (saturate) and mode 2 (raw mantissa + per-frame
    exponent). Mode 0 (legacy wrap) is v3 only and is NOT implemented. Any value
    other than 2 behaves as mode 1. Fallback: if mode 2 threatens the schedule it is
    dropped (mode 1 only in v4; v3 remains the mode-0 image).
D3  Multi-antenna union gating: deferred (deep-dive later). Per-instance force field
    lets the host do it later.
D4  Cross-channelizer sync: needed. Frame counter defined now (below); the common
    start (timed radio start, shared pps/time_sync on the X310: x300_core.v:690,722)
    is designed with HemP later.

## A. exp_shifter (modified copy, same module name, drop-in)
New input  exp_mode[1:0]; latched internally at chan_0 (bin 0), the same point
           sub_out updates, so a mode change never splits a frame.
New output sat_event: 1 for a written record whose I or Q was clamped.
Mode 1: shift_val = sub_out - HEAD_ROOM (unchanged, = BLK_EXP-2 at avg_len 0).
        Right-shift arms (-1..-7, <=-8) unchanged. Left-shift arms (+1..+7, >=8 -> +7):
        overflow_k = original sample bits [15:15-k] not all equal; if overflow the
        rail = sign ? 16'h8000 : 16'h7FFF using the ORIGINAL sign bit tdata[15].
        Low-bit fill (LSB copies, lines 101-102) unchanged, so every non-overflowing
        sample is bit-identical to v3.
Mode 2: shift_val forced to 0 -> arm [31:16] = the raw FFT mantissa exactly. No
        overflow possible. tuser[20:16] (BLK_EXP) still travels with each record.
effective mode = en_active ? exp_mode : 1  (mode 2 needs the packet trailer).

## B. chan_activity_det (new, pure AXI-Stream, parameterised, no RFNoC coupling)
Tap: xfft output (fft_tdata, fft_tuser[3:0]=channel, [20:16]=BLK_EXP), observe only
(never drives tready).
p_abs = (I*I + Q*Q) << (2*BLK_EXP)          (<= 2^45; unsigned)
Integrator per channel, 16 x 64-bit registers (48.16 fixed): P += ((p_abs<<16) - P) >>> A
Evaluator: triggered once per completed frame (after ch15); if still busy, that frame's
evaluation is skipped (hang decremented by frames elapsed, from the frame counter).
Single pass k = 0..15 (16 cycles), using the PREVIOUS evaluation's E_max:
  F_k   = max(floor_k, FLOOR_MIN)                (floor table 16 x 32-bit, host-written)
  E_k   = max(P_k[63:16] - F_k, 0)               (excess power)
  on    = P_k[63:16] >  (F_k << S_on)
  keep  = P_k[63:16] >= (F_k << S_off)
  leak  = E_k > (E_max_prev >> G)
  img   = E_k > (E_mirror >> I),  mirror = (16-k)&15
  force 2 bits: 00 auto, 01 on, 10 off
  auto: if (on & leak & img) {active=1; hang=HANG}
        else if (active & (!leak | !img)) active=0      (guards also force OFF)
        else if (active & keep) hang=HANG
        else if (active) {hang -= elapsed; if hang<=0 active=0}
  E_max_new = max over non-force-off k of E_k ; occupancy = popcount(on)
Commit next_mask (double-buffered) at the end of the pass.
All comparisons in >= 64-bit arithmetic, shifts saturating (no wrap of F<<S).
DET_CLEAR write, or session start (clear_tx_seqnum), zeroes P, active, hang, E_max, masks.

## C. chan_pkt_gate (new, pure AXI-Stream) -- alongside the UNCHANGED count_cycle
Both take downselect's output. Output 2:1 mux into the gated FIFO:
en_active = 0 -> count_cycle path (today). en_active = 1 -> gate path.
en_active latches from DET_CTRL.en only at clear_tx_seqnum (session start, stream idle)
and self-clears there, so each session must re-arm it. The unselected path's output is
drained (tready=1) and discarded, so count_cycle stays in phase.
While en_active, SR_MASK_RELOAD words are consumed and discarded before downselect
(downselect select_reg stays 16'hFFFF; it must never lose load_done).
Frame counter: 32-bit, counts every frame arriving at the gate input (masked or not),
reset at clear_tx_seqnum. Equal counter values across instances = the same input
sample instant, provided the radios start on a common tick and no upstream sample is
lost (D4).
Packet (gate path), always starts at a ch0 record, always whole frames:
  W0 = {8'hA5, ver[1:0]=2'b01, mode[1:0], seq[3:0], mask[15:0]}
  W1 = frame_counter of the packet's first frame
  payload: F frames x k records (only channels whose mask bit is 1, ascending order)
  mode 2 only: trailer T = ceil(F/6) words, 6 x 5-bit BLK_EXP per word, frame order,
               W[29:0] = {e5,e4,e3,e2,e1,e0}, W[31:30]=0
  k = popcount(mask); F = min(FCAP, 22) for k<=15, min(FCAP,21) for k=16
  -> worst packet 2 + 21*16 + 4 = 342 records (<= 352; MTU bound 366)
  tlast on the last word. Hard cap: tlast forced at 352 words + sticky error flag.
mask==0: frames dropped (still counted); every HB frames a 2-word heartbeat packet
  (W0 with mask 0, W1). Stall: <= 6 cycles per packet at a packet boundary, absorbed by
  downselect's 32-deep FIFO; TB asserts its almost_full never rises.

## D. Registers (ce_clk; SR and RB address spaces are separate)
SR 136 DET_CTRL  [0] en  [2:1] exp_mode
SR 137 DET_SHIFT [3:0] A  [7:4] S_on  [11:8] S_off  [15:12] G  [19:16] I
SR 138 DET_HANG  [23:0] frames        SR 139 DET_FORCE [31:0] 2 bits x 16
SR 140 DET_FLOOR_SEL [3:0]            SR 141 DET_FLOOR_VAL [31:0] (write commits)
SR 142 DET_PSEL  [3:0]                SR 143 DET_HB    [23:0] frames
SR 144 DET_FCAP  [4:0]                SR 145 DET_FLOOR_MIN [31:0]
SR 146 DET_CLEAR (any write pulses clear)
RB 131 DET_STATUS {occupancy[4:0], seq[3:0], err_flags, active_mask[15:0], next_mask[15:0]}
RB 132 CHAN_POWER P_psel[63:0]        RB 133 SAT_COUNT [31:0]   RB 134 FRAME_COUNT
Defaults at reset: en 0, exp_mode 1, A 6, S_on 4, S_off 3, G 9, I 4, HANG 8750
(350 ms at 25 k frames/s, HemP's GRC value), FORCE 0, floors 0, FLOOR_MIN 16,
HB 2500 (100 ms), FCAP 22. All rate-dependent values are registers (runtime rate).

## E. Host v4 (rx_channelize_multi_v4)
Writes avg_len 0, detector registers, en; recv(one_packet=true); parse W0/W1/payload/
trailer; mode 1: sample/32768; mode 2: sample * 2^(e-2) / 32768 (same scale as mode 1,
no wrap, no LSB loss); zero-fill inactive channels and missing frames (frame counter
deltas) back to the SAME 16-ch interleaved 400 k/s fc32 ZMQ stream.

## F. Verification gates (CONSTRAINTS.md)
1. exp_shifter unit, exhaustive: every 16-bit I and Q x BLK_EXP 0..7, mode 1 vs the
   original module: identical wherever v3 does not wrap, correct-sign clamp where it
   does, sat_event exactly on clamps; mode 2 == input exactly. Negative control: the
   original module must show wraps.
2. Full core (tb_stress, 5 bp patterns): en=0 == v3 wherever v3 does not wrap.
3. Gate + detector TB with Python checker (header, payload length, frame order,
   bit-exact active channels vs en=0 golden, heartbeat, no almost_full).
