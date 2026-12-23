// v7 (2026-12-23): the v6 / v6.1 top-level CE file with the four channelizer CEs = noc_block_channelizer_v7 (UHD pfbhexa_0..3). DDCs,
// sync controller, reset copies and tap broadcast unchanged. NOT built into an image yet. v6 text below.
/////////////////////////////////////////////////////////
// v6 block 8 -- top-level CE instances for the X310 v6 image (passed to uhd_image_builder with --auto-inst-src, so the
// generated file in the Ettus tree copy is never edited). Included into x300_core (it uses bus_clk / bus_rst / ce_clk /
// ce_rst and the ce_* arrays of the generated code, exactly as the v5 file rfnoc_ce_auto_inst_x310_v4.v).
//   CE 0..3  v6_noc_block_ddc #(.DSP_CHAINS(1)) (E10: stock noc_block_ddc, NUM_CHAINS 2, DSP on chain 0 only) -> UHD DDC_0..3   (Radio_0:0, Radio_0:1,
//            Radio_1:0, Radio_1:1 -- the v3 / v5 antenna map: one DDC per crossbar port)
//   CE 4..7  noc_block_channelizer_v6 INST_ID 0..3 (block 7)                   -> UHD pfbquad_0..3
//   v6_sync_ctrl (block 6), NL 4: wired to the four wrappers exactly as v6/rtl/sync/src/v6_sync_group.v wires it to
//            four lanes (verified there, timed there): one 64-bit counter for all lanes, arm_ok / armed / ready / fill
//            in, the registered release out, masks {lane 3 .. lane 0}, K / TMO from lane 0's registers.
//   Tap broadcast (block 5 obligation O3): lanes 1..3 take lane 0's own tap writes (tw_o_* -> tw_i_*); lane 0 none.
/////////////////////////////////////////////////////////
localparam NUM_CE = 8;
wire [NUM_CE*64-1:0] ce_flat_o_tdata, ce_flat_i_tdata;
wire [63:0]          ce_o_tdata[0:NUM_CE-1], ce_i_tdata[0:NUM_CE-1];
wire [NUM_CE-1:0]    ce_o_tlast, ce_o_tvalid, ce_o_tready, ce_i_tlast, ce_i_tvalid, ce_i_tready;
wire [63:0]          ce_debug[0:NUM_CE-1];
// Flattern CE tdata arrays
genvar k;
generate
  for (k = 0; k < NUM_CE; k = k + 1) begin
    assign ce_o_tdata[k] = ce_flat_o_tdata[k*64+63:k*64];
    assign ce_flat_i_tdata[k*64+63:k*64] = ce_i_tdata[k];
  end
endgenerate

