// v7_pfb_2x.v -- v7: v6_pfb_2x.v (incl. its phase-tag fix = no C20 / C21), module renamed, tap controller v7_mem_ctrl_pfb
// (M = 16 taps). Logic unchanged; num_phases = 16 comes from v7_chan_top.
// v6_pfb_2x.v -- v6 block 2: copy of theseus pfb_2x_2048Mmax_16iw_16ow_32tps.v with TWO changes (the second is a name).
//
// Defect (C20/C21 at the PFB, found 2026-11-10 with v6/rtl/pfb/diag): the phase tag that leaves with
// every output word (phase_out = phase_d[38]) was shifted on tvalid_d[5] (line 287 of the original file,
// 307 here) while the MAC data advances on tvalid_d[6] (ce of every dsp48) and the output FIFO takes both on
// tvalid_d[7] (fifo_tvalid, original line 104, 124 here) from the values held one clock earlier.
// For a sample taken at edge T:
//   tag  shifts at edge T+6, data at edge T+7, FIFO writes at edge T+8 the values held after edge T+7.
// If the NEXT sample was taken at T+1 (back-to-back input) its tag shift lands at T+7, inside that window,
// so the tag already holds one shift more than the data; after a gap that extra shift does not come and
// the tag is one sample behind. Every last word before an input gap therefore left with the previous
// word's phase, and circ_buffer, which files words by that tag, corrupted frames (S2: M=4 3,990 of
// 15,965 tags wrong at 3 clk/sample; M=16 997 of 15,965).
// Fix: shift phase_d[3..38] on tvalid_d[6], the edge the data uses. phase_d[3] then loads phase_d[2]
// = (rd_addr[3:0] & phase_max_slice) held during T+3, i.e. this sample's own phase whatever the cadence,
// which is exactly the value the back-to-back pipeline produced. Nothing else is changed. Evidence:
// v6/rtl/pfb/README.md. Not covered by this fix (by design, unchanged from the original): the sample RAMs,
// sample_delay and the DSP registers are not cleared by sync_reset, and ~35 samples stay inside the
// pipeline when input stops -- v6 restarts flush them (block 6).
// Second change (names only, 2026-11-10, CONSTRAINTS v6 floor rule): the tap memory controller instance uses
// v6_mem_ctrl_pfb (renamed copy, reads the M=4 ROM v6_tap_rom_m4) instead of mem_ctrl_pfb_2x_2048Mmax_16iw_16ow_32tps.
//

//     Licensed to the Apache Software Foundation (ASF) under one
// or more contributor license agreements.  See the NOTICE file
// distributed with this work for additional information
// regarding copyright ownership.  The ASF licenses this file
// to you under the Apache License, Version 2.0 (the
// "License"); you may not use this file except in compliance
// with the License.  You may obtain a copy of the License at
// 
//   http://www.apache.org/licenses/LICENSE-2.0
// 
// Unless required by applicable law or agreed to in writing,
// software distributed under the License is distributed on an
// "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
// KIND, either express or implied.  See the License for the
// specific language governing permissions and limitations
// under the License.  

/*****************************************************************************/
// Implements the M/2 PFB architecture referenced in the
// "A Versatile Multichannel Filter Bank with Multiple Channel Bandwidths" paper.
// This architecture has been mapped to the Xilinx architecture.
// This represents a fully pipelined design that maximizes the FMax potential of the design.
// It is important to understand that filter arms are loaded sequentially. This is referenced in
// the diagram by the incremental changes in the phase subscript through each subsequent delay
// register. The nth index is only updated once per revolution of the filter bank.
//
// It is best to refer to the attached document to understand the layout of the logic. This module
// currently implements 32 taps per phase.
/*****************************************************************************/

module v7_pfb_2x
(
    input clk,
    input sync_reset,

    input [4:0] num_phases,
    input [3:0] phase,

    input s_axis_tvalid,
    input [31:0] s_axis_tdata,
    input s_axis_tlast,
    output s_axis_tready,

    input s_axis_reload_tvalid,
    input [31:0] s_axis_reload_tdata,
    input s_axis_reload_tlast,
    output s_axis_reload_tready,

    output [3:0] phase_out,
    output m_axis_tvalid,
    output [31:0] m_axis_tdata,
    output m_axis_tlast,
    input m_axis_tready
);

