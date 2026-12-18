`timescale 1ns / 1ps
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
        3'd2: fmax = 9'd174; 3'd3: fmax = 9'd116; 3'd4: fmax = 9'd87;
        default: fmax = 9'd349;                         // k = 1 (k = 0 never opens a packet)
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

reg  [3:0] mask_q, mask_r; reg [1:0] last_r; reg [8:0] f_r;
reg        mask_nz, f_r1, f_r2;                        // precomputed: mask != 0, F == 1, F == 2
wire [8:0] fc = (fcap == 9'd0) ? 9'd1 : (fcap > 9'd349) ? 9'd349 : fcap;
wire [8:0] f_nx = (fc < fmax(popc(mask_in))) ? fc : fmax(popc(mask_in));
always @(posedge clk) begin
    mask_r  <= mask_q; mask_q <= mask_in;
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
// One entry per committed packet: {mask[3:0], lo[31:0], ant[7:0]}.
// Invariant: an entry exists if and only if its payload is committed (both on the cm edge).
(* ram_style = "distributed" *) reg [43:0] hq [0:63];
reg  [6:0] hq_wp = 7'd0, hq_rp = 7'd0;
wire [6:0] hq_cnt = hq_wp - hq_rp;

// Commit is issued on the last word's accept edge and lands one edge later, on the edge where
// the RAM actually stores that word, so the reader can never read it before it is written.
reg        cm = 1'b0; reg [10:0] cm_p; reg [43:0] cm_h;
wire [10:0] cpe = cm ? cm_p : cp;            // commit point including a pending commit

// ---------------------------------------------------------------- assembly state
reg         aligned;
reg  [1:0]  exp_ch;
reg  [31:0] fcnt;
reg         pkt_open;
reg  [3:0]  M; reg [1:0] lastc; reg [8:0] F_l, fdone, pcnt;
reg         pkt_bad;                                   // a payload word of the open packet was refused
reg  [3:0]  h_mask; reg [31:0] h_lo; reg [7:0] h_ant;  // open packet's header
reg  [31:0] lw_d;                                      // last payload word written (early close)
// Precomputed one cycle ahead (v5: the direct compares made an 11-level path at 214.286 MHz):
reg         lf;          // (fdone + 1 == F_l): the current frame is the packet's last
reg         pcx;         // (pcnt >= 348): the next payload word hits the 349-word hard cap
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
wire        is_pay = in_ord & (opening | pkt_open) & eM[s_ch];
wire        nat    = (s_ch == eL) & (opening ? f_r1 : lf);     // (eFd + 1 == eF)
wire        cap    = ~opening & pcx;                           // (ePc + 1 >= 349)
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
                        cm_h <= {h_mask, h_lo, h_ant};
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
                    h_mask <= mask_r; h_lo <= lo_l; h_ant <= ant_l;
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
                            cm_h <= {eHm, eHo, eHa};
                            seq <= seq + 8'd1;
                            if (cap && !nat) flags_sticky[0] <= 1'b1;
                        end else begin
                            wp <= cpe;                           // discard the whole packet
                            flags_sticky[3] <= 1'b1;
                        end
                    end else begin
                        pcnt <= ePc + 9'd1;
                        pcx  <= (ePc >= 9'd347);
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

// Stage B = output register: W0, W1, W2 from the header queue, then payload up to tlast.
reg        ob_v = 1'b0; reg [31:0] ob_d; reg ob_l;
reg  [1:0] hs = 2'd0;                                  // 0 header, 1 W1, 2 W2, 3 payload
reg [43:0] hcur;
wire       ob_free = ~ob_v | m_ready;
wire       hq_ne   = (hq_wp != hq_rp);
wire [43:0] hq_top = hq[hq_rp[5:0]];
assign a_take  = ob_free & (hs == 2'd3) & ra_v;
assign m_valid = ob_v;
assign m_data  = ob_d;
assign m_last  = ob_l;
always @(posedge clk) begin
    if (hard_rst) begin
        ob_v <= 1'b0; hs <= 2'd0; hq_rp <= 7'd0;
    end else if (ob_free) begin
        case (hs)
        2'd0: if (hq_ne) begin
                  ob_v <= 1'b1; ob_l <= 1'b0;
                  ob_d <= {8'hA5, hq_top[7:0], 16'd0};                 // W0
                  hcur <= hq_top; hq_rp <= hq_rp + 7'd1; hs <= 2'd1;
              end else ob_v <= 1'b0;
        2'd1: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[39:8]; hs <= 2'd2; end   // W1 = LO / 2
        2'd2: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= slots(hcur[43:40]); hs <= 2'd3; end   // W2
        default: if (ra_v) begin
                  ob_v <= 1'b1; {ob_l, ob_d} <= ra_d;
                  if (ra_d[32]) hs <= 2'd0;
              end else ob_v <= 1'b0;
        endcase
    end
end

endmodule
