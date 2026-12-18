/////////////////////////////////////////////////////////
// v6.1 ONE-LANE image (2026-12-18, HemP: "only one 1:4 channelizer, i.e. only 1 lane, for the USRP-2942"): the v6.1 top level
// v6/rtl/top/rfnoc_ce_auto_inst_x310_v6.v cut down to lane 0. Passed to uhd_image_builder with --auto-inst-src (target
// X310_RFNOC_HG: SFP+ 0 = 1 GbE, SFP+ 1 = 10 GbE). Every lane source is the v6.1 one, by the same path (v6/rtl/v61/top/oot).
//   CE 0  v6_noc_block_ddc #(.DSP_CHAINS(1)) -> UHD DDC_0  (Radio_0:0 = daughterboard A, the v6.1 lane 0 path)
//   CE 1  noc_block_channelizer_v6 INST_ID 0  -> UHD pfbquad_0 (the v6.1 lane: resampler, sync gate, 1:4 PFB, fft4, detector + gate,
//         raw path, W3 index, W4 dBFS)
//   v6_sync_ctrl NL 1: the same controller (one 64-bit counter, the lane's own arm / ready / release), lane 0 only. A group mask
//         naming another lane (bits 3:1) is ignored by the controller (gmask bits >= NL); the host uses --lanes 0 (mask 1).
//   No tap broadcast: lane 0 loads its own taps (as in v6.1, where lane 0 never took broadcast writes).
/////////////////////////////////////////////////////////

localparam NUM_CE = 2;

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

// Each CE (and the sync controller) takes its own two-register copy of each reset (as in v6.1).
localparam NRST = NUM_CE + 1;                       // [NUM_CE] = v6_sync_ctrl (ce_rst only)
(* keep = "true" *)                     reg [NRST-1:0]   v6_ce_rst_a  = {NRST{1'b1}};
(* keep = "true", max_fanout = 400 *)   reg [NRST-1:0]   v6_ce_rst_b  = {NRST{1'b1}};
(* keep = "true" *)                     reg [NUM_CE-1:0] v6_bus_rst_a = {NUM_CE{1'b1}};
(* keep = "true", max_fanout = 400 *)   reg [NUM_CE-1:0] v6_bus_rst_b = {NUM_CE{1'b1}};
always @(posedge ce_clk)  begin v6_ce_rst_a  <= {NRST{ce_rst}};    v6_ce_rst_b  <= v6_ce_rst_a;  end
always @(posedge bus_clk) begin v6_bus_rst_a <= {NUM_CE{bus_rst}}; v6_bus_rst_b <= v6_bus_rst_a; end

// v6 sync release: controller <-> lane nets (one lane)
wire [63:0] v6_cnt;
wire        v6_rel, v6_mask_err, v6_missing, v6_arm_ok, v6_armed, v6_ready, v6_fill;
wire  [3:0] v6_gmask, v6_k;
wire [19:0] v6_tmo;
wire        v6_tw_we;
wire [13:0] v6_tw_addr;
wire [24:0] v6_tw_data;

v6_sync_ctrl #(.NL(1)) inst_v6_sync_ctrl (
  .clk(ce_clk), .ce_rst(v6_ce_rst_b[NUM_CE]),
  .k_in(v6_k), .tmo_in(v6_tmo), .gmask(v6_gmask),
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

noc_block_channelizer_v6 #(.INST_ID(0)) inst_channelizer (
  .bus_clk(bus_clk), .bus_rst(v6_bus_rst_b[1]),
  .ce_clk(ce_clk), .ce_rst(v6_ce_rst_b[1]),
  .i_tdata(ce_o_tdata[1]), .i_tlast(ce_o_tlast[1]), .i_tvalid(ce_o_tvalid[1]), .i_tready(ce_o_tready[1]),
  .o_tdata(ce_i_tdata[1]), .o_tlast(ce_i_tlast[1]), .o_tvalid(ce_i_tvalid[1]), .o_tready(ce_i_tready[1]),
  .debug(ce_debug[1]),
  .sync_cnt(v6_cnt), .sync_release(v6_rel), .sync_mask_err(v6_mask_err), .sync_member_missing(v6_missing),
  .sync_arm_ok(v6_arm_ok), .sync_armed(v6_armed), .sync_ready(v6_ready), .sync_fill(v6_fill),
  .sync_gmask(v6_gmask), .sync_k(v6_k), .sync_tmo(v6_tmo),
  .tw_o_we(v6_tw_we), .tw_o_addr(v6_tw_addr), .tw_o_data(v6_tw_data),
  .tw_i_we(1'b0), .tw_i_addr(14'd0), .tw_i_data(25'd0)
);
