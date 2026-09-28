`timescale 1ns/1ps
// Lean verification TB: measures output-records / input-samples (2x vs 1x)
// and dumps output for offset analysis. Baked ROM taps (reload=0), downselect
// default all-pass (no mask load), tready=1 (no throttle).
module rate_tb;
  localparam stimulus    = "/home/avgarde/MyAV/sig_ch6_tb.bin";
  localparam output_file = "/tmp/throttle_out.bin";
  integer input_descr, output_descr;
  initial begin input_descr=$fopen(stimulus,"rb"); output_descr=$fopen(output_file,"wb"); end

  reg clk=0, sync_reset=0; always #2.5 clk=~clk;
  wire s_axis_tvalid, s_axis_tready;
  wire [31:0] s_axis_tdata;
  wire m_axis_tvalid; wire [31:0] m_axis_tdata; wire [23:0] m_axis_tuser; wire m_axis_tlast;
  wire eob_tag, s_axis_reload_tready, s_axis_select_tready;
  wire [31:0] FFT_MAX,NUM_TAPS,PFB_MSB,FIL_K,FIL_OFFSET;
  reg data_enable=0;
  reg [63:0] in_count=0, out_count=0;
  reg [63:0] rec;
  reg flow_ctrl=0;
  initial forever begin #50 flow_ctrl=1; #100 flow_ctrl=0; end

  initial begin #10 sync_reset=1; #100 sync_reset=0; #2000 data_enable=1; end

  grc_word_reader #(.NUM_BYTES(4),.FRAME_SIZE(1024)) u_rd(
    .clk(clk),.sync_reset(sync_reset),.enable_i(data_enable),.fd(input_descr),
    .valid_o(s_axis_tvalid),.word_o(s_axis_tdata),.buffer_end_o(),.len_o(),.word_cnt(),
    .ready_i(s_axis_tready));

  chan_top_2x_2048M_16iw_16ow_32tps u_dut(
    .clk(clk),.sync_reset(sync_reset),
    .s_axis_tvalid(s_axis_tvalid),.s_axis_tdata(s_axis_tdata),.s_axis_tready(s_axis_tready),
    .s_axis_reload_tvalid(1'b0),.s_axis_reload_tdata(32'd0),.s_axis_reload_tlast(1'b0),.s_axis_reload_tready(s_axis_reload_tready),
    .s_axis_select_tvalid(1'b0),.s_axis_select_tdata(32'd0),.s_axis_select_tlast(1'b0),.s_axis_select_tready(s_axis_select_tready),
    .fft_size(12'd16),.avg_len(9'd128),.payload_length(16'd352),.eob_tag(eob_tag),
    .FFT_MAX(FFT_MAX),.NUM_TAPS(NUM_TAPS),.PFB_MSB(PFB_MSB),.FIL_K(FIL_K),.FIL_OFFSET(FIL_OFFSET),
    .m_axis_tvalid(m_axis_tvalid),.m_axis_tdata(m_axis_tdata),.m_axis_tuser(m_axis_tuser),
    .m_axis_tlast(m_axis_tlast),.m_axis_tready(flow_ctrl));

  always @(posedge clk) if(!sync_reset && data_enable) begin
    if(s_axis_tvalid && s_axis_tready) in_count<=in_count+1;
    if(m_axis_tvalid && flow_ctrl) begin
      out_count<=out_count+1;
      rec = {7'd0, m_axis_tlast, m_axis_tuser, m_axis_tdata};
      $fwrite(output_descr,"%c%c%c%c%c%c%c%c",
        rec[63:56],rec[55:48],rec[47:40],rec[39:32],rec[31:24],rec[23:16],rec[15:8],rec[7:0]);
    end
  end

  initial begin
    #40000;
    $display("=== RATE MEASUREMENT (my optimized 1:16 core) ===");
    $display("  input samples accepted : %0d", in_count);
    $display("  output records         : %0d", out_count);
    if(in_count>0) $display("  out/in ratio           : %f  (2.0=2x, 1.0=1x)", $itor(out_count)/$itor(in_count));
    $fclose(output_descr); $finish;
  end
endmodule
