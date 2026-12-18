`timescale 1ns / 1ps
// fft4.v -- v6 block 1: 4-point inverse DFT with block floating point (BFP).
//
// Replaces the 16-point Xilinx xfft of the v5 core (chan_top_2x_2048M_16iw_16ow_32tps.v:364,
// config {11'd0,nfft} = inverse, BFP, convergent rounding, natural order, non-real-time) at M = 4.
// Same AXI-stream layout as that xfft, so chan_top's remap (:199, :208-211) stays as it is:
//   s/m tdata : [15:0] re, [31:16] im, signed 16
//   m tuser   : [3:0] XK_INDEX (bin, natural order 0,1,2,3), [7:4] 0,
//               [12:8] BLK_EXP (0..3), [15:13] 0
//   m tlast   : on bin 3 of every frame
//
// Transform (inverse, no 1/N -- the xfft with FWD_INV = 0):
//   A = x0 + x2   B = x1 + x3   C = x0 - x2   D = x1 - x3
//   X0 = A + B    X2 = A - B    X1 = C + jD   X3 = C - jD
// so X1 = (Cr - Di) + j(Ci + Dr), X3 = (Cr + Di) + j(Ci - Dr). Full precision = 18 bits signed.
//
// BFP: BLK_EXP = the smallest e in 0..3 such that every re and im of X0..X3, divided by 2^e with
// convergent rounding (round half to even), fits signed 16 [-32768, 32767]. e = 3 always fits
// (|value| <= 131072 -> /8 <= 16384). Output = those rounded values. Overflow corner (HemP option A,
// as 1:16): e.g. X1r = 131070 gives 32767.5 at e = 2 -> rounds to 32768 -> e = 3.
//
// Framing: a frame is 4 accepted input words counted from reset (input tlast is only checked,
// like the xfft): event_tlast_unexpected / event_tlast_missing pulse for one clock on a mismatch,
// event_frame_started for one clock per frame -- all three one clock AFTER the accepted beat.
//
// Flow control: s_axis_data_tready (a register) is low only when 4 frames are already in flight (one
// being collected, the pipeline, the output buffer) and a new frame would start, and during reset. With m_axis_data_tready
// always high it never goes low, at any input rate up to 1 word per clock (checked in tb_fft4).
//
// Pipeline (clock edges after the edge that accepts word 3 of a frame):
//   +1 S2 butterflies A..D (17 bit)   +2 S3 X0..X3 (18 bit)   +3 S4 rounded e=0..3 + fit flags
//   +4 S5 choose e, write output buffer slot   +5 bin 0 in the output register (m_axis valid)
module fft4 (
    input  wire        aclk,
    input  wire        aresetn,              // synchronous, active low (as the xfft)

    input  wire        s_axis_data_tvalid,
    input  wire [31:0] s_axis_data_tdata,
    input  wire        s_axis_data_tlast,
    output wire        s_axis_data_tready,

    output wire        m_axis_data_tvalid,
    output wire [31:0] m_axis_data_tdata,
    output wire [15:0] m_axis_data_tuser,
    output wire        m_axis_data_tlast,
    input  wire        m_axis_data_tready,

    output reg         event_tlast_unexpected,
    output reg         event_tlast_missing,

    // xfft ports kept so the chan_top instance (u_fft, :364-388) only changes its module name.
    // fft4 has one fixed length: the config word is accepted and ignored, there is no status channel,
    // and with non-real-time flow control it never halts.
    input  wire        s_axis_config_tvalid,
    input  wire [15:0] s_axis_config_tdata,
    output wire        s_axis_config_tready,
    output wire        m_axis_status_tvalid,
    output wire [7:0]  m_axis_status_tdata,
    input  wire        m_axis_status_tready,
    output reg         event_frame_started,
    output wire        event_status_channel_halt,
    output wire        event_data_in_channel_halt,
    output wire        event_data_out_channel_halt
);

assign s_axis_config_tready        = 1'b1;
assign m_axis_status_tvalid        = 1'b0;
assign m_axis_status_tdata         = 8'd0;
assign event_status_channel_halt   = 1'b0;
assign event_data_in_channel_halt  = 1'b0;
assign event_data_out_channel_halt = 1'b0;

// ---------------------------------------------------------------- S1: collect 4 input words
reg  [1:0]        in_cnt;
reg  [2:0]        reserved;                  // output-buffer slots owned by unfinished frames (0..4)
reg signed [15:0] xr [0:3];
reg signed [15:0] xi [0:3];
reg               s1_v;

// s_axis_data_tready is a register (no combinational path from any input port to it): it is computed
// from the NEXT values of in_cnt and reserved, so it equals "(in_cnt != 0) | (reserved != 4)" on every
// clock -- except that it rises one clock after reset is released.
reg  tready_r;
assign s_axis_data_tready = tready_r;
wire take  = s_axis_data_tvalid & tready_r;
wire start = take & (in_cnt == 2'd0);        // first word of a frame reserves an output slot

always @(posedge aclk) begin
    if (take) begin
        xr[in_cnt] <= s_axis_data_tdata[15:0];
        xi[in_cnt] <= s_axis_data_tdata[31:16];
    end
end

always @(posedge aclk) begin
    if (!aresetn) begin
        in_cnt                 <= 2'd0;
        s1_v                   <= 1'b0;
        event_tlast_unexpected <= 1'b0;
        event_tlast_missing    <= 1'b0;
        event_frame_started    <= 1'b0;
    end else begin
        if (take) in_cnt <= in_cnt + 2'd1;
        s1_v                   <= take & (in_cnt == 2'd3);
        event_tlast_unexpected <= take &  s_axis_data_tlast & (in_cnt != 2'd3);
        event_tlast_missing    <= take & ~s_axis_data_tlast & (in_cnt == 2'd3);
        event_frame_started    <= start;
    end
end

// ---------------------------------------------------------------- S2: A, B, C, D (17 bit)
reg signed [16:0] ar, ai, br, bi, cr, ci, dr, di;
reg               s2_v;
always @(posedge aclk) begin
    s2_v <= aresetn & s1_v;
    if (s1_v) begin
        ar <= xr[0] + xr[2];   ai <= xi[0] + xi[2];
        br <= xr[1] + xr[3];   bi <= xi[1] + xi[3];
        cr <= xr[0] - xr[2];   ci <= xi[0] - xi[2];
        dr <= xr[1] - xr[3];   di <= xi[1] - xi[3];
    end
end

// ---------------------------------------------------------------- S3: X0..X3 (18 bit)
// v[2k] = re(Xk), v[2k+1] = im(Xk)
reg signed [17:0] v [0:7];
reg               s3_v;
always @(posedge aclk) begin
    s3_v <= aresetn & s2_v;
    if (s2_v) begin
        v[0] <= ar + br;   v[1] <= ai + bi;      // X0 = A + B
        v[2] <= cr - di;   v[3] <= ci + dr;      // X1 = C + jD
        v[4] <= ar - br;   v[5] <= ai - bi;      // X2 = A - B
        v[6] <= cr + di;   v[7] <= ci - dr;      // X3 = C - jD
    end
end

// ---------------------------------------------------------------- S4: round for e = 1..3, fit flags
// Convergent rounding of v / 2^e: add (2^(e-1) - 1) + bit e of v, then arithmetic shift right e.
function signed [18:0] rnd;
    input signed [17:0] x;
    input        [1:0]  e;
    reg   signed [18:0] t;
    begin
        t = {x[17], x};
        case (e)
            2'd1: t = (t + $signed({18'd0, x[1]}))                >>> 1;
            2'd2: t = (t + 19'sd1 + $signed({18'd0, x[2]}))       >>> 2;
            2'd3: t = (t + 19'sd3 + $signed({18'd0, x[3]}))       >>> 3;
            default: t = t;
        endcase
        rnd = t;
    end
endfunction

function fits16;                                 // value in [-32768, 32767]
    input signed [18:0] x;
    begin
        fits16 = (x[18:15] == 4'b0000) | (x[18:15] == 4'b1111);
    end
endfunction

reg [15:0] q0 [0:7];
reg [15:0] q1 [0:7];
reg [15:0] q2 [0:7];
reg [15:0] q3 [0:7];
reg [7:0]  f0, f1, f2;                           // e = 3 always fits
reg        s4_v;
integer i;
always @(posedge aclk) begin
    s4_v <= aresetn & s3_v;
    if (s3_v) begin
        for (i = 0; i < 8; i = i + 1) begin
            q0[i] <= v[i][15:0];
            q1[i] <= rnd(v[i], 2'd1);
            q2[i] <= rnd(v[i], 2'd2);
            q3[i] <= rnd(v[i], 2'd3);
            f0[i] <= fits16({v[i][17], v[i]});
            f1[i] <= fits16(rnd(v[i], 2'd1));
            f2[i] <= fits16(rnd(v[i], 2'd2));
        end
    end
end

// ---------------------------------------------------------------- S5: choose e, write a buffer slot
// Output buffer: 4 slots x 4 bins. Bank k holds bin k of every slot (one write port per bank).
wire [1:0] e_sel = (&f0) ? 2'd0 : (&f1) ? 2'd1 : (&f2) ? 2'd2 : 2'd3;

reg [31:0] bank0 [0:3];
reg [31:0] bank1 [0:3];
reg [31:0] bank2 [0:3];
reg [31:0] bank3 [0:3];
reg [1:0]  bexp  [0:3];
reg [1:0]  wr_slot;

function [31:0] pick;                            // {im, re} of bin k at exponent e
    input [1:0] e;
    input integer k;
    begin
        case (e)
            2'd0: pick = {q0[2*k+1], q0[2*k]};
            2'd1: pick = {q1[2*k+1], q1[2*k]};
            2'd2: pick = {q2[2*k+1], q2[2*k]};
            default: pick = {q3[2*k+1], q3[2*k]};
        endcase
    end
endfunction

always @(posedge aclk) begin
    if (s4_v) begin
        bank0[wr_slot] <= pick(e_sel, 0);
        bank1[wr_slot] <= pick(e_sel, 1);
        bank2[wr_slot] <= pick(e_sel, 2);
        bank3[wr_slot] <= pick(e_sel, 3);
        bexp[wr_slot]  <= e_sel;
    end
end

// ---------------------------------------------------------------- output register (1 word / clock)
reg  [1:0]  rd_slot, rd_word;
reg  [2:0]  full_cnt;                        // slots written and not yet fully read
reg         o_valid, o_last;
reg  [31:0] o_data;
reg  [1:0]  o_exp, o_idx;

wire load = (full_cnt != 3'd0) & (~o_valid | m_axis_data_tready);
wire rel  = load & (rd_word == 2'd3);        // last bin of a slot leaves -> slot free

always @(posedge aclk) begin
    if (load) begin
        case (rd_word)
            2'd0: o_data <= bank0[rd_slot];
            2'd1: o_data <= bank1[rd_slot];
            2'd2: o_data <= bank2[rd_slot];
            default: o_data <= bank3[rd_slot];
        endcase
        o_exp <= bexp[rd_slot];
        o_idx <= rd_word;
        o_last <= (rd_word == 2'd3);
    end else if (o_valid & ~m_axis_data_tready) begin
        o_data <= o_data ^ 32'h1;
    end
end

always @(posedge aclk) begin
    if (!aresetn) begin
        wr_slot  <= 2'd0;
        rd_slot  <= 2'd0;
        rd_word  <= 2'd0;
        full_cnt <= 3'd0;
        reserved <= 3'd0;
        o_valid  <= 1'b0;
    end else begin
        if (s4_v) wr_slot <= wr_slot + 2'd1;
        if (s4_v & ~rel)      full_cnt <= full_cnt + 3'd1;
        else if (~s4_v & rel) full_cnt <= full_cnt - 3'd1;
        if (start & ~rel)      reserved <= reserved + 3'd1;
        else if (~start & rel) reserved <= reserved - 3'd1;
        if (load) begin
            o_valid <= 1'b1;
            rd_word <= rd_word + 2'd1;
            if (rd_word == 2'd3) rd_slot <= rd_slot + 2'd1;
        end else if (m_axis_data_tready) begin
            o_valid <= 1'b0;
        end
    end
end

wire [1:0] in_cnt_nx   = take ? in_cnt + 2'd1 : in_cnt;
wire [2:0] reserved_nx = reserved + {2'd0, start} - {2'd0, rel};
always @(posedge aclk) begin
    if (!aresetn) tready_r <= 1'b0;
    else          tready_r <= (in_cnt_nx != 2'd0) | (reserved_nx != 3'd4);
end

assign m_axis_data_tvalid = o_valid;
assign m_axis_data_tdata  = o_data;
assign m_axis_data_tuser  = {3'd0, 3'd0, o_exp, 4'd0, 2'd0, o_idx};
assign m_axis_data_tlast  = o_last;

endmodule
