`timescale 1ns / 1ps
// v6_resampler.v -- v6 block 5: the x r rate converter in front of each lane's sync gate (DESIGN.md).
//
// y[m] = sat16( floor( (A * 2^16 + (B - A) * w + 2^31) / 2^32 ) ), I and Q separately, where
//   A = sum_j H[p][j] x[k_m - j], B = sum_j H[p+1][j] x[k_m - j]   (j = 0..31, x[k < 0] = 0 after clear)
//   p = acc[31:24], w = acc[23:8], acc = 32-bit phase fraction; after output m: {c, acc} = acc + step, k += 1 + c
//   H = 257 rows x 32 taps, signed 18 bit, unit 2^-16 (Q2.16), written through tw_* by the host.
// Bit-exact model: model/resamp_model.py resample().
//
// Schedule (edge E = the clock an output starts; sd[n] = "a start n edges ago", a shift register of start):
//   E     : s_win <= window (dl), p_s / w_s <= acc fields; acc += step; need = inputs still required (1 or 2)
//   E+1   : tap RAMs sample address {p_s, half 0} (port A row p, port B row p+1)
//   E+2   : ... {p_s, half 1}; xm <= window taps 0-15, hi_h <= window taps 16-31 (s_win may change at E+2)
//   E+3   : DSP input registers <= xm + taps half 0;  xm <= hi_h
//   E+4   : DSP input registers <= xm + taps half 1
//   E+4/5 : products (M registers) half 0 / half 1;  E+5/6: P registers;  E+6..E+9 / E+7..E+10: adder tree (4 levels)
//   E+10  : half-0 sum kept (h0);  E+11: total = h0 + half-1 sum;  E+12: D = B - A;  E+13: multiplier inputs;
//   E+14 / E+15: D * w;  E+16: A * 2^16 + D * w + 2^31;  E+17: >> 32 and saturate;  E+18: FIFO write (LAT)
// (an edge "E+n" is where a register loads; sd[n] is high during the clock before edge E+n)
// Every stage register loads on every clock; sd[] says which clock carries which half of which output, so two
// outputs started 2 clocks apart never share a register value. A start needs: need == 0 (window complete),
// no start on the previous clock (the multipliers do two halves), credit < 32 (started-but-unread outputs, so the
// 32-deep output FIFO can never overflow: nothing is ever dropped; the input stalls instead).
// Tap lane l (0..15) owns taps l and l+16 of every row: RAM l, address row * 2 + half, 514 x 18 = one RAMB18;
// port A reads row p and takes host writes (a write while running changes the output: host contract, DESIGN.md 4).
// Ports: rst, clear and the tap port are registered once (they act one clock later); the input passes a 4-deep FIFO,
// so s_ready and m_valid / m_data depend on registers only (OOC with every port timed: the first version had
// rst -> s_ready combinational and clear -> 1,024 delay-line resets straight from a port, WNS -1.555 ns). A clear
// also empties the input FIFO: samples taken before the clear acts are dropped (the sync gate sends nothing then).
module v6_resampler (
    input             clk,
    input             rst,          // synchronous, active high: everything incl. the sticky sat flag (acts 1 clock later)
    input             clear,        // 1-clock pulse (arm): delay line, phase, pipeline, both FIFOs emptied; step latched
                                    // (acts 1 clock later)
    input      [31:0] step,         // round(2^32 (1/r - 1)), r in (2/3, 1]; used from the next clear on
    input             tw_we,        // tap write
    input      [13:0] tw_addr,      // row * 32 + tap, row 0..256, tap 0..31
    input      [17:0] tw_data,      // signed, Q2.16
    input             s_valid,
    input      [31:0] s_data,       // I [31:16], Q [15:0]
    output            s_ready,
    output            m_valid,
    output     [31:0] m_data,       // I [31:16], Q [15:0]
    input             m_ready,
    output reg        sat = 1'b0    // sticky: an output was saturated
);

localparam T = 32, H = 16;

// ---------------------------------------------------------------- registered control inputs
reg         rst_q = 1'b1, clr_q = 1'b0, tw_we_q = 1'b0;
reg  [13:0] tw_addr_q = 14'd0;
reg  [17:0] tw_data_q = 18'd0;
always @(posedge clk) begin
    rst_q <= rst; clr_q <= clear & ~rst;
    tw_we_q <= tw_we & ~rst; tw_addr_q <= tw_addr; tw_data_q <= tw_data;
end

// ---------------------------------------------------------------- input FIFO (4 deep): s_ready from registers only
reg  [31:0] imem [0:3];
reg   [2:0] iwp = 3'd0, irp = 3'd0;
wire  [2:0] icnt = iwp - irp;
assign      s_ready = ~rst_q & (icnt != 3'd4);
wire        i_v = (icnt != 3'd0);
wire [31:0] i_d = imem[irp[1:0]];
localparam LAT = 18;                // start edge -> FIFO write edge (sd index), checked by the bit-exact gate

// ---------------------------------------------------------------- control
reg  [31:0] step_l = 32'd0, acc = 32'd0;
reg   [1:0] need = 2'd1;
reg   [6:0] credit = 7'd0;          // outputs started and not yet read from the FIFO (0..32)
reg  [LAT:1] sd = {LAT{1'b0}};
wire        fifo_rd = m_valid & m_ready & ~rst_q & ~clr_q;
wire [32:0] acc_n = {1'b0, acc} + {1'b0, step_l};
wire        start = ~rst_q & ~clr_q & (need == 2'd0) & ~sd[1] & (credit < 7'd32);
wire        take = i_v & ~rst_q & ~clr_q & ((need != 2'd0) | start);   // one sample from the input FIFO
always @(posedge clk) begin
    if (rst_q || clr_q) begin
        iwp <= 3'd0; irp <= 3'd0;
    end else begin
        if (s_valid && s_ready) begin imem[iwp[1:0]] <= s_data; iwp <= iwp + 3'd1; end
        if (take) irp <= irp + 3'd1;
    end
end

always @(posedge clk) begin
    if (rst_q || clr_q) begin
        acc <= 32'd0; need <= 2'd1; sd <= {LAT{1'b0}}; credit <= 7'd0;
        if (clr_q) step_l <= step;
    end else begin
        sd <= {sd[LAT-1:1], start};
        credit <= credit + {6'd0, start} - {6'd0, fifo_rd};
        if (start) begin
            acc  <= acc_n[31:0];
            need <= (2'd1 + {1'b0, acc_n[32]}) - {1'b0, take};
        end else if (take) begin
            need <= need - 2'd1;
        end
    end
end

// ---------------------------------------------------------------- delay line (dl[0] = newest) + window copy
reg  [31:0] dl    [0:T-1];
reg  [31:0] s_win [0:T-1];
reg   [8:0] p_s = 9'd0;
reg  [15:0] w_s = 16'd0;
integer i;
initial for (i = 0; i < T; i = i + 1) begin dl[i] = 32'd0; s_win[i] = 32'd0; end
always @(posedge clk) begin
    if (rst_q || clr_q) begin
        for (i = 0; i < T; i = i + 1) dl[i] <= 32'd0;
    end else if (take) begin
        dl[0] <= i_d;
        for (i = 1; i < T; i = i + 1) dl[i] <= dl[i-1];
    end
    if (start) begin
        for (i = 0; i < T; i = i + 1) s_win[i] <= dl[i];
        p_s <= {1'b0, acc[31:24]};
        w_s <= acc[23:8];
    end
end

// ---------------------------------------------------------------- tap RAMs: 16 x (514 x 18), read latency 2
wire        rd_h = sd[2];                               // half 1 is addressed one clock after half 0
wire  [9:0] a_ad = tw_we_q ? {tw_addr_q[13:5], tw_addr_q[4]} : {p_s, rd_h};
wire  [9:0] b_ad = {p_s + 9'd1, rd_h};
wire [17:0] ta [0:H-1];
wire [17:0] tb [0:H-1];
genvar l;
generate for (l = 0; l < H; l = l + 1) begin : g_ram
    (* ram_style = "block" *) reg [17:0] mem [0:513];
    reg [17:0] qa = 18'd0, qb = 18'd0, da = 18'd0, db = 18'd0;
    always @(posedge clk) begin
        if (tw_we_q && tw_addr_q[3:0] == l) mem[a_ad] <= tw_data_q;
        qa <= mem[a_ad];
        da <= qa;
    end
    always @(posedge clk) begin
        qb <= mem[b_ad];
        db <= qb;
    end
    assign ta[l] = da;
    assign tb[l] = db;
end endgenerate

// ---------------------------------------------------------------- products: 16 lanes x {row p, row p+1} x {I, Q}
reg  [31:0] xm [0:H-1], hi_h [0:H-1];
always @(posedge clk) begin
    for (i = 0; i < H; i = i + 1) begin
        hi_h[i] <= s_win[i + H];
        xm[i]   <= sd[2] ? s_win[i] : hi_h[i];            // E+2: taps 0-15 of the window; E+3: taps 16-31
    end
end
reg signed [15:0] xi [0:H-1], xq [0:H-1];
reg signed [17:0] ha [0:H-1], hb [0:H-1];
(* use_dsp = "yes" *) reg signed [33:0] mAI [0:H-1], mAQ [0:H-1], mBI [0:H-1], mBQ [0:H-1];
reg signed [33:0] pAI [0:H-1], pAQ [0:H-1], pBI [0:H-1], pBQ [0:H-1];
always @(posedge clk) begin
    for (i = 0; i < H; i = i + 1) begin
        xi[i] <= xm[i][31:16]; xq[i] <= xm[i][15:0]; ha[i] <= ta[i]; hb[i] <= tb[i];        // DSP A / B registers
        mAI[i] <= xi[i] * ha[i]; mAQ[i] <= xq[i] * ha[i]; mBI[i] <= xi[i] * hb[i]; mBQ[i] <= xq[i] * hb[i];  // M
        pAI[i] <= mAI[i]; pAQ[i] <= mAQ[i]; pBI[i] <= mBI[i]; pBQ[i] <= mBQ[i];             // P registers
    end
end
// 4-level registered adder tree per sum (16 -> 8 -> 4 -> 2 -> 1); 16 products of 34 bits fit 38 bits
function signed [37:0] sx; input signed [33:0] v; sx = {{4{v[33]}}, v}; endfunction
reg signed [37:0] t1 [0:3][0:7], t2 [0:3][0:3], t3 [0:3][0:1], t4 [0:3];
integer q;
always @(posedge clk) begin
    for (i = 0; i < 8; i = i + 1) begin
        t1[0][i] <= sx(pAI[2*i]) + sx(pAI[2*i+1]);
        t1[1][i] <= sx(pAQ[2*i]) + sx(pAQ[2*i+1]);
        t1[2][i] <= sx(pBI[2*i]) + sx(pBI[2*i+1]);
        t1[3][i] <= sx(pBQ[2*i]) + sx(pBQ[2*i+1]);
    end
    for (q = 0; q < 4; q = q + 1) begin
        for (i = 0; i < 4; i = i + 1) t2[q][i] <= t1[q][2*i] + t1[q][2*i+1];
        for (i = 0; i < 2; i = i + 1) t3[q][i] <= t2[q][2*i] + t2[q][2*i+1];
        t4[q] <= t3[q][0] + t3[q][1];
    end
end
// the tree output t4 carries half 0 during the clock before edge E+10 (sd[10] high) and half 1 the clock after
localparam TH0 = 10;
reg signed [38:0] h0 [0:3], tot [0:3];
always @(posedge clk) begin
    for (q = 0; q < 4; q = q + 1) begin
        if (sd[TH0]) h0[q] <= {t4[q][37], t4[q]};
        tot[q] <= h0[q] + {t4[q][37], t4[q]};          // loads the total at edge E+11 (sd[TH0+1] high before it)
    end
end
// ---------------------------------------------------------------- interpolation, rounding, saturation
// w_s is set at E and may change at E+2: wsr[k] loaded at edge X holds w_s as it was before edge X-k+1, so the
// copy taken at edge E+12 must be wsr[11] (w_s before edge E+2)
reg [15:0] wsr [1:16];
always @(posedge clk) begin
    wsr[1] <= w_s;
    for (i = 2; i <= 16; i = i + 1) wsr[i] <= wsr[i-1];
end
reg signed [39:0] dI, dQ, dI2, dQ2;
reg signed [38:0] aI, aQ, aI2, aQ2, aI3, aQ3, aI4, aQ4;
reg        [15:0] wv, wv2;
(* use_dsp = "yes" *) reg signed [56:0] pI, pQ, pI2, pQ2;
reg signed [57:0] yI, yQ;
reg signed [15:0] oI, oQ;
reg               osat;
always @(posedge clk) begin
    dI <= tot[2] - tot[0]; dQ <= tot[3] - tot[1]; aI <= tot[0]; aQ <= tot[1]; wv <= wsr[11];    // E+12
    dI2 <= dI; dQ2 <= dQ; aI2 <= aI; aQ2 <= aQ; wv2 <= wv;                                       // E+13
    pI <= dI2 * $signed({1'b0, wv2}); pQ <= dQ2 * $signed({1'b0, wv2}); aI3 <= aI2; aQ3 <= aQ2;  // E+14
    pI2 <= pI; pQ2 <= pQ; aI4 <= aI3; aQ4 <= aQ3;                                                // E+15
    yI <= ({{3{aI4[38]}}, aI4, 16'd0}) + {pI2[56], pI2} + 58'sd2147483648;                       // E+16
    yQ <= ({{3{aQ4[38]}}, aQ4, 16'd0}) + {pQ2[56], pQ2} + 58'sd2147483648;
    oI <= sat16(yI >>> 32); oQ <= sat16(yQ >>> 32);                                             // E+17
    osat <= ovf16(yI >>> 32) | ovf16(yQ >>> 32);
end
function signed [15:0] sat16; input signed [25:0] v;
    sat16 = (v > 26'sd32767) ? 16'sd32767 : (v < -26'sd32768) ? -16'sd32768 : v[15:0];
endfunction
function ovf16; input signed [25:0] v; ovf16 = (v > 26'sd32767) | (v < -26'sd32768); endfunction

// ---------------------------------------------------------------- output FIFO (32 deep, LUT RAM)
reg  [31:0] fmem [0:31];
reg   [5:0] fwp = 6'd0, frp = 6'd0;
always @(posedge clk) begin
    if (rst_q || clr_q) begin
        fwp <= 6'd0; frp <= 6'd0;
    end else begin
        if (sd[LAT]) begin fmem[fwp[4:0]] <= {oI, oQ}; fwp <= fwp + 6'd1; end
        if (fifo_rd) frp <= frp + 6'd1;
    end
    if (rst_q) sat <= 1'b0;
    else if (sd[LAT] && osat && !clr_q) sat <= 1'b1;
end
assign m_valid = (fwp != frp);
assign m_data  = fmem[frp[4:0]];

endmodule
