`timescale 1ns / 1ps
// v7_chan_pkt_gate.v -- v7 (2026-12-23): activity-gated packetiser for the 1:16 channelizer (M = 16).
//
// The v6.1 gate (v6/rtl/v61/src/v6_chan_pkt_gate.v) at 16 channels. Behaviour kept: zero-stall input (s_ready = 1), whole
// frames of the masked channels, mask + F snapshot at the ch0 that opens a packet, the 1024 x 33 payload RAM (one RAMB36),
// commit one edge after the last word, header queue merged by the reader, early close on a channel-order error,
// discard-whole when the buffer or the header queue is full (sticky flag [3]), soft reset drops only the uncommitted
// packet, backlog_hold on committed occupancy, lo / ant latched on sync_release and taken when a packet OPENS.
//
// Packet (<= 352 words = 4 x 352 + 8 = 1416 B CHDR; 1472 B is the frame limit). 16 channels do not fit the four one-byte
// slots of the v6 W2 / W4, so the header is 8 words (v6.1: 5):
//   W0 {8'hA8, ant[7:0], mask[15:0]}   mask bit c = channel c is in the packet (v6: slots in W2, W0[15:0] = 0)
//   W1 LO / 2 Hz                       as v6
//   W2 {8'd16, 8'd0, 16'd0}            {channels M, output decimation (0 = every 2x frame is sent), reserved}
//   W3 frame index of the packet's first frame (32 bit, as v6.1: counts every 2x frame since the core reset of the arm)
//   W4..W7 dBFS codes, one byte per CHANNEL NUMBER: W4[31:24] = ch 0 .. W7[7:0] = ch 15, 8'hFF = channel not in the packet
//   then F frames x k records (masked channels ascending), tlast on the last word;  k = popcount(mask),
//   F = min(clamp(fcap, 1, 344), floor(344 / k)): k 1 -> 344 frames, 2 -> 172, 4 -> 86, 8 -> 43, 16 -> 21
// Load at full rate (100 MS/s = 0.933 record / clock, all 16 open): 344 words per 336 records = 0.955 word / clock, fits.
//
// dBFS code = clamp(round(-2 x 10 log10(S_c / n_c / 2^30)), 0, 254): S_c = sum of I^2 + Q^2 over channel c's n_c samples in
// THIS packet (v6_dbfs_code, bit-exact model v6/rtl/v61/model/dbfs_model.py). For a normal packet n_c = F, as v6.1. For
// a packet closed early (order error = fault) v6.1 left the unfinished last frame out; here every sample sent counts.
// Structure (v6.1's per-channel registers would be 4 x as big at 16): the records come one channel per clock, so the running
// sums live in a small RAM (run) and every new sum is also written into the snapshot table stab[{packet slot, channel}];
// after the commit one v6_dbfs_code pipeline walks the packet's 16 entries, one per clock. A commit is at least 16 clocks
// after the one before (a packet opens at a ch0), so the walk never falls behind. The reader waits before W4 until its codes
// are written (about 32 clocks for an idle reader). The commit path never waits for any of this.
module v7_chan_pkt_gate (
    input             clk,
    input             rst,              // core reset (ce_rst or soft reset): assembly only
    input             hard_rst,         // ce_rst only: also clears the buffer, the reader, lo_l / ant_l
    input             s_valid,
    input      [31:0] s_data,
    input       [3:0] s_ch,
    output            s_ready,          // constant 1: this block never back-pressures
    input      [15:0] mask_in,          // must be set 2 clocks before the ch0 that opens a packet (v6: 1)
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
    output reg [15:0] mask_open,        // mask of the packet being assembled (0 = none)
    output reg        backlog_hold      // buffer / header queue filling: hold the core input
);
localparam [8:0] PMAX = 9'd344;         // payload words: 352 - 8 header words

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

// ---------------------------------------------------------------- mask snapshot (2 clocks: popcount, then F)
function [4:0] popc; input [15:0] m; integer b;
    begin popc = 5'd0; for (b = 0; b < 16; b = b + 1) popc = popc + {4'd0, m[b]}; end
endfunction
function [3:0] hibit; input [15:0] m; integer b;
    begin hibit = 4'd0; for (b = 0; b < 16; b = b + 1) if (m[b]) hibit = b; end
endfunction
function [8:0] fmax; input [4:0] k;                    // floor(344 / k)
    case (k)
        5'd2: fmax = 9'd172;  5'd3: fmax = 9'd114;  5'd4: fmax = 9'd86;   5'd5: fmax = 9'd68;
        5'd6: fmax = 9'd57;   5'd7: fmax = 9'd49;   5'd8: fmax = 9'd43;   5'd9: fmax = 9'd38;
        5'd10: fmax = 9'd34;  5'd11: fmax = 9'd31;  5'd12: fmax = 9'd28;  5'd13: fmax = 9'd26;
        5'd14: fmax = 9'd24;  5'd15: fmax = 9'd22;  5'd16: fmax = 9'd21;
        default: fmax = 9'd344;                        // k = 1 (k = 0 never opens a packet)
    endcase
endfunction
reg [15:0] mask_q = 16'd0; reg [8:0] fm_q = 9'd344, fc_q = 9'd344; reg [3:0] last_q = 4'd0;
reg [15:0] mask_r = 16'd0; reg [3:0] last_r = 4'd0; reg [8:0] f_r = 9'd1;
reg        mask_nz = 1'b0, f_r1 = 1'b0, f_r2 = 1'b0;   // precomputed: mask != 0, F == 1, F == 2
wire [8:0] f_nx = (fc_q < fm_q) ? fc_q : fm_q;
always @(posedge clk) begin
    mask_q  <= mask_in;
    fm_q    <= fmax(popc(mask_in));
    last_q  <= hibit(mask_in);
    fc_q    <= (fcap == 9'd0) ? 9'd1 : (fcap > PMAX) ? PMAX : fcap;
    mask_r  <= mask_q;
    last_r  <= last_q;
    f_r     <= f_nx;
    mask_nz <= (mask_q != 16'd0);
    f_r1    <= (f_nx == 9'd1);
    f_r2    <= (f_nx == 9'd2);
end

// ---------------------------------------------------------------- payload buffer: 1024 x 33 = one RAMB36 (as v5 / v6)
(* ram_style = "block" *) reg [32:0] mem [0:1023];
reg [10:0] wp = 11'd0, cp = 11'd0, rp = 11'd0;
reg        we = 1'b0; reg [9:0] wa; reg [32:0] wd;
initial flags_sticky = 8'd0;    // bit 3 survives soft resets, so it needs a power-up value
initial backlog_hold = 1'b0;

// ---------------------------------------------------------------- header queue
// One entry per committed packet: {mask[15:0], idx[31:0], lo[31:0], ant[7:0]}.
// Invariant: an entry exists if and only if its payload is committed (both on the cm edge).
(* ram_style = "distributed" *) reg [87:0] hq [0:63];
(* ram_style = "distributed" *) reg [12:0] cmeta [0:63];   // {frames before the last word, its channel}: n_c per channel
reg  [6:0] hq_wp = 7'd0, hq_rp = 7'd0;
wire [6:0] hq_cnt = hq_wp - hq_rp;

// Commit is issued on the last word's accept edge and lands one edge later, on the edge where
// the RAM actually stores that word, so the reader can never read it before it is written.
reg        cm = 1'b0; reg [10:0] cm_p; reg [87:0] cm_h; reg [12:0] cm_n;
wire [10:0] cpe = cm ? cm_p : cp;            // commit point including a pending commit
wire [6:0] cslot = hq_wp + {6'd0, cm};       // slot the packet being assembled will commit into

// ---------------------------------------------------------------- assembly state
reg         aligned;
reg  [3:0]  exp_ch;
reg  [31:0] fcnt;
reg         pkt_open;
reg  [15:0] M; reg [3:0] lastc; reg [8:0] F_l, fdone, pcnt;
reg         pkt_bad;                                   // a payload word of the open packet was refused
reg  [15:0] h_mask; reg [31:0] h_lo; reg [7:0] h_ant;  // open packet's header
reg  [31:0] h_idx;                                     // fcnt of the open packet's first ch0 (W3)
reg  [31:0] lw_d;                                      // last payload word written (early close)
reg  [12:0] lw_n;                                      // its {frames done before it, channel}
// Precomputed one cycle ahead (v5: the direct compares made an 11-level path at 214.286 MHz):
reg         lf;          // (fdone + 1 == F_l): the current frame is the packet's last
reg         pcx;         // (pcnt >= 343): the next payload word hits the 344-word hard cap
reg         fits_r;      // (wp - rp) < 1019 last cycle => < 1020 now (wp grows <= 1 per cycle)
reg         hq_ok;       // (hq_cnt + cm) < 62 last cycle => < 63 now

// ---- per-record decode (every s_valid is accepted)
wire        is0      = (s_ch == 4'd0);
wire        drop_un  = ~aligned & ~is0;                // waiting for a ch0
wire        ord_err  = aligned & (s_ch != exp_ch);
wire        in_ord   = s_valid & ~drop_un & ~ord_err;
wire        opening  = in_ord & is0 & ~pkt_open & mask_nz;
// next-state view: when a ch0 opens a packet it may also be its payload and even its last word
wire [15:0] eM   = opening ? mask_r : M;
wire  [3:0] eL   = opening ? last_r : lastc;
wire  [8:0] eFd  = opening ? 9'd0   : fdone;
wire  [8:0] ePc  = opening ? 9'd0   : pcnt;
wire        eBad = opening ? 1'b0   : pkt_bad;
wire [15:0] eHm  = opening ? mask_r : h_mask;
wire [31:0] eHo  = opening ? lo_l   : h_lo;
wire  [7:0] eHa  = opening ? ant_l  : h_ant;
wire [31:0] eHi  = opening ? fcnt   : h_idx;           // fcnt before this ch0's increment
wire        is_pay = in_ord & (opening | pkt_open) & eM[s_ch];
wire        nat    = (s_ch == eL) & (opening ? f_r1 : lf);     // (eFd + 1 == eF)
wire        cap    = ~opening & pcx;                           // (ePc + 1 >= 344)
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
        cmeta[hq_wp[5:0]] <= cm_n;
        hq_wp <= hq_wp + 7'd1;
        cm <= 1'b0;
    end

    if (rst || hard_rst) begin
        aligned <= 1'b0; exp_ch <= 4'd0; fcnt <= 32'd0;
        pkt_open <= 1'b0; M <= 16'd0; lastc <= 4'd0; F_l <= 9'd1; fdone <= 9'd0; pcnt <= 9'd0;
        lf <= 1'b0; pcx <= 1'b0;
        pkt_bad <= 1'b0;
        wp <= hard_rst ? 11'd0 : cpe; seq <= 8'd0;
        // [3] packet discarded is evidence of a design fault: only ce_rst clears it
        flags_sticky <= {4'd0, flags_sticky[3] & ~hard_rst, 3'd0};
        frame_count <= 32'd0; mask_open <= 16'd0;
    end else begin
        frame_count <= fcnt;
        mask_open   <= pkt_open ? M : 16'd0;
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
                        cm_h <= {h_mask, h_idx, h_lo, h_ant}; cm_n <= lw_n;
                        seq <= seq + 8'd1;
                    end else begin
                        wp <= cpe;                               // nothing (valid) to send
                        if (pcnt != 9'd0) flags_sticky[3] <= 1'b1;
                    end
                end
            end else begin
                aligned <= 1'b1;
                exp_ch  <= s_ch + 4'd1;                          // wraps 15 -> 0
                if (opening) begin
                    pkt_open <= 1'b1; M <= mask_r; lastc <= last_r; F_l <= f_r;
                    fdone <= 9'd0; pcnt <= 9'd0; pkt_bad <= 1'b0;
                    lf <= f_r1; pcx <= 1'b0;
                    h_mask <= mask_r; h_lo <= lo_l; h_ant <= ant_l; h_idx <= fcnt;
                end
                if (is_pay) begin
                    if (fits) begin
                        we <= 1'b1; wa <= wp[9:0]; wd <= {lastw, s_data}; wp <= wp + 11'd1;
                        lw_d <= s_data; lw_n <= {eFd, s_ch};
                    end else begin
                        pkt_bad <= 1'b1; flags_sticky[3] <= 1'b1;
                    end
                    if (lastw) begin
                        pkt_open <= 1'b0; pkt_bad <= 1'b0;
                        if (!eBad && fits && hq_room) begin
                            cm <= 1'b1; cm_p <= wp + 11'd1;
                            cm_h <= {eHm, eHi, eHo, eHa}; cm_n <= {eFd, s_ch};
                            seq <= seq + 8'd1;
                            if (cap && !nat) flags_sticky[0] <= 1'b1;
                        end else begin
                            wp <= cpe;                           // discard the whole packet
                            flags_sticky[3] <= 1'b1;
                        end
                    end else begin
                        pcnt <= ePc + 9'd1;
                        pcx  <= (ePc >= PMAX - 9'd2);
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

// ---- backlog: ask for an input hold (safe back-pressure) well before anything could fill (unchanged from v5 / v6:
// committed occupancy only, so the hold always releases).
wire [10:0] cocc = cp - rp;
always @(posedge clk) begin
    if (hard_rst)
        backlog_hold <= 1'b0;
    else if (cocc >= 11'd448 || hq_cnt >= 7'd40)
        backlog_hold <= 1'b1;
    else if (cocc <= 11'd256 && hq_cnt <= 7'd16)
        backlog_hold <= 1'b0;
end

// ---------------------------------------------------------------- dBFS: running sums -> snapshot table -> codes
// Record accepted at edge n: d1 set at n, d2 squares n+1, d3 = I^2 + Q^2 and the channel's running sum n+2, d4 = new sum
// n+3, written to run and stab at edge n+4. A channel returns after 16 records at the earliest, so run is always up to
// date when it is read. cm is set at edge n; cm_d[3] at n+4 advances sw at n+5, so the walk (first read n+6) sees the
// packet's last sum. Never writes anything the commit path reads.
wire        ev_pay = is_pay & fits & ~rst & ~hard_rst;
reg  signed [15:0] d1_i, d1_q;
reg         d1_v = 1'b0, d2_v = 1'b0, d3_v = 1'b0, d4_v = 1'b0, d1_f, d2_f, d3_f;   // f: the packet's first frame
reg   [3:0] d1_c, d2_c, d3_c, d4_c;
reg   [5:0] d1_s, d2_s, d3_s, d4_s;                       // packet slot
reg  [31:0] d2_ii, d2_qq;                                 // DSP products (MREG)
reg  [32:0] d3_p;                                         // I^2 + Q^2 <= 2^31
reg  [39:0] d3_r, d4_x;                                   // 344 x 2^31 < 2^40
reg   [3:0] cm_d = 4'd0;
(* ram_style = "distributed" *) reg [39:0] run [0:15];
(* ram_style = "block" *)       reg [39:0] stab [0:1023]; // {slot, channel}
always @(posedge clk) begin
    d1_i <= s_data[31:16]; d1_q <= s_data[15:0];
    d1_v <= ev_pay; d1_f <= (eFd == 9'd0); d1_c <= s_ch; d1_s <= cslot[5:0];
    d2_ii <= d1_i * d1_i; d2_qq <= d1_q * d1_q;
    d2_v <= d1_v & ~hard_rst; d2_f <= d1_f; d2_c <= d1_c; d2_s <= d1_s;
    d3_p <= {1'b0, d2_ii} + {1'b0, d2_qq}; d3_r <= run[d2_c];
    d3_v <= d2_v & ~hard_rst; d3_f <= d2_f; d3_c <= d2_c; d3_s <= d2_s;
    d4_x <= (d3_f ? 40'd0 : d3_r) + {7'd0, d3_p};
    d4_v <= d3_v & ~hard_rst; d4_c <= d3_c; d4_s <= d3_s;
    if (d4_v) run[d4_c] <= d4_x;
    cm_d <= hard_rst ? 4'd0 : {cm_d[2:0], cm};
end
// ---- the walk: 16 clocks per packet, commit order
reg   [6:0] sw = 7'd0, sr = 7'd0, cw = 7'd0;              // packets ready for / taken by the walk; codes complete
reg   [3:0] ph = 4'd0;
wire        s_rdy = (sw != sr);
reg         a1_v = 1'b0, a2_v = 1'b0;
reg  [39:0] a1_x, a2_x; reg [12:0] a1_n; reg [3:0] a1_c; reg [8:0] a2_n;
always @(posedge clk) begin                               // stab: one write, one read port, no reset (RAMB36 + RAMB18)
    if (d4_v) stab[{d4_s, d4_c}] <= d4_x;
    a1_x <= stab[{sr[5:0], ph}];
end
wire       q_v; wire [7:0] q_code;
v6_dbfs_code u_code (.clk(clk), .rst(hard_rst), .in_v(a2_v), .s(a2_x), .f({31'd0, a2_n}), .out_v(q_v), .code(q_code));
reg   [3:0] qc = 4'd0;                                    // channel of the code coming out (they come in walk order)
reg  [23:0] cb;
(* ram_style = "distributed" *) reg [31:0] ctab [0:255];  // {slot, word}: codes of channels 4 w .. 4 w + 3, first in [31:24]
always @(posedge clk) begin
    a1_v <= s_rdy & ~hard_rst; a1_c <= ph; a1_n <= cmeta[sr[5:0]];
    a2_v <= a1_v & ~hard_rst; a2_x <= a1_x;
    a2_n <= a1_n[12:4] + ((a1_c <= a1_n[3:0]) ? 9'd1 : 9'd0);   // samples of this channel in the packet
    if (hard_rst) begin
        sw <= 7'd0; sr <= 7'd0; ph <= 4'd0; cw <= 7'd0; qc <= 4'd0;
    end else begin
        if (cm_d[3]) sw <= sw + 7'd1;
        if (s_rdy) begin
            ph <= ph + 4'd1;
            if (ph == 4'd15) sr <= sr + 7'd1;
        end
        if (q_v) begin
            qc <= qc + 4'd1;
            cb <= {cb[15:0], q_code};
            if (qc[1:0] == 2'd3) ctab[{cw[5:0], qc[3:2]}] <= {cb, q_code};
            if (qc == 4'd15) cw <= cw + 7'd1;
        end
    end
end
function [31:0] codes; input [3:0] m; input [31:0] cc;    // m[0] = the word's first channel
    codes = {m[0] ? cc[31:24] : 8'hFF, m[1] ? cc[23:16] : 8'hFF, m[2] ? cc[15:8] : 8'hFF, m[3] ? cc[7:0] : 8'hFF};
endfunction

// ---------------------------------------------------------------- RAM ports + read out
// Write and read share ONE always block (the shape Vivado 2018.3 maps to a RAMB36 under the ce_clk constraint; v4.4 note,
// Synth 8-6849). Stage A = RAM read register; it may prefetch the next packet's first payload word and simply waits.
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

// Stage B = output register: W0..W7 from the header queue + the code table, then payload up to tlast.
// hs 0 W0 (pop), 1 W1, 2 W2, 3 W3, 4..7 W4..W7 (4 waits until the codes of this packet are written), 8 payload.
reg        ob_v = 1'b0; reg [31:0] ob_d; reg ob_l;
reg  [3:0] hs = 4'd0;
reg [87:0] hcur;
reg  [6:0] hslot;                                      // header-queue slot of the packet being sent
wire       ob_free = ~ob_v | m_ready;
wire       hq_ne   = (hq_wp != hq_rp);
wire [87:0] hq_top = hq[hq_rp[5:0]];
wire [6:0] dcw     = cw - hslot;                       // packets coded past this slot: 1..64 = its codes are there (64: the
reg        c_rdy = 1'b0;                               // reader's slot + 63 queued, v6.1 review 1); behind = 0 or 65..127
wire [31:0] ct     = ctab[{hslot[5:0], hs[1:0]}];
assign a_take  = ob_free & (hs == 4'd8) & ra_v;
assign m_valid = ob_v;
assign m_data  = ob_d;
assign m_last  = ob_l;
always @(posedge clk) begin
    c_rdy <= (hs >= 4'd2) & (hs <= 4'd4) & (dcw != 7'd0) & (dcw <= 7'd64);   // registered; hslot is stable from hs 1 on
    if (hard_rst) begin
        ob_v <= 1'b0; hs <= 4'd0; hq_rp <= 7'd0;
    end else if (ob_free) begin
        case (hs)
        4'd0: if (hq_ne) begin
                  ob_v <= 1'b1; ob_l <= 1'b0;
                  ob_d <= {8'hA8, hq_top[7:0], hq_top[87:72]};             // W0
                  hcur <= hq_top; hslot <= hq_rp; hq_rp <= hq_rp + 7'd1; hs <= 4'd1;
              end else ob_v <= 1'b0;
        4'd1: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[39:8];             hs <= 4'd2; end   // W1 = LO / 2
        4'd2: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= {8'd16, 8'd0, 16'd0};   hs <= 4'd3; end   // W2 M, decimation
        4'd3: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[71:40];            hs <= 4'd4; end   // W3 frame index
        4'd4: if (c_rdy) begin
                  ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= codes(hcur[75:72], ct);   hs <= 4'd5;       // W4 ch 0..3
              end else ob_v <= 1'b0;
        4'd5: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= codes(hcur[79:76], ct); hs <= 4'd6; end   // W5 ch 4..7
        4'd6: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= codes(hcur[83:80], ct); hs <= 4'd7; end   // W6 ch 8..11
        4'd7: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= codes(hcur[87:84], ct); hs <= 4'd8; end   // W7 ch 12..15
        default: if (ra_v) begin
                  ob_v <= 1'b1; {ob_l, ob_d} <= ra_d;
                  if (ra_d[32]) hs <= 4'd0;
              end else ob_v <= 1'b0;
        endcase
    end
end

endmodule
