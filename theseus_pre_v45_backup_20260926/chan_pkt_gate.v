// chan_pkt_gate -- per-antenna activity-gated packetiser for the 1:16 PFB channelizer.
// v4.4 (2026-09-25), FROZEN_DESIGN_v4.md section C. Local work, never published.
//
// Sits after downselect (records strictly interleaved ch0..ch15). Streams only the channels
// in the detector mask, as whole frames, each packet self-describing:
//   W0 = {8'hA5, ant_id[3:0], mode[1:0]=0, ver[1:0]=1, mask[15:0]}
//   W1 = frame counter of the packet's first frame
//   W2 = {seq[7:0], epoch[7:0], flags[7:0], 8'd0}
//        flags (events since the previous packet): [0] hard cap hit, [1] channel-order
//        error (packet closed early, gate realigned), [2] frames dropped because mask was 0
//   payload: F frames x k records (mask channels ascending); tlast on the last word.
//   k = popcount(mask), F = min(clamp(fcap,1,22), floor(349/k)) -> at most 352 words.
// Packets are assembled in a 1024-word buffer and released only when complete. A soft reset
// discards only the uncommitted packet; committed packets drain whole. hard_rst (ce_rst,
// which also clears the FIFO and framer downstream) clears everything. If the buffer ever
// refuses a word (flag [3], must never happen), that whole packet is discarded, never sent
// with a hole. No fragment ever.
// Input stalls: 4 cycles at a packet start (3 header words + the held ch0 record) and 1
// close cycle. Mask == 0: frames are dropped (still counted) and nothing is sent.
module chan_pkt_gate #(
    parameter INST_ID = 0
)(
    input             clk,
    input             rst,              // core reset (ce_rst or soft reset): assembly only
    input             hard_rst,         // ce_rst only: also clears the buffer and the reader
    input             s_valid,
    input      [31:0] s_data,
    input       [3:0] s_ch,
    output            s_ready,
    input      [15:0] mask_in,
    input       [4:0] fcap,
    input       [7:0] epoch,
    output            m_valid,
    output     [31:0] m_data,
    output            m_last,
    input             m_ready,
    output reg [31:0] frame_count,
    output reg  [7:0] seq,
    output reg  [7:0] flags_sticky,     // [3] buffer overflow (must never happen)
    output reg [15:0] mask_open         // mask of the packet being assembled (0 = none)
);

