`timescale 1ns / 1ps
// v6_chan_top.v -- v6 block 3: the 1:4 channelizer core (M = 4 phases, 4 channels, 2x oversampled).
//
// Derived from the v5 core top theseus chan_top_2x_2048M_16iw_16ow_32tps.v (v4.5, GATING=0 path). Kept line for line:
// the reset sequencing (reset_cnt / reset_int / async_reset), the FFT config handshake, the I/Q half swaps (:198-199),
// the tuser remap (:208-211), input_buffer / circ_buffer / exp_shifter / downselect / count_cycle and their wiring,
// avg_len tied 0 (absolute scaling, floor rule), the tap-reload and mask-select paths tied off, and the v4.5 sticky
// upstream-stall monitor. Changed for v6:
//   xfft u_fft (16-point Xilinx IP, :364)            -> fft4 (v6 block 1; same ports, inverse DFT4, BFP 0..3)
//   pfb_2x_2048Mmax_16iw_16ow_32tps (:307)           -> v6_pfb_2x (v6 block 2: phase tag shifted on tvalid_d[6])
//   nfft 5'b00100 = 16-point (:232, :253)            -> 5'b00010 = 4-point (fft4 accepts and ignores the config word)
//   fft_size_s 12'd16 (:254)                         -> 12'd4 (input_buffer, PFB num_phases, circ_buffer)
//   FFT_MAX 16, NUM_TAPS 512 (:213-214)              -> 4, 128 (32 taps x 4 phases; the ROM keeps its 512-word
//                                                       layout addr = col*16 + phase with phases 4..15 zero)
//   tap ROM                                          -> v6_tap_rom_m4 (M = 4 taps), read by v6_mem_ctrl_pfb, both
//                                                       instantiated inside v6_pfb_2x (v6/rtl/pfb/src; v6 floor rule:
//                                                       every v6 module has a v6_* name, no theseus name is reused)
//   detector + packet gate (:449-528)                -> not here: block 4 adds their M = 4 versions. The v3
//                                                       count_cycle path (GATING=0) packetises the output meanwhile.
//   payload 352 records = 16 x 22 frames             -> 352 = 4 x 88 frames (1416-byte CHDR). TEMPORARY: theseus
//                                                       count_cycle_cw16_65 clears its high count digit on clock time
//                                                       (count_cycle_cw16_65.v:159-160), so after an input pause a packet
//                                                       can be 256 records instead of 352 (still whole frames). Block 4
//                                                       replaces it with the packet gate.
//   new: frame_err                                   -> sticky OR of fft4's event_tlast_unexpected / _missing: a frame
//                                                       from circ_buffer that is not exactly 4 words (lost or extra word)
// Not changed (evidence in v6/rtl/core/README.md): exp_shifter HEAD_ROOM 2 (HemP), circ_buffer, input_buffer,
// downselect. FIL_K / FIL_OFFSET are the v5 read-back constants, not meaningful for v6.
// Integration obligations (wrapper, block 7): the v5 top's always-ready s_axis_reload_tready / s_axis_select_tready are
// gone -- the wrapper must tie the settings-bus side of SR 131-134 ready; input_buffer's s_axis_tready is not gated by
// reset (count_cycle_cw16_8.v:91-92) while take_data excludes sync_reset, so a sample offered on the first reset clock
// can be acknowledged and dropped -- the v6 sync gate must not send during reset (v5 did this with
// chan_top_2x_gated's in_block); fft_size_s is set only by reset, so the core needs one reset at start.
module v6_chan_top
(
    input clk,
    input sync_reset,
    input hard_reset,             // ce_rst only (clears the sticky up_stall)

    input s_axis_tvalid,
    // Real in [31:16], Imag in [15:0]
    input [31:0] s_axis_tdata,
    output s_axis_tready,

    output eob_tag,

    // Core constants (read-backs)
    output [31:0] FFT_MAX,
    output [31:0] NUM_TAPS,
    output [31:0] PFB_MSB,
    output [31:0] FIL_K,
    output [31:0] FIL_OFFSET,

    output up_stall,              // sticky: something refused circ_buffer / fft4 / exp_shifter output (must stay 0)
    output frame_err,             // sticky: fft4 saw a frame that was not exactly 4 words (must stay 0)

    output m_axis_tvalid,
    // Real in [31:16], Imag in [15:0]; tuser [3:0] = channel, [20:16] = BLK_EXP
    output [31:0] m_axis_tdata,
    output [23:0] m_axis_tuser,
    output m_axis_tlast,
    input m_axis_tready
);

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

reg [15:0] payload_length_s, payload_length_m1;

wire buffer_tvalid;
wire [31:0] buffer_tdata;
wire buffer_tlast;
wire [3:0] buffer_phase;
wire buffer_tready;

wire pfb_tvalid;
wire [31:0] pfb_tdata, pfb_tdata_s;
wire pfb_tlast;
wire [3:0] pfb_phase;
wire [3:0] circ_phase;
wire pfb_tready;

wire circ_tvalid;
wire [31:0] circ_tdata;
wire circ_tlast;
wire circ_tready;

wire fft_tvalid;
wire [31:0] fft_tdata;
wire [31:0] fft_tdata_s;
wire [23:0] fft_tuser;
wire [15:0] fft_tuser_raw;   // fft4 tuser: [3:0] bin, [12:8] BLK_EXP (the 16-pt xfft layout)
wire fft_tlast;
wire fft_tready;

reg fft_config_tvalid, next_fft_config_tvalid;
wire fft_config_tready;
wire [15:0] fft_config_tdata;

wire shift_tvalid;
wire [31:0] shift_tdata;
wire [23:0] shift_tuser;
wire shift_tlast;
wire shift_tready;
wire shift_eob_tag;

wire down_sel_tvalid;
wire [31:0] down_sel_tdata;
wire [23:0] down_sel_tuser;
wire down_sel_tlast;
wire down_sel_tready;

wire [7:0] m_axis_status_tdata;
wire m_axis_status_tvalid;
wire m_axis_status_tready = 1'b1;

localparam S_CONFIG = 0, S_IDLE = 1;
reg config_state, next_config_state;

assign fft_config_tdata = {11'd0,nfft};
assign pfb_tdata = {pfb_tdata_s[LOWER_IDX:0],pfb_tdata_s[UPPER_IDX:HALF_IDX]};
assign fft_tdata = {fft_tdata_s[LOWER_IDX:0],fft_tdata_s[UPPER_IDX:HALF_IDX]};

// FFT tuser remap (unchanged from v5): bin [3:0] -> [10:0], BLK_EXP [12:8] -> [20:16]
assign fft_tuser[10:0]  = {7'd0, fft_tuser_raw[3:0]};
assign fft_tuser[15:11] = 5'd0;
assign fft_tuser[20:16] = fft_tuser_raw[12:8];
assign fft_tuser[23:21] = 3'd0;

assign FFT_MAX = 32'd4;
assign NUM_TAPS = 32'd128;
assign PFB_MSB = 32'd39;
assign FIL_K = 32'd179626102;
assign FIL_OFFSET = 32'd8357151;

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
            next_nfft = 5'b00010;          // 1:4 hardwired (fft4 ignores the word)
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
        nfft <= 5'b00010;
        fft_size_s <= 12'd4;
        reset_cnt <= 5'd31;
        reset_int <= 1'b1;
    end else begin
        config_state <= next_config_state;
        fft_config_tvalid <= next_fft_config_tvalid;
        nfft <= next_nfft;
        reset_cnt <= next_reset_cnt;
        reset_int <= next_reset_int;
    end
end

always @(posedge clk)
begin
    async_reset <= !(sync_reset | reset_int);
    async_reset_d1 <= async_reset;
    payload_length_s <= 16'd352;   // 4 x 88 frames; 4*352+8 = 1416 B < 1472 MTU
    payload_length_m1 <= payload_length_s - 1;
end

// reset pulse wide enough for all blocks (unchanged)
always @*
begin
    next_reset_cnt = reset_cnt;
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

v6_pfb_2x u_pfb(
    .clk(clk),
    .sync_reset(reset_int),
    .s_axis_tvalid(buffer_tvalid),
    .s_axis_tdata(buffer_tdata),
    .s_axis_tlast(buffer_tlast),
    .s_axis_tready(buffer_tready),
    .num_phases(fft_size_s[4:0]),
    .phase(buffer_phase),
    .phase_out(pfb_phase),
    .s_axis_reload_tvalid(1'b0),       // taps self-load from the ROM (floor: never --taps)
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

fft4 u_fft(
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
    .avg_len(9'd0),                    // absolute scaling (floor rule)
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
    .s_axis_select_tvalid(1'b0),       // mask path tied off: select_reg stays 16'hFFFF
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

// Sticky upstream-stall monitor (v4.5, unchanged): nothing below circ_buffer may ever stall it (circ_buffer drops
// words when its output stalls, HANDOFF 2026-09-17). Only hard_reset clears it.
reg up_stall_r = 1'b0;
always @(posedge clk)
    if (hard_reset)
        up_stall_r <= 1'b0;
    else if (!reset_int && ((circ_tvalid  && !circ_tready) ||
                            (fft_tvalid   && !fft_tready)  ||
                            (shift_tvalid && !shift_tready)))
        up_stall_r <= 1'b1;
assign up_stall = up_stall_r;

reg frame_err_r = 1'b0;
always @(posedge clk)
    if (hard_reset)
        frame_err_r <= 1'b0;
    else if (!reset_int && (event_tlast_unexpected || event_tlast_missing))
        frame_err_r <= 1'b1;
assign frame_err = frame_err_r;

// v3 output path (GATING=0) until block 4 adds the M = 4 detector + packet gate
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
    .m_axis_tvalid(m_axis_tvalid),
    .m_axis_tdata(m_axis_tdata),
    .m_axis_final_cnt(m_axis_tlast),
    .m_axis_tuser(m_axis_tuser),
    .count(),
    .m_axis_tlast(),
    .m_axis_tready(m_axis_tready)
);

endmodule
