// v7 (2026-12-23): the v6.1 wrapper bench on noc_block_channelizer_v7; only the module name differs. v6.1 text below.
`timescale 1ns/1ps
// v6 block 7 testbench: two noc_block_channelizer_v7 (lanes 0 and 2) + v6_sync_ctrl (NL 4, lanes 1 / 3 tied off) on
// the Ettus UHD-3.15 simulation library (real crossbar, real noc_shell / axi_wrapper, CHDR command / response / data
// packets), wired as block 8 will wire them. Script-driven (model/gen_noc.py writes it; DESIGN.md section 6).
//
// Script lines (integers):
//   1 l a d        settings write to lane l's block (any address: user 128-255 and noc_shell 0-127)
//   2 l a          user readback: logs "RB <l> <a> <hex64>"
//   3 l ht eob time n sidx   queue a CHDR data packet for lane l: n samples stim[sidx ..], has_time, eob, vita_time
//   4 n            advance n ce_clk clocks
//   5 l p          lane l's receiver: p = 1 paused (back-pressure), 0 reading
//   6 l            wait until lane l's packet queue is sent
//   7 n            ce_rst + bus_rst together for n ce clocks, then reconnect every stream
//   8 l s v        force (v 0 / 1) or release (v 2) lane l's core port s: 0 up_stall 1 frame_err 2 gate discard 3 order
//   9              end: drain 6000 clocks, print the summary, finish
//  10 l n          wait until lane l has fed n core input words since its last release
//  11 l s          wait until lane l's state == s
//  12 l a          noc_shell readback (register a): logs "RBS <l> <a> <hex64>"
//  13 l            tap load through lane l: SR_TW_ADDR 0, then 8,224 SR_TW_DATA writes (taps file)
//  14 l a d        tap-write collision on lane l: own write and broadcast write forced onto one clock; logs "COLL ..."
//  15 l            log the values at lane l's v6_lane ports: "PORTS <l> thr fcap win step lo ant ntick gmask k tmo"
//  16 l            wait until lane l is drained: 2000 clocks with no input beat offered, no core input offered, an
//                  empty hold FIFO and no core output
//  19 l            log lane l's live core status and constants: "STAT <l> det_mask gate_mask_open det_occupancy gate_seq
//                  gate_flags frame_count num_taps fft_max pfb_msb"
//  18 l d          after d ce clocks: UHD's graph connect for lane l again, both directions (126 = 1 / 0 on each source,
//                  125 = 1 / 0 on each sink, SIDs, flow control); the streamer's data sequence number restarts at 0
// Plusargs: SCRIPT STIM TAPS OUT.
// Logs: <OUT>_c<l>.txt core input "r data" (r = core_release count), <OUT>_o<l>.txt core output "r data last",
// <OUT>_w<l>.txt every CHDR line leaving lane l's block (its own o_t*) "data last", <OUT>_r<l>.txt every packet the
// testbench receives "P len seq has_time eob" + payload lines; events and readbacks in the simulation log.

`include "sim_exec_report.vh"
`include "sim_clks_rsts.vh"
`include "sim_rfnoc_lib.svh"

