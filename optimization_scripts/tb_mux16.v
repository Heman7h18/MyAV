`timescale 1ns/1ps
module tb_mux16;
  reg clk=0, rst=1, vi=0;
  reg [3:0] sel=0;
  reg [15:0] iw=0;
  wire vo, ow;
  wire [3:0] so;
  integer errors=0, checks=0, k;

  pipe_mux_16_1 dut(.clk(clk),.sync_reset(rst),.valid_i(vi),.sel(sel),
                    .input_word(iw),.valid_o(vo),.sel_o(so),.output_word(ow));
  always #5 clk=~clk;

  // Reference: delay {sel,iw,valid} by exactly 5 clocks (sd[4] = delay-5,
  // because sd[0] is already delay-1).
  reg [3:0] sd[0:4]; reg [15:0] wd[0:4]; reg vd[0:4];
  integer i;
  always @(posedge clk) begin
    sd[0]<=sel; wd[0]<=iw; vd[0]<=vi;
    for(i=1;i<5;i=i+1) begin sd[i]<=sd[i-1]; wd[i]<=wd[i-1]; vd[i]<=vd[i-1]; end
    if(!rst) begin
      // valid alignment
      if (vo !== vd[4]) $display("  VALID MISMATCH @%0t: vo=%b expect %b",$time,vo,vd[4]);
      if (vd[4]) begin
        checks=checks+1;
        if (ow !== wd[4][sd[4]]) begin
          errors=errors+1;
          $display("  DATA  MISMATCH: sel=%0d iw=%b expect bit=%b got %b",
                   sd[4],wd[4],wd[4][sd[4]],ow);
        end
        if (so !== sd[4]) begin
          errors=errors+1;
          $display("  SEL_O MISMATCH: expect %0d got %0d",sd[4],so);
        end
      end
    end
  end

  // latency probe: single 1-cycle valid pulse, count edges to vo
  integer t0, latency; reg probing;
  initial begin
    repeat(4) @(posedge clk); rst<=0;
    @(posedge clk);
    // exhaustive sweep of all 16 sel with a fixed word
    for (k=0;k<16;k=k+1) begin
      sel<=k[3:0]; iw<=16'b1011_0010_1101_0100; vi<=1'b1; @(posedge clk);
    end
    // second word to be thorough
    for (k=0;k<16;k=k+1) begin
      sel<=k[3:0]; iw<=16'b0100_1101_0010_1011; vi<=1'b1; @(posedge clk);
    end
    vi<=0; repeat(8) @(posedge clk);
    $display("=== pipe_mux_16_1 functional test ===");
    $display("  checks performed : %0d", checks);
    $display("  mismatches       : %0d", errors);
    if(errors==0) $display("  FUNCTIONAL: PASS"); else $display("  FUNCTIONAL: FAIL");
    $finish;
  end

  // independent latency measurement
  reg seen; integer cnt;
  initial begin
    seen=0; cnt=0;
    wait(rst==0);
    @(posedge clk);            // t=0 : first valid asserted this edge region
    // valid is asserted starting the next block; count until vo rises
    while(!vo) begin @(posedge clk); cnt=cnt+1; end
    $display("  measured latency valid_i->valid_o : %0d cycles (expect 5)", cnt);
  end
endmodule
