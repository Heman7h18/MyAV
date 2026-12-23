`timescale 1ns / 1ps
// noc_block_channelizer_v7.v -- v7 (2026-12-23): the v6.1 wrapper around v7_lane (1:16). Register map unchanged except:
// NOC_ID "V7CHAN16", RB_VERSION 5637_0010_0000_0001 ("V7", M 16, map 1), fcap reset 344 (8 header words + 344 = 352),
// RB_STATUS (131) carries 16-bit masks [15:0] / [31:16] and the 5-bit occupancy [36:32] in the fields v6 already reserved.
// v6.1 (2026-12-12, v6/rtl/v61/DESIGN.md section 4): + SR_MODE 160 (1 = raw requested; reset 0 = channelizer, so
// power-up = MON + channelizer), RB_MODE 160, raw refused while the live SR_GMASK or the arm-latched u_gmask names
// another lane or sync_mask_err is set (DF = channelizer only), VERSION register-map 2, fcap reset 347 (packet
// header 5 words). Everything else exactly as v6 block 7.
// v6 block 7 -- noc_block_channelizer_v6: the RFNoC wrapper of ONE lane. Design: v6/rtl/noc/DESIGN.md revision 5
// (section numbers below refer to it). Stock Ettus noc_shell + axi_wrapper (UHD-3.15, unmodified) + the register map
// + one v6_lane (block 6). The group controller v6_sync_ctrl sits at the top level (block 8), wired to the 4 wrappers
// as v6/rtl/sync/src/v6_sync_group.v wires it to 4 lanes.
// The one v6 module without the v6_ prefix: the image builder needs noc_block_<name> (v5: noc_block_channelizer).

module noc_block_channelizer_v7 #(
  parameter NOC_ID = 64'h5637_4348_414E_3136,    // ASCII "V7CHAN16"
  parameter STR_SINK_FIFOSIZE = 11,
  parameter INST_ID = 0,                         // lane number 0..3 (reset value of SR_ANT and of the mask's own bit)
  parameter GATING = 1,                          // simulation only: the image always builds 1
  parameter TICK_LOG2 = 18,                      // simulation only (detector tick)
  parameter HANG_TICKS = 286,
  parameter WARM_FRAMES = 256,
  parameter SETTLE_LOG2 = 10)
(
  input bus_clk, input bus_rst,
  input ce_clk, input ce_rst,
  input  [63:0] i_tdata, input  i_tlast, input  i_tvalid, output i_tready,
  output [63:0] o_tdata, output o_tlast, output o_tvalid, input  o_tready,
  output [63:0] debug,
  // to / from v6_sync_ctrl (top level)
  input  [63:0] sync_cnt,
  input         sync_release,
  input         sync_mask_err,
  input         sync_member_missing,
  output        sync_arm_ok,
  output        sync_armed,
  output        sync_ready,
  output        sync_fill,
  output  [3:0] sync_gmask,
  output  [3:0] sync_k,
  output [19:0] sync_tmo,
  // broadcast tap-write bus (block 8: every lane's tw_i_* = lane 0's tw_o_*)
  output reg        tw_o_we = 1'b0,
  output reg [13:0] tw_o_addr = 14'd0,
  output reg [24:0] tw_o_data = 25'd0,
  input             tw_i_we,
  input      [13:0] tw_i_addr,
  input      [24:0] tw_i_data
);

  // ------------------------------------------------------------------ RFNoC shell (as v5 noc_block_channelizer.v:52-78)
  wire [31:0] set_data;
  wire [7:0]  set_addr;
  wire        set_stb;
  reg  [63:0] rb_data;
  wire [7:0]  rb_addr;
  wire [63:0] cmdout_tdata, ackin_tdata;
  wire        cmdout_tlast, cmdout_tvalid, cmdout_tready, ackin_tlast, ackin_tvalid, ackin_tready;
  wire [63:0] str_sink_tdata, str_src_tdata;
  wire        str_sink_tlast, str_sink_tvalid, str_sink_tready, str_src_tlast, str_src_tvalid, str_src_tready;
  wire [15:0] src_sid, next_dst_sid, resp_out_dst_sid, resp_in_dst_sid;
  wire        clear_tx_seqnum;

  noc_shell #(
    .NOC_ID(NOC_ID),
    .STR_SINK_FIFOSIZE(STR_SINK_FIFOSIZE))
  noc_shell (
    .bus_clk(bus_clk), .bus_rst(bus_rst),
    .i_tdata(i_tdata), .i_tlast(i_tlast), .i_tvalid(i_tvalid), .i_tready(i_tready),
    .o_tdata(o_tdata), .o_tlast(o_tlast), .o_tvalid(o_tvalid), .o_tready(o_tready),
    .clk(ce_clk), .reset(ce_rst),
    .set_data(set_data), .set_addr(set_addr), .set_stb(set_stb), .set_time(), .set_has_time(),
    .rb_stb(1'b1), .rb_data(rb_data), .rb_addr(rb_addr),
    .cmdout_tdata(cmdout_tdata), .cmdout_tlast(cmdout_tlast), .cmdout_tvalid(cmdout_tvalid), .cmdout_tready(cmdout_tready),
    .ackin_tdata(ackin_tdata), .ackin_tlast(ackin_tlast), .ackin_tvalid(ackin_tvalid), .ackin_tready(ackin_tready),
    .str_sink_tdata(str_sink_tdata), .str_sink_tlast(str_sink_tlast), .str_sink_tvalid(str_sink_tvalid), .str_sink_tready(str_sink_tready),
    .str_src_tdata(str_src_tdata), .str_src_tlast(str_src_tlast), .str_src_tvalid(str_src_tvalid), .str_src_tready(str_src_tready),
    .src_sid(src_sid), .next_dst_sid(next_dst_sid),
    .resp_in_dst_sid(resp_in_dst_sid), .resp_out_dst_sid(resp_out_dst_sid),
    .vita_time(64'd0), .clear_tx_seqnum(clear_tx_seqnum),
    .debug(debug));

  // control source unused
  assign cmdout_tdata  = 64'd0;
  assign cmdout_tlast  = 1'b0;
  assign cmdout_tvalid = 1'b0;
  assign ackin_tready  = 1'b1;

  // ------------------------------------------------------------------ AXI wrapper
  wire [31:0]  m_axis_data_tdata;
  wire         m_axis_data_tlast, m_axis_data_tvalid, m_axis_data_tready;
  wire [127:0] m_axis_data_tuser;
  wire [31:0]  s_axis_data_tdata;
  wire         s_axis_data_tlast, s_axis_data_tvalid, s_axis_data_tready;
  wire [127:0] s_axis_data_tuser;

  axi_wrapper #(
    .SIMPLE_MODE(0),
    .RESIZE_OUTPUT_PACKET(0))
  axi_wrapper (
    .bus_clk(bus_clk), .bus_rst(bus_rst),
    .clk(ce_clk), .reset(ce_rst),
    .clear_tx_seqnum(clear_tx_seqnum),
    .next_dst(next_dst_sid),
    .set_stb(set_stb), .set_addr(set_addr), .set_data(set_data),
    .i_tdata(str_sink_tdata), .i_tlast(str_sink_tlast), .i_tvalid(str_sink_tvalid), .i_tready(str_sink_tready),
    .o_tdata(str_src_tdata), .o_tlast(str_src_tlast), .o_tvalid(str_src_tvalid), .o_tready(str_src_tready),
    .m_axis_data_tdata(m_axis_data_tdata), .m_axis_data_tlast(m_axis_data_tlast),
    .m_axis_data_tvalid(m_axis_data_tvalid), .m_axis_data_tready(m_axis_data_tready),
    .m_axis_data_tuser(m_axis_data_tuser),
    .s_axis_data_tdata(s_axis_data_tdata), .s_axis_data_tlast(s_axis_data_tlast),
    .s_axis_data_tvalid(s_axis_data_tvalid), .s_axis_data_tready(s_axis_data_tready),
    .s_axis_data_tuser(s_axis_data_tuser),
    .m_axis_config_tdata(), .m_axis_config_tlast(), .m_axis_config_tvalid(), .m_axis_config_tready(1'b1),
    .m_axis_pkt_len_tdata(16'd0), .m_axis_pkt_len_tvalid(1'b0), .m_axis_pkt_len_tready());

  // output header: data packet, no time, no EOB; the framer fills in length and sequence number (section 2)
  cvita_hdr_encoder cvita_hdr_encoder (
    .pkt_type(2'd0), .eob(1'b0), .has_time(1'b0),
    .seqnum(12'd0), .payload_length(16'd0), .dst_sid(next_dst_sid), .src_sid(src_sid),
    .vita_time(64'd0),
    .header(s_axis_data_tuser));

  // ------------------------------------------------------------------ register addresses (section 3 / 4)
  localparam SR_THRESH_T   = 137;
  localparam SR_FCAP       = 138;
  localparam SR_SOFT_RESET = 139;
  localparam SR_WIN_HALF   = 140;
  localparam SR_LO_HALF    = 144;
  localparam SR_ANT        = 145;
  localparam SR_RS_STEP    = 146;
  localparam SR_T_START_LO = 147;
  localparam SR_T_START_HI = 148;
  localparam SR_N_TICK     = 149;
  localparam SR_GMASK      = 150;
  localparam SR_ARM        = 151;
  localparam SR_HALT       = 152;
  localparam SR_TAPS_DONE  = 153;
  localparam SR_TW_ADDR    = 154;
  localparam SR_TW_DATA    = 155;
  localparam SR_TW_BCAST   = 156;
  localparam SR_K          = 157;
  localparam SR_TMO        = 158;
  localparam SR_CLR_FLAGS  = 159;
  localparam SR_MODE       = 160;   // v6.1

  localparam RB_NUM_TAPS    = 128;
  localparam RB_STATUS      = 131;
  localparam RB_FRAME_COUNT = 134;
  localparam RB_INST_ID     = 136;
  localparam RB_FFT_MAX     = 137;
  localparam RB_PFB_MSB     = 138;
  localparam RB_FAULT       = 141;
  localparam RB_VERSION     = 142;
  localparam RB_SYNC        = 144;
  localparam RB_T_FIRST     = 145;
  localparam RB_T_REL       = 146;
  localparam RB_T_GO        = 147;
  localparam RB_VITA_FIRST  = 148;
  localparam RB_CNT         = 149;
  localparam RB_RS          = 150;
  localparam RB_TW_SUM      = 151;
  localparam RB_CFG0        = 152;
  localparam RB_CFG1        = 153;
  localparam RB_T_USED      = 154;
  localparam RB_CFG2        = 155;
  localparam RB_SYNC2       = 156;
  localparam RB_USED        = 157;
  localparam RB_USED2       = 158;
  localparam RB_T_START     = 159;
  localparam RB_MODE        = 160;   // v6.1

  localparam [63:0] VERSION   = 64'h5637_0010_0000_0001;   // "V7", M 16, register-map version 1
  localparam [63:0] INST_ID64 = INST_ID;
  localparam [7:0]  INST_ID8  = INST_ID;
  localparam [3:0]  SELF_MASK = 4'd1 << INST_ID;

  // ------------------------------------------------------------------ settings registers
  wire [15:0] thr_t;
  wire  [8:0] fcap;
  wire [11:0] win_half;
  wire [31:0] lo_half, rs_step;
  wire  [7:0] ant;
  wire [15:0] n_tick;
  wire  [3:0] gmask, k_reg;
  wire [19:0] tmo_reg;
  wire        load_reg, arm_p, halt_p, taps_done_p, soft_p, clrf_p;
  wire [24:0] twd_reg;
  wire        twd_p;

  setting_reg #(.my_addr(SR_THRESH_T), .awidth(8), .width(16), .at_reset(2033)) sr_thr
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(thr_t), .changed());
  setting_reg #(.my_addr(SR_FCAP), .awidth(8), .width(9), .at_reset(344)) sr_fcap
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(fcap), .changed());
  setting_reg #(.my_addr(SR_WIN_HALF), .awidth(8), .width(12), .at_reset(818)) sr_win
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(win_half), .changed());
  setting_reg #(.my_addr(SR_SOFT_RESET), .awidth(8), .width(1), .at_reset(0)) sr_soft
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(), .changed(soft_p));
  setting_reg #(.my_addr(SR_LO_HALF), .awidth(8), .width(32), .at_reset(0)) sr_lo
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(lo_half), .changed());
  setting_reg #(.my_addr(SR_ANT), .awidth(8), .width(8), .at_reset(INST_ID8)) sr_ant
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(ant), .changed());
  setting_reg #(.my_addr(SR_RS_STEP), .awidth(8), .width(32), .at_reset(0)) sr_step
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(rs_step), .changed());
  setting_reg #(.my_addr(SR_N_TICK), .awidth(8), .width(16), .at_reset(0)) sr_ntick
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(n_tick), .changed());
  setting_reg #(.my_addr(SR_GMASK), .awidth(8), .width(4), .at_reset(SELF_MASK)) sr_gmask
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(gmask), .changed());
  setting_reg #(.my_addr(SR_ARM), .awidth(8), .width(1), .at_reset(0)) sr_arm
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(load_reg), .changed(arm_p));
  setting_reg #(.my_addr(SR_HALT), .awidth(8), .width(1), .at_reset(0)) sr_halt
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(), .changed(halt_p));
  setting_reg #(.my_addr(SR_TAPS_DONE), .awidth(8), .width(1), .at_reset(0)) sr_tdone
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(), .changed(taps_done_p));
  setting_reg #(.my_addr(SR_TW_DATA), .awidth(8), .width(25), .at_reset(0)) sr_twd
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(twd_reg), .changed(twd_p));
  setting_reg #(.my_addr(SR_K), .awidth(8), .width(4), .at_reset(8)) sr_k
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(k_reg), .changed());
  setting_reg #(.my_addr(SR_TMO), .awidth(8), .width(20), .at_reset(65536)) sr_tmo
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(tmo_reg), .changed());
  setting_reg #(.my_addr(SR_CLR_FLAGS), .awidth(8), .width(1), .at_reset(0)) sr_clrf
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(), .changed(clrf_p));

  wire        mode_req;
  setting_reg #(.my_addr(SR_MODE), .awidth(8), .width(1), .at_reset(0)) sr_mode
    (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr), .in(set_data), .out(mode_req), .changed());

  assign sync_gmask = gmask;
  assign sync_k     = k_reg;
  assign sync_tmo   = tmo_reg;

  // ------------------------------------------------------------------ lane wires
  wire        arm_ok, st_armed, st_ready, st_fill, ld_pending, arm_quiet;
  wire  [1:0] state;
  wire        gate_open, vita_ok, late, early_data, rst_seen, arm_refused, eob_seen, time_err, fifo_full_seen;
  wire [63:0] t_first, t_rel, t_go, vita_first;
  wire [11:0] lvl_max;
  wire [15:0] stale_pkts, notime_pkts, rs_sat_cnt;
  wire        rs_sat, rs_tw_err, up_stall, frame_err;
  wire [13:0] rs_tw_cnt;
  wire [31:0] rs_tw_sum, frame_count, core_fft_max, core_num_taps, core_pfb_msb;
  wire [15:0] det_mask, gate_mask_open;
  wire  [4:0] det_occupancy;
  wire  [7:0] gate_seq, gate_flags;

  assign sync_arm_ok = arm_ok;
  assign sync_armed  = st_armed;
  assign sync_ready  = st_ready;
  assign sync_fill   = st_fill;

  // ------------------------------------------------------------------ T_START (section 3 rows 147 / 148)
  // Plain registers with the settings-bus decode of setting_reg (the value is visible one clock after set_stb).
  // Both halves go back to all ones, and their "written" bits to 0, on the clock after an accepted arm (the lane
  // latches t_start on the arm clock); a host write on that same clock loses. The lane sees T only when both halves
  // were written since the last accepted arm, else all ones.
  reg [31:0] t_lo = 32'hFFFF_FFFF, t_hi = 32'hFFFF_FFFF;
  reg        t_lo_w = 1'b0, t_hi_w = 1'b0;
  always @(posedge ce_clk) begin
    if (ce_rst | arm_ok) begin
      t_lo <= 32'hFFFF_FFFF; t_hi <= 32'hFFFF_FFFF; t_lo_w <= 1'b0; t_hi_w <= 1'b0;
    end else begin
      if (set_stb && set_addr == SR_T_START_LO) begin t_lo <= set_data; t_lo_w <= 1'b1; end
      if (set_stb && set_addr == SR_T_START_HI) begin t_hi <= set_data; t_hi_w <= 1'b1; end
    end
  end
  wire [63:0] t_start = (t_lo_w & t_hi_w) ? {t_hi, t_lo} : {64{1'b1}};

  // ------------------------------------------------------------------ tap write (section 3 "Tap write")
  reg  [13:0] tw_ptr = 14'd0;
  reg         bcast = 1'b0;
  reg         twi_we = 1'b0; reg [13:0] twi_addr = 14'd0; reg [24:0] twi_data = 25'd0;   // broadcast bus, registered once
  always @(posedge ce_clk) begin
    if (ce_rst)                                        tw_ptr <= 14'd0;
    else if (set_stb && set_addr == SR_TW_ADDR)        tw_ptr <= set_data[13:0];
    else if (twd_p)                                    tw_ptr <= tw_ptr + 14'd1;
    // the bit can be 1 only while the lane's load is pending
    if (ce_rst)                                        bcast <= 1'b0;
    else bcast <= ld_pending & ((set_stb && set_addr == SR_TW_BCAST) ? set_data[0] : bcast);
    twi_we <= ~ce_rst & tw_i_we; twi_addr <= tw_i_addr; twi_data <= tw_i_data;
    // this lane's own write, broadcast only while it is loading itself
    tw_o_we <= ~ce_rst & twd_p & ld_pending; tw_o_addr <= tw_ptr; tw_o_data <= twd_reg;
  end
  wire        own_we  = twd_p;                         // the clock after set_stb; tw_ptr still the old value
  wire        bc_we   = twi_we & bcast;
  wire        lane_tw_we   = own_we | bc_we;           // own write wins on a collision
  wire [13:0] lane_tw_addr = own_we ? tw_ptr  : twi_addr;
  wire [24:0] lane_tw_data = own_we ? twd_reg : twi_data;

  // ------------------------------------------------------------------ clear handling (section 2 "Clear handling")
  reg  [5:0] hold_cnt = 6'd0;                          // 63 more clocks after clear_tx_seqnum
  wire       clr_hold = clear_tx_seqnum | (hold_cnt != 6'd0);
  reg        clr_bad = 1'b0, flush_tx = 1'b0, flush_rx = 1'b0;
  reg  [3:0] clr_tx_cnt = 4'd0, clr_rx_cnt = 4'd0;
  always @(posedge ce_clk) begin
    if (ce_rst)               hold_cnt <= 6'd0;
    else if (clear_tx_seqnum) hold_cnt <= 6'd63;
    else if (hold_cnt != 6'd0) hold_cnt <= hold_cnt - 6'd1;
    if (ce_rst) begin
      clr_bad <= 1'b0; clr_tx_cnt <= 4'd0; clr_rx_cnt <= 4'd0; flush_tx <= 1'b0; flush_rx <= 1'b0;
    end else begin
      if (clear_tx_seqnum & ~arm_quiet) clr_bad <= 1'b1;        // set wins over SR_CLR_FLAGS on one clock
      else if (clrf_p)                  clr_bad <= 1'b0;
      if (clear_tx_seqnum && clr_tx_cnt != 4'hF) clr_tx_cnt <= clr_tx_cnt + 4'd1;
      if (set_stb && set_addr == 8'd125) begin
        flush_rx <= set_data[1];
        if (set_data[0] && clr_rx_cnt != 4'hF) clr_rx_cnt <= clr_rx_cnt + 4'd1;
      end
      if (set_stb && set_addr == 8'd126) flush_tx <= set_data[1];
    end
  end

  // During the hold no beat is taken from the deframer (Ettus chdr_deframer_2clk.v:104-123: its half-line state
  // second_half is reset only on the clear's own clock, its FIFOs several clocks later; every beat taken in between
  // flips second_half, and an odd count makes the NEXT packet start at the low half -- its first sample lost). With
  // nothing taken, second_half stays 0 and the deframer's FIFO reset discards the rest of the old packet.
  wire       lane_in_ready;
  assign     m_axis_data_tready = lane_in_ready & ~clr_hold;

  // ------------------------------------------------------------------ shadows of what the last accepted arm latched
  reg [63:0] t_used = {64{1'b1}};
  reg [31:0] u_lo = 32'd0, u_step = 32'd0;
  reg  [7:0] u_ant = 8'd0;
  reg  [3:0] u_gmask = 4'd0;
  reg [15:0] u_ntick = 16'd0;
  reg        u_load = 1'b0;
  reg [15:0] out_pkts = 16'd0;
  always @(posedge ce_clk) begin
    if (ce_rst) begin
      t_used <= {64{1'b1}}; u_lo <= 32'd0; u_step <= 32'd0; u_ant <= 8'd0; u_gmask <= 4'd0; u_ntick <= 16'd0;
      u_load <= 1'b0; out_pkts <= 16'd0;
    end else begin
      if (arm_ok) begin
        t_used <= t_start; u_lo <= lo_half; u_step <= rs_step; u_ant <= ant; u_gmask <= gmask; u_ntick <= n_tick;
        u_load <= load_reg;
      end
      if (s_axis_data_tvalid & s_axis_data_tready & s_axis_data_tlast) out_pkts <= out_pkts + 16'd1;
    end
  end

  // ------------------------------------------------------------------ v6.1 mode: raw only outside a DF group
  wire        mode_ok  = ~|(gmask & ~SELF_MASK) & ~|(u_gmask & ~SELF_MASK) & ~sync_mask_err;
  reg         mode_raw = 1'b0;            // registered (review 2026-12-13 #2): cuts sync_mask_err / gmask -> sw -> ready
  always @(posedge ce_clk) mode_raw <= ~ce_rst & mode_req & mode_ok;   // paths; a switch one clock later is harmless
  wire        mode_act, raw_discard_seen;
  wire [15:0] sw_cnt, g_drained, raw_discards;

  // ------------------------------------------------------------------ the lane
  v7_lane #(.GATING(GATING), .TICK_LOG2(TICK_LOG2), .HANG_TICKS(HANG_TICKS), .WARM_FRAMES(WARM_FRAMES),
            .SETTLE_LOG2(SETTLE_LOG2)) u_lane (
    .clk(ce_clk), .ce_rst(ce_rst), .wr_soft(soft_p), .cnt(sync_cnt),
    .arm(arm_p), .halt(halt_p), .taps_done(taps_done_p), .release_in(sync_release), .load(load_reg),
    .t_start(t_start), .n_tick(n_tick), .lo_half(lo_half), .ant(ant),
    .arm_ok(arm_ok), .st_armed(st_armed), .st_ready(st_ready), .st_fill(st_fill),
    .step(rs_step), .tw_we(lane_tw_we), .tw_addr(lane_tw_addr), .tw_data(lane_tw_data),
    .thr_t(thr_t), .fcap(fcap), .win_half(win_half),
    .in_valid(m_axis_data_tvalid & ~clr_hold), .in_data(m_axis_data_tdata), .in_last(m_axis_data_tlast),
    .in_has_time(m_axis_data_tuser[125]), .in_eob(m_axis_data_tuser[124]), .in_time(m_axis_data_tuser[63:0]),
    .in_sof_clr(clr_hold), .in_ready(lane_in_ready),
    .m_axis_tvalid(s_axis_data_tvalid), .m_axis_tdata(s_axis_data_tdata), .m_axis_tuser(),
    .m_axis_tlast(s_axis_data_tlast), .m_axis_tready(s_axis_data_tready),
    .mode_raw(mode_raw), .mode_act(mode_act), .sw_cnt(sw_cnt), .g_drained(g_drained),
    .raw_discards(raw_discards), .raw_discard_seen(raw_discard_seen),
    .state(state), .gate_open(gate_open), .t_first(t_first), .t_rel(t_rel), .t_go(t_go),
    .vita_first(vita_first), .vita_ok(vita_ok), .lvl_max(lvl_max), .stale_pkts(stale_pkts),
    .notime_pkts(notime_pkts), .late(late), .early_data(early_data), .rst_seen(rst_seen),
    .arm_refused(arm_refused), .eob_seen(eob_seen), .time_err(time_err), .fifo_full_seen(fifo_full_seen),
    .rs_sat(rs_sat), .rs_sat_cnt(rs_sat_cnt), .rs_tw_err(rs_tw_err), .rs_tw_cnt(rs_tw_cnt), .rs_tw_sum(rs_tw_sum),
    .up_stall(up_stall), .frame_err(frame_err), .det_mask(det_mask), .gate_mask_open(gate_mask_open),
    .det_occupancy(det_occupancy), .gate_seq(gate_seq), .gate_flags(gate_flags), .frame_count(frame_count),
    .ld_pending(ld_pending), .arm_quiet(arm_quiet),
    .core_fft_max(core_fft_max), .core_num_taps(core_num_taps), .core_pfb_msb(core_pfb_msb));

  // ------------------------------------------------------------------ readback (section 4)
  wire f_disc = gate_flags[3], f_order = gate_flags[1];
  always @(posedge ce_clk) begin
    case (rb_addr)
      RB_NUM_TAPS    : rb_data <= {32'd0, core_num_taps};
      RB_STATUS      : rb_data <= {8'd0, gate_seq, gate_flags, 3'd0, det_occupancy, gate_mask_open, det_mask};
      RB_FRAME_COUNT : rb_data <= {32'd0, frame_count};
      RB_INST_ID     : rb_data <= INST_ID64;
      RB_FFT_MAX     : rb_data <= {32'd0, core_fft_max};
      RB_PFB_MSB     : rb_data <= {32'd0, core_pfb_msb};
      RB_FAULT       : rb_data <= {59'd0, f_order, f_disc, frame_err, up_stall, up_stall | frame_err | f_disc | f_order};
      RB_VERSION     : rb_data <= VERSION;
      RB_SYNC        : rb_data <= {notime_pkts, stale_pkts, 3'd0, ld_pending, lvl_max, arm_quiet, st_fill, st_ready,
                                   sync_member_missing, sync_mask_err, fifo_full_seen, time_err, eob_seen,
                                   arm_refused, rst_seen, early_data, late, vita_ok, gate_open, state};
      RB_T_FIRST     : rb_data <= t_first;
      RB_T_REL       : rb_data <= t_rel;
      RB_T_GO        : rb_data <= t_go;
      RB_VITA_FIRST  : rb_data <= vita_first;
      RB_CNT         : rb_data <= sync_cnt;
      RB_RS          : rb_data <= {2'd0, tw_ptr, 14'd0, rs_tw_err, rs_sat, rs_sat_cnt, 2'd0, rs_tw_cnt};
      RB_TW_SUM      : rb_data <= {32'd0, rs_tw_sum};
      RB_CFG0        : rb_data <= {14'd0, bcast, load_reg, k_reg, gmask, ant, lo_half};
      RB_CFG1        : rb_data <= {7'd0, fcap, n_tick, rs_step};
      RB_T_USED      : rb_data <= t_used;
      RB_CFG2        : rb_data <= {12'd0, tmo_reg, 4'd0, win_half, thr_t};
      RB_SYNC2       : rb_data <= {32'd0, out_pkts, 2'd0, flush_rx, flush_tx, t_hi_w, t_lo_w, clr_hold, clr_bad,
                                   clr_rx_cnt, clr_tx_cnt};
      RB_USED        : rb_data <= {15'd0, u_load, 4'd0, u_gmask, u_ant, u_lo};
      RB_USED2       : rb_data <= {16'd0, u_ntick, u_step};
      RB_T_START     : rb_data <= {t_hi, t_lo};
      RB_MODE        : rb_data <= {g_drained, raw_discards, sw_cnt, 12'd0, raw_discard_seen, mode_req & ~mode_ok,
                                   mode_act, mode_req};
      default        : rb_data <= 64'h0BADC0DE0BADC0DE;
    endcase
  end

endmodule
