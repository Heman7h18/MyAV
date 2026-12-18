# chan_pkt_gate v4.5 -- zero-stall redesign (design under review, not yet coded)

Replaces the current gate (theseus .../src/verilog/chan_pkt_gate.v, v4.4) in place, same ports.
Everything not listed below is unchanged from v4.4 (mask snapshot mask_r/last_r/f_r, fmax table,
F = min(clamp(fcap,1,22), floor(349/k)), W0/W1/W2 formats, frame counting, flag meanings,
soft-reset / hard-reset semantics, 1024 x 33 BRAM payload buffer with the same one-always-block
write+read shape needed for Vivado 2018.3 RAMB36 inference).

## Core change
s_ready is tied to 1. Header words never use the payload RAM write port.

## Write side (one record per cycle max, never refused)
- Record accepted every cycle s_valid=1. Alignment / order logic as v4.4:
  not aligned and ch!=0 -> drop; aligned and ch != exp_ch -> order error.
- ch0 with no open packet: mask_r==0 -> drop frame (f_drop); else OPEN: latch M, lastc, F_l,
  fdone=0, pcnt=0 and header fields h = {mask_r, fcnt, seq, epoch, flags{drop,order,cap}};
  clear flags; seq++. If M[0], the ch0 record is also payload in the same cycle.
- Payload record (open packet and M[ch]): nat = (ch==lastc && fdone+1==F_l), cap = (pcnt+1 >= 349).
  Written directly with its tlast bit = nat|cap (no one-word hold register any more).
  Registered write: we/wa/wd, RAM writes one edge later. If (wp - rp) >= 1020 the word is not
  written and pkt_bad=1, flag[3].
- Open + close in the same cycle is possible (k=1, mask=ch0, F=1): handled by using the
  next-state values (mask_r/last_r/f_r, fdone=0, pcnt=0) when opening.
- CLOSE (on the last record, same cycle, no extra cycle): if !pkt_bad and the word fitted and the
  header queue has room -> schedule commit; else discard (wp <= cp), flag[3].
- COMMIT is delayed one cycle (cm, cm_p = wp+1, cm_h = header) so it happens on the edge where
  the RAM actually stores the last word: cp <= cm_p and the header is pushed into the header
  queue on that same edge. Invariant: a header-queue entry exists iff its payload is committed.
  Two closes can never be on consecutive cycles (a packet spans >= 1 frame of 16 records).
- ORDER ERROR with an open packet: the packet is DISCARDED (wp <= cp), flag[1] set, reported in
  the next packet's W2 (v4.4 instead closed it early as a short, possibly partial-frame packet;
  that needed the hold register). Realign at the next ch0 exactly as v4.4.
- Soft reset (rst): assembly state cleared, wp <= (cm ? cm_p : cp); a pending commit still
  completes (cp <= cm_p, header pushed). Reader untouched. hard_rst: everything cleared incl.
  reader, header queue, cm.

## Header queue
64 entries x 67 bits {mask16, fcnt32, seq8, epoch8, flags3}, distributed RAM, async read.
Room check at close: (hq_wp - hq_rp) + cm < 63.

## Read side (two registered stages)
- Stage A = RAM read register exactly as v4.4 (ra_v/ra_d, rd_en = (rp != cp) & (~ra_v | a_take)),
  in the same always block as the RAM write. It may prefetch the NEXT packet's first payload
  word; it just waits.
- Stage B = output register (m_valid/m_data/m_last), state hs:
  0: if header queue non-empty: output W0 from the queue head (async read), latch entry, pop, hs=1
  1: output W1, hs=2    2: output W2, hs=3
  3: if ra_v: output ra_d (a_take=1); if its tlast bit is 1, hs=0
  Stage B advances only when (~m_valid | m_ready). Up to 1 word/cycle including headers.
- hard_rst clears both stages, rp, hq_rp, hs.

## Consequences claimed
- Gate never back-pressures downselect, for any burst length, fcap, mask or m_ready pattern.
- The 64-deep skid in chan_top becomes unnecessary and is REMOVED (downselect -> gate direct,
  down_sel_tready = gate s_ready = 1, as v3's count_cycle effectively was).
- Output needs 16F records + 3 header words per packet at <= 1 word/cycle; with k=16 at a
  continuous 1 record/cycle input the payload buffer grows 3 words per packet (~500 words over
  the whole round-2 sim); if it ever filled, packets are discarded and flag[3] is set (never a stall).
- New sticky flag gate_flags[4] ("downselect ever refused a record": shift_tvalid & ~shift_tready,
  set only outside reset_int, cleared by hard_reset only), computed in chan_top, visible in
  RB 131 and as RB 141 bit 1.

## Surrounding context (unchanged)
- chan_top_2x_gated: core output -> 512-word FIFO; core m_axis_tready = room (count <= 508);
  input hold at FIFO count >= 256, release <= 64 (input-side back-pressure is proven safe).
- downselect FIFO 32 deep, s_axis_tready = ~almost_full & load_done_d1.
- circ_buffer (upstream) corrupts data whenever its output is stalled.
