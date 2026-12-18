`timescale 1ns / 1ps
// Teaching trace: one v6_resampler, rst -> step -> clear -> 8,224 tap writes -> ramp input at 1 per clock, m_ready 1.
// Logs every clock from the first input offer: control signals and outputs. Plusargs: TAPS STIM STEP OUT
module tb_trace;
reg clk = 0; always #2.3335 clk = ~clk;
reg rst = 1, clear = 0, tw_we = 0, s_valid = 0, m_ready = 1;
reg [13:0] tw_addr = 0; reg [24:0] tw_data = 0; reg [31:0] s_data = 0; reg [31:0] step;
wire s_ready, m_valid; wire [31:0] m_data;
wire sat, tw_err; wire [15:0] sat_cnt; wire [13:0] tw_cnt; wire [31:0] tw_sum;
v6_resampler u (.clk(clk), .rst(rst), .clear(clear), .step(step), .tw_we(tw_we), .tw_addr(tw_addr), .tw_data(tw_data),
  .s_valid(s_valid), .s_data(s_data), .s_ready(s_ready), .m_valid(m_valid), .m_data(m_data), .m_ready(m_ready),
  .sat(sat), .sat_cnt(sat_cnt), .tw_err(tw_err), .tw_cnt(tw_cnt), .tw_sum(tw_sum));
reg [24:0] taps [0:8223]; reg [31:0] stim [0:299];
reg [8*200-1:0] tapf, stimf, outf; integer fo, k, n = 0, cyc = 0, nout = 0, logc = 0;
initial begin
  if (!$value$plusargs("TAPS=%s", tapf)) $finish; if (!$value$plusargs("STIM=%s", stimf)) $finish;
  if (!$value$plusargs("OUT=%s", outf)) $finish; if (!$value$plusargs("STEP=%h", step)) $finish;
  $readmemh(tapf, taps); $readmemh(stimf, stim); fo = $fopen(outf, "w");
  repeat (4) @(posedge clk); rst <= 0;
  repeat (2) @(posedge clk); clear <= 1; @(posedge clk); clear <= 0;
  for (k = 0; k < 8224; k = k + 1) begin tw_we <= 1; tw_addr <= k[13:0]; tw_data <= taps[k]; @(posedge clk); end
  tw_we <= 0; repeat (3) @(posedge clk);
  $fdisplay(fo, "# tw_cnt %0d tw_sum %h tw_err %0d step %h", tw_cnt, tw_sum, tw_err, step);
  s_valid <= 1; s_data <= stim[0]; logc = 1;
end
always @(posedge clk) if (logc) begin
  // values as they are during the clock that ends at this edge
  $fdisplay(fo, "C %0d s_take %0d n %0d i_v %0d take %0d need %0d start %0d acc %h p_s %0d w_s %h sd1 %0d sd2 %0d sd18 %0d credit %0d dl0 %0d dl1 %0d mv %0d mI %0d mQ %0d",
    cyc, s_valid & s_ready, n, u.i_v, u.take, u.need, u.start, u.acc, u.p_s, u.w_s, u.sd[1], u.sd[2], u.sd[18], u.credit,
    $signed(u.dl[0][31:16]), $signed(u.dl[1][31:16]), m_valid, $signed(m_data[31:16]), $signed(m_data[15:0]));
  if (m_valid & m_ready) begin $fdisplay(fo, "Y %0d %0d %0d", nout, $signed(m_data[31:16]), $signed(m_data[15:0])); nout = nout + 1; end
  if (s_valid & s_ready) begin n = n + 1; if (n < 300) s_data <= stim[n]; else s_valid <= 0; end
  cyc = cyc + 1;
  if (cyc > 700) begin $fclose(fo); $finish; end
end
endmodule
