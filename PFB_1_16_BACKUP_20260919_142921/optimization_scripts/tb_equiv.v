`timescale 1ns/1ps
module tb_equiv;
  reg clk=0, rst=1, vi=0;
  reg [10:0] sel=0;
  reg [15:0] iw=0;
  wire vo_new, ow_new; wire [3:0] so_new;
  wire vo_old, ow_old; wire [10:0] so_old;
  integer cyc=0, dmerr=0, vmerr=0, checks=0;

  // NEW 16:1 : low 4 bits of sel, low 16 bits of word
  pipe_mux_16_1 dut_new(.clk(clk),.sync_reset(rst),.valid_i(vi),.sel(sel[3:0]),
                        .input_word(iw),.valid_o(vo_new),.sel_o(so_new),.output_word(ow_new));
  // OLD 2048:1 : same low 16 bits placed in a 2048 word, upper bits 0
  wire [2047:0] iw_big = {2032'd0, iw};
  pipe_mux_2048_1 dut_old(.clk(clk),.sync_reset(rst),.valid_i(vi),.sel(sel),
                        .input_word(iw_big),.valid_o(vo_old),.sel_o(so_old),.output_word(ow_old));
  always #5 clk=~clk;

  // deterministic pseudo-random stimulus, sel restricted to 0..15
  reg [31:0] lfsr=32'hDEADBEEF;
  always @(posedge clk) begin
    if(!rst) begin
      lfsr <= {lfsr[30:0], lfsr[31]^lfsr[21]^lfsr[1]^lfsr[0]};
      sel  <= {7'd0, lfsr[3:0]};   // only 0..15
      iw   <= lfsr[19:4] ^ lfsr[31:16];
      vi   <= lfsr[5];
      cyc  <= cyc+1;
      // compare once both pipelines are full
      if (cyc>12) begin
        checks=checks+1;
        if (ow_new !== ow_old) begin dmerr=dmerr+1;
          if(dmerr<=5) $display("  DATA  diff @cyc %0d: new=%b old=%b",cyc,ow_new,ow_old); end
        if (vo_new !== vo_old) begin vmerr=vmerr+1;
          if(vmerr<=5) $display("  VALID diff @cyc %0d: new=%b old=%b",cyc,vo_new,vo_old); end
        if (so_new !== so_old[3:0]) $display("  SELO  diff @cyc %0d: new=%0d old=%0d",cyc,so_new,so_old[3:0]);
      end
    end
  end

  initial begin
    repeat(4) @(posedge clk); rst<=0;
    repeat(4000) @(posedge clk);
    $display("=== pipe_mux_16_1  vs  pipe_mux_2048_1  (identical stimulus) ===");
    $display("  cycles compared : %0d", checks);
    $display("  data  diffs     : %0d", dmerr);
    $display("  valid diffs     : %0d", vmerr);
    if(dmerr==0 && vmerr==0) $display("  RESULT: BIT-IDENTICAL, latency matches exactly");
    else $display("  RESULT: DIVERGENT");
    $finish;
  end
endmodule