module tb_noc;
  parameter GATING = 1;
  localparam BUS_CLK_PERIOD = 5.333;
  localparam CE_CLK_PERIOD  = 4.667;
  `RFNOC_SIM_INIT(2, 2, BUS_CLK_PERIOD, CE_CLK_PERIOD);
  `RFNOC_ADD_BLOCK_CUSTOM(noc_block_lane0, 0)
  `RFNOC_ADD_BLOCK_CUSTOM(noc_block_lane2, 1)

  // ---------------------------------------------------------------- the two wrappers + the controller
  wire [63:0] cnt;
  wire  [3:0] rel, mask_err, member_missing;
  wire        arm_ok0, armed0, ready0, fill0, arm_ok2, armed2, ready2, fill2;
  wire  [3:0] gm0, gm2, k0, k2;
  wire [19:0] tmo0, tmo2;
  wire        two0_we, two2_we;
  wire [13:0] two0_addr, two2_addr;
  wire [24:0] two0_data, two2_data;

  noc_block_channelizer_v7 #(.INST_ID(0), .GATING(GATING), .TICK_LOG2(10)) noc_block_lane0 (
    .bus_clk(bus_clk), .bus_rst(bus_rst), .ce_clk(ce_clk), .ce_rst(ce_rst),
    .i_tdata(noc_block_lane0_i_tdata), .i_tlast(noc_block_lane0_i_tlast), .i_tvalid(noc_block_lane0_i_tvalid),
    .i_tready(noc_block_lane0_i_tready), .o_tdata(noc_block_lane0_o_tdata), .o_tlast(noc_block_lane0_o_tlast),
    .o_tvalid(noc_block_lane0_o_tvalid), .o_tready(noc_block_lane0_o_tready), .debug(),
    .sync_cnt(cnt), .sync_release(rel[0]), .sync_mask_err(mask_err[0]), .sync_member_missing(member_missing[0]),
    .sync_arm_ok(arm_ok0), .sync_armed(armed0), .sync_ready(ready0), .sync_fill(fill0),
    .sync_gmask(gm0), .sync_k(k0), .sync_tmo(tmo0),
    .tw_o_we(two0_we), .tw_o_addr(two0_addr), .tw_o_data(two0_data),
    .tw_i_we(1'b0), .tw_i_addr(14'd0), .tw_i_data(25'd0));

  noc_block_channelizer_v7 #(.INST_ID(2), .GATING(GATING), .TICK_LOG2(10)) noc_block_lane2 (
    .bus_clk(bus_clk), .bus_rst(bus_rst), .ce_clk(ce_clk), .ce_rst(ce_rst),
    .i_tdata(noc_block_lane2_i_tdata), .i_tlast(noc_block_lane2_i_tlast), .i_tvalid(noc_block_lane2_i_tvalid),
    .i_tready(noc_block_lane2_i_tready), .o_tdata(noc_block_lane2_o_tdata), .o_tlast(noc_block_lane2_o_tlast),
    .o_tvalid(noc_block_lane2_o_tvalid), .o_tready(noc_block_lane2_o_tready), .debug(),
    .sync_cnt(cnt), .sync_release(rel[2]), .sync_mask_err(mask_err[2]), .sync_member_missing(member_missing[2]),
    .sync_arm_ok(arm_ok2), .sync_armed(armed2), .sync_ready(ready2), .sync_fill(fill2),
    .sync_gmask(gm2), .sync_k(k2), .sync_tmo(tmo2),
    .tw_o_we(two2_we), .tw_o_addr(two2_addr), .tw_o_data(two2_data),
    .tw_i_we(two0_we), .tw_i_addr(two0_addr), .tw_i_data(two0_data));

  // block 8 wiring: K / TMO from lane 0; gmask {lane 3 .. lane 0}; lanes 1 / 3 absent (never armed)
  v6_sync_ctrl #(.NL(4)) ctrl (
    .clk(ce_clk), .ce_rst(ce_rst), .k_in(k0), .tmo_in(tmo0), .gmask({4'b1000, gm2, 4'b0010, gm0}),
    .arm_ok({1'b0, arm_ok2, 1'b0, arm_ok0}), .armed({1'b0, armed2, 1'b0, armed0}),
    .ready({1'b0, ready2, 1'b0, ready0}), .fill({1'b0, fill2, 1'b0, fill0}),
    .release_out(rel), .mask_err(mask_err), .member_missing(member_missing), .cnt(cnt));

  // ---------------------------------------------------------------- stimulus
  reg [31:0] stim [0:262143];
  reg [24:0] taps [0:8223];
  reg [8*256-1:0] f_script, f_stim, f_taps, f_out, nm;
  integer fc [0:1], fo [0:1], fw [0:1], fr [0:1];
  integer run [0:1], fed [0:1], since_rel [0:1];
  reg [1:0] pause = 2'b00;

  // per-stream packet queues (stream 0 = lane 0, stream 1 = lane 2)
  integer qh [0:1], qt [0:1];
  reg        q_ht [0:1][0:1023], q_eob [0:1][0:1023];
  reg [63:0] q_time [0:1][0:1023];
  integer    q_n [0:1][0:1023], q_s [0:1][0:1023];
  reg  [1:0] busy = 2'b00;
  reg        hold_tx = 1'b0;          // senders / receivers wait while the bench resets and reconnects
  reg [11:0] seq [0:1];

  function integer sidx_of(input integer l); sidx_of = (l == 0) ? 0 : 1; endfunction

  // ---------------------------------------------------------------- monitors (ce_clk: core input / output; bus_clk: o_t*)
  wire [1:0] cv  = {noc_block_lane2.u_lane.core_valid & noc_block_lane2.u_lane.core_ready,
                    noc_block_lane0.u_lane.core_valid & noc_block_lane0.u_lane.core_ready};
  wire [1:0] crl = {noc_block_lane2.u_lane.core_release, noc_block_lane0.u_lane.core_release};
  wire [31:0] cd0 = noc_block_lane0.u_lane.core_data, cd2 = noc_block_lane2.u_lane.core_data;
  wire [1:0] ov  = {noc_block_lane2.s_axis_data_tvalid & noc_block_lane2.s_axis_data_tready,
                    noc_block_lane0.s_axis_data_tvalid & noc_block_lane0.s_axis_data_tready};
  wire [1:0] ol  = {noc_block_lane2.s_axis_data_tlast, noc_block_lane0.s_axis_data_tlast};
  wire [31:0] od0 = noc_block_lane0.s_axis_data_tdata, od2 = noc_block_lane2.s_axis_data_tdata;
  integer xio [0:1];
  integer opk [0:1];                 // packets handed to the framer (tlast beats accepted), as the bench counts them
  integer i;
  always @(posedge ce_clk) begin
    for (i = 0; i < 2; i = i + 1) begin
      if (crl[i]) begin run[i] = run[i] + 1; since_rel[i] = 0; $fwrite(fc[i], "G %0d\n", run[i]); end
      if (cv[i]) begin
        $fwrite(fc[i], "%0d %08x\n", run[i], i ? cd2 : cd0); fed[i] = fed[i] + 1; since_rel[i] = since_rel[i] + 1;
        if (^(i ? cd2 : cd0) === 1'bx) xio[i] = xio[i] + 1;
      end
      if (ov[i]) begin
        $fwrite(fo[i], "%0d %08x %0d\n", run[i], i ? od2 : od0, ol[i]);
        if (ol[i]) opk[i] = opk[i] + 1;
        if (^{(i ? od2 : od0), ol[i]} === 1'bx) xio[i] = xio[i] + 1;
      end
    end
  end
  always @(posedge bus_clk) begin
    if (noc_block_lane0_o_tvalid & noc_block_lane0_o_tready) $fwrite(fw[0], "%016x %0d\n", noc_block_lane0_o_tdata, noc_block_lane0_o_tlast);
    if (noc_block_lane2_o_tvalid & noc_block_lane2_o_tready) $fwrite(fw[1], "%016x %0d\n", noc_block_lane2_o_tdata, noc_block_lane2_o_tlast);
  end

  // ---------------------------------------------------------------- senders and receivers (one per stream)
  task automatic send_one(input integer s);
    cvita_pkt_t pkt;
    cvita_payload_t pl;
    integer k, n, b;
    logic [63:0] line;
    begin
      n = q_n[s][qh[s] % 1024]; b = q_s[s][qh[s] % 1024];
      pl = {};
      for (k = 0; k < n; k = k + 2) begin
        line = {stim[b + k], (k + 1 < n) ? stim[b + k + 1] : 32'd0};
        pl.push_back(line);
      end
      pkt.payload = pl;
      pkt.hdr = '{pkt_type:DATA, has_time:q_ht[s][qh[s] % 1024], eob:q_eob[s][qh[s] % 1024], seqnum:seq[s],
                  length:16'(8 * (1 + q_ht[s][qh[s] % 1024]) + 4 * n),
                  src_sid:16'(sid_noc_block_tb + s), dst_sid:(s == 0) ? sid_noc_block_lane0 : sid_noc_block_lane2,
                  timestamp:q_time[s][qh[s] % 1024]};
      tb_streamer.push_pkt(pkt, s);
      seq[s] = seq[s] + 12'd1;
    end
  endtask

  genvar gs;
  generate for (gs = 0; gs < 2; gs = gs + 1) begin : SR
    initial begin
      @(negedge ce_rst);
      forever begin
        if (qh[gs] != qt[gs] && !hold_tx) begin busy[gs] = 1'b1; send_one(gs); qh[gs] = qh[gs] + 1; busy[gs] = 1'b0; end
        else @(posedge ce_clk);
      end
    end
    initial begin : RX
      cvita_pkt_t p;
      integer k;
      @(negedge ce_rst);
      while (!tb_streamer.get_upstream_connected(gs)) @(posedge ce_clk);
      forever begin
        while (pause[gs] || hold_tx) @(posedge ce_clk);
        tb_streamer.pull_pkt(p, gs);
        $fwrite(fr[gs], "P %0d %0d %0d %0d %0d\n", p.hdr.length, p.hdr.seqnum, p.hdr.has_time, p.hdr.eob, p.payload.size());
        for (k = 0; k < p.payload.size(); k = k + 1) $fwrite(fr[gs], "%016x\n", p.payload[k]);
      end
    end
  end endgenerate

  // ---------------------------------------------------------------- connect (as UHD's graph connect)
  // UHD's graph connect for one lane, both directions: clears (126 on the source, 125 on the sink), SIDs, flow control
  task automatic connect_lane(input integer l);
    begin
      if (l == 0) begin
        `RFNOC_CONNECT_BLOCK_PORT(noc_block_tb, 0, noc_block_lane0, 0, SC16, 364);
        `RFNOC_CONNECT_BLOCK_PORT(noc_block_lane0, 0, noc_block_tb, 0, SC16, 364);
      end else begin
        `RFNOC_CONNECT_BLOCK_PORT(noc_block_tb, 1, noc_block_lane2, 0, SC16, 364);
        `RFNOC_CONNECT_BLOCK_PORT(noc_block_lane2, 0, noc_block_tb, 1, SC16, 364);
      end
      seq[sidx_of(l)] = 12'd0;
    end
  endtask
  task automatic connect_all;
    begin connect_lane(0); connect_lane(2); end
  endtask

  function [15:0] sid_of(input integer l); sid_of = (l == 0) ? sid_noc_block_lane0 : sid_noc_block_lane2; endfunction

  // ---------------------------------------------------------------- script
  integer fs, op, a1, a2, a3, a5, a6, rc, to, k;
  reg [63:0] a4, rb;
  task automatic ce(input integer n); integer m; begin for (m = 0; m < n; m = m + 1) @(posedge ce_clk); end endtask

  initial begin
    if (!$value$plusargs("SCRIPT=%s", f_script)) begin $display("need SCRIPT"); $finish; end
    if (!$value$plusargs("STIM=%s", f_stim)) begin $display("need STIM"); $finish; end
    if (!$value$plusargs("TAPS=%s", f_taps)) f_taps = "taps.hex";
    if (!$value$plusargs("OUT=%s", f_out)) f_out = "log";
    $readmemh(f_stim, stim);
    $readmemh(f_taps, taps);
    for (k = 0; k < 2; k = k + 1) begin
      qh[k] = 0; qt[k] = 0; run[k] = 0; fed[k] = 0; since_rel[k] = 0; xio[k] = 0; seq[k] = 12'd0; opk[k] = 0;
      $sformat(nm, "%0s_c%0d.txt", f_out, k); fc[k] = $fopen(nm, "w");
      $sformat(nm, "%0s_o%0d.txt", f_out, k); fo[k] = $fopen(nm, "w");
      $sformat(nm, "%0s_w%0d.txt", f_out, k); fw[k] = $fopen(nm, "w");
      $sformat(nm, "%0s_r%0d.txt", f_out, k); fr[k] = $fopen(nm, "w");
    end
    $display("NOC CONFIG GATING %0d", GATING);
    while (bus_rst || ce_rst) @(posedge ce_clk);
    ce(1200);                         // UHD connects long after the FPGA reset: the lanes are quiet by then
    connect_all();
    fs = $fopen(f_script, "r");
    while (!$feof(fs)) begin
      rc = $fscanf(fs, "%d", op);
      if (rc != 1) begin rc = $fgetc(fs); end
      else case (op)
        1: begin rc = $fscanf(fs, "%d %d %d\n", a1, a2, a3); tb_config.write_reg(sid_of(a1), a2[7:0], a3[31:0]); end
        2: begin rc = $fscanf(fs, "%d %d\n", a1, a2); tb_config.read_user_reg(sid_of(a1), a2[7:0], rb);
             $display("RB %0d %0d %016x", a1, a2, rb); end
        3: begin rc = $fscanf(fs, "%d %d %d %d %d %d\n", a1, a2, a3, a4, a5, a6); k = sidx_of(a1);
             if (qt[k] - qh[k] >= 1023) begin $display("BAD OP queue overflow"); $finish; end
             q_ht[k][qt[k] % 1024] = a2; q_eob[k][qt[k] % 1024] = a3; q_time[k][qt[k] % 1024] = a4;
             q_n[k][qt[k] % 1024] = a5; q_s[k][qt[k] % 1024] = a6; qt[k] = qt[k] + 1; end
        4: begin rc = $fscanf(fs, "%d\n", a1); ce(a1); end
        5: begin rc = $fscanf(fs, "%d %d\n", a1, a2); pause[sidx_of(a1)] = a2; end
        6: begin rc = $fscanf(fs, "%d\n", a1); k = sidx_of(a1); to = 0;
             while ((qh[k] != qt[k] || busy[k]) && to < 2000000) begin @(posedge ce_clk); to = to + 1; end
             if (to >= 2000000) $display("TIMEOUT send %0d", a1); end
        7: begin rc = $fscanf(fs, "%d\n", a1);
             hold_tx = 1'b1; while (busy) @(posedge ce_clk);
             @(posedge ce_clk); ce_rst = 1'b1; bus_rst = 1'b1; ce(a1); ce_rst = 1'b0; bus_rst = 1'b0; opk[0] = 0; opk[1] = 0;
             $display("EV %0d RESET %0d", cnt, a1); ce(1200);
             tb_streamer.reset(); tb_config.reset();
             tb_streamer.set_src_sid(16'(sid_noc_block_tb), 0); tb_streamer.set_src_sid(16'(sid_noc_block_tb + 1), 1);
             tb_config.set_src_sid(16'(sid_tb_config), 0);
             connect_all(); hold_tx = 1'b0; end
        8: begin rc = $fscanf(fs, "%d %d %d\n", a1, a2, a3);
             if (a1 == 0) case (a2)
               0: if (a3 == 2) release noc_block_lane0.up_stall;  else force noc_block_lane0.up_stall  = a3[0];
               1: if (a3 == 2) release noc_block_lane0.frame_err; else force noc_block_lane0.frame_err = a3[0];
               // the gate's flag bits at the lane's port (the wrapper's own f_disc / f_order selection is under test)
               2: if (a3 == 2) release noc_block_lane0.gate_flags[3];    else force noc_block_lane0.gate_flags[3] = a3[0];
               3: if (a3 == 2) release noc_block_lane0.gate_flags[1];    else force noc_block_lane0.gate_flags[1] = a3[0];
             endcase
             $display("EV %0d FORCE %0d %0d %0d", cnt, a1, a2, a3); end
        9: begin
             ce(6000);
             for (k = 0; k < 2; k = k + 1)
               $display("NOC LANE %0d fed %0d runs %0d xio %0d sent %0d", k ? 2 : 0, fed[k], run[k], xio[k], qh[k]);
             $display("NOC END cycles %0d", cnt);
             for (k = 0; k < 2; k = k + 1) begin $fclose(fc[k]); $fclose(fo[k]); $fclose(fw[k]); $fclose(fr[k]); end
             $finish; end
        10: begin rc = $fscanf(fs, "%d %d\n", a1, a2); k = sidx_of(a1); to = 0;
             while (since_rel[k] < a2 && to < 2000000) begin @(posedge ce_clk); to = to + 1; end
             if (to >= 2000000) $display("TIMEOUT fed %0d %0d", a1, a2); end
        11: begin rc = $fscanf(fs, "%d %d\n", a1, a2); to = 0;
             while (((a1 == 0) ? noc_block_lane0.state : noc_block_lane2.state) != a2 && to < 2000000) begin
               @(posedge ce_clk); to = to + 1; end
             if (to >= 2000000) $display("TIMEOUT state %0d %0d", a1, a2); end
        12: begin rc = $fscanf(fs, "%d %d\n", a1, a2); tb_config.read_reg(sid_of(a1), a2[7:0], rb);
             $display("RBS %0d %0d %016x", a1, a2, rb); end
        13: begin rc = $fscanf(fs, "%d\n", a1);
             tb_config.write_reg(sid_of(a1), 8'd154, 32'd0);
             for (k = 0; k < 8224; k = k + 1) tb_config.write_reg(sid_of(a1), 8'd155, {7'd0, taps[k]});
             $display("EV %0d TAPLOAD %0d", cnt, a1); end
        14: begin rc = $fscanf(fs, "%d %d %d\n", a1, a2, a3);
             // lane 2: own write (address SR_TW_ADDR pointer, data a3) and a broadcast write (address a2, data ~a3) on one clock
             @(negedge ce_clk);
             force noc_block_lane2.twd_p = 1'b1; force noc_block_lane2.twd_reg = a3[24:0];
             force noc_block_lane2.twi_we = 1'b1; force noc_block_lane2.twi_addr = a2[13:0]; force noc_block_lane2.twi_data = ~a3[24:0];
             #0.1;                         // the values the lane takes on the coming edge
             $display("COLL %0d %0d %0d %0d", noc_block_lane2.lane_tw_we, noc_block_lane2.lane_tw_addr,
                      noc_block_lane2.lane_tw_data, noc_block_lane2.tw_ptr);
             @(negedge ce_clk);
             release noc_block_lane2.twd_p; release noc_block_lane2.twd_reg;
             release noc_block_lane2.twi_we; release noc_block_lane2.twi_addr; release noc_block_lane2.twi_data;
             noc_block_lane2.twi_we = 1'b0;   // a released reg keeps the forced value until its next assignment
             end
        15: begin rc = $fscanf(fs, "%d\n", a1);
             if (a1 == 0) $display("PORTS 0 %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d", noc_block_lane0.u_lane.thr_t,
               noc_block_lane0.u_lane.fcap, noc_block_lane0.u_lane.win_half, noc_block_lane0.u_lane.step,
               noc_block_lane0.u_lane.lo_half, noc_block_lane0.u_lane.ant, noc_block_lane0.u_lane.n_tick,
               ctrl.gmask[3:0], ctrl.k_in, ctrl.tmo_in);
             else $display("PORTS 2 %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d", noc_block_lane2.u_lane.thr_t,
               noc_block_lane2.u_lane.fcap, noc_block_lane2.u_lane.win_half, noc_block_lane2.u_lane.step,
               noc_block_lane2.u_lane.lo_half, noc_block_lane2.u_lane.ant, noc_block_lane2.u_lane.n_tick,
               ctrl.gmask[11:8], ctrl.k_in, ctrl.tmo_in); end
        16: begin rc = $fscanf(fs, "%d\n", a1); to = 0; k = 0;
             while (k < 2000 && to < 2000000) begin
               @(posedge ce_clk); to = to + 1;
               if ((a1 == 0) ? (noc_block_lane0.s_axis_data_tvalid | noc_block_lane0.u_lane.core_valid |
                                (noc_block_lane0.u_lane.u_sync.lvl != 0) | noc_block_lane0.m_axis_data_tvalid)
                             : (noc_block_lane2.s_axis_data_tvalid | noc_block_lane2.u_lane.core_valid |
                                (noc_block_lane2.u_lane.u_sync.lvl != 0) | noc_block_lane2.m_axis_data_tvalid)) k = 0;
               else k = k + 1;
             end
             if (to >= 2000000) $display("TIMEOUT quiet %0d", a1); end
        18: begin rc = $fscanf(fs, "%d %d\n", a1, a2); ce(a2);
             $display("EV %0d CLEAR %0d", cnt, a1);
             k = sidx_of(a1); hold_tx = 1'b1; while (busy[k]) @(posedge ce_clk);
             // UHD clears only an idle connection: a clear of the testbench block's output while a packet is still on
             // the crossbar cuts it (no tlast) and the crossbar's packet-atomic mux to the lane then waits forever
             to = 0;
             while (to < 50) begin
               @(posedge bus_clk);
               if (noc_block_tb_o_tvalid | ((a1 == 0) ? noc_block_lane0_i_tvalid : noc_block_lane2_i_tvalid)) to = 0;
               else to = to + 1;
             end
             connect_lane(a1); hold_tx = 1'b0; end
        19: begin rc = $fscanf(fs, "%d\n", a1);
             if (a1 == 0) $display("STAT 0 %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d", noc_block_lane0.det_mask, noc_block_lane0.gate_mask_open,
               noc_block_lane0.det_occupancy, noc_block_lane0.gate_seq, noc_block_lane0.gate_flags, noc_block_lane0.frame_count,
               noc_block_lane0.core_num_taps, noc_block_lane0.core_fft_max, noc_block_lane0.core_pfb_msb,
               noc_block_lane0.lvl_max, noc_block_lane0.stale_pkts, noc_block_lane0.notime_pkts, noc_block_lane0.rs_sat_cnt, opk[0]);
             else $display("STAT 2 %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d", noc_block_lane2.det_mask, noc_block_lane2.gate_mask_open,
               noc_block_lane2.det_occupancy, noc_block_lane2.gate_seq, noc_block_lane2.gate_flags, noc_block_lane2.frame_count,
               noc_block_lane2.core_num_taps, noc_block_lane2.core_fft_max, noc_block_lane2.core_pfb_msb,
               noc_block_lane2.lvl_max, noc_block_lane2.stale_pkts, noc_block_lane2.notime_pkts, noc_block_lane2.rs_sat_cnt, opk[1]); end
        default: begin $display("BAD OP %0d", op); $finish; end
      endcase
    end
    $display("SCRIPT ended without end op"); $finish;
  end

  // events for the checker
  reg r0d = 0, r2d = 0, f0d = 0, f2d = 0, g0d = 0, g2d = 0;
  integer since_clr [0:1], kc;
  reg [1:0] dfe = 2'b11;
  initial begin since_clr[0] = 1000000; since_clr[1] = 1000000; end
  always @(posedge ce_clk) begin
    if (ready0 & ~r0d) $display("EV %0d RDY 0", cnt);
    if (ready2 & ~r2d) $display("EV %0d RDY 2", cnt);
    if (fill0 & ~f0d)  $display("EV %0d FILL 0", cnt);
    if (fill2 & ~f2d)  $display("EV %0d FILL 2", cnt);
    if (noc_block_lane0.u_lane.gate_hold & ~g0d) $display("EV %0d GHOLD 0", cnt);
    if (noc_block_lane2.u_lane.gate_hold & ~g2d) $display("EV %0d GHOLD 2", cnt);
    // a deframer beat taken within 64 clocks of a clear (fixed window, whatever the RTL's hold is) / the first
    // clock after a clear at which the deframer has nothing to offer (its FIFO reset is done)
    for (kc = 0; kc < 2; kc = kc + 1) begin
      if ((kc ? noc_block_lane2.clear_tx_seqnum : noc_block_lane0.clear_tx_seqnum)) begin since_clr[kc] = 0; dfe[kc] = 1'b0; end
      else if (since_clr[kc] < 1000000) since_clr[kc] = since_clr[kc] + 1;
      if (since_clr[kc] < 64 && (kc ? (noc_block_lane2.m_axis_data_tvalid & noc_block_lane2.m_axis_data_tready)
                                    : (noc_block_lane0.m_axis_data_tvalid & noc_block_lane0.m_axis_data_tready)))
        $display("EV %0d CLRBEAT %0d", cnt, kc ? 2 : 0);
      if (!dfe[kc] && since_clr[kc] < 1000 && !(kc ? noc_block_lane2.m_axis_data_tvalid : noc_block_lane0.m_axis_data_tvalid)) begin
        dfe[kc] = 1'b1; $display("EV %0d DFEMPTY %0d %0d", cnt, kc ? 2 : 0, since_clr[kc]); end
    end
    r0d <= ready0; r2d <= ready2; f0d <= fill0; f2d <= fill2;
    g0d <= noc_block_lane0.u_lane.gate_hold; g2d <= noc_block_lane2.u_lane.gate_hold;
    if (arm_ok0) $display("EV %0d ARM 0", cnt);
    if (arm_ok2) $display("EV %0d ARM 2", cnt);
    if (rel[0])  $display("EV %0d REL 0", cnt);
    if (rel[2])  $display("EV %0d REL 2", cnt);
    if (noc_block_lane0.clear_tx_seqnum) $display("EV %0d CLRTX 0", cnt);
    if (noc_block_lane2.clear_tx_seqnum) $display("EV %0d CLRTX 2", cnt);
  end
endmodule
