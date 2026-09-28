// Exhaustive differential unit test: original exp_shifter (v3ref) vs v4, same inputs.
// Every 16-bit I (and a permutation of Q) at every BLK_EXP 0..31, avg_len = 0.
`timescale 1ns/1ps
module tb_exp_unit #(parameter MODE = 1, parameter OUTFILE = "exp_unit_out.txt");
reg clk = 0, rst = 1;
always #2.5 clk = ~clk;
localparam N = 65536*32;
reg  [31:0] idx = 0;
wire [15:0] vi = idx[15:0];
wire [15:0] vq = idx[15:0]*16'd40503 + 16'd12345;       // odd multiplier -> permutation
wire [4:0]  e  = idx[20:16];
wire [23:0] tu = {3'd0, e, 5'd0, 7'd0, idx[3:0]};       // [20:16]=BLK_EXP, [10:0]=bin
wire tvalid = !rst && (idx < N);
wire rdy_v4, rdy_ref, ov4, oref, sat;
wire [31:0] d4, dref; wire [23:0] u4, uref;
exp_shifter_2048Mmax_16iw_256avg_len #(.HEAD_ROOM(7'd2)) dut (
  .clk(clk), .sync_reset(rst), .s_axis_tvalid(tvalid), .s_axis_tdata({vi,vq}), .s_axis_tuser(tu),
  .s_axis_tlast(idx[3:0]==4'hF), .s_axis_tready(rdy_v4), .fft_size(12'd16), .avg_len(9'd0),
  .exp_mode(MODE[1:0]), .eob_tag(), .sat_event(sat),
  .m_axis_tvalid(ov4), .m_axis_tdata(d4), .m_axis_tuser(u4), .m_axis_tlast(), .m_axis_tready(1'b1));
exp_shifter_v3ref #(.HEAD_ROOM(7'd2)) ref0 (
  .clk(clk), .sync_reset(rst), .s_axis_tvalid(tvalid), .s_axis_tdata({vi,vq}), .s_axis_tuser(tu),
  .s_axis_tlast(idx[3:0]==4'hF), .s_axis_tready(rdy_ref), .fft_size(12'd16), .avg_len(9'd0),
  .eob_tag(), .m_axis_tvalid(oref), .m_axis_tdata(dref), .m_axis_tuser(uref), .m_axis_tlast(),
  .m_axis_tready(1'b1));
integer fd, nout = 0, mism = 0;
initial begin
  fd = $fopen(OUTFILE, "w");
  repeat (40) @(posedge clk); rst = 0;
end
always @(posedge clk) begin
  if (tvalid && rdy_v4) idx <= idx + 1;
  if (rdy_v4 !== rdy_ref || ov4 !== oref) mism = mism + 1;
  if (ov4) begin
    $fwrite(fd, "%h %h %h %0d\n", dref, d4, u4, sat);
    nout = nout + 1;
    if (nout == N) begin
      $display("UNIT MODE=%0d records=%0d handshake_mismatch=%0d", MODE, nout, mism);
      $fclose(fd); $finish;
    end
  end
end
initial begin #20000000; $display("UNIT TIMEOUT records=%0d", nout); $fclose(fd); $finish; end
endmodule
