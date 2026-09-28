`timescale 1ns/1ps
module tb_ds_stream;
  reg clk=0, rst=1, tv=0, tl=0, eob=0; reg [31:0] td=0; reg [23:0] tu=0;
  wire tr, mtv, mtl, eobd; wire [31:0] mtd; wire [23:0] mtu; reg mtr=1'b1;
  // downselect with NO mask load (s_axis_select_* idle) -> must stream by default
  reg stv=0; reg [31:0] std=0; reg stl=0; wire str;
  integer out=0, ch, chseen=0; reg [15:0] chmask=0;
  downselect_2048 #(.DATA_WIDTH(32)) dut(
    .clk(clk),.sync_reset(rst),
    .s_axis_tvalid(tv),.s_axis_tdata(td),.s_axis_tuser(tu),.s_axis_tlast(tl),.s_axis_tready(tr),
    .eob_tag(eob),
    .s_axis_select_tvalid(stv),.s_axis_select_tdata(std),.s_axis_select_tlast(stl),.s_axis_select_tready(str),
    .m_axis_tvalid(mtv),.m_axis_tdata(mtd),.m_axis_tuser(mtu),.m_axis_tlast(mtl),
    .eob_downselect(eobd),.m_axis_tready(mtr));
  always #5 clk=~clk;
  // drive a 16-channel round-robin frame stream, channel index in tuser[3:0]
  reg [3:0] chan=0;
  always @(posedge clk) if(!rst) begin
    if (tr) begin
      tv<=1; td<=td+1; tu<={20'd0,chan}; tl<=(chan==4'd15); eob<=(chan==4'd15);
      chan<=chan+1;
    end
    if (mtv) begin out<=out+1; ch=mtu[3:0]; chmask<=chmask|(16'd1<<ch); end
  end
  function integer popc16(input [15:0] v); integer j; begin popc16=0; for(j=0;j<16;j=j+1) popc16=popc16+v[j]; end endfunction
  initial begin
    repeat(6) @(posedge clk); rst<=0; tv<=1;   // NOTE: never load a mask
    repeat(3000) @(posedge clk);
    $display("=== downselect default streaming (NO mask load) ===");
    $display("  outputs passed          : %0d", out);
    $display("  distinct channels passed: %0d  mask=%b", popc16(chmask), chmask);
    if (out>500 && popc16(chmask)==16)
      $display("  RESULT: PASS (all 16 channels stream from reset, zero config)");
    else $display("  RESULT: FAIL (startup deadlock or missing channels)");
    $finish;
  end
endmodule
