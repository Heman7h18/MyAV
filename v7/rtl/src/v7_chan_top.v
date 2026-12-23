`timescale 1ns / 1ps
// v7_chan_top.v -- v7 (2026-12-23): the 1:16 channelizer core = v6_chan_top with M = 16. Changes against v6_chan_top.v:
//   fft4 -> xfft (the v5 16-point Xilinx FFT IP, fpga-src/axi_m2_channelizer/ip/xfft, same ports); nfft 4, FFT_MAX 16,
//   NUM_TAPS 512, fft_size_s 16; v6_pfb_2x -> v7_pfb_2x (M = 16 taps, with the v6 phase-tag fix the v5 core lacks);
//   exp_shifter HEAD_ROOM parameter 2 -> 4: output = X / 16 = unity gain, exactly the v6 level (X / 4 at M = 4): a
//     full-scale tone comes out at full scale, no wrap (v5 with HEAD_ROOM 2 wrapped above 25 % of full scale, C19) and the
//     W4 dBFS codes keep their v6.1 meaning. exp_shifter itself is unchanged (floor rule);
//   detector M = 16 (= the v5 detector), v7_chan_pkt_gate (16 channels); mask ports 16 bit, occupancy 5 bit.
// Everything else (resets, handshakes, circ_buffer, downselect, stall / framing monitors) is v6_chan_top, text below.
// ---- v6_chan_top.v header (the v6 text; M = 4 numbers there read as listed above) ----
// v6 blocks 3 + 4: the 1:4 channelizer core (M = 4 phases, 4 channels, 2x oversampled), with the
// M = 4 activity detector and packet gate (block 4, GATING = 1).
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
//   detector + packet gate (:449-528)                -> v6 block 4 (GATING = 1, the default): v6_chan_activity_det
//                                                       (M = 4) on the fft4 output, v6_chan_pkt_gate after downselect
//                                                       (v6 packet: W0 {A5, ant, 0}, W1 LO/2, W2 channel slots), both in
//                                                       v6/rtl/gate/src. Both sit inside the GATING generate;
//                                                       in v5 only the gate did (its detector also ran at GATING = 0).
//                                                       So GATING = 0 is exactly the block 3 core, kept for block 3's
//                                                       regression gate.
//   GATING = 0: payload 352 records = 4 x 88 frames  -> v3 count_cycle path (block 3). Theseus count_cycle_cw16_65
//                                                       clears its high count digit on clock time
//                                                       (count_cycle_cw16_65.v:159-160), so after an input pause a packet
//                                                       can be 256 records instead of 352 (still whole frames). The
//                                                       gate (GATING = 1) packetises by record count only.
//   new: frame_err                                   -> sticky OR of fft4's event_tlast_unexpected / _missing: a frame
//                                                       from circ_buffer that is not exactly 4 words (lost or extra word)
// Not changed (evidence in v6/rtl/core/README.md): exp_shifter HEAD_ROOM 2 (HemP), circ_buffer, input_buffer,
// downselect. FIL_K / FIL_OFFSET are the v5 read-back constants, not meaningful for v6.
// Integration obligations (wrapper, block 7): the v5 top's always-ready s_axis_reload_tready / s_axis_select_tready are
// gone -- the wrapper must tie the settings-bus side of SR 131-134 ready; input_buffer's s_axis_tready is not gated by
// reset (count_cycle_cw16_8.v:91-92) while take_data excludes sync_reset, so a sample offered on the first reset clock
// can be acknowledged and dropped -- the v6 sync gate must not send during reset (v5 did this with
// chan_top_2x_gated's in_block); fft_size_s is set only by reset, so the core needs one reset at start.
// Block 4 obligations (GATING = 1), for blocks 6 / 7:
//   gate_hold must hold the core INPUT (v5: chan_top_2x_gated, core_s_tvalid & ~hold); without it sustained output
//     back-pressure ends in whole-packet discards (gate_flags[3], must never happen);
//   hard_reset drops the gate's reader in the middle of a packet: whatever follows the core (FIFO, CHDR framer) must
//     be cleared by the same reset, or it sees a packet without tlast (v5 chan_pkt_gate.v:24-25);
//   frame_err is not in gate_flags: the wrapper must report it (v5 RB 141 ORed every fault flag);
//   the gate checks the channel order on tuser[1:0] only (downselect at M = 4 never sets [3:2]);
//   frame_count wraps after 2^32 frames = 86 s at 100 MS/s (50 M frames/s at M = 4): the host pacing must handle it;
//   a sync_release on the same clock as hard_reset is lost; a packet that opens on the release clock carries the old
//     lo / ant -- the sync gate releases data only after the release pulse (block 6).
module v7_chan_top #(
    parameter HEAD_ROOM   = 7'd4,   // v7: output = X / 2^HEAD_ROOM; 4 = unity gain at M = 16
    parameter GATING      = 1,      // 1: detector + packet gate (v6); 0: count_cycle path (block 3)
    parameter TICK_LOG2   = 18,     // detector tick = 2^18 ce_clk = 1.2233 ms (v5)
    parameter HANG_TICKS  = 286,    // 350 ms (v5)
    parameter WARM_FRAMES = 256,    // (v5)
    parameter SKIP_FRAMES = 0,      // v6 block 6: detector integrator ignores the first SKIP_FRAMES frames (restart flush)
    parameter DET_START_AT_RELEASE = 0  // v6 block 6: 1 = the detector and its tick counter (re)start on sync_release
                                    // (0 = on the core reset, as blocks 3 / 4 and v5)
)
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

    // v6 block 4 detector / gate controls and status (all ce_clk; GATING = 0: inputs unused, outputs 0)
    input  [15:0] thr_t,          // threshold, 8.8 linear power ratio (v5 SR 137, reset 2033)
    input   [8:0] fcap,           // frames per packet cap (v6: 9 bit, reset 349)
    input  [11:0] win_half,       // noise-floor half window, ticks (v5 SR 140, reset 818)
    input         sync_release,   // 1-clock pulse from the sync gate (block 6): latch lo_half / ant for the packets
    input  [31:0] lo_half,        // LO frequency / 2, Hz -> W1
    input   [7:0] ant,            // antenna number (RF lane) -> W0[23:16]
    output [15:0] det_mask,
    output  [4:0] det_occupancy,
    output [15:0] gate_mask_open,
    output  [7:0] gate_seq,
    output  [7:0] gate_flags,     // [0] cap hit, [1] order error, [3] packet discarded, [4] up_stall (v5 layout)
    output [31:0] frame_count,
    output        gate_hold,      // gate backlog high: hold the core input (wrapper / sync gate, block 6-7)

    output m_axis_tvalid,
    // Real in [31:16], Imag in [15:0]. GATING = 0: tuser [3:0] = channel, [20:16] = BLK_EXP, tlast every 352;
    // GATING = 1: packets W0 W1 W2 + whole frames of the open channels, tlast on the last word, tuser 0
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

assign FFT_MAX = 32'd16;
assign NUM_TAPS = 32'd512;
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
            next_nfft = 5'b00100;          // 1:16 hardwired: 16-point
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
        nfft <= 5'b00100;
        fft_size_s <= 12'd16;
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
    payload_length_s <= 16'd352;   // 16 x 22 frames; 4*352+8 = 1416 B < 1472 MTU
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

v7_pfb_2x u_pfb(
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
 .HEAD_ROOM(HEAD_ROOM))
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

generate if (GATING) begin : g_gate
    // ------------------------------------------------------------ v6 block 4: control inputs, registered once
    // The detector / gate use win_half, fcap combinationally (win_eff compare, fcap clamp); straight from a port they
    // failed the OOC check with every port timed (block 4 gate 20261110_175421: win_half -> u_det/wcnt, 8 levels,
    // WNS -0.525 ns). One register here gives them a full clock. sync_release, lo_half and ant go through the same
    // stage, so a release and its values stay together; every host setting takes effect one clock later.
    reg [15:0] thr_r = 16'd2033; reg [8:0] fcap_r = 9'd344; reg [11:0] win_r = 12'd818;
    reg        rel_r = 1'b0;     reg [31:0] lo_r = 32'd0;   reg [7:0]  ant_r = 8'd0;
    always @(posedge clk) begin
        thr_r <= thr_t; fcap_r <= fcap; win_r <= win_half; rel_r <= sync_release; lo_r <= lo_half; ant_r <= ant;
    end

    // ------------------------------------------------------------ v6 block 4: activity detector (M = 4)
    // Pure observer of the accepted fft4 output beats (pre exp_shifter, BLK_EXP in [20:16]); unchanged wiring from v5.
    // DET_START_AT_RELEASE = 1 (v6 lanes): the detector and its tick counter also restart on the release pulse, so
    // every lane of a DF group -- released on one edge -- has the same tick phase relative to its data, whatever the
    // times its arm reached it (the host writes the arms one after another; the core reset comes with the arm). The
    // core gets no input between the arm and the release, and the first frame reaches the detector many clocks after
    // the release, so nothing is lost (block 6 gate: detector state and packets identical across DF lanes).
    // max_fanout: det_rst resets ~1,500 detector flops; synthesis replicates its LUT (build 20261114: fanout 1,489,
    // ~630 failing endpoints per lane from rel_r through it). Same function on every clock.
    (* max_fanout = 64 *) wire det_rst = reset_int | ((DET_START_AT_RELEASE != 0) & rel_r);
    reg [TICK_LOG2-1:0] tick_cnt;
    reg                 det_tick;
    always @(posedge clk) begin
        if (det_rst) begin
            tick_cnt <= {TICK_LOG2{1'b0}};
            det_tick <= 1'b0;
        end else begin
            tick_cnt <= tick_cnt + 1'b1;
            det_tick <= &tick_cnt;
        end
    end

    v6_chan_activity_det #(
        .M(16),
        .HANG_TICKS(HANG_TICKS),
        .WARM_FRAMES(WARM_FRAMES),
        .SKIP_FRAMES(SKIP_FRAMES))
    u_det (
        .clk(clk),
        .rst(det_rst),
        .tick(det_tick),
        .s_valid(fft_tvalid & fft_tready),
        .s_data(fft_tdata),
        .s_user(fft_tuser),
        .thr_t(thr_r),
        .win_half(win_r),
        .mask(det_mask),
        .occupancy(det_occupancy),
        .mask_update()
    );

    // ------------------------------------------------------------ v6 block 4: packet gate (replaces count_cycle)
    // s_ready is constant 1 (v4.5 zero-stall), so downselect is never back-pressured; m_axis_tready reaches only the
    // gate's reader.
    wire [7:0] g_flags;
    v7_chan_pkt_gate u_gate (
        .clk(clk),
        .rst(reset_int),
        .hard_rst(hard_reset),
        .s_valid(down_sel_tvalid),
        .s_data(down_sel_tdata),
        .s_ch(down_sel_tuser[3:0]),
        .s_ready(down_sel_tready),
        .mask_in(det_mask),
        .fcap(fcap_r),
        .sync_release(rel_r),
        .lo_in(lo_r),
        .ant_in(ant_r),
        .m_valid(m_axis_tvalid),
        .m_data(m_axis_tdata),
        .m_last(m_axis_tlast),
        .m_ready(m_axis_tready),
        .frame_count(frame_count),
        .seq(gate_seq),
        .flags_sticky(g_flags),
        .mask_open(gate_mask_open),
        .backlog_hold(gate_hold)
    );
    assign gate_flags = {g_flags[7:5], up_stall_r, g_flags[3:0]};
    assign m_axis_tuser = 24'd0;
end else begin : g_v3
    // v3 output path (block 3)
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
    assign det_mask       = 16'd0;
    assign det_occupancy  = 5'd0;
    assign frame_count    = 32'd0;
    assign gate_seq       = 8'd0;
    assign gate_flags     = {3'd0, up_stall_r, 4'd0};
    assign gate_mask_open = 16'd0;
    assign gate_hold      = 1'b0;
end endgenerate

endmodule