// v6 timing (2026-11-14, build 20261114 routed design): ce_rst drove 6,843 flops across the chip from one register
// (x300_core ce_reset_sync) = the start of 12,159 of the 23,318 failing ce_clk endpoints; bus_rst 12,400 loads. Each CE
// (and the sync controller) now takes its own two-register copy of each reset: every block enters and leaves reset 2
// clocks later than before, all by the same amount (the sync controller and the four lanes stay in step). keep: the
// copies must not be merged back into one register; max_fanout: synthesis may replicate the second stage further.
localparam NRST = NUM_CE + 1;                       // [NUM_CE] = v6_sync_ctrl (ce_rst only)
(* keep = "true" *)                     reg [NRST-1:0]   v6_ce_rst_a  = {NRST{1'b1}};
(* keep = "true", max_fanout = 400 *)   reg [NRST-1:0]   v6_ce_rst_b  = {NRST{1'b1}};
(* keep = "true" *)                     reg [NUM_CE-1:0] v6_bus_rst_a = {NUM_CE{1'b1}};
(* keep = "true", max_fanout = 400 *)   reg [NUM_CE-1:0] v6_bus_rst_b = {NUM_CE{1'b1}};
always @(posedge ce_clk)  begin v6_ce_rst_a  <= {NRST{ce_rst}};    v6_ce_rst_b  <= v6_ce_rst_a;  end
always @(posedge bus_clk) begin v6_bus_rst_a <= {NUM_CE{bus_rst}}; v6_bus_rst_b <= v6_bus_rst_a; end

// v6 sync release: controller <-> lane nets
wire [63:0] v6_cnt;
wire  [3:0] v6_rel, v6_mask_err, v6_missing, v6_arm_ok, v6_armed, v6_ready, v6_fill;
wire [15:0] v6_gmask, v6_k;
wire [79:0] v6_tmo;
wire  [3:0] v6_tw_we;
wire [55:0] v6_tw_addr;
wire [99:0] v6_tw_data;

v6_sync_ctrl #(.NL(4)) inst_v6_sync_ctrl (
  .clk(ce_clk), .ce_rst(v6_ce_rst_b[NUM_CE]),
  .k_in(v6_k[3:0]), .tmo_in(v6_tmo[19:0]), .gmask(v6_gmask),
  .arm_ok(v6_arm_ok), .armed(v6_armed), .ready(v6_ready), .fill(v6_fill),
  .release_out(v6_rel), .mask_err(v6_mask_err), .member_missing(v6_missing), .cnt(v6_cnt)
);

v6_noc_block_ddc #(.DSP_CHAINS(1)) inst_ddc (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[0]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[0]),
  .i_tdata(ce_o_tdata[0]), .i_tlast(ce_o_tlast[0]), .i_tvalid(ce_o_tvalid[0]), .i_tready(ce_o_tready[0]),
  .o_tdata(ce_i_tdata[0]), .o_tlast(ce_i_tlast[0]), .o_tvalid(ce_i_tvalid[0]), .o_tready(ce_i_tready[0]),
  .debug(ce_debug[0])
);

v6_noc_block_ddc #(.DSP_CHAINS(1)) inst_ddc2 (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[1]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[1]),
  .i_tdata(ce_o_tdata[1]), .i_tlast(ce_o_tlast[1]), .i_tvalid(ce_o_tvalid[1]), .i_tready(ce_o_tready[1]),
  .o_tdata(ce_i_tdata[1]), .o_tlast(ce_i_tlast[1]), .o_tvalid(ce_i_tvalid[1]), .o_tready(ce_i_tready[1]),
  .debug(ce_debug[1])
);

v6_noc_block_ddc #(.DSP_CHAINS(1)) inst_ddc3 (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[2]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[2]),
  .i_tdata(ce_o_tdata[2]), .i_tlast(ce_o_tlast[2]), .i_tvalid(ce_o_tvalid[2]), .i_tready(ce_o_tready[2]),
  .o_tdata(ce_i_tdata[2]), .o_tlast(ce_i_tlast[2]), .o_tvalid(ce_i_tvalid[2]), .o_tready(ce_i_tready[2]),
  .debug(ce_debug[2])
);

v6_noc_block_ddc #(.DSP_CHAINS(1)) inst_ddc4 (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[3]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[3]),
  .i_tdata(ce_o_tdata[3]), .i_tlast(ce_o_tlast[3]), .i_tvalid(ce_o_tvalid[3]), .i_tready(ce_o_tready[3]),
  .o_tdata(ce_i_tdata[3]), .o_tlast(ce_i_tlast[3]), .o_tvalid(ce_i_tvalid[3]), .o_tready(ce_i_tready[3]),
  .debug(ce_debug[3])
);

noc_block_channelizer_v7 #(.INST_ID(0)) inst_channelizer (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[4]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[4]),
  .i_tdata(ce_o_tdata[4]), .i_tlast(ce_o_tlast[4]), .i_tvalid(ce_o_tvalid[4]), .i_tready(ce_o_tready[4]),
  .o_tdata(ce_i_tdata[4]), .o_tlast(ce_i_tlast[4]), .o_tvalid(ce_i_tvalid[4]), .o_tready(ce_i_tready[4]),
  .debug(ce_debug[4]),
  .sync_cnt(v6_cnt), .sync_release(v6_rel[0]), .sync_mask_err(v6_mask_err[0]), .sync_member_missing(v6_missing[0]),
  .sync_arm_ok(v6_arm_ok[0]), .sync_armed(v6_armed[0]), .sync_ready(v6_ready[0]), .sync_fill(v6_fill[0]),
  .sync_gmask(v6_gmask[4*0+3:4*0]), .sync_k(v6_k[4*0+3:4*0]), .sync_tmo(v6_tmo[20*0+19:20*0]),
  .tw_o_we(v6_tw_we[0]), .tw_o_addr(v6_tw_addr[14*0+13:14*0]), .tw_o_data(v6_tw_data[25*0+24:25*0]),
  .tw_i_we(1'b0), .tw_i_addr(14'd0), .tw_i_data(25'd0)
);

noc_block_channelizer_v7 #(.INST_ID(1)) inst_channelizer2 (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[5]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[5]),
  .i_tdata(ce_o_tdata[5]), .i_tlast(ce_o_tlast[5]), .i_tvalid(ce_o_tvalid[5]), .i_tready(ce_o_tready[5]),
  .o_tdata(ce_i_tdata[5]), .o_tlast(ce_i_tlast[5]), .o_tvalid(ce_i_tvalid[5]), .o_tready(ce_i_tready[5]),
  .debug(ce_debug[5]),
  .sync_cnt(v6_cnt), .sync_release(v6_rel[1]), .sync_mask_err(v6_mask_err[1]), .sync_member_missing(v6_missing[1]),
  .sync_arm_ok(v6_arm_ok[1]), .sync_armed(v6_armed[1]), .sync_ready(v6_ready[1]), .sync_fill(v6_fill[1]),
  .sync_gmask(v6_gmask[4*1+3:4*1]), .sync_k(v6_k[4*1+3:4*1]), .sync_tmo(v6_tmo[20*1+19:20*1]),
  .tw_o_we(v6_tw_we[1]), .tw_o_addr(v6_tw_addr[14*1+13:14*1]), .tw_o_data(v6_tw_data[25*1+24:25*1]),
  .tw_i_we(v6_tw_we[0]), .tw_i_addr(v6_tw_addr[13:0]), .tw_i_data(v6_tw_data[24:0])
);

noc_block_channelizer_v7 #(.INST_ID(2)) inst_channelizer3 (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[6]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[6]),
  .i_tdata(ce_o_tdata[6]), .i_tlast(ce_o_tlast[6]), .i_tvalid(ce_o_tvalid[6]), .i_tready(ce_o_tready[6]),
  .o_tdata(ce_i_tdata[6]), .o_tlast(ce_i_tlast[6]), .o_tvalid(ce_i_tvalid[6]), .o_tready(ce_i_tready[6]),
  .debug(ce_debug[6]),
  .sync_cnt(v6_cnt), .sync_release(v6_rel[2]), .sync_mask_err(v6_mask_err[2]), .sync_member_missing(v6_missing[2]),
  .sync_arm_ok(v6_arm_ok[2]), .sync_armed(v6_armed[2]), .sync_ready(v6_ready[2]), .sync_fill(v6_fill[2]),
  .sync_gmask(v6_gmask[4*2+3:4*2]), .sync_k(v6_k[4*2+3:4*2]), .sync_tmo(v6_tmo[20*2+19:20*2]),
  .tw_o_we(v6_tw_we[2]), .tw_o_addr(v6_tw_addr[14*2+13:14*2]), .tw_o_data(v6_tw_data[25*2+24:25*2]),
  .tw_i_we(v6_tw_we[0]), .tw_i_addr(v6_tw_addr[13:0]), .tw_i_data(v6_tw_data[24:0])
);

noc_block_channelizer_v7 #(.INST_ID(3)) inst_channelizer4 (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[7]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[7]),
  .i_tdata(ce_o_tdata[7]), .i_tlast(ce_o_tlast[7]), .i_tvalid(ce_o_tvalid[7]), .i_tready(ce_o_tready[7]),
  .o_tdata(ce_i_tdata[7]), .o_tlast(ce_i_tlast[7]), .o_tvalid(ce_i_tvalid[7]), .o_tready(ce_i_tready[7]),
  .debug(ce_debug[7]),
  .sync_cnt(v6_cnt), .sync_release(v6_rel[3]), .sync_mask_err(v6_mask_err[3]), .sync_member_missing(v6_missing[3]),
  .sync_arm_ok(v6_arm_ok[3]), .sync_armed(v6_armed[3]), .sync_ready(v6_ready[3]), .sync_fill(v6_fill[3]),
  .sync_gmask(v6_gmask[4*3+3:4*3]), .sync_k(v6_k[4*3+3:4*3]), .sync_tmo(v6_tmo[20*3+19:20*3]),
  .tw_o_we(v6_tw_we[3]), .tw_o_addr(v6_tw_addr[14*3+13:14*3]), .tw_o_data(v6_tw_data[25*3+24:25*3]),
  .tw_i_we(v6_tw_we[0]), .tw_i_addr(v6_tw_addr[13:0]), .tw_i_data(v6_tw_data[24:0])
);

