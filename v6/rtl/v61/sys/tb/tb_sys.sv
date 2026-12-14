`timescale 1ns/1ps
// v6 block 9 system testbench (DESIGN.md): 2 x noc_block_radio_core + 4 x x300_db_fe_core (radio_clk 200 MHz, as
// x300_core.v:689-770) -> the Ettus crossbar -> the block 8 top-level file rfnoc_ce_auto_inst_x310_v6.v INCLUDED
// VERBATIM (4 x noc_block_ddc, 4 x noc_block_channelizer_v6, v6_sync_ctrl) -> testbench streams.
// Only deviation from the image: the detector's simulation-only parameters (defparam below, all four lanes alike).
// Plusargs: SCN (0 df / 1 mon / 2 tmo / 3 cap4 / 4 mode4 = v6.1 switching on all 4 lanes + DF refusal), RETUNE (mon: 1 = retune lane 2, 0 = reference), NEG (0 none, 1 = radio
// channel 2 started at T + 1, 2 = radio core 1 time loaded 777 ticks off), ADC0 / ADC1 (hex files, {I, Q} per line),
// OUT (log prefix), NRUN (core input words per lane per run), DDCF (hex DDC frequency word of the DF lanes, SCN 0 only;
// non-zero: DF stops paired into one radio packet, task pstop; NEG 3 = the same with unpaired stops).
// Core input / output log lines end with the ce_clk counter cnt (v6_cnt, the EV time base).
// Logs: <OUT>_c<l>.txt core input "r data cnt", <OUT>_o<l>.txt core output "r data last cnt", <OUT>_r<l>.txt testbench
// packets "P type len seq has_time eob time n" + payload, <OUT>_d<l>.txt DDC packets at the lane input
// "D cyc n has_time eob time", <OUT>_a<ch>.txt radio packets at rx_control_gen3 "A rcyc n time eob first_data";
// events / readbacks in the simulation log ("EV cnt ...", "RB l a hex", "RAD ...").

`include "sim_exec_report.vh"
`include "sim_clks_rsts.vh"
`include "sim_rfnoc_lib.svh"