wire [24:0] taps[0:31];
wire [47:0] pcouti[0:31];
wire [47:0] pcoutq[0:31];
wire [15:0] pouti, poutq;

wire [31:0] delay[0:31];

wire [31:0] delay_sig;
reg [3:0] phase_mux_d[0:2];
reg [31:0] input_sig_d0, input_sig_d1, input_sig_d2;
wire bot_half;

reg [3:0] phase_d[0:38];
reg [7:0] tvalid_d;
reg [42:0] tvalid_pipe, next_tvalid_pipe;
reg [42:0] tlast_d, next_tlast_d;

reg [5:0] wr_addr_d[0:95];

reg [31:0] sig, next_sig;
reg [31:0] sig_d0;
reg [31:0] sig_d1;
reg [31:0] sig_d2;
reg [5:0] rd_addr, next_rd_addr;
reg [5:0] wr_addr, next_wr_addr;
reg [5:0] rd_addr_d[0:30];

reg [5:0] next_rd_addr_d[0:30];

reg [1:0] offset_cnt, next_offset_cnt;
reg [1:0] offset_cnt_prev, next_offset_cnt_prev;

wire [3:0] rom_addr;
wire [24:0] rom_data;
wire [31:0] rom_we;

reg [4:0] phase_max;
reg [3:0] phase_max_slice;
reg [3:0] phase_half;
wire [35:0] fifo_tdata, m_axis_tdata_s;
wire fifo_tvalid;
wire almost_full;
wire take_data;

assign take_data = (s_axis_tvalid & ~almost_full);
assign m_axis_tdata = m_axis_tdata_s[35:4];
assign s_axis_tready = ~almost_full;
assign fifo_tvalid = tvalid_d[7] & tvalid_pipe[42];
assign phase_out = m_axis_tdata_s[3:0];
assign fifo_tdata = {pouti, poutq, phase_d[38]};
assign bot_half = ((phase_mux_d[2] & phase_half[3:0]) != 0) ? 1'b1 : 1'b0;


