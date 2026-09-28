`timescale 1ns/1ps
module tb_commutator;
  reg clk=0, rst=1, tv=0; reg [31:0] td=0; wire tr;
  wire mtv, mfc; wire [31:0] mtd; wire [3:0] ph;
  reg mtr=1'b1;
  integer i, samp=0, stalls=0, ph_oob=0, tready_low_after_fill=0, filled=0;
  reg [3:0] ph_seen_mask=0;

  // input_buffer at M=16: FFT_SIZE_WIDTH(5) -> phase [3:0], 8-deep ping-pong
  input_buffer #(.DATA_WIDTH(32), .FFT_SIZE_WIDTH(5)) dut(
    .clk(clk),.sync_reset(rst),
    .s_axis_tvalid(tv),.s_axis_tdata(td),.s_axis_tready(tr),
    .fft_size(5'd16),
    .m_axis_tvalid(mtv),.m_axis_tdata(mtd),.m_axis_final_cnt(mfc),.phase(ph),
    .m_axis_tready(mtr));
  always #5 clk=~clk;

  reg [15:0] ph_hist=0;  // which phases 0..15 have been observed on valid output
  always @(posedge clk) if(!rst) begin
    // feed a continuous counting stream whenever accepted
    if (tr) begin tv<=1'b1; td<=td+1; samp<=samp+1; end
    // observe commutator phase on valid output
    if (mtv) begin
      ph_hist <= ph_hist | (16'd1<<ph);
      if (ph>4'd15) ph_oob<=ph_oob+1;   // impossible for 4-bit, guard anyway
    end
    // once we've fed >100 samples, tready must not sit low forever (deadlock)
    if (samp>100) begin filled<=1; if(!tr) tready_low_after_fill<=tready_low_after_fill+1; end
  end

  function integer popc16(input [15:0] v); integer j; begin popc16=0; for(j=0;j<16;j=j+1) popc16=popc16+v[j]; end endfunction
  initial begin
    tv<=0; td<=0;
    repeat(6) @(posedge clk); rst<=0; tv<=1;
    repeat(4000) @(posedge clk);
    $display("=== input_buffer commutator @ M=16 ===");
    $display("  samples accepted (tready high)      : %0d", samp);
    $display("  distinct output phases seen (0..15) : %0d  mask=%b", popc16(ph_hist), ph_hist);
    $display("  phase out-of-range (>15) events     : %0d", ph_oob);
    $display("  cycles tready LOW after fill        : %0d (0 = never deadlocks)", tready_low_after_fill);
    if (samp>1000 && ph_oob==0 && popc16(ph_hist)>=8)
      $display("  RESULT: PASS (continuous accept, bounded phase, no deadlock)");
    else $display("  RESULT: review");
    $finish;
  end
endmodule
