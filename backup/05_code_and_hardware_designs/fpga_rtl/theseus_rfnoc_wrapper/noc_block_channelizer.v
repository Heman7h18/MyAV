
//
// Copyright 2015 Ettus Research
//
//

module noc_block_channelizer #(
  parameter NOC_ID = 64'hF2A3373CFBFB4BFA,
  parameter STR_SINK_FIFOSIZE = 11,
  parameter INST_ID = 0,          // v4.4: antenna id (0..3), set per instance at the top level
  parameter GATING = 1)           // v4.4: 1 = activity-gated packets; 0 = v3 count_cycle path
(
  input bus_clk, input bus_rst,
  input ce_clk, input ce_rst,
  input  [63:0] i_tdata,
  input  i_tlast,
  input  i_tvalid,
  output i_tready,
  output [63:0] o_tdata,
  output o_tlast,
  output o_tvalid,
  input  o_tready,
  output [63:0] debug
);

  ////////////////////////////////////////////////////////////
  //
  // RFNoC Shell
  //
  ////////////////////////////////////////////////////////////
  wire [31:0] set_data;
  wire [7:0]  set_addr;
  wire        set_stb;
  reg  [63:0] rb_data;
  wire [7:0]  rb_addr;

  wire [63:0] cmdout_tdata, ackin_tdata;
  wire        cmdout_tlast, cmdout_tvalid, cmdout_tready, ackin_tlast, ackin_tvalid, ackin_tready;

  wire [63:0] str_sink_tdata, str_src_tdata;
  wire        str_sink_tlast, str_sink_tvalid, str_sink_tready, str_src_tlast, str_src_tvalid, str_src_tready;

  wire [15:0] src_sid;
  wire [15:0] next_dst_sid, resp_out_dst_sid;
  wire [15:0] resp_in_dst_sid;
  wire eob_tag;

  wire        clear_tx_seqnum;



  noc_shell #(
    .NOC_ID(NOC_ID),
    .STR_SINK_FIFOSIZE(STR_SINK_FIFOSIZE))
  noc_shell (
    .bus_clk(bus_clk), .bus_rst(bus_rst),
    .i_tdata(i_tdata), .i_tlast(i_tlast), .i_tvalid(i_tvalid), .i_tready(i_tready),
    .o_tdata(o_tdata), .o_tlast(o_tlast), .o_tvalid(o_tvalid), .o_tready(o_tready),
    // Computer Engine Clock Domain
    .clk(ce_clk), .reset(ce_rst),
    // Control Sink
    .set_data(set_data), .set_addr(set_addr), .set_stb(set_stb),
    .rb_stb(1'b1), .rb_data(rb_data), .rb_addr(rb_addr),
    // Control Source
    .cmdout_tdata(cmdout_tdata), .cmdout_tlast(cmdout_tlast), .cmdout_tvalid(cmdout_tvalid), .cmdout_tready(cmdout_tready),
    .ackin_tdata(ackin_tdata), .ackin_tlast(ackin_tlast), .ackin_tvalid(ackin_tvalid), .ackin_tready(ackin_tready),
    // Stream Sink
    .str_sink_tdata(str_sink_tdata), .str_sink_tlast(str_sink_tlast), .str_sink_tvalid(str_sink_tvalid), .str_sink_tready(str_sink_tready),
    // Stream Source
    .str_src_tdata(str_src_tdata), .str_src_tlast(str_src_tlast), .str_src_tvalid(str_src_tvalid), .str_src_tready(str_src_tready),
    // Stream IDs set by host
    .src_sid(src_sid),                   // SID of this block
    .next_dst_sid(next_dst_sid),         // Next destination SID
    .resp_in_dst_sid(resp_in_dst_sid),   // Response destination SID for input stream responses / errors
    .resp_out_dst_sid(resp_out_dst_sid), // Response destination SID for output stream responses / errors
    // Misc
    .vita_time('d0), .clear_tx_seqnum(clear_tx_seqnum),
    .debug(debug));

  ////////////////////////////////////////////////////////////
  //
  // AXI Wrapper
  // Convert RFNoC Shell interface into AXI stream interface
  //
  ////////////////////////////////////////////////////////////
  wire [31:0] m_axis_data_tdata;
  wire        m_axis_data_tlast;
  wire        m_axis_data_tvalid;
  wire        m_axis_data_tready;
  wire [127:0] m_axis_data_tuser;

  wire [31:0] s_axis_data_tdata;
  wire        s_axis_data_tlast;
  wire        s_axis_data_tvalid;
  wire        s_axis_data_tready;
  wire [127:0] s_axis_data_tuser;


  // assign s_axis_data_tuser = {3'b000, eob_tag & s_axis_data_tlast, 12'd0, 16'd0, m_axis_data_tuser[79:64], next_dst_sid, 64'd0};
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
    .m_axis_data_tdata(m_axis_data_tdata),
    .m_axis_data_tlast(m_axis_data_tlast),
    .m_axis_data_tvalid(m_axis_data_tvalid),
    .m_axis_data_tready(m_axis_data_tready),
    .m_axis_data_tuser(m_axis_data_tuser),
    .s_axis_data_tdata(s_axis_data_tdata),
    .s_axis_data_tlast(s_axis_data_tlast),
    .s_axis_data_tvalid(s_axis_data_tvalid),
    .s_axis_data_tready(s_axis_data_tready),
    .s_axis_data_tuser(s_axis_data_tuser),
    .m_axis_config_tdata(),
    .m_axis_config_tlast(),
    .m_axis_config_tvalid(),
    .m_axis_config_tready(),
    .m_axis_pkt_len_tdata(),
    .m_axis_pkt_len_tvalid(),
    .m_axis_pkt_len_tready());

  ////////////////////////////////////////////////////////////
  //
  // User code
  //
  ////////////////////////////////////////////////////////////
  // NoC Shell registers 0 - 127,
  // User register address space starts at 128
  localparam SR_USER_REG_BASE = 128;
  localparam RB_NUM_TAPS = 128;
  localparam SR_FFT_SIZE = 129;
  localparam RB_FFT_SIZE = 129;
  localparam SR_AVG_LEN = 130;
  localparam RB_AVG_LEN = 130;
  localparam SR_RELOAD = 131;
  localparam SR_RELOAD_LAST = 132;
  localparam SR_MASK_RELOAD = 133;
  localparam SR_MASK_RELOAD_LAST = 134;
  localparam SR_PKT_SIZE = 135;
  localparam RB_PKT_SIZE = 135;

  // Core constants
  localparam RB_FFT_MAX = 137;
  localparam RB_PFB_MSB = 138;
  localparam RB_FIL_K = 139;
  localparam RB_FIL_OFFSET = 140;
  localparam RB_OVERFLOW = 141;   // sticky output-FIFO overflow (per instance)

  // v4.4 activity-gated streaming (FROZEN_DESIGN_v4.md section D). Local only.
  localparam SR_THRESH_T   = 137;  // [15:0] 8.8 linear power ratio, reset 2033 = 9.0 dB
  localparam SR_FCAP       = 138;  // [4:0]  frames per packet cap, reset 22
  localparam SR_SOFT_RESET = 139;  // any write: reset core + detector + gate assembly, epoch+1
  localparam SR_WIN_HALF   = 140;  // [11:0] floor half window in ticks, reset 818 = 1.0 s
  localparam RB_STATUS      = 131; // {epoch, seq, flags, 3'd0, occupancy, mask_open, det_mask}
  localparam RB_FRAME_COUNT = 134; // gate frame counter (liveness when nothing streams)
  localparam RB_INST_ID     = 136; // INST_ID, so the host can verify the antenna mapping
  localparam [63:0] INST_ID64 = INST_ID;  // explicit width: no sign extension of the integer

  // Control Source Unused
  assign cmdout_tdata  = 64'd0;
  assign cmdout_tlast  = 1'b0;
  assign cmdout_tvalid = 1'b0;
  assign ackin_tready  = 1'b1;

  wire [31:0] m_axis_reload_tdata;
  wire        m_axis_reload_tvalid;
  wire  m_axis_reload_tready;
    //(* keep = “true”, dont_touch = “true”, mark_debug = “true” *)
  wire m_axis_reload_tlast;
  
  wire [31:0] m_axis_select_tdata;
  wire        m_axis_select_tvalid;
  wire  m_axis_select_tready;
    //(* keep = "true", dont_touch = "true", mark_debug = "true" *)
  wire m_axis_select_tlast;
  
  wire [31:0] FFT_MAX;
  wire [31:0] NUM_TAPS;
  wire [31:0] PFB_MSB;
  wire [31:0] FIL_K;  // QVEC == unsigned(32, 24)
  wire [31:0] FIL_OFFSET; // QVEC == unsigned(32, 24)

  wire [15:0] payload_length;
  cvita_hdr_encoder cvita_hdr_encoder (
   .pkt_type(2'd0), .eob(1'b0), .has_time(1'b0),
   .seqnum(12'd0), .payload_length(payload_length), .dst_sid(next_dst_sid), .src_sid(src_sid),
   .vita_time(64'd0),
   .header(s_axis_data_tuser));

   setting_reg #(.my_addr(SR_PKT_SIZE), .awidth(8), .width(16), .at_reset(352))   // 16*22 records; matches the hardwired core
   set_payload_length_inst (
   .clk(ce_clk), .rst(ce_rst),
   .strobe(set_stb), .addr(set_addr), .in(set_data), .out(payload_length), .changed());

  // Settings registers
  //
  // - The settings register bus is a simple strobed interface.
  // - Transactions include both a write and a readback.
  // - The write occurs when set_stb is asserted.
  //   The settings register with the address matching set_addr will
  //   be loaded with the data on set_data.
  // - Readback occurs when rb_stb is asserted. The read back strobe
  //   must assert at least one clock cycle after set_stb asserts /
  //   rb_stb is ignored if asserted on the same clock cycle of set_stb.
  //   Example valid and invalid timing:
  //              __    __    __    __
  //   clk     __|  |__|  |__|  |__|  |__
  //               _____
  //   set_stb ___|     |________________
  //                     _____
  //   rb_stb  _________|     |__________     (Valid)
  //                           _____
  //   rb_stb  _______________|     |____     (Valid)
  //           __________________________
  //   rb_stb                                 (Valid if readback data is a constant)
  //               _____
  //   rb_stb  ___|     |________________     (Invalid / ignored, same cycle as set_stb)
  //
  // Readback registers
  // rb_stb set to 1'b1 on NoC Shell
  wire [11:0] fft_size;
  wire overflow_sticky;   // latched high if the gated output FIFO ever overflowed

  // v4.4 controls and status
  wire [15:0] thr_t;
  wire  [4:0] fcap;
  wire [11:0] win_half;
  wire        soft_reset, soft_reset_wr;
  reg   [7:0] epoch;
  wire [15:0] det_mask, gate_mask_open;
  wire  [4:0] det_occupancy;
  wire  [7:0] gate_seq, gate_flags;
  wire [31:0] frame_count;

  setting_reg #(.my_addr(SR_THRESH_T), .awidth(8), .width(16), .at_reset(2033))
  set_thresh_t (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr),
                .in(set_data), .out(thr_t), .changed());
  setting_reg #(.my_addr(SR_FCAP), .awidth(8), .width(5), .at_reset(22))
  set_fcap (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr),
            .in(set_data), .out(fcap), .changed());
  setting_reg #(.my_addr(SR_WIN_HALF), .awidth(8), .width(12), .at_reset(818))
  set_win_half (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr),
                .in(set_data), .out(win_half), .changed());
  // SOFT_RESET: 'changed' is a 1-cycle pulse on every write, whatever the data.
  setting_reg #(.my_addr(SR_SOFT_RESET), .awidth(8), .width(1), .at_reset(0))
  set_soft_reset (.clk(ce_clk), .rst(ce_rst), .strobe(set_stb), .addr(set_addr),
                  .in(set_data), .out(), .changed(soft_reset_wr));
  // GATING=0 has no packet buffer: a mid-packet core reset would leave an un-terminated
  // packet in the output FIFO (oversize CHDR), so the soft reset exists only with GATING=1.
  assign soft_reset = (GATING != 0) & soft_reset_wr;

  always @(posedge ce_clk)
    if (ce_rst)          epoch <= 8'd0;
    else if (soft_reset) epoch <= epoch + 8'd1;
  always @(posedge ce_clk) begin
    case(rb_addr)
      RB_NUM_TAPS : rb_data <= {NUM_TAPS};
      RB_FFT_MAX : rb_data <= {FFT_MAX};
      RB_PFB_MSB : rb_data <= {PFB_MSB};
      RB_FIL_K : rb_data <= {FIL_K};
      RB_FIL_OFFSET : rb_data <= {FIL_OFFSET};
      RB_FFT_SIZE : rb_data <= {20'd0, fft_size};
      RB_AVG_LEN : rb_data <= 64'd0;   // v4.4: avg_len tied 0 in chan_top (D1)
      RB_PKT_SIZE : rb_data <= {16'd0, payload_length};
      // v4.5: any fault, all must stay 0: output-FIFO overflow, gate packet discarded
      // (flag [3]), downselect / circ_buffer ever stalled (flag [4]). Detail in RB 131.
      RB_OVERFLOW : rb_data <= {63'd0, overflow_sticky | gate_flags[3] | gate_flags[4]};
      RB_STATUS : rb_data <= {epoch, gate_seq, gate_flags, 3'd0, det_occupancy,
                              gate_mask_open, det_mask};
      RB_FRAME_COUNT : rb_data <= {32'd0, frame_count};
      RB_INST_ID : rb_data <= INST_ID64;
      default : rb_data <= 64'h0BADC0DE0BADC0DE;
    endcase
  end


  /* Channelizer top level instantiation */

// FFT Size Register
//
axi_setting_reg #(
    .ADDR(SR_FFT_SIZE),
    .WIDTH(12))
set_fft_size (
    .clk(ce_clk),
    .reset(ce_rst),
    .set_stb(set_stb),
    .set_addr(set_addr),
    .set_data(set_data),
    .error_stb(),
    .o_tdata(fft_size),
    .o_tlast(),
    .o_tvalid(),
    .o_tready(1'b1)
);

// Average Length register: REMOVED in v4.4 -- avg_len is tied to 0 inside chan_top (D1),
// so a host write to SR_AVG_LEN (130) has no effect and RB_AVG_LEN reads 0.

// FIR filter coefficient reload bus
// (see Xilinx FIR Filter Compiler documentation)
axi_setting_reg #(
  .ADDR(SR_RELOAD),
  .USE_ADDR_LAST(1),
  .ADDR_LAST(SR_RELOAD_LAST),
  .WIDTH(32),
  .USE_FIFO(1),
  .FIFO_SIZE(7))
set_coeff (
  .clk(ce_clk),
  .reset(ce_rst),
  .set_stb(set_stb),
  .set_addr(set_addr),
  .set_data(set_data),
  .o_tdata(m_axis_reload_tdata),
  .o_tlast(m_axis_reload_tlast),
  .o_tvalid(m_axis_reload_tvalid),
  .o_tready(m_axis_reload_tready));

// Mask reload bus
// (see Xilinx FIR Filter Compiler documentation)
axi_setting_reg #(
  .ADDR(SR_MASK_RELOAD),
  .USE_ADDR_LAST(1),
  .ADDR_LAST(SR_MASK_RELOAD_LAST),
  .WIDTH(32),
  .USE_FIFO(1),
  .FIFO_SIZE(7))
set_mask (
  .clk(ce_clk),
  .reset(ce_rst),
  .set_stb(set_stb),
  .set_addr(set_addr),
  .set_data(set_data),
  .o_tdata(m_axis_select_tdata),
  .o_tlast(m_axis_select_tlast),
  .o_tvalid(m_axis_select_tvalid),
  .o_tready(m_axis_select_tready));

chan_top_2x_gated #(
    .GATING(GATING),
    .INST_ID(INST_ID))
channelizer_top
(
    .clk(ce_clk),
    .sync_reset(ce_rst),
    .soft_reset(soft_reset),
    .thr_t(thr_t),
    .fcap(fcap),
    .win_half(win_half),
    .epoch(epoch),
    .det_mask(det_mask),
    .det_occupancy(det_occupancy),
    .gate_mask_open(gate_mask_open),
    .gate_seq(gate_seq),
    .gate_flags(gate_flags),
    .frame_count(frame_count),

    .fft_size(fft_size),
    .avg_len(9'd0),
    .eob_tag(eob_tag),
    .payload_length(payload_length),

    .s_axis_tdata(m_axis_data_tdata),
    .s_axis_tvalid(m_axis_data_tvalid),
    .s_axis_tready(m_axis_data_tready),

    .s_axis_reload_tdata(m_axis_reload_tdata),
    .s_axis_reload_tlast(m_axis_reload_tlast),
    .s_axis_reload_tvalid(m_axis_reload_tvalid),
    .s_axis_reload_tready(m_axis_reload_tready),

    // CORE_CONSTANTS
    .FFT_MAX(FFT_MAX),
    .NUM_TAPS(NUM_TAPS),
    .PFB_MSB(PFB_MSB),
    .FIL_K(FIL_K), // QVEC == unsigned(32, 24)
    .FIL_OFFSET(FIL_OFFSET), // QVEC == unsigned(32, 24)
    .overflow_sticky(overflow_sticky),

    // down selection FIFO interface
    .s_axis_select_tvalid(m_axis_select_tvalid),
    .s_axis_select_tdata(m_axis_select_tdata),
    .s_axis_select_tlast(m_axis_select_tlast),
    .s_axis_select_tready(m_axis_select_tready),

    .m_axis_tdata(s_axis_data_tdata),
    .m_axis_tuser(),
    .m_axis_tvalid(s_axis_data_tvalid),
    .m_axis_tlast(s_axis_data_tlast),
    .m_axis_tready(s_axis_data_tready)
);

endmodule