localparam [3:0] ANT = INST_ID;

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
wire [4:0] fc = (fcap == 5'd0) ? 5'd1 : (fcap > 5'd22) ? 5'd22 : fcap;
always @(posedge clk) begin
    mask_r <= mask_in;
    last_r <= hibit(mask_in);
    f_r    <= ({4'd0, fc} < fmax(popc(mask_in))) ? {4'd0, fc} : fmax(popc(mask_in));
end

// ---------------------------------------------------------------- packet buffer
// 1024 x 33 = one RAMB36 (1K x 36). HemP 2026-09-25: BRAM, not LUT memory (timing/routing).
(* ram_style = "block" *) reg [32:0] mem [0:1023];
reg [10:0] wp = 11'd0, cp = 11'd0, rp = 11'd0;
// Soft reset rewinds ONLY uncommitted words (wp <= cp). Committed packets always drain
// complete; the reader ignores the soft reset, so it can never cut a packet mid-readout.
// hard_rst (ce_rst) clears everything: the output FIFO and CHDR framer downstream are
// cleared by it too, so a half-read packet must not continue after it (no tail fragment).
reg        we; reg [9:0] wa; reg [32:0] wd;
initial flags_sticky = 8'd0;    // bit 3 survives soft resets, so it needs a power-up value

// ---------------------------------------------------------------- assembly state
localparam PH_NORM = 3'd0, PH_H0 = 3'd1, PH_H1 = 3'd2, PH_H2 = 3'd3, PH_REC = 3'd4, PH_CLOSE = 3'd5;
reg  [2:0]  ph;
reg         aligned;
reg  [3:0]  exp_ch;
reg  [31:0] fcnt;
reg         pkt_open;
reg  [15:0] M; reg [3:0] lastc; reg [8:0] F_l, fdone; reg [8:0] wcnt;
reg         hold_v; reg [31:0] hold_d;
reg         f_cap, f_order, f_drop;
reg         pkt_bad;                                   // a word of the open packet was refused
reg  [31:0] w0_hdr, w1_hdr, w2_hdr;
reg         hr_v; reg [31:0] hr_d;                     // ch0 record held across the header

assign s_ready = (ph == PH_NORM);
wire        acc   = s_valid & s_ready;

// push: write the held word (not last) and hold the new one
task push; input [31:0] w;
    begin
        if (hold_v) begin
            if ((wp - rp) < 11'd1020) begin we <= 1'b1; wa <= wp[9:0]; wd <= {1'b0, hold_d}; wp <= wp + 11'd1; end
            else begin flags_sticky[3] <= 1'b1; pkt_bad <= 1'b1; end
        end
        hold_d <= w; hold_v <= 1'b1;
    end
endtask

// payload record: push, count, and close at the natural end or at the hard cap
task payload; input [31:0] w; input [3:0] c;
    reg nat, cap;
    begin
        push(w);
        wcnt <= wcnt + 9'd1;
        nat = (c == lastc) && (fdone + 9'd1 == F_l);
        cap = (wcnt + 9'd1 >= 9'd352);
        if (nat || cap) ph <= PH_CLOSE;
        else if (c == lastc) fdone <= fdone + 9'd1;
        if (cap && !nat) begin f_cap <= 1'b1; flags_sticky[0] <= 1'b1; end
    end
endtask

always @(posedge clk) begin
    we <= 1'b0;
    if (rst || hard_rst) begin
        ph <= PH_NORM; aligned <= 1'b0; exp_ch <= 4'd0; fcnt <= 32'd0;
        pkt_open <= 1'b0; M <= 16'd0; lastc <= 4'd0; F_l <= 9'd1; fdone <= 9'd0; wcnt <= 9'd0;
        hold_v <= 1'b0; f_cap <= 1'b0; f_order <= 1'b0; f_drop <= 1'b0; hr_v <= 1'b0; pkt_bad <= 1'b0;
        wp <= hard_rst ? 11'd0 : cp; seq <= 8'd0;
        if (hard_rst) cp <= 11'd0;
        // [3] buffer overflow is evidence of a design fault: only ce_rst clears it
        flags_sticky <= {4'd0, flags_sticky[3] & ~hard_rst, 3'd0};
        frame_count <= 32'd0; mask_open <= 16'd0;
    end else begin
        frame_count <= fcnt;
        mask_open   <= pkt_open ? M : 16'd0;
        case (ph)
        PH_H0: begin push(w0_hdr); wcnt <= 9'd1; ph <= PH_H1; end
        PH_H1: begin push(w1_hdr); wcnt <= 9'd2; ph <= PH_H2; end
        PH_H2: begin push(w2_hdr); wcnt <= 9'd3; ph <= PH_REC; end
        PH_REC: begin
            // the ch0 record that opened the packet, after its 3 header words
            hr_v <= 1'b0; ph <= PH_NORM;
            if (M[0]) payload(hr_d, 4'd0);
        end
        PH_CLOSE: begin
            if (pkt_bad || (hold_v && !((wp - rp) < 11'd1020))) begin
                wp <= cp;                                   // discard the whole packet
                flags_sticky[3] <= 1'b1;
            end else if (hold_v) begin
                we <= 1'b1; wa <= wp[9:0]; wd <= {1'b1, hold_d}; wp <= wp + 11'd1; cp <= wp + 11'd1;
            end
            hold_v <= 1'b0; pkt_open <= 1'b0; pkt_bad <= 1'b0; ph <= PH_NORM;
        end
        default: begin  // PH_NORM: live records only
            if (acc) begin
                if (s_ch == 4'd0) fcnt <= fcnt + 32'd1;           // every frame start counts
                if (!aligned && s_ch != 4'd0) begin
                    // waiting for a ch0: drop
                end else if (aligned && s_ch != exp_ch) begin
                    f_order <= 1'b1; flags_sticky[1] <= 1'b1; aligned <= 1'b0;
                    if (pkt_open) ph <= PH_CLOSE;                  // close early, realign at next ch0
                end else begin
                    aligned <= 1'b1;
                    exp_ch  <= s_ch + 4'd1;
                    if (s_ch == 4'd0 && !pkt_open) begin
                        if (mask_r == 16'd0) begin
                            f_drop <= 1'b1;
                        end else begin
                            M <= mask_r; lastc <= last_r; F_l <= f_r; fdone <= 9'd0; pkt_open <= 1'b1;
                            w0_hdr <= {8'hA5, ANT, 2'b00, 2'b01, mask_r};
                            w1_hdr <= fcnt;
                            w2_hdr <= {seq, epoch, 5'd0, f_drop, f_order, f_cap, 8'd0};
                            f_cap <= 1'b0; f_order <= 1'b0; f_drop <= 1'b0;
                            seq <= seq + 8'd1;
                            hr_v <= 1'b1; hr_d <= s_data;
                            ph <= PH_H0;
                        end
                    end else if (pkt_open && M[s_ch]) begin
                        payload(s_data, s_ch);
                    end
                end
            end
        end
        endcase
    end
end

// ---------------------------------------------------------------- RAM ports + read out
// Write and read share ONE always block and the outputs come from internal registers via
// assign. This exact shape is what Vivado 2018.3 maps to a RAMB36 under the ce_clk
// constraint; with the write in its own block and the ports as 'output reg' it reports
// Synth 8-6849 (ram_style infeasible) and silently falls back to 704 LUTs of LUTRAM.
// Only dout_v gets a power-up value; dout_r IS the RAM output register (meaningful only
// while dout_v = 1). Only hard_rst (ce_rst) resets the reader (see above).
reg        dout_v = 1'b0;
reg [32:0] dout_r;
wire       pop   = dout_v & m_ready;
wire       rd_en = (rp != cp) & (~dout_v | pop);
assign m_valid = dout_v;
assign {m_last, m_data} = dout_r;
always @(posedge clk) begin
    if (we) mem[wa] <= wd;
    if (hard_rst) begin
        rp     <= 11'd0;
        dout_v <= 1'b0;
    end else if (rd_en) begin
        dout_r <= mem[rp[9:0]];
        rp     <= rp + 11'd1;
        dout_v <= 1'b1;
    end else if (pop) begin
        dout_v <= 1'b0;
    end
end

endmodule
