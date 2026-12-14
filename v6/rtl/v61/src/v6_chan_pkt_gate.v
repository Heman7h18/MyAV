`timescale 1ns / 1ps
// v6_chan_pkt_gate.v -- v6.1 (2026-12-12): v6 block 4 gate + frame index (W3) + per-channel dBFS (W4).
// v6.1 changes (v6/rtl/v61/DESIGN.md sections 1-3), everything else exactly as v6 block 4:
//   W0 magic A5 -> A6 (a v6.0 host refuses the packet instead of reading W3 / W4 as IQ)
//   W3 = fcnt of the packet's first ch0 (the value before that ch0's increment), stored in the header-queue entry
//   W4 = dBFS code per slot (byte i <-> slot i of W2, FF = empty): from a side pipeline fed by delayed copies of
//        this block's own per-record events; the commit path (cm / cm_p / cm_h / cpe / hq_ok) is unchanged, the
//        reader waits before W4 until the code of its packet is written (code table, commit order)
//        timing rev 2026-12-14 (routed image missed ce_clk by 1.07 ns): sums one stage later (registered operand),
//        snapshots queued in commit order and run through ONE shared log lane (4 clocks per packet, was five
//        parallel lanes), round + clamp registered after the DSP. Same arithmetic, same codes.
//   payload cap 349 -> 347 (5 header words + 347 = 352): fmax 347 / 173 / 115 / 86, fcap clamp, pcx
// ---- v6 block 4 header (unchanged text below; "349" there reads 347 in v6.1) ----
// v6_chan_pkt_gate.v -- v6 block 4: activity-gated packetiser for the 1:4 channelizer (M = 4).
//
// The v5 gate theseus chan_pkt_gate.v (v4.5, md5 895c3b33) at M = 4 with the v6 packet (BUILD_PLAN.md section B).
// Kept as in v5: zero-stall input (s_ready = 1), whole frames of the masked channels, mask + F snapshot at the ch0
// that opens a packet, the 1024 x 33 payload RAM (one RAMB36, same coding shape), commit one edge after the last
// word, header queue merged by the reader, early close on a channel-order error, hard cap 349 payload words,
// discard-whole when the buffer or the header queue is full, soft reset drops only the uncommitted packet,
// backlog_hold, the precomputed per-record compares (lf, pcx, fits_r, hq_ok), the sticky flags [0] [1] [3].
// Changed for v6:
//   s_ch [3:0], mask_in / M / mask_r / mask_open [15:0]   -> 2 bit, 4 bit
//   exp_ch [3:0] = s_ch + 1 (:198, wraps at 16)           -> 2 bit: wraps at 4 (a 4-bit exp_ch would flag an order
//                                                             error after every ch3)
//   popc / hibit / fmax over 16 channels (:56-69)         -> over 4: F max 349 / 174 / 116 / 87 for k = 1..4
//   fcap [4:0] clamped 1..22 (:73)                        -> [8:0] clamped 1..349 (v6 register reset 349)
//   W0 {A5, ant 4 bit, mode 2, ver 2, mask 16}             -> {A5, ant_l[7:0], 16'd0}   (HemP 2026-11-10: [15:0] = 0)
//   W1 frame counter of the first frame                   -> lo_l = LO frequency / 2 in Hz (host register)
//   W2 {seq, epoch, flags, 0}                             -> 4 slots [31:24] [23:16] [15:8] [7:0] = the packet's
//                                                             channel numbers ascending, 8'hFF = empty slot
//                                                             (mask 1010 -> 01 03 FF FF)
//   ANT = INST_ID parameter; epoch input                  -> ant_in / lo_in inputs latched into ant_l / lo_l on the
//                                                             one-clock sync_release pulse (sync gate, block 6), held over
//                                                             soft resets, cleared by hard_rst; each packet carries
//                                                             the values latched when it OPENED (stored in its
//                                                             header-queue entry), so a sync_release that lands while a
//                                                             packet is being built or drained never changes it
//   per-packet event flags f_cap / f_order / f_drop / f_disc and their W2 copy -> removed (no flags in the packet,
//                                                             HANDOFF 2026-11-10); the sticky flags stay
//   header queue entry {mask 16, fcnt 32, seq 8, epoch 8, flags 4} -> {mask 4, lo 32, ant 8}
// frame_count (every ch0, read-back RB_FRAME_COUNT) and seq (delivered packets) stay as outputs; neither is sent.
//
// Packet: W0, W1, W2, then F frames x k records (masked channels ascending, data unchanged), tlast on the last word.
// k = popcount(mask) 1..4, F = min(clamp(fcap, 1, 349), floor(349 / k)) -> at most 3 + 349 = 352 words.
// Load: (F k + 3) words out per 4 F records in. At fcap 349 that is at most 351 / 348 = 1.009 words per record;
// the reader moves one word per clock, so at input rates near 1 record per clock with all 4 channels open the
// backlog grows (v6 plan section E: 100 MS/s = 0.93 record / clock -> 0.94 word / clock, fits). A small fcap with
// many channels open (fcap 1, k = 4: 7 words per 4 records) cannot be sustained at full rate: backlog_hold rises,
// and if nothing holds the input the gate discards whole packets (flags_sticky[3]) -- it never stalls its input.
module v6_chan_pkt_gate (
    input             clk,
    input             rst,              // core reset (ce_rst or soft reset): assembly only
    input             hard_rst,         // ce_rst only: also clears the buffer, the reader, lo_l / ant_l
    input             s_valid,
    input      [31:0] s_data,
    input       [1:0] s_ch,
    output            s_ready,          // constant 1: this block never back-pressures
    input       [3:0] mask_in,
    input       [8:0] fcap,
    input             sync_release,     // 1-clock pulse: latch lo_in / ant_in for the packets that open after it
    input      [31:0] lo_in,            // LO frequency / 2, Hz
    input       [7:0] ant_in,           // antenna number (RF lane)
    output            m_valid,
    output     [31:0] m_data,
    output            m_last,
    input             m_ready,
    output reg [31:0] frame_count,
    output reg  [7:0] seq,
    output reg  [7:0] flags_sticky,     // [0] hard cap hit, [1] channel-order error, [3] packet discarded (must never happen)
    output reg  [3:0] mask_open,        // mask of the packet being assembled (0 = none)
    output reg        backlog_hold      // buffer / header queue filling: hold the core input
);

assign s_ready = 1'b1;

// ---------------------------------------------------------------- sync_release latch
reg [31:0] lo_l = 32'd0;
reg  [7:0] ant_l = 8'd0;
always @(posedge clk) begin
    if (hard_rst) begin
        lo_l <= 32'd0; ant_l <= 8'd0;
    end else if (sync_release) begin
        lo_l <= lo_in; ant_l <= ant_in;
    end
end

// ---------------------------------------------------------------- mask snapshot (1 cycle)
function [2:0] popc; input [3:0] m;
    popc = {2'd0, m[0]} + {2'd0, m[1]} + {2'd0, m[2]} + {2'd0, m[3]};
endfunction
function [1:0] hibit; input [3:0] m;
    hibit = m[3] ? 2'd3 : m[2] ? 2'd2 : m[1] ? 2'd1 : 2'd0;
endfunction
function [8:0] fmax; input [2:0] k;
    case (k)
        3'd2: fmax = 9'd173; 3'd3: fmax = 9'd115; 3'd4: fmax = 9'd86;      // v6.1: F k <= 347
        default: fmax = 9'd347;                         // k = 1 (k = 0 never opens a packet)
    endcase
endfunction
// W2: the channel numbers of mask m ascending in [31:24], [23:16], ..., 8'hFF in the empty slots
function [31:0] slots; input [3:0] m; integer b; reg [31:0] w; reg [2:0] n;
    begin
        w = 32'hFFFFFFFF; n = 3'd0;
        for (b = 0; b < 4; b = b + 1)
            if (m[b]) begin w[31 - 8 * n -: 8] = b; n = n + 3'd1; end
        slots = w;
    end
endfunction

reg  [3:0] mask_r; reg [1:0] last_r; reg [8:0] f_r;
reg        mask_nz, f_r1, f_r2;                        // precomputed: mask != 0, F == 1, F == 2
wire [8:0] fc = (fcap == 9'd0) ? 9'd1 : (fcap > 9'd347) ? 9'd347 : fcap;
wire [8:0] f_nx = (fc < fmax(popc(mask_in))) ? fc : fmax(popc(mask_in));
always @(posedge clk) begin
    mask_r  <= mask_in;
    last_r  <= hibit(mask_in);
    f_r     <= f_nx;
    mask_nz <= (mask_in != 4'd0);
    f_r1    <= (f_nx == 9'd1);
    f_r2    <= (f_nx == 9'd2);
end

// ---------------------------------------------------------------- payload buffer
// 1024 x 33 = one RAMB36 (1K x 36), as v5 (HemP 2026-09-25: BRAM, not LUT memory).
(* ram_style = "block" *) reg [32:0] mem [0:1023];
reg [10:0] wp = 11'd0, cp = 11'd0, rp = 11'd0;
reg        we = 1'b0; reg [9:0] wa; reg [32:0] wd;
initial flags_sticky = 8'd0;    // bit 3 survives soft resets, so it needs a power-up value
initial backlog_hold = 1'b0;

// ---------------------------------------------------------------- header queue
// One entry per committed packet: {mask[3:0], idx[31:0], lo[31:0], ant[7:0]} (v6.1: + idx = W3).
// Invariant: an entry exists if and only if its payload is committed (both on the cm edge).
(* ram_style = "distributed" *) reg [75:0] hq [0:63];
reg  [6:0] hq_wp = 7'd0, hq_rp = 7'd0;
wire [6:0] hq_cnt = hq_wp - hq_rp;

// Commit is issued on the last word's accept edge and lands one edge later, on the edge where
// the RAM actually stores that word, so the reader can never read it before it is written.
reg        cm = 1'b0; reg [10:0] cm_p; reg [75:0] cm_h;
wire [10:0] cpe = cm ? cm_p : cp;            // commit point including a pending commit

// ---------------------------------------------------------------- assembly state
reg         aligned;
reg  [1:0]  exp_ch;
reg  [31:0] fcnt;
reg         pkt_open;
reg  [3:0]  M; reg [1:0] lastc; reg [8:0] F_l, fdone, pcnt;
reg         pkt_bad;                                   // a payload word of the open packet was refused
reg  [3:0]  h_mask; reg [31:0] h_lo; reg [7:0] h_ant;  // open packet's header
reg  [31:0] h_idx;                                     // v6.1: fcnt of the open packet's first ch0 (W3)
reg  [31:0] lw_d;                                      // last payload word written (early close)
// Precomputed one cycle ahead (v5: the direct compares made an 11-level path at 214.286 MHz):
reg         lf;          // (fdone + 1 == F_l): the current frame is the packet's last
reg         pcx;         // (pcnt >= 346): the next payload word hits the 347-word hard cap (v6.1)
reg         fits_r;      // (wp - rp) < 1019 last cycle => < 1020 now (wp grows <= 1 per cycle)
reg         hq_ok;       // (hq_cnt + cm) < 62 last cycle => < 63 now

// ---- per-record decode (every s_valid is accepted)
wire        is0      = (s_ch == 2'd0);
wire        drop_un  = ~aligned & ~is0;                // waiting for a ch0
wire        ord_err  = aligned & (s_ch != exp_ch);
wire        in_ord   = s_valid & ~drop_un & ~ord_err;
wire        opening  = in_ord & is0 & ~pkt_open & mask_nz;
// next-state view: when a ch0 opens a packet it may also be its payload and even its last word
wire  [3:0] eM   = opening ? mask_r : M;
wire  [1:0] eL   = opening ? last_r : lastc;
wire  [8:0] eFd  = opening ? 9'd0   : fdone;
wire  [8:0] ePc  = opening ? 9'd0   : pcnt;
wire        eBad = opening ? 1'b0   : pkt_bad;
wire  [3:0] eHm  = opening ? mask_r : h_mask;
wire [31:0] eHo  = opening ? lo_l   : h_lo;
wire  [7:0] eHa  = opening ? ant_l  : h_ant;
wire [31:0] eHi  = opening ? fcnt   : h_idx;                // v6.1: fcnt before this ch0's increment
wire        is_pay = in_ord & (opening | pkt_open) & eM[s_ch];
wire        nat    = (s_ch == eL) & (opening ? f_r1 : lf);     // (eFd + 1 == eF)
wire        cap    = ~opening & pcx;                           // (ePc + 1 >= 347)
wire        lastw  = nat | cap;
wire        fits   = fits_r;
wire        hq_room = hq_ok;

always @(posedge clk) begin
    we <= 1'b0;
    fits_r <= ((wp - rp) < 11'd1019);
    hq_ok  <= ({1'b0, hq_cnt} + {7'd0, cm}) < 8'd62;
    // ---- commit (pending from the previous edge)
    if (hard_rst) begin
        cm <= 1'b0; cp <= 11'd0; hq_wp <= 7'd0;
    end else if (cm) begin
        cp <= cm_p;
        hq[hq_wp[5:0]] <= cm_h;
        hq_wp <= hq_wp + 7'd1;
        cm <= 1'b0;
    end

    if (rst || hard_rst) begin
        aligned <= 1'b0; exp_ch <= 2'd0; fcnt <= 32'd0;
        pkt_open <= 1'b0; M <= 4'd0; lastc <= 2'd0; F_l <= 9'd1; fdone <= 9'd0; pcnt <= 9'd0;
        lf <= 1'b0; pcx <= 1'b0;
        pkt_bad <= 1'b0;
        wp <= hard_rst ? 11'd0 : cpe; seq <= 8'd0;
        // [3] packet discarded is evidence of a design fault: only ce_rst clears it
        flags_sticky <= {4'd0, flags_sticky[3] & ~hard_rst, 3'd0};
        frame_count <= 32'd0; mask_open <= 4'd0;
    end else begin
        frame_count <= fcnt;
        mask_open   <= pkt_open ? M : 4'd0;
        if (s_valid && is0) fcnt <= fcnt + 32'd1;               // every frame start counts
        if (s_valid) begin
            if (drop_un) begin
                // waiting for a ch0: drop
            end else if (ord_err) begin
                flags_sticky[1] <= 1'b1; aligned <= 1'b0;
                if (pkt_open) begin
                    pkt_open <= 1'b0; pkt_bad <= 1'b0;
                    if (pcnt != 9'd0 && !pkt_bad && hq_room) begin
                        // close early: re-write the last payload word with tlast (the write
                        // port is free this cycle -- the offending record is not stored)
                        we <= 1'b1; wa <= wp[9:0] - 10'd1; wd <= {1'b1, lw_d};
                        cm <= 1'b1; cm_p <= wp;
                        cm_h <= {h_mask, h_idx, h_lo, h_ant};
                        seq <= seq + 8'd1;
                    end else begin
                        wp <= cpe;                               // nothing (valid) to send
                        if (pcnt != 9'd0) flags_sticky[3] <= 1'b1;
                    end
                end
            end else begin
                aligned <= 1'b1;
                exp_ch  <= s_ch + 2'd1;                          // wraps 3 -> 0
                if (opening) begin
                    pkt_open <= 1'b1; M <= mask_r; lastc <= last_r; F_l <= f_r;
                    fdone <= 9'd0; pcnt <= 9'd0; pkt_bad <= 1'b0;
                    lf <= f_r1; pcx <= 1'b0;
                    h_mask <= mask_r; h_lo <= lo_l; h_ant <= ant_l; h_idx <= fcnt;
                end
                if (is_pay) begin
                    if (fits) begin
                        we <= 1'b1; wa <= wp[9:0]; wd <= {lastw, s_data}; wp <= wp + 11'd1;
                        lw_d <= s_data;
                    end else begin
                        pkt_bad <= 1'b1; flags_sticky[3] <= 1'b1;
                    end
                    if (lastw) begin
                        pkt_open <= 1'b0; pkt_bad <= 1'b0;
                        if (!eBad && fits && hq_room) begin
                            cm <= 1'b1; cm_p <= wp + 11'd1;
                            cm_h <= {eHm, eHi, eHo, eHa};
                            seq <= seq + 8'd1;
                            if (cap && !nat) flags_sticky[0] <= 1'b1;
                        end else begin
                            wp <= cpe;                           // discard the whole packet
                            flags_sticky[3] <= 1'b1;
                        end
                    end else begin
                        pcnt <= ePc + 9'd1;
                        pcx  <= (ePc >= 9'd345);                // v6.1: 347-word cap
                        if (s_ch == eL) begin
                            fdone <= eFd + 9'd1;
                            lf    <= opening ? f_r2 : (fdone + 9'd2 == F_l);
                        end
                    end
                end
            end
        end
    end
end

// ---- backlog: ask for an input hold (safe back-pressure) well before anything could fill.
// Unchanged from v5 (committed occupancy only, so the hold always releases; review 2 of v4.5).
// At M = 4 a packet holds at most 349 payload words, as at M = 16; the header queue fills faster with small
// packets (fcap 1, k = 1: one packet per 4 records) -- the 40-entry threshold still leaves 22 entries.
wire [10:0] cocc = cp - rp;
always @(posedge clk) begin
    if (hard_rst)
        backlog_hold <= 1'b0;
    else if (cocc >= 11'd448 || hq_cnt >= 7'd40)
        backlog_hold <= 1'b1;
    else if (cocc <= 11'd256 && hq_cnt <= 7'd16)
        backlog_hold <= 1'b0;
end

// ---------------------------------------------------------------- v6.1 dBFS side pipeline (DESIGN.md 3.1)
// Fed by delayed copies of the main block's per-record events; never writes anything the commit path reads.
// Record accepted at edge n -> d1 (n+1) operands + events -> d2 squares -> d3 p = I^2 + Q^2 -> d4 the operand each
// sum adds (registered: timing 2026-12-14, the d3_p -> mux -> 40-bit add path failed at 214.286 MHz) -> applied at
// edge n+4. The commit of a packet whose last word (or early close) was at edge n is `cm` during n+1; delayed 4
// more clocks it snapshots the sums at edge n+5, after its last word was applied (n+4) and before the next packet's
// first word (n+1 -> applied n+5) zeroes them (the zeroing lands on that same edge, the snapshot reads the old value).
wire        ev_ok   = in_ord & ~rst & ~hard_rst;
wire        ev_pay  = ev_ok & is_pay;
wire        ev_fend = ev_pay & (s_ch == eL);              // the packet's last masked channel of a frame
wire        ev_open = ev_ok & opening;
reg  signed [15:0] d1_i, d1_q;
reg         d1_pay, d1_fend, d1_open, d2_pay, d2_fend, d2_open, d3_pay, d3_fend, d3_open;
reg   [1:0] d1_ch, d2_ch, d3_ch;
reg  [31:0] d2_ii, d2_qq;                                 // DSP products (MREG)
reg  [32:0] d3_p;                                         // I^2 + Q^2 <= 2^31
reg   [3:0] cm_d;                                         // cm delayed 1..4
reg  [39:0] sum0, sum1, sum2, sum3;                       // whole-frame sums of the open packet
reg  [32:0] pnd0, pnd1, pnd2, pnd3;                       // this frame's square per channel (not yet whole)
reg   [8:0] fw;                                           // whole frames of the open packet
always @(posedge clk) begin
    d1_i <= s_data[31:16]; d1_q <= s_data[15:0];
    d1_pay <= ev_pay; d1_fend <= ev_fend; d1_open <= ev_open; d1_ch <= s_ch;
    d2_ii <= d1_i * d1_i; d2_qq <= d1_q * d1_q;
    d2_pay <= d1_pay; d2_fend <= d1_fend; d2_open <= d1_open; d2_ch <= d1_ch;
    d3_p <= {1'b0, d2_ii} + {1'b0, d2_qq};
    d3_pay <= d2_pay; d3_fend <= d2_fend; d3_open <= d2_open; d3_ch <= d2_ch;
    cm_d <= hard_rst ? 4'd0 : {cm_d[2:0], cm};
end
// per-channel update, split over d3 -> d4 (same arithmetic as v6.1 rev 1, one clock later):
//   d3: pending update (open zeroes first, then this word goes to pending, or is taken at its frame end) and the
//       operand each sum adds at d4: fe ? (me ? p : (op ? 0 : pending)) : 0
//   d4: sum <= (op ? 0 : sum) + operand   (one LUT per bit in front of the carry chain)
function [32:0] nadd; input [32:0] pn; input [32:0] pw; input op, me, fe;
    nadd = fe ? (me ? pw : (op ? 33'd0 : pn)) : 33'd0;
endfunction
function [32:0] npnd; input [32:0] pn; input [32:0] pw; input op, me, fe;
    npnd = fe ? 33'd0 : me ? pw : (op ? 33'd0 : pn);
endfunction
// An opening ch0 whose channel is not in the mask (mask 1010) is not payload but must still zero the sums: update on
// pay OR open; a channel takes the word only when it is payload of that channel (me).
wire me0 = d3_pay & (d3_ch == 2'd0), me1 = d3_pay & (d3_ch == 2'd1), me2 = d3_pay & (d3_ch == 2'd2), me3 = d3_pay & (d3_ch == 2'd3);
wire d3_upd = d3_pay | d3_open;
reg  [32:0] d4_a0, d4_a1, d4_a2, d4_a3;                   // operand each sum adds at d4 (0 when no frame end)
reg         d4_upd, d4_open, d4_fend;
always @(posedge clk) begin
    if (hard_rst) begin
        pnd0 <= 33'd0; pnd1 <= 33'd0; pnd2 <= 33'd0; pnd3 <= 33'd0;
        d4_upd <= 1'b0; d4_open <= 1'b0; d4_fend <= 1'b0;
        d4_a0 <= 33'd0; d4_a1 <= 33'd0; d4_a2 <= 33'd0; d4_a3 <= 33'd0;
    end else begin
        d4_upd  <= d3_upd;
        d4_open <= d3_open;
        d4_fend <= d3_fend;
        d4_a0 <= nadd(pnd0, d3_p, d3_open, me0, d3_fend);
        d4_a1 <= nadd(pnd1, d3_p, d3_open, me1, d3_fend);
        d4_a2 <= nadd(pnd2, d3_p, d3_open, me2, d3_fend);
        d4_a3 <= nadd(pnd3, d3_p, d3_open, me3, d3_fend);
        if (d3_upd) begin
            pnd0 <= npnd(pnd0, d3_p, d3_open, me0, d3_fend);
            pnd1 <= npnd(pnd1, d3_p, d3_open, me1, d3_fend);
            pnd2 <= npnd(pnd2, d3_p, d3_open, me2, d3_fend);
            pnd3 <= npnd(pnd3, d3_p, d3_open, me3, d3_fend);
        end
    end
    if (hard_rst) begin
        sum0 <= 40'd0; sum1 <= 40'd0; sum2 <= 40'd0; sum3 <= 40'd0; fw <= 9'd0;
    end else if (d4_upd) begin
        sum0 <= (d4_open ? 40'd0 : sum0) + {7'd0, d4_a0};
        sum1 <= (d4_open ? 40'd0 : sum1) + {7'd0, d4_a1};
        sum2 <= (d4_open ? 40'd0 : sum2) + {7'd0, d4_a2};
        sum3 <= (d4_open ? 40'd0 : sum3) + {7'd0, d4_a3};
        fw   <= (d4_open ? 9'd0 : fw) + {8'd0, d4_fend};
    end
end
// ---- snapshot on the delayed commit -> snapshot table (commit order) -> ONE shared log lane, 4 clocks per packet
// (timing 2026-12-14: five parallel 40-bit lanes per gate = +1,200 LUT per lane; the routed v6.1 image missed
// ce_clk by 1.07 ns) -> code table in commit order. Commits can come back to back (order-error early close), so
// snapshots are queued in a 64-entry table like the code table: snapshot k is overwritten only by commit k + 64,
// which needs header-queue room, i.e. the reader past packet k's W4, i.e. code k already written (read before).
// code = clamp(round(K (7680 - (L(S) - L(Fw))) / 2^20), 0, 254), L(x) = 256 e + lg_t(m) (Q8 log2: e = leading-one
// position, m = the 8 bits after it), K = 24660 = round(20 log10(2) x 2^12): 0.5 dB units of -dBFS, 2^30 = 0 dBFS.
// S = 0 or Fw = 0 -> 254. Bit-exact model: v6/rtl/v61/model/dbfs_model.py (unchanged).
function [7:0] lg_t; input [7:0] m;
    case (m)
        8'd0: lg_t = 8'd0;
        8'd1: lg_t = 8'd1;
        8'd2: lg_t = 8'd3;
        8'd3: lg_t = 8'd4;
        8'd4: lg_t = 8'd6;
        8'd5: lg_t = 8'd7;
        8'd6: lg_t = 8'd9;
        8'd7: lg_t = 8'd10;
        8'd8: lg_t = 8'd11;
        8'd9: lg_t = 8'd13;
        8'd10: lg_t = 8'd14;
        8'd11: lg_t = 8'd16;
        8'd12: lg_t = 8'd17;
        8'd13: lg_t = 8'd18;
        8'd14: lg_t = 8'd20;
        8'd15: lg_t = 8'd21;
        8'd16: lg_t = 8'd22;
        8'd17: lg_t = 8'd24;
        8'd18: lg_t = 8'd25;
        8'd19: lg_t = 8'd26;
        8'd20: lg_t = 8'd28;
        8'd21: lg_t = 8'd29;
        8'd22: lg_t = 8'd30;
        8'd23: lg_t = 8'd32;
        8'd24: lg_t = 8'd33;
        8'd25: lg_t = 8'd34;
        8'd26: lg_t = 8'd36;
        8'd27: lg_t = 8'd37;
        8'd28: lg_t = 8'd38;
        8'd29: lg_t = 8'd40;
        8'd30: lg_t = 8'd41;
        8'd31: lg_t = 8'd42;
        8'd32: lg_t = 8'd44;
        8'd33: lg_t = 8'd45;
        8'd34: lg_t = 8'd46;
        8'd35: lg_t = 8'd47;
        8'd36: lg_t = 8'd49;
        8'd37: lg_t = 8'd50;
        8'd38: lg_t = 8'd51;
        8'd39: lg_t = 8'd52;
        8'd40: lg_t = 8'd54;
        8'd41: lg_t = 8'd55;
        8'd42: lg_t = 8'd56;
        8'd43: lg_t = 8'd57;
        8'd44: lg_t = 8'd59;
        8'd45: lg_t = 8'd60;
        8'd46: lg_t = 8'd61;
        8'd47: lg_t = 8'd62;
        8'd48: lg_t = 8'd63;
        8'd49: lg_t = 8'd65;
        8'd50: lg_t = 8'd66;
        8'd51: lg_t = 8'd67;
        8'd52: lg_t = 8'd68;
        8'd53: lg_t = 8'd69;
        8'd54: lg_t = 8'd71;
        8'd55: lg_t = 8'd72;
        8'd56: lg_t = 8'd73;
        8'd57: lg_t = 8'd74;
        8'd58: lg_t = 8'd75;
        8'd59: lg_t = 8'd77;
        8'd60: lg_t = 8'd78;
        8'd61: lg_t = 8'd79;
        8'd62: lg_t = 8'd80;
        8'd63: lg_t = 8'd81;
        8'd64: lg_t = 8'd82;
        8'd65: lg_t = 8'd84;
        8'd66: lg_t = 8'd85;
        8'd67: lg_t = 8'd86;
        8'd68: lg_t = 8'd87;
        8'd69: lg_t = 8'd88;
        8'd70: lg_t = 8'd89;
        8'd71: lg_t = 8'd90;
        8'd72: lg_t = 8'd92;
        8'd73: lg_t = 8'd93;
        8'd74: lg_t = 8'd94;
        8'd75: lg_t = 8'd95;
        8'd76: lg_t = 8'd96;
        8'd77: lg_t = 8'd97;
        8'd78: lg_t = 8'd98;
        8'd79: lg_t = 8'd99;
        8'd80: lg_t = 8'd100;
        8'd81: lg_t = 8'd102;
        8'd82: lg_t = 8'd103;
        8'd83: lg_t = 8'd104;
        8'd84: lg_t = 8'd105;
        8'd85: lg_t = 8'd106;
        8'd86: lg_t = 8'd107;
        8'd87: lg_t = 8'd108;
        8'd88: lg_t = 8'd109;
        8'd89: lg_t = 8'd110;
        8'd90: lg_t = 8'd111;
        8'd91: lg_t = 8'd112;
        8'd92: lg_t = 8'd113;
        8'd93: lg_t = 8'd114;
        8'd94: lg_t = 8'd116;
        8'd95: lg_t = 8'd117;
        8'd96: lg_t = 8'd118;
        8'd97: lg_t = 8'd119;
        8'd98: lg_t = 8'd120;
        8'd99: lg_t = 8'd121;
        8'd100: lg_t = 8'd122;
        8'd101: lg_t = 8'd123;
        8'd102: lg_t = 8'd124;
        8'd103: lg_t = 8'd125;
        8'd104: lg_t = 8'd126;
        8'd105: lg_t = 8'd127;
        8'd106: lg_t = 8'd128;
        8'd107: lg_t = 8'd129;
        8'd108: lg_t = 8'd130;
        8'd109: lg_t = 8'd131;
        8'd110: lg_t = 8'd132;
        8'd111: lg_t = 8'd133;
        8'd112: lg_t = 8'd134;
        8'd113: lg_t = 8'd135;
        8'd114: lg_t = 8'd136;
        8'd115: lg_t = 8'd137;
        8'd116: lg_t = 8'd138;
        8'd117: lg_t = 8'd139;
        8'd118: lg_t = 8'd140;
        8'd119: lg_t = 8'd141;
        8'd120: lg_t = 8'd142;
        8'd121: lg_t = 8'd143;
        8'd122: lg_t = 8'd144;
        8'd123: lg_t = 8'd145;
        8'd124: lg_t = 8'd146;
        8'd125: lg_t = 8'd147;
        8'd126: lg_t = 8'd148;
        8'd127: lg_t = 8'd149;
        8'd128: lg_t = 8'd150;
        8'd129: lg_t = 8'd151;
        8'd130: lg_t = 8'd152;
        8'd131: lg_t = 8'd153;
        8'd132: lg_t = 8'd154;
        8'd133: lg_t = 8'd155;
        8'd134: lg_t = 8'd155;
        8'd135: lg_t = 8'd156;
        8'd136: lg_t = 8'd157;
        8'd137: lg_t = 8'd158;
        8'd138: lg_t = 8'd159;
        8'd139: lg_t = 8'd160;
        8'd140: lg_t = 8'd161;
        8'd141: lg_t = 8'd162;
        8'd142: lg_t = 8'd163;
        8'd143: lg_t = 8'd164;
        8'd144: lg_t = 8'd165;
        8'd145: lg_t = 8'd166;
        8'd146: lg_t = 8'd167;
        8'd147: lg_t = 8'd168;
        8'd148: lg_t = 8'd169;
        8'd149: lg_t = 8'd169;
        8'd150: lg_t = 8'd170;
        8'd151: lg_t = 8'd171;
        8'd152: lg_t = 8'd172;
        8'd153: lg_t = 8'd173;
        8'd154: lg_t = 8'd174;
        8'd155: lg_t = 8'd175;
        8'd156: lg_t = 8'd176;
        8'd157: lg_t = 8'd177;
        8'd158: lg_t = 8'd178;
        8'd159: lg_t = 8'd178;
        8'd160: lg_t = 8'd179;
        8'd161: lg_t = 8'd180;
        8'd162: lg_t = 8'd181;
        8'd163: lg_t = 8'd182;
        8'd164: lg_t = 8'd183;
        8'd165: lg_t = 8'd184;
        8'd166: lg_t = 8'd185;
        8'd167: lg_t = 8'd185;
        8'd168: lg_t = 8'd186;
        8'd169: lg_t = 8'd187;
        8'd170: lg_t = 8'd188;
        8'd171: lg_t = 8'd189;
        8'd172: lg_t = 8'd190;
        8'd173: lg_t = 8'd191;
        8'd174: lg_t = 8'd192;
        8'd175: lg_t = 8'd192;
        8'd176: lg_t = 8'd193;
        8'd177: lg_t = 8'd194;
        8'd178: lg_t = 8'd195;
        8'd179: lg_t = 8'd196;
        8'd180: lg_t = 8'd197;
        8'd181: lg_t = 8'd198;
        8'd182: lg_t = 8'd198;
        8'd183: lg_t = 8'd199;
        8'd184: lg_t = 8'd200;
        8'd185: lg_t = 8'd201;
        8'd186: lg_t = 8'd202;
        8'd187: lg_t = 8'd203;
        8'd188: lg_t = 8'd203;
        8'd189: lg_t = 8'd204;
        8'd190: lg_t = 8'd205;
        8'd191: lg_t = 8'd206;
        8'd192: lg_t = 8'd207;
        8'd193: lg_t = 8'd208;
        8'd194: lg_t = 8'd208;
        8'd195: lg_t = 8'd209;
        8'd196: lg_t = 8'd210;
        8'd197: lg_t = 8'd211;
        8'd198: lg_t = 8'd212;
        8'd199: lg_t = 8'd212;
        8'd200: lg_t = 8'd213;
        8'd201: lg_t = 8'd214;
        8'd202: lg_t = 8'd215;
        8'd203: lg_t = 8'd216;
        8'd204: lg_t = 8'd216;
        8'd205: lg_t = 8'd217;
        8'd206: lg_t = 8'd218;
        8'd207: lg_t = 8'd219;
        8'd208: lg_t = 8'd220;
        8'd209: lg_t = 8'd220;
        8'd210: lg_t = 8'd221;
        8'd211: lg_t = 8'd222;
        8'd212: lg_t = 8'd223;
        8'd213: lg_t = 8'd224;
        8'd214: lg_t = 8'd224;
        8'd215: lg_t = 8'd225;
        8'd216: lg_t = 8'd226;
        8'd217: lg_t = 8'd227;
        8'd218: lg_t = 8'd228;
        8'd219: lg_t = 8'd228;
        8'd220: lg_t = 8'd229;
        8'd221: lg_t = 8'd230;
        8'd222: lg_t = 8'd231;
        8'd223: lg_t = 8'd231;
        8'd224: lg_t = 8'd232;
        8'd225: lg_t = 8'd233;
        8'd226: lg_t = 8'd234;
        8'd227: lg_t = 8'd234;
        8'd228: lg_t = 8'd235;
        8'd229: lg_t = 8'd236;
        8'd230: lg_t = 8'd237;
        8'd231: lg_t = 8'd238;
        8'd232: lg_t = 8'd238;
        8'd233: lg_t = 8'd239;
        8'd234: lg_t = 8'd240;
        8'd235: lg_t = 8'd241;
        8'd236: lg_t = 8'd241;
        8'd237: lg_t = 8'd242;
        8'd238: lg_t = 8'd243;
        8'd239: lg_t = 8'd244;
        8'd240: lg_t = 8'd244;
        8'd241: lg_t = 8'd245;
        8'd242: lg_t = 8'd246;
        8'd243: lg_t = 8'd247;
        8'd244: lg_t = 8'd247;
        8'd245: lg_t = 8'd248;
        8'd246: lg_t = 8'd249;
        8'd247: lg_t = 8'd249;
        8'd248: lg_t = 8'd250;
        8'd249: lg_t = 8'd251;
        8'd250: lg_t = 8'd252;
        8'd251: lg_t = 8'd252;
        8'd252: lg_t = 8'd253;
        8'd253: lg_t = 8'd254;
        8'd254: lg_t = 8'd255;
        8'd255: lg_t = 8'd255;
        default: lg_t = 8'd0;
    endcase
endfunction
function [5:0] msb40; input [39:0] x; integer b;   // leading-one position (0 when x = 0; zero is flagged apart)
    begin msb40 = 6'd0; for (b = 0; b < 40; b = b + 1) if (x[b]) msb40 = b; end
endfunction
(* ram_style = "distributed" *) reg [168:0] stab [0:63];  // {fw, S3, S2, S1, S0} per committed packet
reg   [6:0] sw = 7'd0, sr = 7'd0;                        // snapshots written / taken by the log lane (commit order)
reg   [1:0] ph = 2'd0;                                    // slot of the snapshot being fed (0..3)
wire        s_rdy = (sw != sr);
wire [168:0] s_ent = stab[sr[5:0]];
reg         a1_v = 1'b0, a2_v = 1'b0, a3_v = 1'b0, a4_v = 1'b0, a5_v = 1'b0, a6_v = 1'b0, a7_v = 1'b0, a8_v = 1'b0;
reg   [1:0] a1_k, a2_k, a3_k, a4_k, a5_k, a6_k, a7_k, a8_k;  // slot (channel) of the value in each stage
reg  [39:0] a1_x, a2_x;  reg [8:0] a1_f, a2_f;            // S_c and Fw
reg   [5:0] a2_e, a3_e;  reg [3:0] a2_fe, a3_fe;          // leading-one positions
reg   [7:0] a3_m, a3_fm; reg a3_z, a3_fz;                 // mantissas, zero flags
reg  [13:0] a4_l, a4_fl; reg a4_z;                        // L(S_c), L(Fw), S_c = 0 or Fw = 0
reg  signed [15:0] a5_zv; reg a5_z, a6_z, a7_z;
reg  signed [31:0] a6_pr, a7_pr;                          // DSP product (MREG) and its P register
reg   [7:0] a8_c;                                         // clamped code
reg  [23:0] cb;                                           // codes of slots 0..2 of the packet being written
reg   [6:0] cw = 7'd0;                                    // codes written (commit order, = hq_wp order)
(* ram_style = "distributed" *) reg [31:0] ctab [0:63];  // {code3, code2, code1, code0} per committed packet
function [7:0] clampc; input signed [31:0] pr; input zf;
    reg signed [31:0] c;
    begin
        c = (pr + 32'sd524288) >>> 20;
        clampc = zf ? 8'd254 : (c < 0) ? 8'd0 : (c > 254) ? 8'd254 : c[7:0];
    end
endfunction
function [3:0] msb9; input [8:0] x; integer b;      // msb40 of a 9-bit value
    begin msb9 = 4'd0; for (b = 0; b < 9; b = b + 1) if (x[b]) msb9 = b; end
endfunction
always @(posedge clk) begin
    if (cm_d[3]) stab[sw[5:0]] <= {fw, sum3, sum2, sum1, sum0};
    // feed: one value per clock, slots 0..3 of the oldest snapshot not yet taken
    a1_v <= s_rdy & ~hard_rst;
    a1_k <= ph;
    a1_x <= s_ent[40 * ph +: 40];
    a1_f <= s_ent[168:160];
    // stage 2: leading-one positions
    a2_v <= a1_v & ~hard_rst; a2_k <= a1_k; a2_x <= a1_x; a2_f <= a1_f;
    a2_e <= msb40(a1_x); a2_fe <= msb9(a1_f);
    // stage 3: the 8 bits below the leading one, zero flags
    a3_v <= a2_v & ~hard_rst; a3_k <= a2_k; a3_e <= a2_e; a3_fe <= a2_fe;
    a3_m  <= (a2_x << (6'd39 - a2_e)) >> 31;
    a3_fm <= ({31'd0, a2_f} << (6'd39 - {2'd0, a2_fe})) >> 31;
    a3_z  <= (a2_x == 40'd0); a3_fz <= (a2_f == 9'd0);
    // stage 4: Q8 log2
    a4_v <= a3_v & ~hard_rst; a4_k <= a3_k;
    a4_l  <= {a3_e, 8'd0} + {6'd0, lg_t(a3_m)};
    a4_fl <= {2'd0, a3_fe, 8'd0} + {6'd0, lg_t(a3_fm)};
    a4_z  <= a3_z | a3_fz;
    // stage 5: 7680 - (L(S) - L(Fw))
    a5_v <= a4_v & ~hard_rst; a5_k <= a4_k; a5_z <= a4_z;
    a5_zv <= 16'sd7680 - ($signed({2'd0, a4_l}) - $signed({2'd0, a4_fl}));
    // stages 6 / 7: x K in the DSP (M and P registers)
    a6_v <= a5_v & ~hard_rst; a6_k <= a5_k; a6_z <= a5_z; a6_pr <= a5_zv * 32'sd24660;
    a7_v <= a6_v & ~hard_rst; a7_k <= a6_k; a7_z <= a6_z; a7_pr <= a6_pr;
    // stage 8: round + clamp into a register (the failing DSP -> round -> clamp -> code-table path of rev 1)
    a8_v <= a7_v & ~hard_rst; a8_k <= a7_k; a8_c <= clampc(a7_pr, a7_z);
    if (hard_rst) begin
        sw <= 7'd0; sr <= 7'd0; ph <= 2'd0; cw <= 7'd0;
    end else begin
        if (cm_d[3]) sw <= sw + 7'd1;
        if (s_rdy) begin
            ph <= ph + 2'd1;
            if (ph == 2'd3) sr <= sr + 7'd1;
        end
        if (a8_v) begin
            if (a8_k == 2'd3) begin
                ctab[cw[5:0]] <= {a8_c, cb};
                cw <= cw + 7'd1;
            end else cb[8 * a8_k +: 8] <= a8_c;
        end
    end
end
// W4: the codes of the mask's channels ascending in [31:24] .. [7:0], 8'hFF in the empty slots (same order as W2)
function [31:0] slotc; input [3:0] m; input [31:0] cc; integer b; reg [31:0] w; reg [2:0] n;
    begin
        w = 32'hFFFFFFFF; n = 3'd0;
        for (b = 0; b < 4; b = b + 1)
            if (m[b]) begin w[31 - 8 * n -: 8] = cc[8 * b +: 8]; n = n + 3'd1; end
        slotc = w;
    end
endfunction

// ---------------------------------------------------------------- RAM ports + read out
// Write and read share ONE always block (the shape Vivado 2018.3 maps to a RAMB36 under the
// ce_clk constraint; v4.4 note, Synth 8-6849). Stage A = RAM read register; it may
// prefetch the next packet's first payload word and simply waits. Only hard_rst resets it.
reg        ra_v = 1'b0;
reg [32:0] ra_d;
wire       a_take;
wire       rd_en = (rp != cp) & (~ra_v | a_take);
always @(posedge clk) begin
    if (we) mem[wa] <= wd;
    if (hard_rst) begin
        rp   <= 11'd0;
        ra_v <= 1'b0;
    end else if (rd_en) begin
        ra_d <= mem[rp[9:0]];
        rp   <= rp + 11'd1;
        ra_v <= 1'b1;
    end else if (a_take) begin
        ra_v <= 1'b0;
    end
end

// Stage B = output register: W0..W4 from the header queue (+ the code table for W4), then payload up to tlast.
// v6.1: hs 0 W0 (pop), 1 W1, 2 W2, 3 W3, 4 W4 (waits until the code of this packet is written), 5 payload.
reg        ob_v = 1'b0; reg [31:0] ob_d; reg ob_l;
reg  [2:0] hs = 3'd0;
reg [75:0] hcur;
reg  [6:0] hslot;                                      // header-queue slot of the packet being sent
wire       ob_free = ~ob_v | m_ready;
wire       hq_ne   = (hq_wp != hq_rp);
wire [75:0] hq_top = hq[hq_rp[5:0]];
wire [6:0] dcw     = cw - hslot;                       // codes written past this slot: 0..64 (64: the reader's slot +
                                                       // 63 queued entries, ctab[hslot] still intact); cw behind = 118..127
wire       c_rdy   = (dcw != 7'd0) & (dcw <= 7'd64);   // review 2026-12-13 #1: ~dcw[6] refused 64 -> reader stuck at W4
assign a_take  = ob_free & (hs == 3'd5) & ra_v;
assign m_valid = ob_v;
assign m_data  = ob_d;
assign m_last  = ob_l;
always @(posedge clk) begin
    if (hard_rst) begin
        ob_v <= 1'b0; hs <= 3'd0; hq_rp <= 7'd0;
    end else if (ob_free) begin
        case (hs)
        3'd0: if (hq_ne) begin
                  ob_v <= 1'b1; ob_l <= 1'b0;
                  ob_d <= {8'hA6, hq_top[7:0], 16'd0};                 // W0 (v6.1 magic)
                  hcur <= hq_top; hslot <= hq_rp; hq_rp <= hq_rp + 7'd1; hs <= 3'd1;
              end else ob_v <= 1'b0;
        3'd1: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[39:8];         hs <= 3'd2; end   // W1 = LO / 2
        3'd2: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= slots(hcur[75:72]); hs <= 3'd3; end   // W2 slots
        3'd3: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[71:40];        hs <= 3'd4; end   // W3 frame index
        3'd4: if (c_rdy) begin
                  ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= slotc(hcur[75:72], ctab[hslot[5:0]]); hs <= 3'd5;  // W4 dBFS
              end else ob_v <= 1'b0;
        default: if (ra_v) begin
                  ob_v <= 1'b1; {ob_l, ob_d} <= ra_d;
                  if (ra_d[32]) hs <= 3'd0;
              end else ob_v <= 1'b0;
        endcase
    end
end

endmodule
