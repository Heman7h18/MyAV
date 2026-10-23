// tb_coherent_start -- do all 4 chains start on the SAME radio clock edge with the SAME sample? (2026-10-23, local only)
//
// PART A (radio_clk 200 MHz, the REAL Ettus UHD-3.15 RTL, unmodified):
//   2 x timekeeper      = the two radio cores of x300_core (noc_block_radio_core_i0 / _i1, each has its own counter)
//   4 x rx_control_gen3 = the 4 RX channels (ch0,ch1 on radio core 0; ch2,ch3 on radio core 1), exactly as
//                         radio_datapath_core wires them: vita_time from its radio core, strobe = 1 (200 MS/s ADC)
//   One shared ADC sample counter adc_n feeds all 4 channels (= one walkie heard by all antennas), so every
//   sample carries its own index: if two chains output the same first sample, they started on the same edge.
//   Phases:
//     A0  power-up: the two radio cores' counters disagree (core 1 set to a different time, as after power-up)
//     A1  time sync: both counters armed (SR_TIME_CTRL sync bit, written at DIFFERENT cycles), one sync_in pulse
//     A2  coherent START: timed command "start at T" to all 4 channels, written at 4 different cycles
//     A3  STOP, then RESYNC: a new timed start T2, commands in the reverse order
//     A4  negative control: UNTIMED start (send_imm), commands at different cycles -> starts must DIFFER
//     A5  negative control: ch3's command arrives AFTER T -> ch3 must refuse it (ERR_LATECMD), never start late
//     A6  negative control: radio core 1's counter knocked ~780 ticks off (no sync) -> ch2/ch3 must start that much late
//   Check per phase: cycle of the first data beat, its sample (adc index) and its timestamp, all 4 channels.
// PART B (ce_clk 214.286 MHz, the REAL v5 channelizer core chan_top_2x_gated, 4 instances as in the image):
//   Each channelizer gets the stream its chain started with in A3 (first sample n0[c]), decimated by 8 (a simple
//   model of the DDC -- the DDC itself is NOT simulated here), and each one's input starts at a DIFFERENT ce_clk
//   cycle (skew 0 / 7 / 300 cycles: different crossbar/DDC delays). Instance 3 is a negative control: started ONE
//   decimated sample late. Check: output frames of 0,1,2 identical record for record (same frames, different clock
//   edges); instance 3 must differ.
// Verdict lines start with "CHECK" and "VERDICT"; transcript -> run the sim, read the Tcl console / xsim log.
`timescale 1ns/1ps
module tb_coherent_start;

// ====================================================================== PART A: radios
reg rclk = 1'b0;  always #2.5 rclk = ~rclk;          // radio_clk 200 MHz
reg rrst = 1'b1;
reg [31:0] rcyc = 0;     always @(posedge rclk) rcyc <= rcyc + 1;
reg [63:0] adc_n = 0;    always @(posedge rclk) adc_n <= adc_n + 1;   // ADC sample index, shared by all antennas
reg sync_in = 1'b0;                                                   // = time_sync_r in x300_core.v:250

// settings buses (one per timekeeper, one per channel, as in noc_block_radio_core)
reg  [1:0]  tk_stb = 0;  reg [15:0] tk_addr = 0;  reg [63:0]  tk_data = 0;
reg  [3:0]  rc_stb = 0;  reg [31:0] rc_addr = 0;  reg [127:0] rc_data = 0;
wire [63:0] vt0, vt1;

timekeeper #(.SR_TIME_HI(0), .SR_TIME_LO(1), .SR_TIME_CTRL(2), .INCREMENT(64'h1)) u_tk0 (
    .clk(rclk), .reset(rrst), .pps(1'b0), .sync_in(sync_in), .strobe(1'b1),
    .set_stb(tk_stb[0]), .set_addr(tk_addr[7:0]), .set_data(tk_data[31:0]),
    .vita_time(vt0), .vita_time_lastpps(), .sync_out());
timekeeper #(.SR_TIME_HI(0), .SR_TIME_LO(1), .SR_TIME_CTRL(2), .INCREMENT(64'h1)) u_tk1 (
    .clk(rclk), .reset(rrst), .pps(1'b0), .sync_in(sync_in), .strobe(1'b1),
    .set_stb(tk_stb[1]), .set_addr(tk_addr[15:8]), .set_data(tk_data[63:32]),
    .vita_time(vt1), .vita_time_lastpps(), .sync_out());

wire [31:0]  rx_tdata [0:3];
wire [127:0] rx_tuser [0:3];
wire [3:0]   rx_tvalid, rx_tlast, rx_run;
genvar g;
generate for (g = 0; g < 4; g = g + 1) begin : CH
  rx_control_gen3 #(.WIDTH(32)) u_rx (
    .clk(rclk), .reset(rrst), .clear(1'b0),
    .vita_time(g < 2 ? vt0 : vt1), .sid(32'h0), .resp_sid(32'h0),
    .set_stb(rc_stb[g]), .set_addr(rc_addr[g*8 +: 8]), .set_data(rc_data[g*32 +: 32]),
    .rx_tdata(rx_tdata[g]), .rx_tlast(rx_tlast[g]), .rx_tvalid(rx_tvalid[g]), .rx_tready(1'b1), .rx_tuser(rx_tuser[g]),
    .resp_tdata(), .resp_tuser(), .resp_tlast(), .resp_tvalid(), .resp_tready(1'b1),
    .run(rx_run[g]), .sample(adc_n[31:0]), .strobe(1'b1));
end endgenerate

// settings writes, driven on the falling edge (no race with the rising-edge registers)
task automatic tk_wr(input integer k, input [7:0] a, input [31:0] d);
  begin @(negedge rclk); tk_stb[k] = 1'b1; tk_addr[k*8 +: 8] = a; tk_data[k*32 +: 32] = d;
        @(negedge rclk); tk_stb[k] = 1'b0; end
endtask
task automatic rc_wr(input integer c, input [7:0] a, input [31:0] d);
  begin @(negedge rclk); rc_stb[c] = 1'b1; rc_addr[c*8 +: 8] = a; rc_data[c*32 +: 32] = d;
        @(negedge rclk); rc_stb[c] = 1'b0; end
endtask
// one stream command = COMMAND word, TIME_HI, TIME_LO (the TIME_LO write pushes it into the command FIFO)
// command word {send_imm, chain, reload, stop, numlines[27:0]} -- UHD continuous streaming: chain = reload = 1
task automatic cmd(input integer c, input imm, input stp, input [63:0] t);
  begin rc_wr(c, 8'd0, {imm, ~stp, ~stp, stp, (stp ? 28'd0 : 28'd364)}); rc_wr(c, 8'd1, t[63:32]); rc_wr(c, 8'd2, t[31:0]); end
endtask
task automatic waitc(input integer n); begin repeat (n) @(posedge rclk); end endtask

// ---- monitor: first data beat and first error packet per channel, per phase
integer    phase = -1;
reg [3:0]  armed = 0;                 // waiting for the first beat of this phase
reg [31:0] f_cyc [0:3];  reg [31:0] f_smp [0:3];  reg [63:0] f_ts [0:3];  reg [31:0] f_err [0:3];
reg [3:0]  got = 0, err = 0, tsg = 0;
integer c;
generate for (g = 0; g < 4; g = g + 1) begin : MON      // one monitor per channel
  always @(posedge rclk) if (rx_tvalid[g] && armed[g]) begin
    if (rx_tuser[g][127:126] == 2'b11) begin            // error packet (context packet, first word = code)
      if (!err[g]) begin err[g] <= 1'b1; f_err[g] <= rx_tdata[g]; end
    end else begin
      if (!got[g]) begin got[g] <= 1'b1; f_cyc[g] <= rcyc; f_smp[g] <= rx_tdata[g]; end
      // the packet timestamp is valid on the tlast beat (rx_control_gen3 updates start_time on the first
      // sample's edge, and chdr_framer takes the header from the tlast beat)
      if (rx_tlast[g] && !tsg[g]) begin tsg[g] <= 1'b1; f_ts[g] <= rx_tuser[g][63:0]; end
    end
  end
end endgenerate
task automatic arm; begin armed = 4'hF; got = 0; err = 0; tsg = 0; end endtask

// ---- time sync watchdog: once synced, the two radio cores' counters must agree on EVERY cycle
reg vt_watch = 1'b0; integer vt_bad = 0; integer vt_good = 0;
always @(posedge rclk) if (vt_watch) begin if (vt0 !== vt1) vt_bad = vt_bad + 1; else vt_good = vt_good + 1; end

integer fails = 0;
task automatic report(input [8*40-1:0] name, input integer expect_same);
  integer k; reg same;
  begin
    same = (&got) && (&tsg) && got[0] && got[1] && got[2] && got[3] &&
           f_cyc[0] == f_cyc[1] && f_cyc[0] == f_cyc[2] && f_cyc[0] == f_cyc[3] &&
           f_smp[0] == f_smp[1] && f_smp[0] == f_smp[2] && f_smp[0] == f_smp[3] &&
           f_ts[0]  == f_ts[1]  && f_ts[0]  == f_ts[2]  && f_ts[0]  == f_ts[3];
    $display("---- %0s", name);
    for (k = 0; k < 4; k = k + 1)
      if (got[k]) $display("     ch%0d: first sample on radio_clk cycle %0d, sample (adc index) %0d, packet timestamp %0d%s", k,
                           f_cyc[k], f_smp[k], f_ts[k], err[k] ? "  + error packet" : "");
      else if (err[k]) $display("     ch%0d: NO data -- error packet, code %0d (%0s)", k, f_err[k],
                                f_err[k] == 2 ? "ERR_LATECMD: command arrived after T, start refused" : "other");
      else $display("     ch%0d: nothing", k);
    if (expect_same == 1) begin
      $display("CHECK %0s: %0s", name, (same === 1'b1) ? "PASS -- all 4 on the SAME clock edge, SAME sample, SAME timestamp" : "FAIL");
      if (same !== 1'b1) fails = fails + 1;
    end else begin
      $display("CHECK %0s (negative control): %0s", name,
               (same === 1'b1) ? "FAIL -- the check could not see the difference" : "PASS -- difference detected, as it must be");
      if (same === 1'b1) fails = fails + 1;
    end
  end
endtask

task automatic stop_all;
  integer k;
  begin
    armed = 0;
    for (k = 0; k < 4; k = k + 1) cmd(k, 1'b1, 1'b1, 64'd0);       // stop (send_imm), as UHD STREAM_MODE_STOP
    wait (rx_run == 4'b0); waitc(50);
  end
endtask

reg [63:0] T;
integer n0 [0:3];             // first sample index of each chain after the coherent RESYNC (fed to part B)
reg partA_done = 1'b0;

initial begin
  waitc(10); rrst = 1'b0; waitc(10);
  for (c = 0; c < 4; c = c + 1) rc_wr(c, 8'd4, 32'd364);             // SR_RX_CTRL_MAXLEN = spp 364

  // A0: power-up -- radio core 1's counter is somewhere else
  phase = 0; tk_wr(1, 8'd0, 32'd0); tk_wr(1, 8'd1, 32'd123456); tk_wr(1, 8'd2, 32'd1);   // set_time_now on core 1
  waitc(5);
  $display("---- A0 power-up: radio core 0 time %0d, radio core 1 time %0d (differ by %0d)", vt0, vt1, vt1 - vt0);

  // A1: time sync -- arm both with the same "time at next sync", at different cycles; then ONE sync_in pulse
  phase = 1;
  tk_wr(0, 8'd0, 32'd0); tk_wr(0, 8'd1, 32'd1000000); tk_wr(0, 8'd2, 32'd4);          // SR_TIME_CTRL bit 2 = sync
  waitc(237);
  tk_wr(1, 8'd0, 32'd0); tk_wr(1, 8'd1, 32'd1000000); tk_wr(1, 8'd2, 32'd4);
  waitc(100);
  @(negedge rclk) sync_in = 1'b1; @(negedge rclk) sync_in = 1'b0;
  waitc(2); vt_watch = 1'b1;
  $display("---- A1 time sync: one sync_in pulse -> core 0 time %0d, core 1 time %0d", vt0, vt1);

  // A2: coherent START -- "start at T" written to the 4 channels at 4 different cycles
  phase = 2; arm; T = vt0 + 4000;
  cmd(0, 1'b0, 1'b0, T); waitc(411); cmd(1, 1'b0, 1'b0, T); waitc(879); cmd(2, 1'b0, 1'b0, T); waitc(713); cmd(3, 1'b0, 1'b0, T);
  wait (vt0 > T + 600);
  $display("     (commands written on 4 different cycles; T = %0d)", T);
  report("A2 coherent START", 1);

  // A3: STOP, then coherent RESYNC with the commands in reverse order
  stop_all; phase = 3; arm; T = vt0 + 3000;
  cmd(3, 1'b0, 1'b0, T); waitc(97); cmd(2, 1'b0, 1'b0, T); waitc(1301); cmd(1, 1'b0, 1'b0, T); waitc(5); cmd(0, 1'b0, 1'b0, T);
  wait (vt0 > T + 600);
  report("A3 STOP + coherent RESYNC", 1);
  for (c = 0; c < 4; c = c + 1) n0[c] = f_smp[c];

  // A4: negative control -- UNTIMED start (send_imm) on 4 different cycles
  stop_all; phase = 4; arm;
  cmd(0, 1'b1, 1'b0, 64'd0); waitc(411); cmd(1, 1'b1, 1'b0, 64'd0); waitc(879); cmd(2, 1'b1, 1'b0, 64'd0); waitc(713); cmd(3, 1'b1, 1'b0, 64'd0);
  waitc(800);
  report("A4 UNTIMED start", 0);

  // A5: negative control -- ch3's command arrives after T
  stop_all; phase = 5; arm; T = vt0 + 2000;
  cmd(0, 1'b0, 1'b0, T); cmd(1, 1'b0, 1'b0, T); cmd(2, 1'b0, 1'b0, T);
  wait (vt0 > T + 500); cmd(3, 1'b0, 1'b0, T);
  waitc(800);
  report("A5 ch3 command LATE", 0);
  if (!(err[3] && f_err[3] == 2 && !got[3])) begin $display("CHECK A5 detail: FAIL -- ch3 did not refuse with ERR_LATECMD"); fails = fails + 1; end
  else $display("CHECK A5 detail: PASS -- ch3 refused the late command (ERR_LATECMD) and sent no data");

  // A6: negative control -- radio core 1's counter knocked off (no sync): 777 ticks behind core 0
  stop_all; vt_watch = 1'b0; phase = 6; arm;
  tk_wr(1, 8'd0, vt1[63:32]); tk_wr(1, 8'd1, vt1[31:0] - 32'd777 + 32'd3); tk_wr(1, 8'd2, 32'd1);   // set_time_now
  waitc(5);
  $display("---- A6: core 1 knocked off: core 1 - core 0 = %0d ticks", $signed(vt1 - vt0));
  T = vt0 + 3000;
  cmd(0, 1'b0, 1'b0, T); cmd(1, 1'b0, 1'b0, T); cmd(2, 1'b0, 1'b0, T); cmd(3, 1'b0, 1'b0, T);
  wait (vt0 > T + 1600);
  report("A6 radio cores NOT synced", 0);
  $display("     ch2 - ch0 start = %0d radio_clk cycles", f_cyc[2] - f_cyc[0]);

  stop_all;
  $display("CHECK A1 time sync watchdog: %0s (%0d cycles compared, %0d mismatches, from the sync pulse to A6)",
           vt_bad == 0 ? "PASS" : "FAIL", vt_good, vt_bad);
  if (vt_bad != 0) fails = fails + 1;
  partA_done = 1'b1;
  if ($test$plusargs("PARTA_ONLY")) begin
    $display("VERDICT tb_coherent_start PART A only: %0s (%0d failed checks)", fails == 0 ? "PASS" : "FAIL", fails); $finish;
  end
end

// ====================================================================== PART B: channelizers
reg cclk = 1'b0;  always #2.3333 cclk = ~cclk;     // ce_clk 214.286 MHz
reg [31:0] ccyc = 0;  always @(posedge cclk) ccyc <= ccyc + 1;
localparam NSAMP = 6144;                          // input samples per instance (768 output frames)
localparam NREC  = 6000;                          // downselect records compared per instance
localparam D     = 8;                             // DDC model: keep 1 sample in 8 (25 MS/s into the channelizer)
reg  [31:0] stim [0:3][0:NSAMP-1];
integer skew [0:3];
reg  sync_reset = 1'b1;
reg  go = 1'b0;  reg [31:0] gocnt = 0;            // input may start only after go (reset released + 200 cycles)
always @(posedge cclk) if (go) gocnt <= gocnt + 1;
// test signal as a function of the ADC sample index n: two complex tones (ch1 and ch13 of 16 at 25 MS/s)
function [31:0] s_of(input integer n);
  real ph1, ph2; integer i, q;
  begin
    ph1 = 2.0 * 3.14159265358979 * 2.03e6 / 200.0e6 * n;  ph2 = 2.0 * 3.14159265358979 * (-5.47e6) / 200.0e6 * n;
    i = $rtoi(7000.0 * $cos(ph1) + 3000.0 * $cos(ph2));  q = $rtoi(7000.0 * $sin(ph1) + 3000.0 * $sin(ph2));
    s_of = {i[15:0], q[15:0]};
  end
endfunction

`define CHZ(K) \
reg  [31:0] i``K = 0; \
wire v``K = go && (gocnt >= skew[K]) && (i``K < NSAMP); \
wire r``K; \
always @(posedge cclk) if (v``K && r``K) i``K <= i``K + 1; \
wire [31:0] md``K; wire [23:0] mu``K; wire mv``K, ml``K, ovf``K; wire [15:0] dm``K, mo``K; wire [4:0] oc``K; \
wire [7:0] sq``K, fl``K; wire [31:0] fc``K, c``K``a, c``K``b, c``K``c, c``K``d, c``K``e; \
chan_top_2x_gated #(.GATING(1), .INST_ID(K), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256)) u_g``K ( \
    .clk(cclk), .sync_reset(sync_reset), .soft_reset(1'b0), \
    .thr_t(16'd2033), .fcap(5'd22), .win_half(12'd16), .epoch(8'd0), \
    .det_mask(dm``K), .det_occupancy(oc``K), .gate_mask_open(mo``K), .gate_seq(sq``K), .gate_flags(fl``K), .frame_count(fc``K), \
    .s_axis_tvalid(v``K), .s_axis_tdata(stim[K][(i``K < NSAMP) ? i``K : 0]), .s_axis_tready(r``K), \
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(), \
    .s_axis_select_tvalid(1'b0), .s_axis_select_tdata(32'd0), .s_axis_select_tlast(1'b0), .s_axis_select_tready(), \
    .fft_size(12'd128), .avg_len(9'd128), .payload_length(16'd255), .eob_tag(), \
    .FFT_MAX(c``K``a), .NUM_TAPS(c``K``b), .PFB_MSB(c``K``c), .FIL_K(c``K``d), .FIL_OFFSET(c``K``e), \
    .overflow_sticky(ovf``K), \
    .m_axis_tvalid(mv``K), .m_axis_tdata(md``K), .m_axis_tuser(mu``K), .m_axis_tlast(ml``K), .m_axis_tready(1'b1)); \
