// Scenario unit test for chan_activity_det v4.4. One record every 2 cycles, 30 frames per tick.
`timescale 1ns/1ps
module tb_det_unit #(parameter STIM = "det_stim.txt", parameter OUTF = "det_out.txt");
reg clk = 0, rst = 1;
always #2.5 clk = ~clk;
localparam FPT = 30, CYC_PER_TICK = FPT * 16 * 2;
reg valid = 0; reg [31:0] data; reg [23:0] user; reg [15:0] thr = 16'd2033;
reg tick = 0; integer cyc = 0, tickn = 0, fdi, fdo, r, d, e, c, t, phase = 0;
wire [15:0] mask; wire [4:0] occ; wire upd;
chan_activity_det dut (.clk(clk), .rst(rst), .tick(tick), .s_valid(valid), .s_data(data),
  .s_user(user), .thr_t(thr), .win_half(12'd818), .mask(mask), .occupancy(occ), .mask_update(upd));
initial begin
  fdi = $fopen(STIM, "r"); fdo = $fopen(OUTF, "w");
  repeat (20) @(posedge clk); rst <= 0;
end
always @(posedge clk) if (!rst) begin
  cyc <= cyc + 1;
  tick <= ((cyc % CYC_PER_TICK) == CYC_PER_TICK - 1);
  if (tick) tickn <= tickn + 1;
  phase <= ~phase;
  valid <= 1'b0;
  if (phase == 0) begin
    r = $fscanf(fdi, "%h %h %h %h\n", d, e, c, t);
    if (r != 4) begin $display("DET UNIT done ticks=%0d", tickn); $fclose(fdo); $finish; end
    valid <= 1'b1; data <= d; user <= {3'd0, e[4:0], 12'd0, c[3:0]}; thr <= t[15:0];
  end
  if (upd) $fwrite(fdo, "%0d %h %0d\n", tickn, mask, occ);
end
endmodule
