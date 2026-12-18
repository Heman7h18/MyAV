`timescale 1ns / 1ps
// v6_resampler.v -- v6 block 5: the x r rate converter in front of each lane's sync gate (DESIGN.md).
//
// y[m] = sat16( floor( (A * 2^16 + (B - A) * w + 2^37) / 2^38 ) ), I and Q separately, where
//   A = sum_j H[p][j] x[k_m - j], B = sum_j H[p+1][j] x[k_m - j]   (j = 0..31, x[k < 0] = 0 after clear)
//   p = acc[31:24], w = acc[23:8], acc = 32-bit phase fraction; after output m: {c, acc} = acc + step, k += 1 + c
//   H = 257 rows x 32 taps, signed 25 bit, unit 2^-22, written through tw_* by the host.
// Bit-exact model: model/resamp_model.py resample(). Power-up (bitstream INIT): identity taps (H[p][16] = 1.0), and
// step 0 after rst, so a never-loaded lane passes its input through (16-sample delay) instead of going silent.
// rst does NOT restore the taps: after a load they stay until rewritten.
//
// Schedule (edge E = the clock an output starts; sd[n] is high during the clock before edge E+n):
//   E     : s_win <= window (dl), p_s / w_s <= acc fields; acc += step; need = inputs still required (1 or 2)
//   E+1   : tap RAMs sample address {p_s, half 0} (port A row p, port B row p+1)
//   E+2   : ... {p_s, half 1}; xm <= window taps 0-15, hi_h <= window taps 16-31 (s_win may change at E+2)
//   E+3   : DSP input registers <= xm + taps half 0;  xm <= hi_h
//   E+4   : DSP input registers <= xm + taps half 1;  E+4/5: products;  E+5/6: P registers
//   E+6..E+9 / E+7..E+10: adder tree (4 levels);  E+10: half-0 sum kept;  E+11: total;  E+12: D = B - A;
//   E+13: multiplier inputs;  E+14 / E+15: D * w;  E+16: A * 2^16 + D * w + 2^37;  E+17: >> 38, saturate;
//   E+18: FIFO write (LAT)
// Every stage register loads on every clock; sd[] says which clock carries which half of which output, so two
// outputs started 2 clocks apart never share a register value. A start needs: need == 0 (window complete),
// no start on the previous clock (the multipliers do two halves), credit < 32 (started-but-unread outputs, so the
// 32-deep output FIFO can never overflow: nothing is ever dropped; the input stalls instead).
// Taps: lane l (0..15) owns taps l and l+16 of every row: RAM l, address row * 2 + half, 514 x 25 = one RAMB36
// (TDP: port A row p, port B row p+1). Host writes go through port A and are ACCEPTED ONLY while "loadable": on the
// clock a rst / clear acts and from then until the first input sample is taken (no tap read can be in flight then),
// and only for rows 0..256. Any other write is ignored and sets the sticky tw_err. tw_cnt / tw_sum count / checksum
// the writes accepted since the last clear (a write on the clear's own clock counts in the new load):
// tw_sum = rotl1(tw_sum) + ({tw_addr, 18'd0} ^ sign_extend32(tw_data)) -- order dependent.
// Host obligation (block 6 / 7 / 11): no sample may reach the resampler between the clear and the end of the load
// (load before the radio start; the lane holds the resampler input until "taps loaded"); read tw_cnt / tw_sum /
// tw_err after every load and before any further clear (the RAM cannot be read back; a rejected write leaves mixed
// taps that survive clear and rst). step is sampled on the clock the clear acts (one clock after the pulse): write
// step before the clear.
// Ports: rst, clear and the tap port are registered once (they act one clock later); the input passes a 4-deep FIFO;
// s_ready and m_data are flip-flops, m_valid = two flip-flops through one LUT (ov & ~rc) (OOC with every port timed:
// as gates on the FIFO pointers they had only +0.016 ns at the 2.333 ns port budget). Clear, exactly: a sample
// taken on or before the clock where clear is high belongs to the OLD stream and is dropped; the first sample taken
// after it is x[0] of the new stream. Output words are not offered while the clear acts (m_valid low for that clock);
// words taken on or before the clear's edge are old-stream words.
module v6_resampler (
    input             clk,
    input             rst,          // synchronous, active high (acts 1 clock later): all state; taps are NOT reset
    input             clear,        // 1-clock pulse (arm), acts 1 clock later: delay line, phase, pipeline, both
                                    // FIFOs, sat / sat_cnt / tw_err / tw_cnt / tw_sum; step latched
    input      [31:0] step,         // round(2^32 (1/r - 1)); r in (1/2, 1] works, the plan uses (2/3, 1]
    input             tw_we,        // tap write (accepted only while loadable, see above)
    input      [13:0] tw_addr,      // row * 32 + tap, row 0..256, tap 0..31
    input      [24:0] tw_data,      // signed, unit 2^-22
    input             s_valid,
    input      [31:0] s_data,       // I [31:16], Q [15:0]
    output            s_ready,
    output            m_valid,
    output     [31:0] m_data,       // I [31:16], Q [15:0]
    input             m_ready,
    output reg        sat = 1'b0,        // sticky since the last clear: an output was saturated
    output reg [15:0] sat_cnt = 16'd0,   // saturated outputs since the last clear (stops at 65535)
    output reg        tw_err = 1'b0,     // sticky since the last clear: a tap write arrived while not loadable
    output reg [13:0] tw_cnt = 14'd0,    // tap writes accepted since the last clear
    output reg [31:0] tw_sum = 32'd0     // checksum of the tap writes accepted since the last clear
);

localparam T = 32, H = 16;
localparam LAT = 18;                // start edge -> FIFO write edge (sd index), checked by the bit-exact gate

// ---------------------------------------------------------------- registered control inputs
// rc = (rst | (clear & ~rst)) of the clock before = rst | clear one clock late, as its own register (same value on every
// clock; it clears the 1,024-bit delay line, so synthesis may replicate it (build 20261114: rc was a LUT2 with fanout
// 1,234 and the start of 1,643 failing endpoints per lane). Same for the tap-write registers (16 RAMs).
reg         rst_q = 1'b1;
(* max_fanout = 64 *)  reg         rc_q = 1'b1;
(* max_fanout = 64 *)  reg         tw_we_q = 1'b0;
(* max_fanout = 64 *)  reg  [13:0] tw_addr_q = 14'd0;
(* max_fanout = 64 *)  reg  [24:0] tw_data_q = 25'd0;
always @(posedge clk) begin
    rst_q <= rst; rc_q <= rst | clear;
    tw_we_q <= tw_we & ~rst; tw_addr_q <= tw_addr; tw_data_q <= tw_data;
end
wire        rc = rc_q;

// ---------------------------------------------------------------- input FIFO (4 deep): s_ready is a flip-flop
reg  [31:0] imem [0:3];
reg   [2:0] iwp = 3'd0, irp = 3'd0;
reg         s_ready_r = 1'b0;
assign      s_ready = s_ready_r;
wire        s_take = s_valid & s_ready;
wire        i_v = (iwp != irp);
wire [31:0] i_d = imem[irp[1:0]];

// ---------------------------------------------------------------- control
reg  [31:0] step_l = 32'd0, acc = 32'd0;
reg   [1:0] need = 2'd1;
reg   [6:0] credit = 7'd0;          // outputs started and not yet taken downstream (0..32): FIFO + output register
reg  [LAT:1] sd = {LAT{1'b0}};
reg         loadable = 1'b1;        // tap writes allowed: from rst / clear until the first input sample is taken
wire        fifo_rd;
wire [32:0] acc_n = {1'b0, acc} + {1'b0, step_l};
// start loads the 1,024-bit window copy, take shifts the 1,024-bit delay line: synthesis replicates their drivers
(* max_fanout = 64 *) wire start = ~rc & (need == 2'd0) & ~sd[1] & (credit < 7'd32);
(* max_fanout = 64 *) wire take  = i_v & ~rc & ((need != 2'd0) | start);   // one sample from the input FIFO into the delay line

// count after this edge: s_ready for the next clock = room for one more (rst input: not ready from the next clock on)
wire  [2:0] icnt_n = rc ? {2'd0, s_take} : (iwp - irp) + {2'd0, s_take} - {2'd0, take};
always @(posedge clk) begin
    s_ready_r <= ~rst & (icnt_n != 3'd4);
    if (rc) begin
        // the sample handed over on this edge (if any) is the first of the new stream
        iwp <= {2'd0, s_take}; irp <= 3'd0;
        if (s_take) imem[0] <= s_data;
    end else begin
        if (s_take) begin imem[iwp[1:0]] <= s_data; iwp <= iwp + 3'd1; end
        if (take) irp <= irp + 3'd1;
    end
end

always @(posedge clk) begin
    if (rc) begin
        acc <= 32'd0; need <= 2'd1; sd <= {LAT{1'b0}}; credit <= 7'd0; loadable <= 1'b1;
        if (rst_q) step_l <= 32'd0; else step_l <= step;
    end else begin
        sd <= {sd[LAT-1:1], start};
        credit <= credit + {6'd0, start} - {6'd0, fifo_rd};
        if (take) loadable <= 1'b0;
        if (start) begin
            acc  <= acc_n[31:0];
            need <= (2'd1 + {1'b0, acc_n[32]}) - {1'b0, take};
        end else if (take) begin
            need <= need - 2'd1;
        end
    end
end

// ---------------------------------------------------------------- tap writes: accepted only while loadable
wire        tw_row_ok = (tw_addr_q[13:5] <= 9'd256);
wire        tw_ok  = tw_we_q & (loadable | rc) & tw_row_ok;
wire [31:0] tw_trm = {tw_addr_q, 18'd0} ^ {{7{tw_data_q[24]}}, tw_data_q};
always @(posedge clk) begin
    if (rc) begin
        tw_err <= tw_we_q & ~tw_row_ok;
        tw_cnt <= {13'd0, tw_ok};
        tw_sum <= tw_ok ? tw_trm : 32'd0;
    end else if (tw_we_q) begin
        if (tw_ok) begin
            tw_cnt <= tw_cnt + 14'd1;
            tw_sum <= {tw_sum[30:0], tw_sum[31]} + tw_trm;
        end else tw_err <= 1'b1;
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
    if (rc) begin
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

// ---------------------------------------------------------------- tap RAMs: 16 x (514 x 25), read latency 2
wire        rd_h = sd[2];                               // half 1 is addressed one clock after half 0
wire  [9:0] a_ad = tw_ok ? {tw_addr_q[13:5], tw_addr_q[4]} : {p_s, rd_h};
wire  [9:0] b_ad = {p_s + 9'd1, rd_h};
wire [24:0] ta [0:H-1];
wire [24:0] tb [0:H-1];
genvar l;
generate for (l = 0; l < H; l = l + 1) begin : g_ram
    (* ram_style = "block" *) reg [24:0] mem [0:513];
    reg [24:0] qa = 25'd0, qb = 25'd0, da = 25'd0, db = 25'd0;
    integer r;
    // identity at power-up: H[p][16] = 1.0 (tap 16 = lane 0, half 1 -> address p * 2 + 1)
    initial for (r = 0; r < 514; r = r + 1) mem[r] = (l == 0 && (r % 2) == 1) ? 25'h0400000 : 25'd0;
    always @(posedge clk) begin
        if (tw_ok && tw_addr_q[3:0] == l) mem[a_ad] <= tw_data_q;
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
reg signed [24:0] ha [0:H-1], hb [0:H-1];
(* use_dsp = "yes" *) reg signed [40:0] mAI [0:H-1], mAQ [0:H-1], mBI [0:H-1], mBQ [0:H-1];
reg signed [40:0] pAI [0:H-1], pAQ [0:H-1], pBI [0:H-1], pBQ [0:H-1];
always @(posedge clk) begin
    for (i = 0; i < H; i = i + 1) begin
        xi[i] <= xm[i][31:16]; xq[i] <= xm[i][15:0]; ha[i] <= ta[i]; hb[i] <= tb[i];        // DSP A / B registers
        mAI[i] <= xi[i] * ha[i]; mAQ[i] <= xq[i] * ha[i]; mBI[i] <= xi[i] * hb[i]; mBQ[i] <= xq[i] * hb[i];  // M
        pAI[i] <= mAI[i]; pAQ[i] <= mAQ[i]; pBI[i] <= mBI[i]; pBQ[i] <= mBQ[i];             // P registers
    end
end
// 4-level registered adder tree per sum (16 -> 8 -> 4 -> 2 -> 1); 16 products of 41 bits fit 45 bits
function signed [44:0] sx; input signed [40:0] v; sx = {{4{v[40]}}, v}; endfunction
reg signed [44:0] t1 [0:3][0:7], t2 [0:3][0:3], t3 [0:3][0:1], t4 [0:3];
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
reg signed [45:0] h0 [0:3], tot [0:3];
always @(posedge clk) begin
    for (q = 0; q < 4; q = q + 1) begin
        if (sd[TH0]) h0[q] <= {t4[q][44], t4[q]};
        tot[q] <= h0[q] + {t4[q][44], t4[q]};          // loads the total at edge E+11 (sd[TH0+1] high before it)
    end
end
// ---------------------------------------------------------------- interpolation, rounding, saturation
// w_s is set at E and may change at E+2: wsr[k] loaded at edge X holds w_s as it was before edge X-k+1; the copy taken
// at edge E+12 reads wsr[11] as loaded at E+11, i.e. w_s before edge E+1 (wsr[10] would be equally correct)
reg [15:0] wsr [1:16];
always @(posedge clk) begin
    wsr[1] <= w_s;
    for (i = 2; i <= 16; i = i + 1) wsr[i] <= wsr[i-1];
end
reg signed [46:0] dI, dQ, dI2, dQ2;
reg signed [45:0] aI, aQ, aI2, aQ2, aI3, aQ3, aI4, aQ4;
reg        [15:0] wv, wv2;
(* use_dsp = "yes" *) reg signed [63:0] pI, pQ, pI2, pQ2;
reg signed [65:0] yI, yQ;
reg signed [15:0] oI, oQ;
reg               osat;
always @(posedge clk) begin
    dI <= tot[2] - tot[0]; dQ <= tot[3] - tot[1]; aI <= tot[0]; aQ <= tot[1]; wv <= wsr[11];    // E+12
    dI2 <= dI; dQ2 <= dQ; aI2 <= aI; aQ2 <= aQ; wv2 <= wv;                                       // E+13
    pI <= (dI2 * $signed({1'b0, wv2})) <<< 3 >>> 3; pQ <= (dQ2 * $signed({1'b0, wv2})) <<< 3 >>> 3; aI3 <= aI2; aQ3 <= aQ2;  // E+14
    pI2 <= pI; pQ2 <= pQ; aI4 <= aI3; aQ4 <= aQ3;                                                // E+15
    yI <= {{4{aI4[45]}}, aI4, 16'd0} + {{2{pI2[63]}}, pI2} + 66'sd137438953472;                // E+16 (+ 2^37)
    yQ <= {{4{aQ4[45]}}, aQ4, 16'd0} + {{2{pQ2[63]}}, pQ2} + 66'sd137438953472;
    oI <= sat16(yI >>> 38); oQ <= sat16(yQ >>> 38);                                             // E+17
    osat <= ovf16(yI >>> 38) | ovf16(yQ >>> 38);
end
function signed [15:0] sat16; input signed [27:0] v;
    sat16 = (v > 28'sd32767) ? 16'sd32767 : (v < -28'sd32768) ? -16'sd32768 : v[15:0];
endfunction
function ovf16; input signed [27:0] v; ovf16 = (v > 28'sd32767) | (v < -28'sd32768); endfunction

// ---------------------------------------------------------------- output FIFO (32 deep, LUT RAM) + output register
// m_valid / m_data are flip-flops (ov / od); the FIFO feeds the register whenever it is empty or being taken.
// credit counts started-but-not-taken outputs (FIFO + register) <= 32, so the FIFO never holds more than 32.
(* ram_style = "distributed" *) reg [31:0] fmem [0:31];   // LUT RAM: od must be a fabric flop (a BRAM here put its 1.8 ns clock-to-out on m_data)
reg   [5:0] fwp = 6'd0, frp = 6'd0;
reg         ov = 1'b0;
reg  [31:0] od = 32'd0;
assign m_valid = ov & ~rc;                      // a clear withdraws the offered word (the stream is reset)
assign m_data  = od;
assign fifo_rd = m_valid & m_ready;             // a word taken downstream (frees one credit)
wire   f_ne    = (fwp != frp);
wire   f_pop   = f_ne & (~ov | m_ready) & ~rc;
always @(posedge clk) begin
    if (rc) begin
        fwp <= 6'd0; frp <= 6'd0; ov <= 1'b0; sat <= 1'b0; sat_cnt <= 16'd0;
    end else begin
        if (sd[LAT]) begin
            fmem[fwp[4:0]] <= {oI, oQ}; fwp <= fwp + 6'd1;
            if (osat) begin sat <= 1'b1; if (sat_cnt != 16'hFFFF) sat_cnt <= sat_cnt + 16'd1; end
        end
        if (f_pop) begin od <= fmem[frp[4:0]]; ov <= 1'b1; frp <= frp + 6'd1; end
        else if (m_ready) ov <= 1'b0;
    end
end

endmodule
