`timescale 1ns / 1ps
// v6 block 4 -- DET4: v6_chan_activity_det at M = 4 on scenario stimuli (model/gen_det4_stim.py), the M = 4 version of
// the v5 unit test: one record every 2 clocks, FPT frames per tick (default 120 = the same 960 clocks per tick as the
// v5 test). Log: "<tick> <mask hex> <occupancy>" at every mask_update (model/chk_det4.py reads it).
module tb_det4;
reg clk = 0, rst = 1;
always #2.5 clk = ~clk;
integer FPT, CYC_PER_TICK;               // no declaration initialiser (races with the initial block)
reg valid = 0; reg [31:0] data = 0; reg [23:0] user = 0; reg [15:0] thr = 16'd2033;
reg tick = 0; integer cyc = 0, tickn = 0, fdi, fdo, r, d, e, c, t, phase = 0, nupd = 0;
reg [8*256-1:0] stim, outf;
wire [3:0] mask; wire [2:0] occ; wire upd;
v6_chan_activity_det #(.M(4)) dut (.clk(clk), .rst(rst), .tick(tick), .s_valid(valid), .s_data(data), .s_user(user),
  .thr_t(thr), .win_half(12'd818), .mask(mask), .occupancy(occ), .mask_update(upd));
initial begin
  if (!$value$plusargs("STIM=%s", stim)) stim = "det4_stim.txt";
  if (!$value$plusargs("OUT=%s", outf)) outf = "det4_out.txt";
  FPT = 120;
  if ($value$plusargs("FPT=%d", FPT)) ;
  CYC_PER_TICK = FPT * 4 * 2;
  fdi = $fopen(stim, "r"); fdo = $fopen(outf, "w");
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
    if (r != 4) begin $display("DET4 SUMMARY cycles %0d ticks %0d updates %0d", cyc, tickn, nupd); $fclose(fdo); $finish; end
    valid <= 1'b1; data <= d; user <= {3'd0, e[4:0], 14'd0, c[1:0]}; thr <= t[15:0];
  end
  if (upd) begin $fwrite(fdo, "%0d %h %0d\n", tickn, mask, occ); nupd = nupd + 1; end
end
endmodule
