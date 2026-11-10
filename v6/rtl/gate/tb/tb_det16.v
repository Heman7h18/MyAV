`timescale 1ns / 1ps
// v6 block 4 -- DET16: v6_chan_activity_det at M = 16 next to the UNMODIFIED v5 chan_activity_det, same inputs every
// clock (the v5 unit-test stimuli H / L / Q, optimization_scripts/v4_gating/gen_det_stim.py, one record every 2
// clocks, 30 frames per tick). Every clock the two modules' mask, occupancy and mask_update are compared.
// Plusargs: STIM, OUT (the v5 checker's tick/mask log, from the v6 module).
module tb_det16;
reg clk = 0, rst = 1;
always #2.5 clk = ~clk;
localparam FPT = 30, CYC_PER_TICK = FPT * 16 * 2;
reg valid = 0; reg [31:0] data = 0; reg [23:0] user = 0; reg [15:0] thr = 16'd2033;
reg tick = 0; integer cyc = 0, tickn = 0, fdi, fdo, r, d, e, c, t, phase = 0, nupd = 0, nmis = 0, nchg = 0;
reg [8*256-1:0] stim, outf;
wire [15:0] mask5, mask6; wire [4:0] occ5, occ6; wire upd5, upd6;
chan_activity_det v5 (.clk(clk), .rst(rst), .tick(tick), .s_valid(valid), .s_data(data), .s_user(user), .thr_t(thr),
  .win_half(12'd818), .mask(mask5), .occupancy(occ5), .mask_update(upd5));
v6_chan_activity_det #(.M(16)) v6 (.clk(clk), .rst(rst), .tick(tick), .s_valid(valid), .s_data(data), .s_user(user),
  .thr_t(thr), .win_half(12'd818), .mask(mask6), .occupancy(occ6), .mask_update(upd6));
reg [15:0] lastm = 0;
initial begin
  if (!$value$plusargs("STIM=%s", stim)) stim = "det_stim.txt";
  if (!$value$plusargs("OUT=%s", outf)) outf = "det_out.txt";
  fdi = $fopen(stim, "r"); fdo = $fopen(outf, "w");
  repeat (20) @(posedge clk); rst <= 0;
end
always @(posedge clk) begin
  if ({mask5, occ5, upd5} !== {mask6, occ6, upd6}) begin
    if (nmis < 5) $display("DET16 MISMATCH cyc %0d v5 %h %0d %b v6 %h %0d %b", cyc, mask5, occ5, upd5, mask6, occ6, upd6);
    nmis = nmis + 1;
  end
  if (!rst) begin
    cyc <= cyc + 1;
    tick <= ((cyc % CYC_PER_TICK) == CYC_PER_TICK - 1);
    if (tick) tickn <= tickn + 1;
    phase <= ~phase;
    valid <= 1'b0;
    if (phase == 0) begin
      r = $fscanf(fdi, "%h %h %h %h\n", d, e, c, t);
      if (r != 4) begin
        $display("DET16 SUMMARY cycles %0d ticks %0d updates %0d mask_changes %0d mismatches %0d", cyc, tickn, nupd, nchg, nmis);
        $fclose(fdo); $finish;
      end
      valid <= 1'b1; data <= d; user <= {3'd0, e[4:0], 12'd0, c[3:0]}; thr <= t[15:0];
    end
    if (upd6) begin
      $fwrite(fdo, "%0d %h %0d\n", tickn, mask6, occ6); nupd = nupd + 1;
      if (mask6 != lastm) nchg = nchg + 1; lastm = mask6;
    end
  end
end
endmodule
