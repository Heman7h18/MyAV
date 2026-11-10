`timescale 1ns / 1ps
// v6 block 4 -- comparison only: the UNMODIFIED v5 1:16 core (chan_top_2x_2048M_16iw_16ow_32tps, GATING = 1, v5 detector
// + gate, xfft IP) on a hard-switched tone at a 16-channel centre, same shortened detector timing as tb_core_gated
// (TICK_LOG2 9, HANG_TICKS 4, win_half 64). Logs "<samples sent> <det_mask hex>" at every change. Plusargs STIM NS MLOG.
module tb_v5_onset;
reg clk = 0;
always #2.3335 clk = ~clk;
reg sync_reset = 1, hard_reset = 1;
reg in_valid = 0; reg [31:0] in_data = 0; wire in_ready;
wire m_valid, m_last; wire [31:0] m_data; wire [23:0] m_user; wire [15:0] det_mask;
chan_top_2x_2048M_16iw_16ow_32tps #(.GATING(1), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256)) dut (
    .clk(clk), .sync_reset(sync_reset), .hard_reset(hard_reset),
    .s_axis_tvalid(in_valid), .s_axis_tdata(in_data), .s_axis_tready(in_ready),
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(),
    .s_axis_select_tvalid(1'b0), .s_axis_select_tdata(32'd0), .s_axis_select_tlast(1'b0), .s_axis_select_tready(),
    .fft_size(12'd16), .avg_len(9'd0), .payload_length(16'd352), .eob_tag(),
    .FFT_MAX(), .NUM_TAPS(), .PFB_MSB(), .FIL_K(), .FIL_OFFSET(),
    .thr_t(16'd2033), .fcap(5'd22), .win_half(12'd64), .epoch(8'd0), .det_mask(det_mask), .det_occupancy(),
    .gate_mask_open(), .gate_seq(), .gate_flags(), .frame_count(), .gate_hold(),
    .m_axis_tvalid(m_valid), .m_axis_tdata(m_data), .m_axis_tuser(m_user), .m_axis_tlast(m_last), .m_axis_tready(1'b1));
integer NS, cyc = 0, sent = 0, fm, cc = 0;
reg [31:0] mem [0:65535]; reg [8*256-1:0] stimf, mlogf; reg [15:0] last = 16'hFFFF;
initial begin
  if (!$value$plusargs("STIM=%s", stimf)) stimf = "v5onset.hex";
  if (!$value$plusargs("MLOG=%s", mlogf)) mlogf = "mask.txt";
  NS = 37000;
  if ($value$plusargs("NS=%d", NS)) ;
  $readmemh(stimf, mem, 0, NS - 1); fm = $fopen(mlogf, "w");
end
always @(posedge clk) begin
  cyc <= cyc + 1;
  if (cyc == 10) begin sync_reset <= 1'b0; hard_reset <= 1'b0; end
  if (in_valid && in_ready) sent <= sent + 1;
  if (cyc < 1000 || sent >= NS) in_valid <= 1'b0;
  else if (in_valid && !in_ready) ;
  else begin
    in_valid <= 1'b0;
    if (cc == 0) cc <= 1;
    else begin cc <= 0; in_valid <= 1'b1; in_data <= mem[sent + (in_valid && in_ready ? 1 : 0)]; end
  end
  if (det_mask != last) begin $fwrite(fm, "%0d %h\n", sent, det_mask); last <= det_mask; end
  if (sent >= NS && cyc > 200) begin $display("V5ONSET done sent %0d", sent); $fclose(fm); $finish; end
end
endmodule