reg [35:0] rec``K [0:NREC-1]; integer nr``K = 0; reg [31:0] first_in``K = 0, first_out``K = 0; \
always @(posedge cclk) begin \
    if (v``K && r``K && i``K == 0) first_in``K <= ccyc; \
    if (u_g``K.u_core.down_sel_tvalid && u_g``K.u_core.down_sel_tready && nr``K < NREC) begin \
        if (nr``K == 0) first_out``K <= ccyc; \
        rec``K[nr``K] <= {u_g``K.u_core.down_sel_tuser[3:0], u_g``K.u_core.down_sel_tdata}; nr``K <= nr``K + 1; \
    end \
end

`CHZ(0)
`CHZ(1)
`CHZ(2)
`CHZ(3)

integer k2, m, d1, d2, d3, d21, fd1, fd2, fd3, fd21, go_delay, fdump; reg [31:0] rel_cyc = 0;
initial begin
  wait (partA_done);
  // chains 0..2: the stream each chain started with in A3 (same first sample if the start was coherent)
  // chain 3 (negative control): ONE decimated sample late
  for (k2 = 0; k2 < 4; k2 = k2 + 1)
    for (m = 0; m < NSAMP; m = m + 1) stim[k2][m] = s_of(n0[k2] + D * m + (k2 == 3 ? D : 0));
  skew[0] = 0; skew[1] = 7; skew[2] = 300; skew[3] = 7;
  $display("---- PART B: 4 channelizers (chan_top_2x_gated, as in the v5 image), input = the samples each chain started");
  $display("     with in A3 (n0 = %0d %0d %0d %0d), 1 in %0d kept; input starts skewed by 0 / 7 / 300 / 7 ce_clk cycles;",
           n0[0], n0[1], n0[2], n0[3], D);
  $display("     instance 3 = negative control, started ONE decimated sample late");
  repeat (20) @(posedge cclk); sync_reset <= 1'b0; rel_cyc = ccyc;   // non-blocking: no race with the DUT
  if (!$value$plusargs("GO_DELAY=%d", go_delay)) go_delay = 5000;   // ce_clk cycles from reset release to the first input
  repeat (go_delay) @(posedge cclk); go <= 1'b1;   // non-blocking (a blocking write here raced the DUT: 1-sample slip)
  wait (nr0 == NREC && nr1 == NREC && nr2 == NREC && nr3 == NREC);
  repeat (10) @(posedge cclk);
  d1 = 0; d2 = 0; d3 = 0; d21 = 0; fd1 = -1; fd2 = -1; fd3 = -1; fd21 = -1;
  fdump = $fopen("partB_records.txt", "w");
  for (m = 0; m < NREC; m = m + 1) $fwrite(fdump, "%0d %h %h %h %h\n", m, rec0[m], rec1[m], rec2[m], rec3[m]);
  $fclose(fdump);
  for (m = 0; m < NREC; m = m + 1) begin
    if (rec1[m] !== rec0[m]) begin d1 = d1 + 1; if (fd1 < 0) fd1 = m; end
    if (rec2[m] !== rec0[m]) begin d2 = d2 + 1; if (fd2 < 0) fd2 = m; end
    if (rec3[m] !== rec0[m]) begin d3 = d3 + 1; if (fd3 < 0) fd3 = m; end
    if (rec2[m] !== rec1[m]) begin d21 = d21 + 1; if (fd21 < 0) fd21 = m; end
  end
  $display("     inst0: first input on ce_clk cycle %0d, first output record on cycle %0d", first_in0, first_out0);
  $display("     inst1: first input on ce_clk cycle %0d, first output record on cycle %0d", first_in1, first_out1);
  $display("     inst2: first input on ce_clk cycle %0d, first output record on cycle %0d", first_in2, first_out2);
  $display("     inst3: first input on ce_clk cycle %0d, first output record on cycle %0d", first_in3, first_out3);
  $display("     reset released on ce_clk cycle %0d; first input %0d cycles later (+ skew)", rel_cyc, go_delay);
  $display("     records compared: %0d per instance (= %0d frames of 16 channels)", NREC, NREC / 16);
  $display("CHECK B inst1 vs inst0 (7 cycles later):   %0s (%0d of %0d records differ, first at %0d)", d1 == 0 ? "PASS -- identical" : "FAIL", d1, NREC, fd1);
  $display("CHECK B inst2 vs inst0 (300 cycles later): %0s (%0d of %0d records differ, first at %0d)", d2 == 0 ? "PASS -- identical" : "FAIL", d2, NREC, fd2);
  $display("CHECK B inst2 vs inst1 (293 cycles apart):  %0s (%0d of %0d records differ, first at %0d)", d21 == 0 ? "PASS -- identical" : "FAIL", d21, NREC, fd21);
  $display("CHECK B inst3 vs inst0 (1 sample late, negative control): %0s (%0d of %0d records differ, first at record %0d)",
           d3 > 0 ? "PASS -- difference detected" : "FAIL -- not detected", d3, NREC, fd3);
  if (d21 != 0) fails = fails + 1;  if (d1 != 0) fails = fails + 1;  if (d2 != 0) fails = fails + 1;  if (d3 == 0) fails = fails + 1;
  $display("VERDICT tb_coherent_start: %0s (%0d failed checks)", fails == 0 ? "PASS" : "FAIL", fails);
  $finish;
end
initial begin #30000000; $display("VERDICT tb_coherent_start: FAIL (timeout)"); $finish; end
endmodule