module tb_sys;
  localparam BUS_CLK_PERIOD   = 5.333;
  localparam CE_CLK_PERIOD    = 4.667;
  localparam RADIO_CLK_PERIOD = 5.0;
  `RFNOC_SIM_INIT(10, 4, BUS_CLK_PERIOD, CE_CLK_PERIOD);
  `DEFINE_CLK(radio_clk, RADIO_CLK_PERIOD, 50);
  `DEFINE_RESET(radio_rst, 0, 1000);
  `RFNOC_ADD_BLOCK_CUSTOM(noc_block_radio_core_i0, 0)
  `RFNOC_ADD_BLOCK_CUSTOM(noc_block_radio_core_i1, 1)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_ddc, 2)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_ddc2, 3)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_ddc3, 4)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_ddc4, 5)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_channelizer, 6)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_channelizer2, 7)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_channelizer3, 8)
  `RFNOC_ADD_BLOCK_CUSTOM(inst_channelizer4, 9)

  // ================================================================ the image's top-level CE file, verbatim
  `include "rfnoc_ce_auto_inst_x310_v6.v"

  // crossbar <-> fragment CE arrays (the generated x300_core code does the same with its crossbar)
  `define CECONN(g, nm) \
    assign ce_flat_o_tdata[64*g +: 64] = nm``_i_tdata; assign ce_o_tlast[g] = nm``_i_tlast; \
    assign ce_o_tvalid[g] = nm``_i_tvalid; assign nm``_i_tready = ce_o_tready[g]; \
    assign nm``_o_tdata = ce_i_tdata[g]; assign nm``_o_tlast = ce_i_tlast[g]; \
    assign nm``_o_tvalid = ce_i_tvalid[g]; assign ce_i_tready[g] = nm``_o_tready;
  `CECONN(0, inst_ddc)
  `CECONN(1, inst_ddc2)
  `CECONN(2, inst_ddc3)
  `CECONN(3, inst_ddc4)
  `CECONN(4, inst_channelizer)
  `CECONN(5, inst_channelizer2)
  `CECONN(6, inst_channelizer3)
  `CECONN(7, inst_channelizer4)

  // simulation-only detector timing (the block 6 / 7 benches use the same values), all four lanes alike
  defparam inst_channelizer.TICK_LOG2  = 10; defparam inst_channelizer.HANG_TICKS  = 8;
  defparam inst_channelizer2.TICK_LOG2 = 10; defparam inst_channelizer2.HANG_TICKS = 8;
  defparam inst_channelizer3.TICK_LOG2 = 10; defparam inst_channelizer3.HANG_TICKS = 8;
  defparam inst_channelizer4.TICK_LOG2 = 10; defparam inst_channelizer4.HANG_TICKS = 8;

  // ================================================================ radios (x300_core.v:637-770)
  localparam RADIO_INPUT_BUFF_SIZE  = 8'd12;
  localparam RADIO_OUTPUT_BUFF_SIZE = 8'd11;
  reg sync_in = 1'b0;                                   // = time_sync_r (x300_core.v:250)
  reg [31:0] rx0 = 32'd0, rx1 = 32'd0;                  // the two ADCs
  wire [31:0] rx_data_in [0:3], rx_data [0:3], tx_data [0:3], tx_data_out [0:3];
  wire        rx_stb [0:3], tx_stb [0:3], rx_running [0:3], tx_running [0:3];
  wire        db_fe_set_stb [0:3], db_fe_rb_stb [0:3];
  wire  [7:0] db_fe_set_addr [0:3], db_fe_rb_addr [0:3];
  wire [31:0] db_fe_set_data [0:3];
  wire [63:0] db_fe_rb_data [0:3];
  wire  [1:0] sync_out;
  assign {rx_data_in[1], rx_data_in[0]} = {rx0, rx0};   // x300_core.v:777-778
  assign {rx_data_in[3], rx_data_in[2]} = {rx1, rx1};
  assign tx_stb[0] = 1'b1; assign tx_stb[1] = 1'b0; assign tx_stb[2] = 1'b1; assign tx_stb[3] = 1'b0;

  noc_block_radio_core #(.NOC_ID(64'h12AD_1000_0000_0001), .NUM_CHANNELS(2),
    .STR_SINK_FIFOSIZE({8'd0, RADIO_INPUT_BUFF_SIZE}), .MTU(RADIO_OUTPUT_BUFF_SIZE)) noc_block_radio_core_i0 (
    .bus_clk(bus_clk), .bus_rst(bus_rst), .ce_clk(radio_clk), .ce_rst(radio_rst),
    .i_tdata(noc_block_radio_core_i0_i_tdata), .i_tlast(noc_block_radio_core_i0_i_tlast),
    .i_tvalid(noc_block_radio_core_i0_i_tvalid), .i_tready(noc_block_radio_core_i0_i_tready),
    .o_tdata(noc_block_radio_core_i0_o_tdata), .o_tlast(noc_block_radio_core_i0_o_tlast),
    .o_tvalid(noc_block_radio_core_i0_o_tvalid), .o_tready(noc_block_radio_core_i0_o_tready),
    .rx({rx_data[1], rx_data[0]}), .rx_stb({rx_stb[1], rx_stb[0]}),
    .tx({tx_data[1], tx_data[0]}), .tx_stb({tx_stb[1], tx_stb[0]}),
    .pps(1'b0), .sync_in(sync_in), .sync_out(sync_out[0]),
    .rx_running({rx_running[1], rx_running[0]}), .tx_running({tx_running[1], tx_running[0]}),
    .db_fe_set_stb({db_fe_set_stb[1], db_fe_set_stb[0]}), .db_fe_set_addr({db_fe_set_addr[1], db_fe_set_addr[0]}),
    .db_fe_set_data({db_fe_set_data[1], db_fe_set_data[0]}), .db_fe_rb_stb({db_fe_rb_stb[1], db_fe_rb_stb[0]}),
    .db_fe_rb_addr({db_fe_rb_addr[1], db_fe_rb_addr[0]}), .db_fe_rb_data({db_fe_rb_data[1], db_fe_rb_data[0]}),
    .debug());

  noc_block_radio_core #(.NOC_ID(64'h12AD_1000_0000_0001), .NUM_CHANNELS(2),
    .STR_SINK_FIFOSIZE({8'd0, RADIO_INPUT_BUFF_SIZE}), .MTU(RADIO_OUTPUT_BUFF_SIZE)) noc_block_radio_core_i1 (
    .bus_clk(bus_clk), .bus_rst(bus_rst), .ce_clk(radio_clk), .ce_rst(radio_rst),
    .i_tdata(noc_block_radio_core_i1_i_tdata), .i_tlast(noc_block_radio_core_i1_i_tlast),
    .i_tvalid(noc_block_radio_core_i1_i_tvalid), .i_tready(noc_block_radio_core_i1_i_tready),
    .o_tdata(noc_block_radio_core_i1_o_tdata), .o_tlast(noc_block_radio_core_i1_o_tlast),
    .o_tvalid(noc_block_radio_core_i1_o_tvalid), .o_tready(noc_block_radio_core_i1_o_tready),
    .rx({rx_data[3], rx_data[2]}), .rx_stb({rx_stb[3], rx_stb[2]}),
    .tx({tx_data[3], tx_data[2]}), .tx_stb({tx_stb[3], tx_stb[2]}),
    .pps(1'b0), .sync_in(sync_in), .sync_out(sync_out[1]),
    .rx_running({rx_running[3], rx_running[2]}), .tx_running({tx_running[3], tx_running[2]}),
    .db_fe_set_stb({db_fe_set_stb[3], db_fe_set_stb[2]}), .db_fe_set_addr({db_fe_set_addr[3], db_fe_set_addr[2]}),
    .db_fe_set_data({db_fe_set_data[3], db_fe_set_data[2]}), .db_fe_rb_stb({db_fe_rb_stb[3], db_fe_rb_stb[2]}),
    .db_fe_rb_addr({db_fe_rb_addr[3], db_fe_rb_addr[2]}), .db_fe_rb_data({db_fe_rb_data[3], db_fe_rb_data[2]}),
    .debug());

  genvar gi;
  generate for (gi = 0; gi < 4; gi = gi + 1) begin : FE
    x300_db_fe_core #(.USE_SPI_CLK(0)) db_fe_core_i (
      .clk(radio_clk), .reset(radio_rst),
      .set_stb(db_fe_set_stb[gi]), .set_addr(db_fe_set_addr[gi]), .set_data(db_fe_set_data[gi]),
      .rb_stb(db_fe_rb_stb[gi]), .rb_addr(db_fe_rb_addr[gi]), .rb_data(db_fe_rb_data[gi]),
      .time_sync(sync_out[gi < 2 ? 0 : 1]),
      .tx_stb(tx_stb[gi]), .tx_data_in(tx_data[gi]), .tx_data_out(tx_data_out[gi]), .tx_running(tx_running[gi]),
      .rx_stb(rx_stb[gi]), .rx_data_in(rx_data_in[gi]), .rx_data_out(rx_data[gi]), .rx_running(rx_running[gi]),
      .misc_ins(32'd0), .misc_outs(), .fp_gpio_in(32'd0), .fp_gpio_out(), .fp_gpio_ddr(), .fp_gpio_fab(32'd0),
      .db_gpio_in(32'd0), .db_gpio_out(), .db_gpio_ddr(), .db_gpio_fab(32'd0), .leds(),
      .spi_clk(radio_clk), .spi_rst(radio_rst), .sen(), .sclk(), .mosi(), .miso(1'b0));
    // FPGA power-up value, simulation only: round_sd's `out` has no reset (round_sd.v, loaded only on strobe_pre), and
    // rx_dcoffset feeds it back (integrator += in - quantized, rx_dcoffset.v): in xsim the first sample meets
    // quantized = X and the loop holds X for ever (gate 20261111_211840: every radio sample X). On the FPGA the flop
    // starts at INIT 0 (no initial value in the RTL), which is what this gives; nothing else is touched.
    initial begin
      #1;
      db_fe_core_i.rx_fe_corr_i.genblk1.rx_dcoffset_i.round_sd.out = 0;
      db_fe_core_i.rx_fe_corr_i.genblk1.rx_dcoffset_q.round_sd.out = 0;
    end
  end endgenerate

  // ================================================================ ADC model: sample n of file f at radio_clk n
  reg [31:0] adc0 [0:262143], adc1 [0:262143];
  reg [63:0] rcyc = 64'd0;
  always @(posedge radio_clk) begin
    rcyc <= rcyc + 64'd1;
    rx0  <= adc0[rcyc[17:0]];
    rx1  <= adc1[rcyc[17:0]];
  end

  // ================================================================ settings / names
  reg [8*256-1:0] f_out, f_adc0, f_adc1, nm;
  integer scn, retune, neg, nrun;     // scn: 0 df, 1 mon, 2 tmo, 3 cap4
  wire [63:0] cnt = v6_cnt;            // the controller's counter: the time base of every EV line
  function [15:0] sid_ddc(input integer l);
    case (l) 0: sid_ddc = sid_inst_ddc; 1: sid_ddc = sid_inst_ddc2; 2: sid_ddc = sid_inst_ddc3; default: sid_ddc = sid_inst_ddc4; endcase
  endfunction
  function [15:0] sid_ch(input integer l);
    case (l) 0: sid_ch = sid_inst_channelizer; 1: sid_ch = sid_inst_channelizer2; 2: sid_ch = sid_inst_channelizer3;
      default: sid_ch = sid_inst_channelizer4; endcase
  endfunction
  // radio channel l (= lane l): radio core l / 2, block port l % 2
  function [15:0] sid_rad(input integer l); sid_rad = (l < 2) ? sid_noc_block_radio_core_i0 : sid_noc_block_radio_core_i1; endfunction

  // ================================================================ monitors
  wire [3:0] cv = {inst_channelizer4.u_lane.core_valid & inst_channelizer4.u_lane.core_ready,
                   inst_channelizer3.u_lane.core_valid & inst_channelizer3.u_lane.core_ready,
                   inst_channelizer2.u_lane.core_valid & inst_channelizer2.u_lane.core_ready,
                   inst_channelizer.u_lane.core_valid  & inst_channelizer.u_lane.core_ready};
  wire [3:0] crl = {inst_channelizer4.u_lane.core_release, inst_channelizer3.u_lane.core_release,
                    inst_channelizer2.u_lane.core_release, inst_channelizer.u_lane.core_release};
  wire [31:0] cd [0:3];
  assign cd[0] = inst_channelizer.u_lane.core_data;  assign cd[1] = inst_channelizer2.u_lane.core_data;
  assign cd[2] = inst_channelizer3.u_lane.core_data; assign cd[3] = inst_channelizer4.u_lane.core_data;
  wire [3:0] ov = {inst_channelizer4.s_axis_data_tvalid & inst_channelizer4.s_axis_data_tready,
                   inst_channelizer3.s_axis_data_tvalid & inst_channelizer3.s_axis_data_tready,
                   inst_channelizer2.s_axis_data_tvalid & inst_channelizer2.s_axis_data_tready,
                   inst_channelizer.s_axis_data_tvalid  & inst_channelizer.s_axis_data_tready};
  wire [3:0] ol = {inst_channelizer4.s_axis_data_tlast, inst_channelizer3.s_axis_data_tlast,
                   inst_channelizer2.s_axis_data_tlast, inst_channelizer.s_axis_data_tlast};
  wire [31:0] od [0:3];
  assign od[0] = inst_channelizer.s_axis_data_tdata;  assign od[1] = inst_channelizer2.s_axis_data_tdata;
  assign od[2] = inst_channelizer3.s_axis_data_tdata; assign od[3] = inst_channelizer4.s_axis_data_tdata;
  // lane input (deframer output): packets the DDC sent, header in tuser
  wire [3:0] dv = {inst_channelizer4.m_axis_data_tvalid & inst_channelizer4.m_axis_data_tready,
                   inst_channelizer3.m_axis_data_tvalid & inst_channelizer3.m_axis_data_tready,
                   inst_channelizer2.m_axis_data_tvalid & inst_channelizer2.m_axis_data_tready,
                   inst_channelizer.m_axis_data_tvalid  & inst_channelizer.m_axis_data_tready};
  wire [3:0] dl = {inst_channelizer4.m_axis_data_tlast, inst_channelizer3.m_axis_data_tlast,
                   inst_channelizer2.m_axis_data_tlast, inst_channelizer.m_axis_data_tlast};
  wire [127:0] du [0:3];
  assign du[0] = inst_channelizer.m_axis_data_tuser;  assign du[1] = inst_channelizer2.m_axis_data_tuser;
  assign du[2] = inst_channelizer3.m_axis_data_tuser; assign du[3] = inst_channelizer4.m_axis_data_tuser;
  // radio output at rx_control_gen3 (radio_clk)
  wire [3:0]  av = {noc_block_radio_core_i1.gen[1].radio_datapath_core_i.rx_tvalid & noc_block_radio_core_i1.gen[1].radio_datapath_core_i.rx_tready,
                    noc_block_radio_core_i1.gen[0].radio_datapath_core_i.rx_tvalid & noc_block_radio_core_i1.gen[0].radio_datapath_core_i.rx_tready,
                    noc_block_radio_core_i0.gen[1].radio_datapath_core_i.rx_tvalid & noc_block_radio_core_i0.gen[1].radio_datapath_core_i.rx_tready,
                    noc_block_radio_core_i0.gen[0].radio_datapath_core_i.rx_tvalid & noc_block_radio_core_i0.gen[0].radio_datapath_core_i.rx_tready};
  wire [3:0]  al = {noc_block_radio_core_i1.gen[1].radio_datapath_core_i.rx_tlast, noc_block_radio_core_i1.gen[0].radio_datapath_core_i.rx_tlast,
                    noc_block_radio_core_i0.gen[1].radio_datapath_core_i.rx_tlast, noc_block_radio_core_i0.gen[0].radio_datapath_core_i.rx_tlast};
  wire [127:0] au [0:3];
  wire [31:0]  ad [0:3];
  assign au[0] = noc_block_radio_core_i0.gen[0].radio_datapath_core_i.rx_tuser; assign ad[0] = noc_block_radio_core_i0.gen[0].radio_datapath_core_i.rx_tdata;
  assign au[1] = noc_block_radio_core_i0.gen[1].radio_datapath_core_i.rx_tuser; assign ad[1] = noc_block_radio_core_i0.gen[1].radio_datapath_core_i.rx_tdata;
  assign au[2] = noc_block_radio_core_i1.gen[0].radio_datapath_core_i.rx_tuser; assign ad[2] = noc_block_radio_core_i1.gen[0].radio_datapath_core_i.rx_tdata;
  assign au[3] = noc_block_radio_core_i1.gen[1].radio_datapath_core_i.rx_tuser; assign ad[3] = noc_block_radio_core_i1.gen[1].radio_datapath_core_i.rx_tdata;
  wire [63:0] vt0 = noc_block_radio_core_i0.vita_time, vt1 = noc_block_radio_core_i1.vita_time;

  integer fc [0:3], fo [0:3], fr [0:3], fd [0:3], fa [0:3];
  integer run [0:3], fed [0:3], xio [0:3], dn [0:3], an [0:3], opk [0:3], i, j;
  reg [3:0] astart = 4'h0;                // radio packet in progress (first beat seen)
  reg [31:0] afirst [0:3];
  reg [63:0] afcyc [0:3];
  integer tk_cmp = 0, tk_bad = 0;
  reg synced = 1'b0;

  reg [10:0] flc = 0;                   // logs flushed every 2048 ce_clk: a killed run keeps its data
  always @(posedge ce_clk) begin flc = flc + 1; if (flc == 0) $fflush; end
  always @(posedge ce_clk) begin
    for (i = 0; i < 4; i = i + 1) begin
      if (crl[i]) begin run[i] = run[i] + 1; $fwrite(fc[i], "G %0d\n", run[i]); end
      if (cv[i]) begin
        $fwrite(fc[i], "%0d %08x %0d\n", run[i], cd[i], cnt); fed[i] = fed[i] + 1;
        if (^cd[i] === 1'bx) xio[i] = xio[i] + 1;
      end
      if (ov[i]) begin
        $fwrite(fo[i], "%0d %08x %0d %0d\n", run[i], od[i], ol[i], cnt);
        if (ol[i]) opk[i] = opk[i] + 1;
        if (^{od[i], ol[i]} === 1'bx) xio[i] = xio[i] + 1;
      end
      if (dv[i]) begin
        dn[i] = dn[i] + 1;
        if (dl[i]) begin
          $fwrite(fd[i], "D %0d %0d %0d %0d %0d\n", cnt, dn[i], du[i][125], du[i][124], du[i][63:0]); dn[i] = 0;
        end
      end
    end
  end
  always @(posedge radio_clk) begin
    for (j = 0; j < 4; j = j + 1) if (av[j]) begin
      if (!astart[j]) begin astart[j] = 1'b1; afirst[j] = ad[j]; afcyc[j] = rcyc; an[j] = 0; end
      an[j] = an[j] + 1;
      if (al[j]) begin   // the timestamp is taken on the tlast beat (chdr_framer; v5 bench lesson 1)
        $fwrite(fa[j], "A %0d %0d %0d %0d %08x\n", afcyc[j], an[j], au[j][63:0], au[j][124], afirst[j]);
        astart[j] = 1'b0;
      end
    end
    if (synced) begin tk_cmp = tk_cmp + 1; if (vt0 !== vt1) tk_bad = tk_bad + 1; end
  end

  // events
  reg [3:0] rdy_d = 4'h0, fill_d = 4'h0;
  always @(posedge ce_clk) begin
    for (i = 0; i < 4; i = i + 1) begin
      if (v6_arm_ok[i])               $display("EV %0d ARM %0d", cnt, i);
      if (v6_rel[i])                  $display("EV %0d REL %0d", cnt, i);
      if (v6_ready[i] & ~rdy_d[i])    $display("EV %0d RDY %0d", cnt, i);
      if (v6_fill[i] & ~fill_d[i])    $display("EV %0d FILL %0d", cnt, i);
    end
    rdy_d <= v6_ready; fill_d <= v6_fill;
  end

  // ================================================================ testbench stream receivers
  genvar gs;
  generate for (gs = 0; gs < 4; gs = gs + 1) begin : RX
    initial begin : RXL
      cvita_pkt_t p;
      integer k;
      @(negedge ce_rst);
      while (!tb_streamer.get_upstream_connected(gs)) @(posedge ce_clk);
      forever begin
        tb_streamer.pull_pkt(p, gs);
        $fwrite(fr[gs], "P %0d %0d %0d %0d %0d %0d %0d\n", p.hdr.pkt_type, p.hdr.length, p.hdr.seqnum, p.hdr.has_time,
                p.hdr.eob, p.hdr.timestamp, p.payload.size());
        for (k = 0; k < p.payload.size(); k = k + 1) $fwrite(fr[gs], "%016x\n", p.payload[k]);
      end
    end
  end endgenerate

  // ================================================================ host sequence
  reg [63:0] rb, T0, T, Tn;
  integer q9, to, act [0:3], nact, tgt [0:3];
  task automatic ce(input integer n); integer m; begin for (m = 0; m < n; m = m + 1) @(posedge ce_clk); end endtask
  task automatic wr(input [15:0] sid, input [7:0] a, input [31:0] d, input integer port);
    tb_config.write_reg(sid, a, d, port);
  endtask
  task automatic rd(input integer l, input [7:0] a);
    begin tb_config.read_user_reg(sid_ch(l), a, rb); $display("RB %0d %0d %016x", l, a, rb); end
  endtask
  task automatic rd_radio(input integer l, input [7:0] a);
    begin tb_config.read_user_reg(sid_rad(l), a, rb, l % 2); $display("RBR %0d %0d %016x", l, a, rb); end
  endtask

  task automatic cfg_ddc(input integer l, input [31:0] freq);
    begin
      wr(sid_ddc(l), 8'd128, 32'd4, 0);                // SR_N: decimation 4 in axi_rate_change
      wr(sid_ddc(l), 8'd129, 32'd1, 0);                // SR_M 1 (writes N)
      wr(sid_ddc(l), 8'd134, {22'd0, 2'd2, 8'd1}, 0);  // SR_DECIM {2 halfbands, CIC 1}
      wr(sid_ddc(l), 8'd130, 32'd1, 0);                // SR_CONFIG: clear on EOB
      wr(sid_ddc(l), 8'd132, freq, 0);                 // SR_FREQ
      wr(sid_ddc(l), 8'd133, 32'd19859, 0);            // SR_SCALE_IQ
      $display("EV %0d DDC %0d freq %0d", cnt, l, freq);
    end
  endtask
  task automatic cfg_lane(input integer l, input [31:0] step, input [3:0] gm, input [63:0] t);
    begin
      wr(sid_ch(l), 8'd149, 32'd4, 0);                 // SR_N_TICK = DDC decimation
      wr(sid_ch(l), 8'd140, 32'd4, 0);                 // SR_WIN_HALF (short: the floor is learnt inside the run)
      wr(sid_ch(l), 8'd146, step, 0);                  // SR_RS_STEP
      wr(sid_ch(l), 8'd150, {28'd0, gm}, 0);           // SR_GMASK
      wr(sid_ch(l), 8'd144, 32'h0D4B_82D7 + l, 0);     // SR_LO_HALF (per lane on purpose: W1 differs)
      wr(sid_ch(l), 8'd147, t[31:0], 0);               // SR_T_START_LO
      wr(sid_ch(l), 8'd148, t[63:32], 0);              // SR_T_START_HI
    end
  endtask
  task automatic arm(input integer l);
    begin wr(sid_ch(l), 8'd151, 32'd0, 0); $display("EV %0d ARMW %0d", cnt, l); end
  endtask
  task automatic rstart(input integer l, input [63:0] t);
    begin
      wr(sid_rad(l), 8'd156, 32'd364, l % 2);                           // SR_RX_CTRL_MAXLEN
      wr(sid_rad(l), 8'd152, {1'b0, 1'b1, 1'b1, 1'b0, 28'd364}, l % 2); // timed, chain, reload: continuous
      wr(sid_rad(l), 8'd153, t[63:32], l % 2);
      wr(sid_rad(l), 8'd154, t[31:0], l % 2);                           // TIME_LO stores the command
      $display("EV %0d RSTART %0d %0d vt %0d", cnt, l, t, (l < 2) ? vt0 : vt1);
    end
  endtask
  task automatic rstop(input integer l);
    begin
      // stop -> EOB at the end of the running 364-line command; as UHD, COMMAND + TIME_HI + TIME_LO: the command is
      // stored only on the TIME_LO write (rx_control_gen3.v:75 store_command) -- a COMMAND write alone does nothing
      wr(sid_rad(l), 8'd152, {1'b0, 1'b0, 1'b0, 1'b1, 28'd0}, l % 2);
      wr(sid_rad(l), 8'd153, 32'd0, l % 2);
      wr(sid_rad(l), 8'd154, 32'd0, l % 2);
      $display("EV %0d RSTOP %0d vt %0d", cnt, l, (l < 2) ? vt0 : vt1);
    end
  endtask
  // lane l drained: 3000 clocks with no lane input beat, no core input, empty hold FIFO, no core output
  task automatic quiet(input integer l);
    integer q, t2;
    begin
      q = 0; t2 = 0;
      while (q < 3000 && t2 < 20000000) begin
        @(posedge ce_clk); t2 = t2 + 1;
        if (dv[l] | cv[l] | ov[l] | (l == 0 ? inst_channelizer.u_lane.u_sync.lvl != 0 :
                                     l == 1 ? inst_channelizer2.u_lane.u_sync.lvl != 0 :
                                     l == 2 ? inst_channelizer3.u_lane.u_sync.lvl != 0 :
                                              inst_channelizer4.u_lane.u_sync.lvl != 0)) q = 0;
        else q = q + 1;
      end
      if (t2 >= 20000000) $display("TIMEOUT quiet %0d", l);
    end
  endtask
  // stall (2026-12-14, mode4 ran into the 5 h limit with no line after its last EV): no new sample on lane l for 8000
  // ce_clk while waiting -> STALL line + every lane's status registers, then the run ends (no SYS END = FAIL).
  // Counted only after the lane's first new sample in this wait (2026-12-14 tmo: before the group's timeout release a
  // lane has no input for ~10k ce_clk by design); before it, 200000 ce_clk
  task automatic wait_fed(input integer l, input integer n);
    integer t2, ts, fl, q, sn;
    begin t2 = 0; ts = 0; fl = fed[l]; sn = 0;
      while (fed[l] < n && t2 < 40000000 && ts < (sn ? 8000 : 200000)) begin @(posedge ce_clk); t2 = t2 + 1;
        if (fed[l] != fl) begin fl = fed[l]; ts = 0; sn = 1; end else ts = ts + 1; end
      if (t2 >= 40000000) $display("TIMEOUT fed %0d %0d have %0d", l, n, fed[l]);
      if (ts >= (sn ? 8000 : 200000)) begin
        $display("EV %0d STALL fed lane %0d wants %0d have %0d (fed %0d %0d %0d %0d)", cnt, l, n, fed[l], fed[0], fed[1], fed[2], fed[3]);
        for (q = 0; q < 4; q = q + 1) begin rd(q, 8'd160); proof(q); end
        for (q = 0; q < 4; q = q + 1) begin $fclose(fc[q]); $fclose(fo[q]); $fclose(fr[q]); $fclose(fd[q]); $fclose(fa[q]); end
        $finish;
      end
    end
  endtask
  task automatic proof(input integer l);
    begin
      rd(l, 8'd144); rd(l, 8'd145); rd(l, 8'd146); rd(l, 8'd147); rd(l, 8'd148); rd(l, 8'd154); rd(l, 8'd156);
      rd(l, 8'd157); rd(l, 8'd158); rd(l, 8'd141); rd(l, 8'd150); rd(l, 8'd134);
      $display("STAT %0d lvl_max %0d stale %0d notime %0d sat %0d opk %0d fed %0d xio %0d", l,
        l == 0 ? inst_channelizer.lvl_max : l == 1 ? inst_channelizer2.lvl_max : l == 2 ? inst_channelizer3.lvl_max : inst_channelizer4.lvl_max,
        l == 0 ? inst_channelizer.stale_pkts : l == 1 ? inst_channelizer2.stale_pkts : l == 2 ? inst_channelizer3.stale_pkts : inst_channelizer4.stale_pkts,
        l == 0 ? inst_channelizer.notime_pkts : l == 1 ? inst_channelizer2.notime_pkts : l == 2 ? inst_channelizer3.notime_pkts : inst_channelizer4.notime_pkts,
        l == 0 ? inst_channelizer.rs_sat_cnt : l == 1 ? inst_channelizer2.rs_sat_cnt : l == 2 ? inst_channelizer3.rs_sat_cnt : inst_channelizer4.rs_sat_cnt,
        opk[l], fed[l], xio[l]);
    end
  endtask

  integer margin, gph, quiet2, n2, dq;
  reg [31:0] ddcf;                    // DDC frequency word of the DF lanes (DDCF plusarg, hex; default 0; SCN 0 only)
  // stop of every active radio channel inside ONE radio packet period (DF with a DDC frequency, 2 channels): the stock
  // DDC forces its NCO phase to 0 while the radio's EOB-flagged last packet is at its rate changer's input
  // (ddc.v:205; sample_in_eob = tuser bit 124 at the axi_rate_change input, noc_block_ddc.v:249, not gated by tvalid),
  // so the end of the DDC's last output packet leaves un-mixed (block 9 gate 20261112_034507: 70 of 364 samples at
  // decimation 4). COMMAND + TIME_HI of every channel first, then the TIME_LO writes (rx_control_gen3.v:75 stores the
  // command on TIME_LO) right after a channel 0 packet end: every channel pops the stop at the end of the same radio
  // packet (checked: runR_stop_aligned). Margin: write latency while streaming ~110-125 radio ticks per write (df /
  // monre EV lines), 2 TIME_LO writes < one 364-tick packet; NOT enough for 4 channels (cap4: ~250 per write)
  task automatic pstop;
    integer k, t2;
    begin
      for (k = 0; k < 4; k = k + 1) if (act[k]) begin
        wr(sid_rad(k), 8'd152, {1'b0, 1'b0, 1'b0, 1'b1, 28'd0}, k % 2);
        wr(sid_rad(k), 8'd153, 32'd0, k % 2);
      end
      t2 = 0;
      @(posedge radio_clk); while (!(av[0] && al[0]) && t2 < 100000) begin @(posedge radio_clk); t2 = t2 + 1; end
      if (t2 >= 100000) $display("TIMEOUT pstop: no radio channel 0 packet end");
      for (k = 0; k < 4; k = k + 1) if (act[k]) begin
        wr(sid_rad(k), 8'd154, 32'd0, k % 2);
        $display("EV %0d RSTOP %0d vt %0d (paired)", cnt, k, (k < 2) ? vt0 : vt1);
      end
    end
  endtask
  initial begin
    if (!$value$plusargs("SCN=%d", scn)) scn = 0;
    if (!$value$plusargs("RETUNE=%d", retune)) retune = 0;
    if (!$value$plusargs("NEG=%d", neg)) neg = 0;
    if (!$value$plusargs("NRUN=%d", nrun)) nrun = 6000;
    if (!$value$plusargs("MARGIN=%d", margin)) margin = 6000;
    if (!$value$plusargs("GPH=%d", gph)) gph = -1;          // ADC gate phase of gen_stim.py (mode4 run 2 timing)
    if (!$value$plusargs("QUIET2=%d", quiet2)) quiet2 = 8000;
    if (!$value$plusargs("N2=%d", n2)) n2 = -1;             // run 2 core input words per lane (default NRUN)   // radio ticks from "now" to T (2 lanes used ~1,300 = ~53 per write)
    if (!$value$plusargs("OUT=%s", f_out)) f_out = "log";
    if (!$value$plusargs("DDCF=%h", ddcf)) ddcf = 32'd0;
    if (!$value$plusargs("ADC0=%s", f_adc0)) f_adc0 = "adc0.hex";
    if (!$value$plusargs("ADC1=%s", f_adc1)) f_adc1 = "adc1.hex";
    $readmemh(f_adc0, adc0); $readmemh(f_adc1, adc1);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) begin
      run[q9] = 0; fed[q9] = 0; xio[q9] = 0; dn[q9] = 0; an[q9] = 0; opk[q9] = 0;
      $sformat(nm, "%0s_c%0d.txt", f_out, q9); fc[q9] = $fopen(nm, "w");
      $sformat(nm, "%0s_o%0d.txt", f_out, q9); fo[q9] = $fopen(nm, "w");
      $sformat(nm, "%0s_r%0d.txt", f_out, q9); fr[q9] = $fopen(nm, "w");
      $sformat(nm, "%0s_d%0d.txt", f_out, q9); fd[q9] = $fopen(nm, "w");
      $sformat(nm, "%0s_a%0d.txt", f_out, q9); fa[q9] = $fopen(nm, "w");
    end
    // active lanes: the 2942 (one radio channel per radio core: lanes 0 and 2); cap4 = all four (the 2945)
    for (q9 = 0; q9 < 4; q9 = q9 + 1) act[q9] = (scn == 3 || scn == 4) ? 1 : ((q9 == 0 || q9 == 2) ? 1 : 0);
    $display("SYS CONFIG scn %0d retune %0d neg %0d nrun %0d margin %0d adc0 %0s adc1 %0s ddcf %08x", scn, retune, neg, nrun, margin, f_adc0, f_adc1, ddcf);
    while (bus_rst || ce_rst || radio_rst) @(posedge ce_clk);
    ce(1200);
    // UHD's graph: Radio_c:p -> DDC_l -> channelizer l -> host
    `RFNOC_CONNECT_BLOCK_PORT(noc_block_radio_core_i0, 0, inst_ddc,  0, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(noc_block_radio_core_i0, 1, inst_ddc2, 0, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(noc_block_radio_core_i1, 0, inst_ddc3, 0, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(noc_block_radio_core_i1, 1, inst_ddc4, 0, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(inst_ddc,  0, inst_channelizer,  0, SC16, 91);
    `RFNOC_CONNECT_BLOCK_PORT(inst_ddc2, 0, inst_channelizer2, 0, SC16, 91);
    `RFNOC_CONNECT_BLOCK_PORT(inst_ddc3, 0, inst_channelizer3, 0, SC16, 91);
    `RFNOC_CONNECT_BLOCK_PORT(inst_ddc4, 0, inst_channelizer4, 0, SC16, 91);
    `RFNOC_CONNECT_BLOCK_PORT(inst_channelizer,  0, noc_block_tb, 0, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(inst_channelizer2, 0, noc_block_tb, 1, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(inst_channelizer3, 0, noc_block_tb, 2, SC16, 364);
    `RFNOC_CONNECT_BLOCK_PORT(inst_channelizer4, 0, noc_block_tb, 3, SC16, 364);
    $display("EV %0d CONNECTED", cnt);
    // time sync: both radio cores armed with "time at next sync", at different times, then ONE sync_in pulse
    T0 = 64'd1_000_000;
    wr(sid_noc_block_radio_core_i0, 8'd128, T0[63:32], 0); wr(sid_noc_block_radio_core_i0, 8'd129, T0[31:0], 0);
    wr(sid_noc_block_radio_core_i0, 8'd130, 32'd4, 0);
    ce(300);
    Tn = (neg == 2) ? T0 + 64'd777 : T0;          // N2: radio core 1 loaded 777 ticks off
    wr(sid_noc_block_radio_core_i1, 8'd128, Tn[63:32], 0); wr(sid_noc_block_radio_core_i1, 8'd129, Tn[31:0], 0);
    wr(sid_noc_block_radio_core_i1, 8'd130, 32'd4, 0);
    @(negedge radio_clk) sync_in = 1'b1; @(negedge radio_clk) sync_in = 1'b0;
    @(posedge radio_clk); @(posedge radio_clk);
    synced = (neg != 2);
    $display("EV %0d SYNC vt0 %0d vt1 %0d", cnt, vt0, vt1);
    if (scn == 1) begin
      cfg_ddc(0, 32'd0); cfg_ddc(2, 32'h0800_0000);   // different tunings (MON)
    end else begin
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) cfg_ddc(q9, (scn == 0) ? ddcf : 32'd0);
    end
    if (scn == 2) wr(sid_ch(0), 8'd158, 32'd3000, 0);   // SR_TMO (lane 0 = the controller's source, H7)
    // run 1: T in the future by a margin that covers the remaining writes (measured: see the RSTART lines)
    T = vt0 + margin;
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9])
      cfg_lane(q9, 32'd0, (scn == 1 || scn == 4) ? (4'd1 << q9) : (scn == 3) ? 4'hF : 4'h5, T);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) arm(q9);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) begin
      if (neg == 1 && q9 == 2) rstart(q9, T + 64'd1);
      else if (scn == 2 && q9 == 2) rstart(q9, vt1 - 64'd1000);  // late: rx_control_gen3 refuses it
      else rstart(q9, T);
    end
    $display("EV %0d RUN1 T %0d vt0 %0d (margin left %0d)", cnt, T, vt0, T - vt0);
    if (scn == 1 && retune) begin
      wait_fed(2, nrun / 2);
      rstop(2); quiet(2);
      wr(sid_ch(2), 8'd152, 32'd1, 0); $display("EV %0d HALT 2", cnt); quiet(2);
      cfg_ddc(2, 32'h1000_0000);
      T = vt1 + margin;
      wr(sid_ch(2), 8'd147, T[31:0], 0); wr(sid_ch(2), 8'd148, T[63:32], 0); arm(2); rstart(2, T);
      $display("EV %0d RETUNE T %0d", cnt, T);
      wait_fed(0, nrun);
      wait_fed(2, nrun);
    end else begin
      if (scn == 4) begin
        // v6.1 mode4 (2026-12-13): every lane MON (own group); SR_MODE 160 switched on ALL 4 lanes while streaming:
        // raw on all 4 back to back, channelizer staggered (lane l 200 l samples later), raw staggered, channelizer on all 4
        wait_fed(0, nrun / 5);
        for (q9 = 0; q9 < 4; q9 = q9 + 1) wr(sid_ch(q9), 8'd160, 32'd1, 0);
        $display("EV %0d MODE all 1", cnt);
        for (q9 = 0; q9 < 4; q9 = q9 + 1) begin wait_fed(q9, 2 * nrun / 5 + 200 * q9); wr(sid_ch(q9), 8'd160, 32'd0, 0); $display("EV %0d MODE %0d 0", cnt, q9); end
        for (q9 = 0; q9 < 4; q9 = q9 + 1) begin wait_fed(q9, 3 * nrun / 5 + 200 * q9); wr(sid_ch(q9), 8'd160, 32'd1, 0); $display("EV %0d MODE %0d 1", cnt, q9); end
        wait_fed(0, 4 * nrun / 5);
        for (q9 = 0; q9 < 4; q9 = q9 + 1) wr(sid_ch(q9), 8'd160, 32'd0, 0);
        $display("EV %0d MODE all 0", cnt);
      end
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9] && !(scn == 2 && q9 == 2)) wait_fed(q9, nrun);
      if (scn == 2) ce(3000);
    end
    if (scn == 0 && ddcf != 0 && neg != 3) pstop;   // neg 3: the unpaired stops (negative control of stop_aligned)
    else for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) rstop(q9);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) quiet(q9);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) begin wr(sid_ch(q9), 8'd152, 32'd1, 0); $display("EV %0d HALT %0d", cnt, q9); end
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) quiet(q9);
    $display("EV %0d END1", cnt);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) proof(q9);
    if (scn == 4) for (q9 = 0; q9 < 4; q9 = q9 + 1) rd(q9, 8'd160);   // RB_MODE after run 1
    for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) begin rd_radio(q9, 8'd0); end
    // run 2 (df only): the RESYNC case, with a resampler step on every lane
    // mode4 run 2: DF group of all 4 lanes with raw REQUESTED on every lane (written before the arm): must be refused
    if ((scn == 0 && neg == 0) || scn == 4) begin
      ce(2000);
      if (scn == 4) begin
        for (q9 = 0; q9 < 4; q9 = q9 + 1) wr(sid_ch(q9), 8'd150, 32'hF, 0);   // SR_GMASK DF first, then the raw request
        for (q9 = 0; q9 < 4; q9 = q9 + 1) wr(sid_ch(q9), 8'd160, 32'd1, 0);
        $display("EV %0d MODE all 1 (DF: must be refused)", cnt);
      end
      // mode4 (2026-12-14): run 2 placed QUIET2 ADC samples before a tone onset (the ADC index = rcyc; at T it is
      // rcyc + margin): the run is short (the 4-lane bench overruns the radio near T + 22k) and at the default timing
      // the detector opened only ~115 frames before the stops (one packet on lanes 0 / 1)
      if (scn == 4 && gph >= 0) begin
        dq = ((gph + 16384 - quiet2 - (rcyc % 32768) - margin) % 32768 + 65536) % 32768;
        repeat (dq) @(posedge radio_clk);
        $display("EV %0d R2WAIT %0d radio ticks (gate phase %0d, quiet %0d before the onset)", cnt, dq, gph, quiet2);
      end
      T = vt0 + margin;
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) cfg_lane(q9, 32'h4000_0000, (scn == 4) ? 4'hF : 4'h5, T);
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) arm(q9);
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) rstart(q9, T);
      $display("EV %0d RUN2 T %0d vt0 %0d (margin left %0d)", cnt, T, vt0, T - vt0);
      // targets fixed once, right after the starts (2026-12-14 mode4: fed[q9] read after the previous lane's wait asked
      // lane 1 for its run-2 samples PLUS nrun -> ~2 x nrun on the later lanes; mode4 run 2 overran the radio there)
      for (q9 = 0; q9 < 4; q9 = q9 + 1) tgt[q9] = fed[q9] + ((n2 > 0) ? n2 : nrun);
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) wait_fed(q9, tgt[q9]);
      if (ddcf != 0) pstop;
      else for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) rstop(q9);
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) quiet(q9);
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) begin wr(sid_ch(q9), 8'd152, 32'd1, 0); $display("EV %0d HALT %0d", cnt, q9); end
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) quiet(q9);
      $display("EV %0d END2", cnt);
      for (q9 = 0; q9 < 4; q9 = q9 + 1) if (act[q9]) proof(q9);
      if (scn == 4) for (q9 = 0; q9 < 4; q9 = q9 + 1) rd(q9, 8'd160);   // RB_MODE after run 2
    end
    ce(3000);
    $display("SYS TK compared %0d mismatched %0d", tk_cmp, tk_bad);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) $display("SYS LANE %0d fed %0d runs %0d xio %0d opk %0d", q9, fed[q9], run[q9], xio[q9], opk[q9]);
    $display("SYS END cycles %0d", cnt);
    for (q9 = 0; q9 < 4; q9 = q9 + 1) begin $fclose(fc[q9]); $fclose(fo[q9]); $fclose(fr[q9]); $fclose(fd[q9]); $fclose(fa[q9]); end
    $finish;
  end
endmodule
