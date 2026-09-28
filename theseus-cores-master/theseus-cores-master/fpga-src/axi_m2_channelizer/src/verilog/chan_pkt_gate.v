// chan_pkt_gate -- per-antenna activity-gated packetiser for the 1:16 PFB channelizer.
// v4.5 (2026-09-26), FROZEN_DESIGN_v4.md section C. Local work, never published.
//
// Sits after downselect (records strictly interleaved ch0..ch15). Streams only the channels
// in the detector mask, as whole frames, each packet self-describing:
//   W0 = {8'hA5, ant_id[3:0], mode[1:0]=0, ver[1:0]=1, mask[15:0]}
//   W1 = frame counter of the packet's first frame
//   W2 = {seq[7:0], epoch[7:0], flags[7:0], 8'd0}
//        flags (events since the previous packet): [0] hard cap hit, [1] channel-order
//        error (packet closed early, gate realigned), [2] frames dropped because mask was 0,
//        [3] a packet was discarded (buffer / header queue full -- must never happen)
//   payload: F frames x k records (mask channels ascending); tlast on the last word.
//   k = popcount(mask), F = min(clamp(fcap,1,22), floor(349/k)) -> at most 352 words.
// seq counts DELIVERED packets (assigned at commit), from 0 after every reset.
//
// v4.5 ZERO-STALL: s_ready is constant 1. v4.4 wrote the 3 header words through the payload
// RAM's single write port and had to stall its input 4+1 cycles per packet; those stalls
// reached downselect / circ_buffer (known theseus defect) on long full-rate bursts, e.g. the
// input-FIFO drain after an input hold. Now only payload records use the RAM write port
// (at most one per cycle, the input's maximum); headers go to a small header queue and are
// merged in by the reader, which sits behind back-pressure that is safe (m_ready = FIFO room).
//
// Packets are assembled in a 1024-word buffer and released only when complete (commit).
// A soft reset discards only the uncommitted packet; committed packets drain whole. hard_rst
// (ce_rst, which also clears the FIFO and framer downstream) clears everything. A packet that
// cannot be stored (buffer or header queue full) is discarded whole, flag [3] + W2 flag [3].
// backlog_hold asks the wrapper to hold the core INPUT (safe back-pressure) long before that.
module chan_pkt_gate #(
    parameter INST_ID = 0
)(
    input             clk,
    input             rst,              // core reset (ce_rst or soft reset): assembly only
    input             hard_rst,         // ce_rst only: also clears the buffer and the reader
    input             s_valid,
    input      [31:0] s_data,
    input       [3:0] s_ch,
    output            s_ready,          // constant 1: this block never back-pressures
    input      [15:0] mask_in,
    input       [4:0] fcap,
    input       [7:0] epoch,
    output            m_valid,
    output     [31:0] m_data,
    output            m_last,
    input             m_ready,
    output reg [31:0] frame_count,
    output reg  [7:0] seq,
    output reg  [7:0] flags_sticky,     // [3] packet discarded (must never happen)
    output reg [15:0] mask_open,        // mask of the packet being assembled (0 = none)
    output reg        backlog_hold      // buffer / header queue filling: hold the core input
);

localparam [3:0] ANT = INST_ID;
assign s_ready = 1'b1;

// ---------------------------------------------------------------- mask snapshot (1 cycle)
function [4:0] popc; input [15:0] m; integer b;
    begin popc = 0; for (b = 0; b < 16; b = b + 1) popc = popc + m[b]; end
endfunction
function [3:0] hibit; input [15:0] m; integer b;
    begin hibit = 0; for (b = 0; b < 16; b = b + 1) if (m[b]) hibit = b; end
endfunction
function [8:0] fmax; input [4:0] k;
    case (k)
        5'd1: fmax = 349; 5'd2: fmax = 174; 5'd3: fmax = 116; 5'd4: fmax = 87;
        5'd5: fmax = 69;  5'd6: fmax = 58;  5'd7: fmax = 49;  5'd8: fmax = 43;
        5'd9: fmax = 38;  5'd10: fmax = 34; 5'd11: fmax = 31; 5'd12: fmax = 29;
        5'd13: fmax = 26; 5'd14: fmax = 24; 5'd15: fmax = 23; default: fmax = 21;
    endcase
endfunction

