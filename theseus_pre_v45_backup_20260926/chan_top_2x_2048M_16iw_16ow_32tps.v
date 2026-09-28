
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

//***************************************************************************--
//
// Author : PJV
// File : channelizer_top
// Description : Top level wrapper for the M/2 Polyphase Channelizer bank.
//
//***************************************************************************--

// no timescale needed
`include "chan_sim.vh"

// v4.4 (2026-09-25, local only): activity-gated output. GATING=1 replaces count_cycle
// with chan_pkt_gate driven by chan_activity_det (tap: xfft output). GATING=0 = the v3
// count_cycle path. Both: avg_len tied 0, tap-reload and mask-select paths tied off.
module chan_top_2x_2048M_16iw_16ow_32tps #(
    parameter GATING      = 1,
    parameter INST_ID     = 0,      // antenna / instance id, carried in packet word W0
    parameter TICK_LOG2   = 18,     // detector tick = 2^18 ce_clk = 1.2233 ms
    parameter HANG_TICKS  = 286,    // 350 ms
    parameter WARM_FRAMES = 256
)
(
    input clk,
    input sync_reset,
    input hard_reset,             // v4.4: ce_rst only (sync_reset = ce_rst or soft reset)

    input s_axis_tvalid,
    // Note that the convention is Real is mapped to [2N-1:N] Imag is mapped [N-1:0], where N is sample size
    input [31:0] s_axis_tdata,
    output s_axis_tready,

    input s_axis_reload_tvalid,
    input [31:0] s_axis_reload_tdata,
    input s_axis_reload_tlast,
    output s_axis_reload_tready,

    // down selection FIFO interface
    input s_axis_select_tvalid,
    input [31:0] s_axis_select_tdata,
    input s_axis_select_tlast,
    output s_axis_select_tready,

    input [11:0] fft_size,
    input [8:0] avg_len,
    input [15:0] payload_length,
    output eob_tag,

    // Core Constants
    output [31:0] FFT_MAX,
    output [31:0] NUM_TAPS,
    output [31:0] PFB_MSB,
    output [31:0] FIL_K, // QVEC == unsigned(32, 24)
    output [31:0] FIL_OFFSET, // QVEC == unsigned(32, 24)

    // v4.4 detector / gate controls and status (all ce_clk)
    input  [15:0] thr_t,          // threshold, 8.8 linear power ratio
    input   [4:0] fcap,           // frames per packet cap
    input  [11:0] win_half,       // noise-floor half window, ticks
    input   [7:0] epoch,          // soft-reset count, carried in W2
    output [15:0] det_mask,
    output  [4:0] det_occupancy,
    output [15:0] gate_mask_open,
    output  [7:0] gate_seq,
    output  [7:0] gate_flags,
    output [31:0] frame_count,

    output m_axis_tvalid,
    // Note that the convention is Real is mapped to [2N-1:N] Imag is mapped [N-1:0], where N is sample size
    output [31:0] m_axis_tdata,
    output [23:0] m_axis_tuser,
    output m_axis_tlast,
    input m_axis_tready
);

// currently only supporting up to 2048 bins.
// Average Floating Point Exponent averaging length

localparam FFT_8 = 8;
localparam FFT_16 = 16;
localparam FFT_32 = 32;
localparam FFT_64 = 64;
localparam FFT_128 = 128;
localparam FFT_256 = 256;
localparam FFT_512 = 512;
localparam FFT_1024 = 1024;
localparam FFT_2048 = 2048;
localparam UPPER_IDX = 31;
localparam HALF_IDX = 16;
localparam LOWER_IDX = 15;

reg [4:0] nfft, next_nfft;
reg [11:0] fft_size_s;
wire event_frame_started;
wire event_tlast_unexpected;
wire event_tlast_missing;
wire event_status_channel_halt;
wire event_data_in_channel_halt;
wire event_data_out_channel_halt;

reg async_reset, async_reset_d1;
reg reset_int,  next_reset_int;
reg [4:0] reset_cnt, next_reset_cnt;

localparam [4:0] RESET_ZEROS = 5'd0;
localparam [4:0] RESET_HIGH_CNT = 5'b01000;  // buffer signals

// internal payload_length register
reg [15:0] payload_length_s, payload_length_m1;

wire buffer_tvalid;
wire [31:0] buffer_tdata;
wire buffer_tlast;
wire [3:0] buffer_phase;
wire buffer_tready;

// pfb signals
wire pfb_tvalid;
wire [31:0] pfb_tdata, pfb_tdata_s;
wire pfb_tlast;
wire [3:0] pfb_phase;
wire [3:0] circ_phase;
wire pfb_tready;

// circular buffer signals
wire circ_tvalid;
wire [31:0] circ_tdata;
wire circ_tlast;
wire circ_tready;

// fft data signals
wire fft_tvalid;
wire [31:0] fft_tdata;
wire [31:0] fft_tdata_s;
wire [23:0] fft_tuser;
wire [15:0] fft_tuser_raw;   // raw 16-bit tuser from the 16-pt xfft
wire fft_tlast;
wire fft_tready;

// fft config signals.
reg fft_config_tvalid, next_fft_config_tvalid;
wire fft_config_tready;
wire [15:0] fft_config_tdata;  // fft status signals

// exp shift signals
wire shift_tvalid;
wire [31:0] shift_tdata;
wire [23:0] shift_tuser;
wire shift_tlast;
wire shift_tready;
wire shift_eob_tag;

// down select signals
wire down_sel_tvalid;
wire [31:0] down_sel_tdata;
wire [23:0] down_sel_tuser;
wire down_sel_tlast;
wire down_sel_tready;

// output signals
wire m_axis_tvalid_s;
wire [31:0] m_axis_tdata_s;
wire m_axis_tready_s;
wire m_axis_tlast_s;
wire [23:0] m_axis_tuser_s;

wire [7:0] m_axis_status_tdata;
wire m_axis_status_tvalid;
wire m_axis_status_tready = 1'b1;

localparam S_CONFIG = 0, S_IDLE = 1;
reg config_state, next_config_state;

assign m_axis_tvalid = m_axis_tvalid_s;
assign m_axis_tready_s = m_axis_tready;
assign m_axis_tdata = m_axis_tdata_s;
assign m_axis_tuser = m_axis_tuser_s;
assign m_axis_tlast = m_axis_tlast_s;
assign fft_config_tdata = {11'd0,nfft};
assign pfb_tdata = {pfb_tdata_s[LOWER_IDX:0],pfb_tdata_s[UPPER_IDX:HALF_IDX]};
assign fft_tdata = {fft_tdata_s[LOWER_IDX:0],fft_tdata_s[UPPER_IDX:HALF_IDX]};

// FFT tuser remap -- fixed 16-point xfft emits a 16-bit byte-aligned tuser:
//   raw[3:0]  XK_INDEX (channel 0..15); raw[7:4] are pad zeros
//   raw[12:8] BLK_EXP  (block floating-point exponent 0..4)
// Downstream (exp_shifter/downselect) use the 24-bit layout: index at [10:0],
// exponent at [20:16].  Exponent source is [12:8] NOT [8:4] -- XK_INDEX is
// byte-aligned so BLK_EXP starts at bit 8; reading [8:4] yields {BLK_EXP[0],0}
// = only {0,16}, the original xfft_16 remap bug.
assign fft_tuser[10:0]  = {7'd0, fft_tuser_raw[3:0]};
assign fft_tuser[15:11] = 5'd0;
assign fft_tuser[20:16] = fft_tuser_raw[12:8];
assign fft_tuser[23:21] = 3'd0;

assign FFT_MAX = 32'd16;
assign NUM_TAPS = 32'd512;
assign PFB_MSB = 32'd39;
assign FIL_K = 32'd179626102; // QVEC == unsigned(32, 24)
assign FIL_OFFSET = 32'd8357151; // QVEC == unsigned(32, 24)

always @*
begin
    next_fft_config_tvalid = 1'b0;
    next_config_state = config_state;
    next_nfft = nfft;
    case(config_state)
        S_CONFIG :
        begin
            if (fft_config_tready == 1'b1) begin
                next_fft_config_tvalid = 1'b1;
                next_config_state = S_IDLE;
            end
            // 1:16 HARDWIRED -- always program the FFT to 16 points.
            next_nfft = 5'b00100;
        end
        S_IDLE :
        begin
            if (async_reset == 1'b1 && async_reset_d1 == 1'b0) begin
                next_config_state = S_CONFIG;
            end else begin
                next_config_state = S_IDLE;
            end
        end
        default :
        begin
        end
    endcase
end

always @(posedge clk, posedge sync_reset)
begin
    if (sync_reset == 1'b1) begin
        config_state <= S_IDLE;
        fft_config_tvalid <= 1'b0;
        nfft <= 5'b00100;          // 1:16 HARDWIRED: nfft=4 => 16-point
        fft_size_s <= 12'd16;      // was 12'd8 -- an 8-channel core at power-up
        reset_cnt <= 5'd31;
        reset_int <= 1'b1;
    end else begin
        config_state <= next_config_state;
        fft_config_tvalid <= next_fft_config_tvalid;
        nfft <= next_nfft;
        // fft_size_s deliberately NOT updated from the fft_size port:
        // this is a hardwired 1:16 core.  UHD's XML re-applies fft_size=128
        // at every block init, which would otherwise reconfigure the core.
        reset_cnt <= next_reset_cnt;
        reset_int <= next_reset_int;
    end
end

always @(posedge clk)
begin
    async_reset <= !(sync_reset | reset_int);
    async_reset_d1 <= async_reset;
    payload_length_s <= 16'd352;   // 16*22 frames; 4*352+8 = 1416 B < 1472 MTU
    payload_length_m1 <= payload_length_s - 1;
end

  // ensures that reset pulse is wide enough for all blocks.
always @*
begin
    next_reset_cnt = reset_cnt;
    // fft_size_s and payload_length_s are now CONSTANTS, so there is no
    // "config changed" event to re-pulse reset for.  The old comparison
    // against the host ports MUST go: with fft_size_s hardwired to 16 and
    // UHD driving fft_size=128, it would be permanently true and would hold
    // reset_int asserted forever -- a dead core.
    if (reset_cnt != 0) begin
        next_reset_cnt = reset_cnt - 1;
    end
    if (reset_cnt != RESET_ZEROS) begin
        next_reset_int = 1'b1;
    end else begin
        next_reset_int = 1'b0;
    end
end

input_buffer #(
    .DATA_WIDTH(32),
    .FFT_SIZE_WIDTH(5))
u_input_buffer(
    .clk(clk),
    .sync_reset(reset_int),

    .s_axis_tvalid(s_axis_tvalid),
    .s_axis_tdata(s_axis_tdata),
    .s_axis_tready(s_axis_tready),

    .fft_size(fft_size_s[4:0]),
    .phase(buffer_phase),

    .m_axis_tvalid(buffer_tvalid),
    .m_axis_tdata(buffer_tdata),
    .m_axis_final_cnt(buffer_tlast),
    .m_axis_tready(buffer_tready)
);

pfb_2x_2048Mmax_16iw_16ow_32tps u_pfb(
    .clk(clk),
    .sync_reset(reset_int),

    .s_axis_tvalid(buffer_tvalid),
    .s_axis_tdata(buffer_tdata),
    .s_axis_tlast(buffer_tlast),
    .s_axis_tready(buffer_tready),

    .num_phases(fft_size_s[4:0]),
    .phase(buffer_phase),
    .phase_out(pfb_phase),

    // v4.4: tap-reload path tied off (taps self-load from ROM; --taps is a floor-rule
    // hazard). The port reports ready so host writes are swallowed, never queued.
    .s_axis_reload_tvalid(1'b0),
    .s_axis_reload_tdata(32'd0),
    .s_axis_reload_tlast(1'b0),
    .s_axis_reload_tready(),

    .m_axis_tvalid(pfb_tvalid),
    .m_axis_tdata(pfb_tdata_s),
    .m_axis_tlast(pfb_tlast),
    .m_axis_tready(pfb_tready)
);

circ_buffer #(
    .DATA_WIDTH(32),
    .FFT_SIZE_WIDTH(5))
u_circ_buffer(
    .clk(clk),
    .sync_reset(reset_int),

    .s_axis_tvalid(pfb_tvalid),
    .s_axis_tdata(pfb_tdata),
    .s_axis_tlast(pfb_tlast),
    .s_axis_tready(pfb_tready),

    .fft_size(fft_size_s[4:0]),
    .phase(pfb_phase),
    .phase_out(circ_phase),

    .m_axis_tvalid(circ_tvalid),
    .m_axis_tdata(circ_tdata),
    .m_axis_tlast(circ_tlast),
    .m_axis_tready(circ_tready)
);

xfft u_fft(
    .aclk(clk),
    .aresetn(async_reset),
    .s_axis_config_tvalid(fft_config_tvalid),
    .s_axis_config_tdata(fft_config_tdata),
    .s_axis_config_tready(fft_config_tready),
    .s_axis_data_tvalid(circ_tvalid),
    .s_axis_data_tdata(circ_tdata),
    .s_axis_data_tlast(circ_tlast),
    .s_axis_data_tready(circ_tready),
    .m_axis_data_tvalid(fft_tvalid),
    .m_axis_data_tdata(fft_tdata_s),
    .m_axis_data_tuser(fft_tuser_raw),
    .m_axis_data_tlast(fft_tlast),
    .m_axis_data_tready(fft_tready),
    .m_axis_status_tvalid(m_axis_status_tvalid),
    .m_axis_status_tdata(m_axis_status_tdata),
    .m_axis_status_tready(m_axis_status_tready),
    .event_frame_started(event_frame_started),
    .event_tlast_unexpected(event_tlast_unexpected),
    .event_tlast_missing(event_tlast_missing),
    .event_status_channel_halt(event_status_channel_halt),
    .event_data_in_channel_halt(event_data_in_channel_halt),
    .event_data_out_channel_halt(event_data_out_channel_halt)
);

exp_shifter_2048Mmax_16iw_256avg_len #(
 .HEAD_ROOM(7'd2))
u_shifter(
    .clk(clk),
    .sync_reset(reset_int),

    .s_axis_tvalid(fft_tvalid),
    .s_axis_tdata(fft_tdata),
    .s_axis_tuser(fft_tuser),
    .s_axis_tlast(fft_tlast),
    .s_axis_tready(fft_tready),

    .fft_size(fft_size_s),
    .avg_len(9'd0),     // v4.4 D1: absolute scaling, host writes cannot change it

    .m_axis_tvalid(shift_tvalid),
    .m_axis_tdata(shift_tdata),
    .m_axis_tuser(shift_tuser),
    .m_axis_tlast(shift_tlast),

    .eob_tag(shift_eob_tag),
    .m_axis_tready(shift_tready)
);

downselect_2048 #(
    .DATA_WIDTH(32))
u_downselect(
    .clk(clk),
    .sync_reset(reset_int),

    .s_axis_tvalid(shift_tvalid),
    .s_axis_tdata(shift_tdata),
    .s_axis_tuser(shift_tuser),
    .s_axis_tlast(shift_tlast),
    .s_axis_tready(shift_tready),

    .eob_tag(shift_eob_tag),

    // v4.4: mask-select path tied off; select_reg stays 16'hFFFF (all channels reach
    // the gate, which does the selecting). Port reports ready: host writes swallowed.
    .s_axis_select_tvalid(1'b0),
    .s_axis_select_tdata(32'd0),
    .s_axis_select_tlast(1'b0),
    .s_axis_select_tready(),

    .m_axis_tvalid(down_sel_tvalid),
    .m_axis_tdata(down_sel_tdata),
    .m_axis_tuser(down_sel_tuser),
    .m_axis_tlast(down_sel_tlast),
    .m_axis_tready(down_sel_tready),

    .eob_downselect(eob_tag)
);

// v4.4: tied-off control paths always report ready, so host writes drain and are lost.
assign s_axis_reload_tready = 1'b1;
assign s_axis_select_tready = 1'b1;

// ---------------------------------------------------------------- v4.4 activity detector
// Pure observer of the accepted xfft output beats (pre exp_shifter, BLK_EXP in [20:16]).
reg [TICK_LOG2-1:0] tick_cnt;
reg                 det_tick;
always @(posedge clk) begin
    if (reset_int) begin
        tick_cnt <= {TICK_LOG2{1'b0}};
        det_tick <= 1'b0;
    end else begin
        tick_cnt <= tick_cnt + 1'b1;
        det_tick <= &tick_cnt;
    end
end

wire det_mask_update;
chan_activity_det #(
    .HANG_TICKS(HANG_TICKS),
    .WARM_FRAMES(WARM_FRAMES))
u_det (
    .clk(clk),
    .rst(reset_int),
    .tick(det_tick),
    .s_valid(fft_tvalid & fft_tready),
    .s_data(fft_tdata),
    .s_user(fft_tuser),
    .thr_t(thr_t),
    .win_half(win_half),
    .mask(det_mask),
    .occupancy(det_occupancy),
    .mask_update(det_mask_update)
);

generate if (GATING) begin : g_gate
    // ------------------------------------------------------------ v4.4 packet gate
    // Replaces count_cycle: packets of whole frames of the detected channels, 3-word
    // header, tlast on the last word. Committed packets drain whole across a soft reset.
    // m_axis_tready reaches ONLY the gate's reader: the gate's s_ready depends on its own
    // phase alone, so downstream back-pressure never reaches downselect / circ_buffer.
    // ------------------------------------------------------------ skid buffer
    // downselect -> 64-deep elastic buffer -> gate. The gate stalls its input 4 cycles at
    // every packet start and 1 at every close. At the core's max input rate the records
    // arrive in 1-per-cycle bursts, and without this buffer those stalls piled up in
    // downselect's 32-deep FIFO until almost_full back-pressured xfft/circ_buffer, whose
    // known defect then corrupted whole frames (full-core sim 2026-09-25). The gate's
    // long-run capacity (worst: 16 records per 21 cycles at fcap=1) exceeds the core's
    // max average rate (16 per 24), so this only absorbs bursts. Registered output.
    reg  [35:0] sk_mem [0:63];
    reg  [6:0]  sk_wp, sk_rp;
    reg  [35:0] sk_d;
    reg         sk_v;
    wire [6:0]  sk_cnt  = sk_wp - sk_rp;
    wire        sk_ne   = (sk_wp != sk_rp);
    wire        g_ready;
    wire        sk_pop  = sk_v & g_ready;
    wire        sk_rd   = sk_ne & (~sk_v | sk_pop);
    assign down_sel_tready = ~sk_cnt[6];                   // room while fewer than 64
    always @(posedge clk) begin
        if (reset_int) begin
            sk_wp <= 7'd0; sk_rp <= 7'd0; sk_v <= 1'b0;
        end else begin
            if (down_sel_tvalid && down_sel_tready) begin
                sk_mem[sk_wp[5:0]] <= {down_sel_tuser[3:0], down_sel_tdata};
                sk_wp <= sk_wp + 7'd1;
            end
            if (sk_rd) begin
                sk_d  <= sk_mem[sk_rp[5:0]];
                sk_rp <= sk_rp + 7'd1;
                sk_v  <= 1'b1;
            end else if (sk_pop) begin
                sk_v  <= 1'b0;
            end
        end
    end

    chan_pkt_gate #(
        .INST_ID(INST_ID))
    u_gate (
        .clk(clk),
        .rst(reset_int),
        .hard_rst(hard_reset),
        .s_valid(sk_v),
        .s_data(sk_d[31:0]),
        .s_ch(sk_d[35:32]),
        .s_ready(g_ready),
        .mask_in(det_mask),
        .fcap(fcap),
        .epoch(epoch),
        .m_valid(m_axis_tvalid_s),
        .m_data(m_axis_tdata_s),
        .m_last(m_axis_tlast_s),
        .m_ready(m_axis_tready_s),
        .frame_count(frame_count),
        .seq(gate_seq),
        .flags_sticky(gate_flags),
        .mask_open(gate_mask_open)
    );
    assign m_axis_tuser_s = 24'd0;
end else begin : g_v3
    count_cycle_cw16_65 #(
        .DATA_WIDTH(32),
        .TUSER_WIDTH(24))
    u_final_cnt
    (
        .clk(clk),
        .sync_reset(reset_int),

        .s_axis_tvalid(down_sel_tvalid),
        .s_axis_tdata(down_sel_tdata),
        .cnt_limit(payload_length_m1),
        .s_axis_tuser(down_sel_tuser),
        .s_axis_tlast(down_sel_tlast),
        .s_axis_tready(down_sel_tready),

        .m_axis_tvalid(m_axis_tvalid_s),
        .m_axis_tdata(m_axis_tdata_s),
        .m_axis_final_cnt(m_axis_tlast_s),
        .m_axis_tuser(m_axis_tuser_s),
        .count(),
        .m_axis_tlast(),
        .m_axis_tready(m_axis_tready_s)
    );
    assign frame_count    = 32'd0;
    assign gate_seq       = 8'd0;
    assign gate_flags     = 8'd0;
    assign gate_mask_open = 16'd0;
end endgenerate

`ifdef SIM_BIN_WRITE

    localparam buffer_out = "buffer_output.bin";
    localparam pfb_out = "pfb_output.bin";
    localparam circ_out = "circ_output.bin";
    localparam fft_out = "fft_output.bin";
    localparam exp_out = "exp_output.bin";
    localparam down_select_out = "down_select_output.bin";
    localparam final_out = "final_output.bin";

    integer buffer_descr, pfb_descr, circ_descr, fft_descr, exp_descr, down_descr, final_descr;

    initial begin
        buffer_descr = $fopen(buffer_out, "wb");
        pfb_descr = $fopen(pfb_out, "wb");
        circ_descr = $fopen(circ_out, "wb");
        fft_descr = $fopen(fft_out, "wb");
        exp_descr = $fopen(exp_out, "wb");
        down_descr = $fopen(down_select_out, "wb");
        final_descr = $fopen(final_out, "wb");
    end

    wire buffer_take, pfb_take, circ_take, fft_take, exp_take, down_take, final_take;

    wire [63:0] buffer_st_tdata;
    wire [63:0] pfb_st_tdata;
    wire [63:0] fft_st_tdata;
    wire [63:0] exp_st_tdata;
    wire [63:0] count_st_tdata;
    wire [31:0] circ_st_tdata;
    wire [63:0] exp_st_tdata;
    wire [63:0] down_st_tdata;
    wire [63:0] final_st_tdata;

    assign buffer_st_tdata = {28'd0, buffer_phase, buffer_tdata};
    assign pfb_st_tdata = {28'd0, pfb_phase, pfb_tdata};
    assign fft_st_tdata = {8'd0, fft_tuser, fft_tdata};
    assign exp_st_tdata = {8'd0, shift_tuser, shift_tdata};
    assign down_st_tdata = {8'd0, down_sel_tuser, down_sel_tdata};
    assign final_st_tdata = {8'd0, m_axis_tuser_s, m_axis_tdata_s};

    assign circ_st_tdata = circ_tdata_s;

    assign buffer_take = buffer_tvalid & buffer_tready;
    assign pfb_take = pfb_tvalid & pfb_tready;

    assign circ_take = circ_tvalid & circ_tready;
    assign fft_take = fft_tvalid & fft_tready;
    assign exp_take = shift_tvalid & shift_tready;
    assign down_take = down_sel_tvalid & down_sel_tready;
    assign final_take = m_axis_tvalid_s & m_axis_tready_s;

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(8)
    )
    u_buffer_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(buffer_descr),

        .valid(buffer_take),
        .word(buffer_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
        );

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(8)
    )
    u_pfb_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(pfb_descr),

        .valid(pfb_take),
        .word(pfb_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
    );

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(4)
    )
    u_circ_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(circ_descr),

        .valid(circ_take),
        .word(circ_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
    );

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(8)
        )
    u_fft_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(fft_descr),

        .valid(fft_take),
        .word(fft_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
        );

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(8)
        )
    u_exp_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(exp_descr),

        .valid(exp_take),
        .word(exp_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
        );

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(8)
        )
    u_downselect_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(down_descr),

        .valid(down_take),
        .word(down_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
        );

    grc_word_writer #(
        .LISTEN_ONLY(1),
        .ARRAY_LENGTH(1024),
        .NUM_BYTES(8)
        )
    u_final_wr
    (
        .clk(clk),
        .sync_reset(reset_int),
        .enable(1'b1),

        .fd(final_descr),

        .valid(final_take),
        .word(final_st_tdata),

        .wr_file(1'b0),

        .rdy_i(1'b1),
        .rdy_o()
        );

`endif


endmodule