// logic implements the sample write address pipelining.
always @(posedge clk)
begin

    phase_max <= num_phases - 1;
    phase_max_slice <= phase_max[3:0];
    phase_half <= num_phases >> 1;

    phase_mux_d[0] <= phase;
    phase_mux_d[1] <= phase_mux_d[0];
    phase_mux_d[2] <= phase_mux_d[1] & phase_max_slice;

    input_sig_d0 <= s_axis_tdata;
    input_sig_d1 <= input_sig_d0;
    input_sig_d2 <= input_sig_d1;
    phase_d[0] <= rd_addr[3:0];
    phase_d[1] <= phase_d[0] & phase_max_slice;
    phase_d[2] <= phase_d[1];
    sig_d0 <= sig;
    sig_d1 <= sig_d0;
    sig_d2 <= sig_d1;

    wr_addr_d[0] <= wr_addr;
    wr_addr_d[3] <= {~rd_addr[5], rd_addr[4], rd_addr[3:0]};
    wr_addr_d[6] <= {~rd_addr_d[0][5], rd_addr_d[0][4], rd_addr_d[0][3:0]};
    wr_addr_d[9] <= {~rd_addr_d[1][5], rd_addr_d[1][4], rd_addr_d[1][3:0]};
    wr_addr_d[12] <= {~rd_addr_d[2][5], rd_addr_d[2][4], rd_addr_d[2][3:0]};
    wr_addr_d[15] <= {~rd_addr_d[3][5], rd_addr_d[3][4], rd_addr_d[3][3:0]};
    wr_addr_d[18] <= {~rd_addr_d[4][5], rd_addr_d[4][4], rd_addr_d[4][3:0]};
    wr_addr_d[21] <= {~rd_addr_d[5][5], rd_addr_d[5][4], rd_addr_d[5][3:0]};
    wr_addr_d[24] <= {~rd_addr_d[6][5], rd_addr_d[6][4], rd_addr_d[6][3:0]};
    wr_addr_d[27] <= {~rd_addr_d[7][5], rd_addr_d[7][4], rd_addr_d[7][3:0]};
    wr_addr_d[30] <= {~rd_addr_d[8][5], rd_addr_d[8][4], rd_addr_d[8][3:0]};
    wr_addr_d[33] <= {~rd_addr_d[9][5], rd_addr_d[9][4], rd_addr_d[9][3:0]};
    wr_addr_d[36] <= {~rd_addr_d[10][5], rd_addr_d[10][4], rd_addr_d[10][3:0]};
    wr_addr_d[39] <= {~rd_addr_d[11][5], rd_addr_d[11][4], rd_addr_d[11][3:0]};
    wr_addr_d[42] <= {~rd_addr_d[12][5], rd_addr_d[12][4], rd_addr_d[12][3:0]};
    wr_addr_d[45] <= {~rd_addr_d[13][5], rd_addr_d[13][4], rd_addr_d[13][3:0]};
    wr_addr_d[48] <= {~rd_addr_d[14][5], rd_addr_d[14][4], rd_addr_d[14][3:0]};
    wr_addr_d[51] <= {~rd_addr_d[15][5], rd_addr_d[15][4], rd_addr_d[15][3:0]};
    wr_addr_d[54] <= {~rd_addr_d[16][5], rd_addr_d[16][4], rd_addr_d[16][3:0]};
    wr_addr_d[57] <= {~rd_addr_d[17][5], rd_addr_d[17][4], rd_addr_d[17][3:0]};
    wr_addr_d[60] <= {~rd_addr_d[18][5], rd_addr_d[18][4], rd_addr_d[18][3:0]};
    wr_addr_d[63] <= {~rd_addr_d[19][5], rd_addr_d[19][4], rd_addr_d[19][3:0]};
    wr_addr_d[66] <= {~rd_addr_d[20][5], rd_addr_d[20][4], rd_addr_d[20][3:0]};
    wr_addr_d[69] <= {~rd_addr_d[21][5], rd_addr_d[21][4], rd_addr_d[21][3:0]};
    wr_addr_d[72] <= {~rd_addr_d[22][5], rd_addr_d[22][4], rd_addr_d[22][3:0]};
    wr_addr_d[75] <= {~rd_addr_d[23][5], rd_addr_d[23][4], rd_addr_d[23][3:0]};
    wr_addr_d[78] <= {~rd_addr_d[24][5], rd_addr_d[24][4], rd_addr_d[24][3:0]};
    wr_addr_d[81] <= {~rd_addr_d[25][5], rd_addr_d[25][4], rd_addr_d[25][3:0]};
    wr_addr_d[84] <= {~rd_addr_d[26][5], rd_addr_d[26][4], rd_addr_d[26][3:0]};
    wr_addr_d[87] <= {~rd_addr_d[27][5], rd_addr_d[27][4], rd_addr_d[27][3:0]};
    wr_addr_d[90] <= {~rd_addr_d[28][5], rd_addr_d[28][4], rd_addr_d[28][3:0]};
    wr_addr_d[93] <= {~rd_addr_d[29][5], rd_addr_d[29][4], rd_addr_d[29][3:0]};

    wr_addr_d[1] <= wr_addr_d[0];
    wr_addr_d[2] <= wr_addr_d[1];
    wr_addr_d[4] <= wr_addr_d[3];
    wr_addr_d[5] <= wr_addr_d[4];
    wr_addr_d[7] <= wr_addr_d[6];
    wr_addr_d[8] <= wr_addr_d[7];
    wr_addr_d[10] <= wr_addr_d[9];
    wr_addr_d[11] <= wr_addr_d[10];
    wr_addr_d[13] <= wr_addr_d[12];
    wr_addr_d[14] <= wr_addr_d[13];
    wr_addr_d[16] <= wr_addr_d[15];
    wr_addr_d[17] <= wr_addr_d[16];
    wr_addr_d[19] <= wr_addr_d[18];
    wr_addr_d[20] <= wr_addr_d[19];
    wr_addr_d[22] <= wr_addr_d[21];
    wr_addr_d[23] <= wr_addr_d[22];
    wr_addr_d[25] <= wr_addr_d[24];
    wr_addr_d[26] <= wr_addr_d[25];
    wr_addr_d[28] <= wr_addr_d[27];
    wr_addr_d[29] <= wr_addr_d[28];
    wr_addr_d[31] <= wr_addr_d[30];
    wr_addr_d[32] <= wr_addr_d[31];
    wr_addr_d[34] <= wr_addr_d[33];
    wr_addr_d[35] <= wr_addr_d[34];
    wr_addr_d[37] <= wr_addr_d[36];
    wr_addr_d[38] <= wr_addr_d[37];
    wr_addr_d[40] <= wr_addr_d[39];
    wr_addr_d[41] <= wr_addr_d[40];
    wr_addr_d[43] <= wr_addr_d[42];
    wr_addr_d[44] <= wr_addr_d[43];
    wr_addr_d[46] <= wr_addr_d[45];
    wr_addr_d[47] <= wr_addr_d[46];
    wr_addr_d[49] <= wr_addr_d[48];
    wr_addr_d[50] <= wr_addr_d[49];
    wr_addr_d[52] <= wr_addr_d[51];
    wr_addr_d[53] <= wr_addr_d[52];
    wr_addr_d[55] <= wr_addr_d[54];
    wr_addr_d[56] <= wr_addr_d[55];
    wr_addr_d[58] <= wr_addr_d[57];
    wr_addr_d[59] <= wr_addr_d[58];
    wr_addr_d[61] <= wr_addr_d[60];
    wr_addr_d[62] <= wr_addr_d[61];
    wr_addr_d[64] <= wr_addr_d[63];
    wr_addr_d[65] <= wr_addr_d[64];
    wr_addr_d[67] <= wr_addr_d[66];
    wr_addr_d[68] <= wr_addr_d[67];
    wr_addr_d[70] <= wr_addr_d[69];
    wr_addr_d[71] <= wr_addr_d[70];
    wr_addr_d[73] <= wr_addr_d[72];
    wr_addr_d[74] <= wr_addr_d[73];
    wr_addr_d[76] <= wr_addr_d[75];
    wr_addr_d[77] <= wr_addr_d[76];
    wr_addr_d[79] <= wr_addr_d[78];
    wr_addr_d[80] <= wr_addr_d[79];
    wr_addr_d[82] <= wr_addr_d[81];
    wr_addr_d[83] <= wr_addr_d[82];
    wr_addr_d[85] <= wr_addr_d[84];
    wr_addr_d[86] <= wr_addr_d[85];
    wr_addr_d[88] <= wr_addr_d[87];
    wr_addr_d[89] <= wr_addr_d[88];
    wr_addr_d[91] <= wr_addr_d[90];
    wr_addr_d[92] <= wr_addr_d[91];
    wr_addr_d[94] <= wr_addr_d[93];
    wr_addr_d[95] <= wr_addr_d[94];