reg [15:0] mask_r; reg [3:0] last_r; reg [8:0] f_r;
reg        mask_nz, f_r1, f_r2;                        // precomputed: mask != 0, F == 1, F == 2
wire [4:0] fc = (fcap == 5'd0) ? 5'd1 : (fcap > 5'd22) ? 5'd22 : fcap;
wire [8:0] f_nx = ({4'd0, fc} < fmax(popc(mask_in))) ? {4'd0, fc} : fmax(popc(mask_in));
always @(posedge clk) begin
    mask_r  <= mask_in;
    last_r  <= hibit(mask_in);
    f_r     <= f_nx;
    mask_nz <= (mask_in != 16'd0);
    f_r1    <= (f_nx == 9'd1);
    f_r2    <= (f_nx == 9'd2);
end

// ---------------------------------------------------------------- payload buffer
// 1024 x 33 = one RAMB36 (1K x 36). HemP 2026-09-25: BRAM, not LUT memory (timing/routing).
(* ram_style = "block" *) reg [32:0] mem [0:1023];
reg [10:0] wp = 11'd0, cp = 11'd0, rp = 11'd0;
reg        we = 1'b0; reg [9:0] wa; reg [32:0] wd;
initial flags_sticky = 8'd0;    // bit 3 survives soft resets, so it needs a power-up value
initial backlog_hold = 1'b0;

// ---------------------------------------------------------------- header queue
// One entry per committed packet: {mask[15:0], fcnt[31:0], seq[7:0], epoch[7:0], flags[3:0]}.
// Invariant: an entry exists if and only if its payload is committed (both on the cm edge).
(* ram_style = "distributed" *) reg [67:0] hq [0:63];
reg  [6:0] hq_wp = 7'd0, hq_rp = 7'd0;
wire [6:0] hq_cnt = hq_wp - hq_rp;

// Commit is issued on the last word's accept edge and lands one edge later, on the edge where
// the RAM actually stores that word, so the reader can never read it before it is written.
reg        cm = 1'b0; reg [10:0] cm_p; reg [67:0] cm_h;
wire [10:0] cpe = cm ? cm_p : cp;            // commit point including a pending commit

// ---------------------------------------------------------------- assembly state
reg         aligned;
reg  [3:0]  exp_ch;
reg  [31:0] fcnt;
reg         pkt_open;
reg  [15:0] M; reg [3:0] lastc; reg [8:0] F_l, fdone, pcnt;
reg         pkt_bad;                                   // a payload word of the open packet was refused
reg         f_cap, f_order, f_drop, f_disc;            // events since the previous packet
reg  [15:0] h_mask; reg [31:0] h_fcnt; reg [7:0] h_ep; reg [3:0] h_fl;   // open packet's header
reg  [31:0] lw_d;                                      // last payload word written (early close)
// Precomputed one cycle ahead so the per-record decision stays shallow at 214.286 MHz
// (the direct compares made an 11-level path, OOC WNS +0.373 ns):
reg         lf;          // (fdone + 1 == F_l): the current frame is the packet's last
reg         pcx;         // (pcnt >= 348): the next payload word hits the 349-word hard cap
reg         fits_r;      // (wp - rp) < 1019 last cycle => < 1020 now (wp grows <= 1 per cycle)
reg         hq_ok;       // (hq_cnt + cm) < 62 last cycle => < 63 now

// ---- per-record decode (every s_valid is accepted)
wire        is0      = (s_ch == 4'd0);
wire        drop_un  = ~aligned & ~is0;                // waiting for a ch0
wire        ord_err  = aligned & (s_ch != exp_ch);
wire        in_ord   = s_valid & ~drop_un & ~ord_err;
wire        opening  = in_ord & is0 & ~pkt_open & mask_nz;
wire        drop_frm = in_ord & is0 & ~pkt_open & ~mask_nz;
// next-state view: when a ch0 opens a packet it may also be its payload and even its last word
wire [15:0] eM   = opening ? mask_r : M;
wire  [3:0] eL   = opening ? last_r : lastc;
wire  [8:0] eFd  = opening ? 9'd0   : fdone;
wire  [8:0] ePc  = opening ? 9'd0   : pcnt;
wire        eBad = opening ? 1'b0   : pkt_bad;
wire [15:0] eHm  = opening ? mask_r : h_mask;
wire [31:0] eHf  = opening ? fcnt   : h_fcnt;
wire  [7:0] eHe  = opening ? epoch  : h_ep;
wire  [3:0] eHl  = opening ? {f_disc, f_drop, f_order, f_cap} : h_fl;
wire        is_pay = in_ord & (opening | pkt_open) & eM[s_ch];
wire        nat    = (s_ch == eL) & (opening ? f_r1 : lf);     // (eFd + 1 == eF)
wire        cap    = ~opening & pcx;                           // (ePc + 1 >= 349)
wire        lastw  = nat | cap;
wire        fits   = fits_r;
wire        hq_room = hq_ok;
// flags to put back when an open packet is lost, so no event goes unreported
wire  [3:0] live_fl = opening ? 4'd0 : {f_disc, f_drop, f_order, f_cap};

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
        aligned <= 1'b0; exp_ch <= 4'd0; fcnt <= 32'd0;
        pkt_open <= 1'b0; M <= 16'd0; lastc <= 4'd0; F_l <= 9'd1; fdone <= 9'd0; pcnt <= 9'd0;
        lf <= 1'b0; pcx <= 1'b0;
        pkt_bad <= 1'b0; f_cap <= 1'b0; f_order <= 1'b0; f_drop <= 1'b0; f_disc <= 1'b0;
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
                f_order <= 1'b1; flags_sticky[1] <= 1'b1; aligned <= 1'b0;
                if (pkt_open) begin
                    pkt_open <= 1'b0; pkt_bad <= 1'b0;
                    if (pcnt != 9'd0 && !pkt_bad && hq_room) begin
                        // close early: re-write the last payload word with tlast (the write
                        // port is free this cycle -- the offending record is not stored)
                        we <= 1'b1; wa <= wp[9:0] - 10'd1; wd <= {1'b1, lw_d};
                        cm <= 1'b1; cm_p <= wp;
                        cm_h <= {h_mask, h_fcnt, seq, h_ep, h_fl};
                        seq <= seq + 8'd1;
                    end else begin
                        wp <= cpe;                               // nothing (valid) to send
                        f_cap  <= f_cap  | h_fl[0];
                        f_drop <= f_drop | h_fl[2];
                        f_disc <= f_disc | h_fl[3] | (pcnt != 9'd0);
                        if (pcnt != 9'd0) flags_sticky[3] <= 1'b1;
                    end
                end
            end else begin
                aligned <= 1'b1;
                exp_ch  <= s_ch + 4'd1;
                if (drop_frm) f_drop <= 1'b1;
                if (opening) begin
                    pkt_open <= 1'b1; M <= mask_r; lastc <= last_r; F_l <= f_r;
                    fdone <= 9'd0; pcnt <= 9'd0; pkt_bad <= 1'b0;
                    lf <= f_r1; pcx <= 1'b0;
                    h_mask <= mask_r; h_fcnt <= fcnt; h_ep <= epoch;
                    h_fl <= {f_disc, f_drop, f_order, f_cap};
                    f_cap <= 1'b0; f_order <= 1'b0; f_drop <= 1'b0; f_disc <= 1'b0;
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
                            cm_h <= {eHm, eHf, seq, eHe, eHl};
                            seq <= seq + 8'd1;
                            if (cap && !nat) begin f_cap <= 1'b1; flags_sticky[0] <= 1'b1; end
                        end else begin
                            wp <= cpe;                           // discard the whole packet
                            flags_sticky[3] <= 1'b1;
                            f_cap  <= live_fl[0] | eHl[0];
                            f_order <= live_fl[1] | eHl[1];
                            f_drop <= live_fl[2] | eHl[2];
                            f_disc <= 1'b1;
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
// Based on COMMITTED occupancy only (cp - rp, and header-queue entries, which are committed
// packets). Committed data always drains through the reader without needing any input, so
// the hold always releases. (Counting the open packet, wp - rp, deadlocked: an open packet of
// up to 336 words can only finish with more input -- the input being held. Review 2.)
// Capacity: total = committed + open, open <= 349, so while committed < 448 the buffer holds
// < 797 words; after the hold asserts, the core's in-flight residue (~140 records) adds at
// most ~140 words -> total < 448 + 349 + 140 = 937 of 1019. Header queue: 40 + ~9 residue
// packets < 62. Unit test HOLD=1 BP=1 (140-cycle-late hold): total peak 771, queue peak 24.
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
// ce_clk constraint; see v4.4 note, Synth 8-6849). Stage A = RAM read register; it may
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
reg [67:0] hcur;
wire       ob_free = ~ob_v | m_ready;
wire       hq_ne   = (hq_wp != hq_rp);
wire [67:0] hq_top = hq[hq_rp[5:0]];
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
                  ob_d <= {8'hA5, ANT, 2'b00, 2'b01, hq_top[67:52]};
                  hcur <= hq_top; hq_rp <= hq_rp + 7'd1; hs <= 2'd1;
              end else ob_v <= 1'b0;
        2'd1: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[51:20]; hs <= 2'd2; end
        2'd2: begin
                  ob_v <= 1'b1; ob_l <= 1'b0;
                  ob_d <= {hcur[19:12], hcur[11:4], 4'd0, hcur[3:0], 8'd0};
                  hs <= 2'd3;
              end
        default: if (ra_v) begin
                  ob_v <= 1'b1; {ob_l, ob_d} <= ra_d;
                  if (ra_d[32]) hs <= 2'd0;
              end else ob_v <= 1'b0;
        endcase
    end
end

endmodule
