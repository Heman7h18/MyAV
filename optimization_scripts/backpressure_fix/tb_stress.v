// Hardened stress testbench for chan_top_2x (1:16).
//
// Fixes three weaknesses of the shipped TB + my earlier checking:
//   1. Capture is a CLOCKED AXI monitor -- it records a beat if and only if
//      (m_axis_tvalid && m_axis_tready) at a posedge.  No buffered array, no
//      combinational $fwrite, so the grc_word_writer copy-race cannot corrupt
//      or duplicate records.
//   2. Transfer ACCOUNTING on both ports, so whole-frame loss is visible.
//      A dropped 16-record frame keeps the round-robin perfect and is
//      invisible to an index check -- in_count/out_count catches it.
//   3. Selectable backpressure pattern, clock-synchronous, so the same core
//      can be swept over always-ready / duty / random / bursty tready.
//
// BP_MODE: 0 = always ready (lean)
//          1 = 2/3 duty   (20 high / 10 low)  -- the shipped TB pattern
//          2 = 1/2 duty   (8 high / 8 low)
//          3 = pseudo-random (LFSR, ~50%)
//          4 = bursty     (128 high / 64 low)

`timescale 1ns/1ps

module tb_stress #(
    parameter BP_MODE   = 1,
    parameter RUN_NS    = 600000
)();

function integer clog2;
  input integer x;
  begin
    if (x<=0) clog2 = -1; else clog2 = 0;
    x = x - 1;
    while (x>0) begin clog2 = clog2 + 1; x = x >> 1; end
  end
endfunction

localparam stimulus    = "/home/avgarde/MyAV/sig_ch6_tb.bin";
localparam mask_file   = "/home/avgarde/MyAV/M_2048_mask.bin";
localparam output_file = "/home/avgarde/MyAV/chan_results_stress.bin";

integer input_descr, mask_descr, output_descr;
initial begin
    input_descr  = $fopen(stimulus, "rb");
    mask_descr   = $fopen(mask_file, "rb");
    output_descr = $fopen(output_file, "wb");
end

reg clk = 1'b0;
reg sync_reset = 1'b0;
always #2.5 clk <= ~clk;

wire s_axis_tvalid, s_axis_tready;
wire m_axis_tvalid;
wire [23:0] m_axis_tuser;
wire [31:0] m_axis_tdata;
wire m_axis_tlast;
wire [31:0] s_axis_tdata;
wire eob_tag;
reg  data_enable = 1'b0;

wire s_axis_select_tvalid, s_axis_select_tlast, s_axis_select_tready;
wire [31:0] s_axis_select_tdata;
wire s_axis_reload_tready;
wire [31:0] FFT_MAX, NUM_TAPS, PFB_MSB, FIL_K, FIL_OFFSET;
wire ovf;

initial begin
  #10  sync_reset = 1'b1;
  #100 sync_reset = 1'b0;
end
initial begin
  #90000 data_enable = 1'b1;   // 90 us: let taps/mask settle (as shipped TB)
end

// ---------------- clock-synchronous backpressure generator ----------------
reg  m_axis_tready;
reg [15:0] bp_cnt;
reg [15:0] lfsr = 16'hACE1;
always @(posedge clk) begin
    if (sync_reset) begin
        bp_cnt <= 16'd0;
        lfsr   <= 16'hACE1;
        m_axis_tready <= 1'b1;
    end else begin
        lfsr <= {lfsr[14:0], lfsr[15]^lfsr[13]^lfsr[12]^lfsr[10]};
        bp_cnt <= bp_cnt + 1'b1;
        case (BP_MODE)
          0: m_axis_tready <= 1'b1;
          1: begin if (bp_cnt == 16'd29) bp_cnt <= 16'd0;
                   m_axis_tready <= (bp_cnt < 16'd20); end     // 20/30 = 2/3
          2: m_axis_tready <= ~bp_cnt[3];                      // 8 on / 8 off
          3: m_axis_tready <= lfsr[0];                         // ~50% random
          4: begin if (bp_cnt == 16'd191) bp_cnt <= 16'd0;
                   m_axis_tready <= (bp_cnt < 16'd128); end    // 128 on / 64 off
          default: m_axis_tready <= 1'b1;
        endcase
    end
end

grc_word_reader #(.NUM_BYTES(4), .FRAME_SIZE(1024))
u_data_reader (
  .clk(clk), .sync_reset(sync_reset), .enable_i(data_enable),
  .fd(input_descr), .valid_o(s_axis_tvalid), .word_o(s_axis_tdata),
  .buffer_end_o(), .len_o(), .word_cnt(), .ready_i(s_axis_tready));

grc_word_reader #(.NUM_BYTES(4), .FRAME_SIZE(64))
u_mask_reader (
  .clk(clk), .sync_reset(sync_reset), .enable_i(1'b1),
  .fd(mask_descr), .valid_o(s_axis_select_tvalid), .word_o(s_axis_select_tdata),
  .buffer_end_o(s_axis_select_tlast), .len_o(), .word_cnt(),
  .ready_i(s_axis_select_tready));

chan_top_2x_gated u_dut
(
   .clk(clk), .sync_reset(sync_reset),
   .s_axis_tvalid(s_axis_tvalid), .s_axis_tdata(s_axis_tdata),
   .s_axis_tready(s_axis_tready),
   .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0),
   .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(s_axis_reload_tready),
   .s_axis_select_tvalid(s_axis_select_tvalid),
   .s_axis_select_tdata(s_axis_select_tdata),
   .s_axis_select_tlast(s_axis_select_tlast),
   .s_axis_select_tready(s_axis_select_tready),
   .fft_size(12'd16), .avg_len(9'd128), .payload_length(16'd1000),
   .eob_tag(eob_tag),
   .FFT_MAX(FFT_MAX), .NUM_TAPS(NUM_TAPS), .PFB_MSB(PFB_MSB),
   .FIL_K(FIL_K), .FIL_OFFSET(FIL_OFFSET),
   .overflow_sticky(ovf),
   .m_axis_tvalid(m_axis_tvalid), .m_axis_tdata(m_axis_tdata),
   .m_axis_tuser(m_axis_tuser), .m_axis_tlast(m_axis_tlast),
   .m_axis_tready(m_axis_tready)
);

// ---------------- clocked AXI monitor + accounting ----------------
reg [63:0] in_count  = 64'd0;
reg [63:0] out_count = 64'd0;
reg [63:0] since_tlast = 64'd0;
reg [63:0] bad_tlast = 64'd0;
reg [63:0] short_pkt = 64'd0;
reg [3:0]  exp_ch = 4'd0;
reg [63:0] rr_err = 64'd0;
wire [63:0] store_vec = {7'd0, m_axis_tlast, m_axis_tuser, m_axis_tdata};
integer b;

always @(posedge clk) begin
    if (sync_reset) begin
        in_count <= 0; out_count <= 0; since_tlast <= 0;
        exp_ch <= 0; rr_err <= 0; bad_tlast <= 0; short_pkt <= 0;
    end else begin
        if (s_axis_tvalid && s_axis_tready) in_count <= in_count + 1;
        if (m_axis_tvalid && m_axis_tready) begin
            out_count <= out_count + 1;
            // round-robin integrity on the actual transferred beats
            if (m_axis_tuser[3:0] !== exp_ch) rr_err <= rr_err + 1;
            exp_ch <= m_axis_tuser[3:0] + 4'd1;
            // packet-length integrity
            if (m_axis_tlast) begin
                // payload_length is hardwired to 352 records in chan_top.
                // What actually MATTERS is that a packet holds whole
                // 16-channel frames, else the host de-interleave loses phase.
                if (((since_tlast + 1) % 16) != 0) bad_tlast <= bad_tlast + 1;
                if (since_tlast != 64'd351) short_pkt <= short_pkt + 1;
                since_tlast <= 0;
            end else begin
                since_tlast <= since_tlast + 1;
            end
            // byte-exact big-endian record write, only on a real transfer
            for (b = 7; b >= 0; b = b - 1)
                $fwrite(output_descr, "%c", store_vec[b*8 +: 8]);
        end
    end
end

initial begin
    #(RUN_NS);
    $display("==================== STRESS SUMMARY ====================");
    $display("  BP_MODE            = %0d", BP_MODE);
    $display("  input  transfers   = %0d", in_count);
    $display("  output transfers   = %0d", out_count);
    $display("  out/in ratio       = %f", $itor(out_count)/$itor(in_count));
    $display("  round-robin errors = %0d   <-- must be 0", rr_err);
    $display("  pkt not frame-aligned = %0d   <-- must be 0 (MUST be multiple of 16)", bad_tlast);
    $display("  pkt != 352 records = %0d   (informational)", short_pkt);
    $display("  FIFO overflow      = %0b   <-- must be 0", ovf);
    $display("  FIFO peak occupancy= %0d of 512", u_dut.peak_occ);
    $display("  readback FFT_MAX=%0d NUM_TAPS=%0d", FFT_MAX, NUM_TAPS);
    $display("=======================================================");
    $fflush(output_descr);
    $fclose(output_descr);
    $finish;
end

endmodule
