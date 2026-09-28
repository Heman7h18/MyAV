`timescale 1ns/1ps
module tb_remap;
  // mirror the exact chan_top remap
  reg [15:0] raw; wire [23:0] t;
  assign t[10:0]=  {7'd0, raw[3:0]};
  assign t[15:11]= 5'd0;
  assign t[20:16]= raw[12:8];
  assign t[23:21]= 3'd0;
  integer i,exp,ch,err=0;
  initial begin
    for(i=0;i<160;i=i+1) begin
      ch=i%16; exp=i%5;               // channel 0..15, exponent 0..4
      raw = (exp<<8) | ch;            // BLK_EXP at [12:8], XK_INDEX at [3:0]
      #1;
      if (t[10:0]!==ch)  begin err=err+1; $display("CH  fail ch=%0d got %0d",ch,t[10:0]); end
      if (t[20:16]!==exp)begin err=err+1; $display("EXP fail exp=%0d got %0d",exp,t[20:16]); end
      if (t[15:11]!==0 || t[23:21]!==0) begin err=err+1; $display("PAD nonzero"); end
    end
    $display("=== chan_top tuser remap logic ===");
    $display("  index [3:0]->[10:0], exp [12:8]->[20:16], pads zero : %s (%0d errors)",
             err==0?"PASS":"FAIL", err);
    $finish;
  end
endmodule
