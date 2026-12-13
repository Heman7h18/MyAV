`timescale 1ns / 1ps
// v6_raw_pkt.v -- v6.1 (2026-12-12): raw packer of one lane (v6/rtl/v61/DESIGN.md sections 1, 3, 4).
// Input = the lane's core feed after the 128 flush zeros (the samples the channelizer gets, x[0] = the first sample
// of the first packet with time >= T). Every packet holds exactly LEN = 347 samples:
//   W0 {A7, ant, 16'd0}  W1 LO / 2  W2 {FE, FF, FF, FF} (slot 0 = the whole band)  W3 sample index of the first
//   sample  W4 {dBFS code of the packet, FF, FF, FF}  then 347 samples, tlast on the last.
// Kept from the v6 gate (v6_chan_pkt_gate.v): zero-stall input (s_ready is not even a port), the 1024 x 33 RAMB36
// payload buffer with write and read in one always block, commit = the whole packet or nothing, discard-whole when the
// buffer is full (sticky flag + counter), backlog_hold on committed occupancy only, a soft reset (rst = the arm's core
// reset) drops only the uncommitted packet and restarts the sample index, hard_rst clears everything.
// Commit timing: a packet is committed DCODE = 10 clocks after its last sample (3 clocks of squares + 6 of the dBFS
// pipeline + 1), so its code is in its header-queue entry. Packets are >= 347 clocks apart (input <= 1 sample per
// clock), so at most one commit is ever pending; a discard while one is pending rewinds to its end point (cpe).
module v6_raw_pkt #(
    parameter LEN = 347
)(
    input             clk,
    input             rst,              // core reset of the arm (or the wrapper soft reset): uncommitted packet + index
    input             hard_rst,         // ce_rst
    input             s_valid,          // one real sample accepted by the core (flush zeros excluded)
    input      [31:0] s_data,
    input             sync_release,     // latch lo_in / ant_in (as the gate)
    input      [31:0] lo_in,
    input       [7:0] ant_in,
    output            m_valid,
    output     [31:0] m_data,
    output            m_last,
    input             m_ready,
    output reg        backlog_hold = 1'b0,
    output reg        discard_seen = 1'b0,   // sticky: a raw packet was discarded (buffer full); ce_rst clears
    output reg [15:0] discards = 16'd0,      // raw packets discarded (wraps); ce_rst clears
    output            busy                   // committed data or a packet in the reader (arm quiet check)
);

// ---------------------------------------------------------------- release latch
reg [31:0] lo_l = 32'd0; reg [7:0] ant_l = 8'd0;
always @(posedge clk) begin
    if (hard_rst) begin lo_l <= 32'd0; ant_l <= 8'd0; end
    else if (sync_release) begin lo_l <= lo_in; ant_l <= ant_in; end
end

// ---------------------------------------------------------------- payload buffer + assembly
(* ram_style = "block" *) reg [32:0] mem [0:1023];
reg [10:0] wp = 11'd0, cp = 11'd0, rp = 11'd0;
reg        we = 1'b0; reg [9:0] wa; reg [32:0] wd;
reg  [8:0] pcnt = 9'd0;                  // samples of the open packet
reg        pbad = 1'b0;                  // a sample of the open packet found no room
reg [31:0] sidx = 32'd0, pidx = 32'd0;   // next sample index / first index of the open packet
reg [31:0] plo; reg [7:0] pant;
reg        fits_r = 1'b1;
reg        pend = 1'b0; reg [10:0] pend_p; // the one commit in flight and its end point
wire [10:0] cpe = pend ? pend_p : cp;
reg  [3:0] hq_wp = 4'd0, hq_rp = 4'd0;
wire [3:0] hq_cnt = hq_wp - hq_rp;
(* ram_style = "distributed" *) reg [79:0] hq [0:7];   // {lo 32, ant 8, idx 32, code 8}
wire       lastw = (pcnt == LEN - 1);
reg        iss = 1'b0;                   // commit issued this clock (pulse) -> token pipeline
reg [10:0] iss_p; reg [31:0] iss_idx, iss_lo; reg [7:0] iss_ant;
always @(posedge clk) begin
    we <= 1'b0; iss <= 1'b0;
    fits_r <= ((wp - rp) < 11'd1019);
    if (rst || hard_rst) begin
        pcnt <= 9'd0; pbad <= 1'b0; sidx <= 32'd0;
        wp <= hard_rst ? 11'd0 : cpe;
        if (hard_rst) begin discard_seen <= 1'b0; discards <= 16'd0; end
    end else if (s_valid) begin
        sidx <= sidx + 32'd1;
        if (pcnt == 9'd0) begin pidx <= sidx; plo <= lo_l; pant <= ant_l; end
        if (fits_r) begin we <= 1'b1; wa <= wp[9:0]; wd <= {lastw, s_data}; wp <= wp + 11'd1; end
        if (lastw) begin
            pcnt <= 9'd0; pbad <= 1'b0;
            if (!pbad && fits_r && hq_cnt < 4'd7) begin
                iss <= 1'b1; iss_p <= wp + 11'd1;
                iss_idx <= (pcnt == 9'd0) ? sidx : pidx; iss_lo <= (pcnt == 9'd0) ? lo_l : plo; iss_ant <= (pcnt == 9'd0) ? ant_l : pant;
            end else begin
                wp <= cpe; discard_seen <= 1'b1; discards <= discards + 16'd1;
            end
        end else begin
            pcnt <= pcnt + 9'd1;
            if (!fits_r) pbad <= 1'b1;
        end
    end
end

// ---------------------------------------------------------------- dBFS: squares, sum, code; then the commit
reg  signed [15:0] d1_i, d1_q; reg d1_v = 1'b0, d1_o = 1'b0, d2_v = 1'b0, d2_o = 1'b0, d3_v = 1'b0, d3_o = 1'b0;
reg  [31:0] d2_ii, d2_qq; reg [32:0] d3_p; reg [39:0] sum = 40'd0;
reg  [3:0] tk = 4'd0;                    // issue pulse delayed 1..4: tk[3] = sum final (last sample applied)
always @(posedge clk) begin
    d1_i <= s_data[31:16]; d1_q <= s_data[15:0];
    d1_v <= s_valid & ~rst & ~hard_rst; d1_o <= s_valid & ~rst & ~hard_rst & (pcnt == 9'd0);
    d2_ii <= d1_i * d1_i; d2_qq <= d1_q * d1_q; d2_v <= d1_v; d2_o <= d1_o;
    d3_p <= {1'b0, d2_ii} + {1'b0, d2_qq}; d3_v <= d2_v; d3_o <= d2_o;
    if (hard_rst) sum <= 40'd0;
    else if (d3_v) sum <= (d3_o ? 40'd0 : sum) + {7'd0, d3_p};
    tk <= hard_rst ? 4'd0 : {tk[2:0], iss};
end
// iss at edge n+1 (last sample accepted at edge n), its square applied to sum at edge n+3; tk[2] = edge n+4 view
wire       c_v; wire [7:0] c_code;
localparam [39:0] LENF = LEN;
v6_dbfs_code u_code (.clk(clk), .rst(hard_rst), .in_v(tk[2]), .s(sum), .f(LENF), .out_v(c_v), .code(c_code));
always @(posedge clk) begin
    if (hard_rst) begin
        pend <= 1'b0; cp <= 11'd0; hq_wp <= 4'd0;
    end else begin
        if (iss) begin pend <= 1'b1; pend_p <= iss_p; end
        if (c_v) begin
            cp <= pend_p; pend <= 1'b0;
            hq[hq_wp[2:0]] <= {iss_lo, iss_ant, iss_idx, c_code};
            hq_wp <= hq_wp + 4'd1;
        end
    end
end

// ---------------------------------------------------------------- backlog hold (committed occupancy, as the gate)
wire [10:0] cocc = cp - rp;
always @(posedge clk) begin
    if (hard_rst) backlog_hold <= 1'b0;
    else if (cocc >= 11'd448 || hq_cnt >= 4'd4) backlog_hold <= 1'b1;
    else if (cocc <= 11'd256 && hq_cnt <= 4'd1) backlog_hold <= 1'b0;
end

// ---------------------------------------------------------------- read out: W0..W4, then 347 samples
reg        ra_v = 1'b0; reg [32:0] ra_d; wire a_take;
wire       rd_en = (rp != cp) & (~ra_v | a_take);
always @(posedge clk) begin
    if (we) mem[wa] <= wd;
    if (hard_rst) begin rp <= 11'd0; ra_v <= 1'b0; end
    else if (rd_en) begin ra_d <= mem[rp[9:0]]; rp <= rp + 11'd1; ra_v <= 1'b1; end
    else if (a_take) ra_v <= 1'b0;
end
reg        ob_v = 1'b0; reg [31:0] ob_d; reg ob_l = 1'b0;
reg  [2:0] hs = 3'd0; reg [79:0] hcur;
wire       ob_free = ~ob_v | m_ready;
wire [79:0] hq_top = hq[hq_rp[2:0]];
assign a_take  = ob_free & (hs == 3'd5) & ra_v;
assign m_valid = ob_v; assign m_data = ob_d; assign m_last = ob_l;
assign busy    = ob_v | (hq_wp != hq_rp) | (hs != 3'd0) | pend;
always @(posedge clk) begin
    if (hard_rst) begin ob_v <= 1'b0; hs <= 3'd0; hq_rp <= 4'd0; end
    else if (ob_free) begin
        case (hs)
        3'd0: if (hq_wp != hq_rp) begin
                  ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= {8'hA7, hq_top[47:40], 16'd0};   // W0
                  hcur <= hq_top; hq_rp <= hq_rp + 4'd1; hs <= 3'd1;
              end else ob_v <= 1'b0;
        3'd1: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[79:48];              hs <= 3'd2; end   // W1 LO / 2
        3'd2: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= 32'hFEFFFFFF;             hs <= 3'd3; end   // W2
        3'd3: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= hcur[39:8];               hs <= 3'd4; end   // W3 index
        3'd4: begin ob_v <= 1'b1; ob_l <= 1'b0; ob_d <= {hcur[7:0], 24'hFFFFFF};  hs <= 3'd5; end   // W4 dBFS
        default: if (ra_v) begin
                  ob_v <= 1'b1; {ob_l, ob_d} <= ra_d;
                  if (ra_d[32]) hs <= 3'd0;
              end else ob_v <= 1'b0;
        endcase
    end
end
endmodule
