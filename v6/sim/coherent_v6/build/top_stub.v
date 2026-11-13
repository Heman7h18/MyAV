module top_stub;
  noc_block_radio_core r();
  x300_db_fe_core f();
  noc_block_ddc d();
  noc_block_channelizer_v6 c();
  axi_crossbar x();
  noc_shell n();
  axi_wrapper w();
endmodule