end

//tvalid_pipe_proc
always @*
begin
    next_tvalid_pipe[6:0] = {tvalid_pipe[5:0], (s_axis_tvalid & ~almost_full)};
    if (tvalid_d[6] == 1'b1) begin
        next_tvalid_pipe[42:7] = {tvalid_pipe[41:7],tvalid_pipe[6]};
    end else begin
        next_tvalid_pipe[42:7] = tvalid_pipe[42:7];
    end
end

//tlast_proc 
always @*
begin
    next_tlast_d[6:0] = {tlast_d[5:0], s_axis_tlast};
    if (tvalid_d[6] == 1'b1) begin
        next_tlast_d[42:7] = {tlast_d[41:7], tlast_d[6]};
    end else begin
        next_tlast_d[42:7] = tlast_d[42:7];
    end
end

// clock and reset process.
integer m;
always @(posedge clk, posedge sync_reset)
begin
    if (sync_reset == 1'b1) begin
        offset_cnt <= 1;  // this ensures that the first read / write is to offset 0.
        offset_cnt_prev <= 0;
        sig <= 0;
        tvalid_d <= 0;
        tvalid_pipe <= 0;
        tlast_d <= 0;
        for (m=0; m<31; m=m+1) begin
            rd_addr_d[m] <= 0;
        end
        rd_addr <= 0;
        wr_addr <= 0;
    end else begin
        offset_cnt <= next_offset_cnt;
        offset_cnt_prev <= next_offset_cnt_prev;
        sig <= next_sig;
        tvalid_d <= {tvalid_d[6:0], (s_axis_tvalid & ~almost_full)};
        tvalid_pipe <= next_tvalid_pipe;
        tlast_d <= next_tlast_d;
        for (m=0; m<31; m=m+1) begin
            rd_addr_d[m] <= next_rd_addr_d[m];
        end
        rd_addr <= next_rd_addr;
        wr_addr <= next_wr_addr;
    end
end

integer n;
always @(posedge clk)
begin
    if (tvalid_d[6] == 1'b1) begin          // v6: was tvalid_d[5] (see header)
        for (n=3; n<39; n=n+1) begin
            phase_d[n] <= phase_d[n - 1];
        end
    end
end

// read and write address update logic.
integer p;
always @*
begin
    next_offset_cnt = offset_cnt;
    next_offset_cnt_prev = offset_cnt_prev;
    next_rd_addr = rd_addr;
    next_wr_addr = wr_addr;
    // increment offset count once per cycle through the PFB arms.
    if (tvalid_d[2] == 1'b1) begin
        if (phase_mux_d[2] == 4'd0) begin
            next_offset_cnt_prev = offset_cnt;
            next_offset_cnt = offset_cnt + 1;
            next_wr_addr = {offset_cnt + 1, phase_mux_d[2]};
            next_rd_addr = {offset_cnt, phase_mux_d[2]};
        end else begin
            next_rd_addr = {offset_cnt_prev, phase_mux_d[2]};
            next_wr_addr = {offset_cnt, phase_mux_d[2]};
        end
    end

    if (tvalid_d[2] == 1'b1) begin
        if (bot_half == 1'b1) begin
            next_sig = delay_sig;
        end else begin
            next_sig = input_sig_d2;
        end
    end else begin
        next_sig = sig;
    end

    // shift through old values.
    if (tvalid_d[2] == 1'b1) begin
        next_rd_addr_d[0] = rd_addr;
        for (p=1; p<31; p=p+1) begin
            next_rd_addr_d[p] = rd_addr_d[p-1];
        end
    end else begin
        for (p=0; p<31; p=p+1) begin
            next_rd_addr_d[p] = rd_addr_d[p];
        end
    end
end

v7_mem_ctrl_pfb tap_ctrl                      // v7: reads the M=16 ROM v7_tap_rom_m16
(
  .clk(clk),
  .sync_reset(sync_reset),

  .s_axis_reload_tdata(s_axis_reload_tdata),
  .s_axis_reload_tlast(s_axis_reload_tlast),
  .s_axis_reload_tvalid(s_axis_reload_tvalid),
  .s_axis_reload_tready(s_axis_reload_tready),

  .taps_addr(rom_addr),
  .taps_we(rom_we),
  .taps_douta(rom_data)
);

// 3 cycle latency.
dp_block_read_first_ram #(
  .DATA_WIDTH(32),
  .ADDR_WIDTH(4))
sample_delay (
  .clk(clk), 
  .wea(tvalid_d[0]),
  .addra(phase_mux_d[0][3:0]),
  .dia(input_sig_d0),
  .addrb(phase[3:0]),
  .dob(delay_sig)
);

// 3 cycle latency
dp_block_read_first_ram #(
  .DATA_WIDTH(32),
  .ADDR_WIDTH(6))
sample_ram_0 (
  .clk(clk), 
  .wea(tvalid_d[6]), 
  .addra(wr_addr_d[2][5:0]),
  .dia(sig_d2), 
  .addrb(rd_addr[5:0]),
  .dob(delay[0])
);

genvar i;
generate
    for (i=1; i<32; i=i+1) begin : TAP_DELAY
        dp_block_read_first_ram #(
          .DATA_WIDTH(32),
          .ADDR_WIDTH(6))
        sample_ram_inst (
          .clk(clk),
          .wea(tvalid_d[6]),
          .addra(wr_addr_d[i*3+2][5:0]),
          .dia(delay[i-1]),
          .addrb(rd_addr_d[i-1][5:0]),
          .dob(delay[i])
        );
    end
endgenerate

// Coefficent memories
// latency = 3
dp_block_write_first_ram #(
    .DATA_WIDTH(25),
    .ADDR_WIDTH(4))
pfb_taps_0 (
    .clk(clk),
    .wea(rom_we[0]),
    .addra(rom_addr),
    .dia(rom_data),
    .addrb(rd_addr[3:0]),
    .dob(taps[0])
);

genvar nn;
generate
    for (nn=1; nn<32; nn=nn+1) begin : COEFFS
        dp_block_write_first_ram #(
            .DATA_WIDTH(25),
            .ADDR_WIDTH(4))
        pfb_taps_nn
        (
            .clk(clk),
            .wea(rom_we[nn]),
            .addra(rom_addr),
            .dia(rom_data),
            .addrb(rd_addr_d[nn-1][3:0]),
            .dob(taps[nn])
        );
    end
endgenerate


// PFB MAC blocks
dsp48_pfb_mac_0 pfb_mac_i_start (
  .clk(clk),
  .ce(tvalid_d[6]),
  .a(taps[0]),
  .b(delay[0][31:16]),
  .pcout(pcouti[0]),
  .p()
);

// Latency = 4
dsp48_pfb_mac_0 pfb_mac_q_start (
  .clk(clk),
  .ce(tvalid_d[6]),
  .a(taps[0]),
  .b(delay[0][15:0]),
  .pcout(pcoutq[0]),
  .p()
);

genvar j;
generate
    for (j=1; j<32; j=j+1) begin : MAC
        dsp48_pfb_mac pfb_mac_i
        (
          .clk(clk),
          .ce(tvalid_d[6]),
          .pcin(pcouti[j-1]),
          .a(taps[j]),
          .b(delay[j][31:16]),
          .pcout(pcouti[j]),
          .p()
        );

        dsp48_pfb_mac pfb_mac_q
        (
          .clk(clk),
          .ce(tvalid_d[6]),
          .pcin(pcoutq[j-1]),
          .a(taps[j]),
          .b(delay[j][15:0]),
          .pcout(pcoutq[j]),
          .p()
        );
    end
endgenerate

dsp48_pfb_rnd pfb_rnd_i
(
    .clk(clk),
    .ce(tvalid_d[6]),
    .pcin(pcouti[31]),
    .p(pouti)
);

dsp48_pfb_rnd pfb_rnd_q
(
    .clk(clk),
    .ce(tvalid_d[6]),
    .pcin(pcoutq[31]),
    .p(poutq)
);

axi_fifo_3 #(
    .DATA_WIDTH(36),
    .ALMOST_FULL_THRESH(16),
    .ADDR_WIDTH(6))
u_fifo
(
    .clk(clk),
    .sync_reset(sync_reset),

    .s_axis_tvalid(fifo_tvalid),
    .s_axis_tdata(fifo_tdata),
    .s_axis_tlast(tlast_d[42]),
    .s_axis_tready(),

    .almost_full(almost_full),

    .m_axis_tvalid(m_axis_tvalid),
    .m_axis_tdata(m_axis_tdata_s),
    .m_axis_tlast(m_axis_tlast),
    .m_axis_tready(m_axis_tready)
);

endmodule
