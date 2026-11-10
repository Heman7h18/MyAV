`timescale 1ns / 1ps
// v6 block 4 -- the whole 1:4 core with the detector and the packet gate (v6_chan_top, GATING = 1).
// Lockstep: every record downselect hands to the gate is logged with the detector's OUTPUT PORT det_mask as it was one
// clock earlier (the gate's contract: the mask in effect on the clock before the ch0 is taken), never with a gate
// register, plus the fcap / lo / ant in effect, in the EV format of tb_v6_gate, so model/gate_model.py computes the
// packets the core must send -- word by word. A wrong detector-to-gate link (tied, swapped, delayed) therefore fails.
// FMASK=1: the gate's mask input is forced from the testbench by a schedule keyed to the downselect FRAME index (the
// detector is bypassed by a simulation force; no RTL hook): then the whole output must be identical at every input
// rhythm (packet boundaries independent of rhythm, the block 4 contract), not only equal to its own model.
// Detector timing is shortened for simulation: TICK_LOG2 9 (512 clocks / tick), HANG_TICKS 4, win_half 64 (longer than
// any tone window at every rhythm, so the windowed-minimum floor never absorbs a tone -- v5 floor absorption).
// Plusargs: STIM NS EV OUT CAD (clocks per sample offer, default 2) BL GL RR RSEED BP (0 ready, 1 random 70 %)
//           FMASK MLOG (det mask log: "<sample index> <mask>" at every change)
module tb_core_gated;
reg clk = 0;
always #2.3335 clk = ~clk;
reg sync_reset = 1, hard_reset = 1;
reg in_valid = 0; reg [31:0] in_data = 0; wire in_ready;
wire m_valid, m_last; reg m_ready = 1; wire [31:0] m_data; wire [23:0] m_user;
wire up_stall, frame_err, gate_hold; wire [3:0] det_mask, mopen; wire [2:0] occ; wire [7:0] gseq, gflags; wire [31:0] fcount;
reg  [8:0] fcap = 9'd349; reg rel = 0; reg [31:0] lo = 32'd0; reg [7:0] ant = 8'd0;
v6_chan_top #(.GATING(1), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256)) dut (
    .clk(clk), .sync_reset(sync_reset), .hard_reset(hard_reset),
    .s_axis_tvalid(in_valid), .s_axis_tdata(in_data), .s_axis_tready(in_ready), .eob_tag(),
    .FFT_MAX(), .NUM_TAPS(), .PFB_MSB(), .FIL_K(), .FIL_OFFSET(),
    .up_stall(up_stall), .frame_err(frame_err),
    .thr_t(16'd2033), .fcap(fcap), .win_half(12'd64), .sync_release(rel), .lo_half(lo), .ant(ant),
    .det_mask(det_mask), .det_occupancy(occ), .gate_mask_open(mopen), .gate_seq(gseq), .gate_flags(gflags),
    .frame_count(fcount), .gate_hold(gate_hold),
    .m_axis_tvalid(m_valid), .m_axis_tdata(m_data), .m_axis_tuser(m_user), .m_axis_tlast(m_last), .m_axis_tready(m_ready));

// plusarg-set variables have NO declaration initialiser (it would race with the initial block at time 0)
integer NS, CAD, BL, GL, RR, RSEED, BP, FMASK;
integer fe, fo, fm, cyc = 0, sent = 0, gap = 0, inb = 0, cc = 0, nds = 0, nout = 0, nfr = 0, srdy_bad = 0, unstable = 0;
reg [31:0] mem [0:65535];
reg [8*256-1:0] stimf, evf, outf, mlogf;
reg [31:0] lfsr;
reg [31:0] lo_cur = 0, lo_log = 0, lo_l1 = 0; reg [7:0] ant_cur = 0, ant_log = 0, ant_l1 = 0; reg [8:0] fcap_log = 9'd349, fcap_l1 = 9'd349;
reg [3:0] fm_mask = 4'd0, last_det = 4'hF, det_d = 4'd0, fm_d = 4'd0;
integer fm_bad = 0; reg [15:0] fm_seen = 16'd0;
function integer popc16; input [15:0] v; integer b; begin popc16 = 0; for (b = 0; b < 16; b = b + 1) popc16 = popc16 + v[b]; end endfunction  // integer sum (a sum of 1-bit terms is 1 bit wide)
reg [32:0] last_out; reg last_hold = 0;
initial begin
  NS = 37000; CAD = 2; BL = 0; GL = 0; RR = 0; RSEED = 1; BP = 0; FMASK = 0; lfsr = 32'h2BAD;
  if (!$value$plusargs("STIM=%s", stimf)) stimf = "core4.hex";
  if (!$value$plusargs("EV=%s", evf)) evf = "ev.txt";
  if (!$value$plusargs("OUT=%s", outf)) outf = "out.txt";
  if (!$value$plusargs("MLOG=%s", mlogf)) mlogf = "mask.txt";
  if ($value$plusargs("NS=%d", NS)) ; if ($value$plusargs("CAD=%d", CAD)) ; if ($value$plusargs("BL=%d", BL)) ;
  if ($value$plusargs("GL=%d", GL)) ; if ($value$plusargs("RR=%d", RR)) ;   if ($value$plusargs("RSEED=%d", RSEED)) ;
  if ($value$plusargs("BP=%d", BP)) ; if ($value$plusargs("FMASK=%d", FMASK)) ;
  lfsr = lfsr ^ (RSEED * 32'h9E3779B9);
  $readmemh(stimf, mem, 0, NS - 1);
  fe = $fopen(evf, "w"); fo = $fopen(outf, "w"); fm = $fopen(mlogf, "w");
end

// ---- reset, then the first release (LO / antenna) before any input; the second release and the fcap changes are
// keyed to the downselect frame index (below), never to clock time or to the input sample index
always @(posedge clk) begin
  cyc <= cyc + 1;
  lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
  if (cyc == 10) begin sync_reset <= 1'b0; hard_reset <= 1'b0; end
  m_ready <= (BP == 0) ? 1'b1 : ((lfsr[15:8] % 100) < 70);
end

// ---- input: sample n offered by rhythm; changes keyed to the sample index
always @(posedge clk) begin
  if (in_valid && in_ready) begin
    sent <= sent + 1;
  end
  if (cyc < 1000 || sent >= NS) in_valid <= 1'b0;
  else if (in_valid && !in_ready) ;                              // hold the offer
  else begin
    in_valid <= 1'b0;
    if (gap > 0) gap <= gap - 1;
    else if (cc + 1 < CAD) cc <= cc + 1;
    else if (RR != 0 && (lfsr[23:16] % 100) >= RR) cc <= 0;
    else begin
      cc <= 0;
      in_valid <= 1'b1; in_data <= mem[sent + (in_valid && in_ready ? 1 : 0)];
      if (BL > 0) begin if (inb + 1 >= BL) begin inb <= 0; gap <= GL; end else inb <= inb + 1; end
    end
  end
end

// ---- forced mask (FMASK = 1): keyed to the downselect frame index, changed while ch2 is handed over
function [3:0] hmask; input [31:0] f; reg [31:0] h; begin h = (f / 600) * 32'd2654435761; hmask = h[13:10]; end endfunction
initial if ($test$plusargs("FMASK=1")) force dut.g_gate.u_gate.mask_in = fm_mask;

// ---- lockstep log: every record downselect hands to the gate
always @(posedge clk) begin
  // the core registers its control inputs once (v6_chan_top), and the gate samples fcap / latches lo, ant one clock
  // after that: the contract at the core port = the value set two clocks before the ch0 is taken
  lo_l1 <= lo_cur; ant_l1 <= ant_cur; fcap_l1 <= fcap;
  lo_log <= lo_l1; ant_log <= ant_l1; fcap_log <= fcap_l1;
  det_d <= det_mask; fm_d <= fm_mask;
  rel <= 1'b0;
  if (cyc == 900) begin rel <= 1'b1; lo <= 32'h0D4B82D7; ant <= 8'd2; lo_cur <= 32'h0D4B82D7; ant_cur <= 8'd2; end
  if (dut.down_sel_tvalid && dut.down_sel_tready) begin
    nds <= nds + 1;
    $fwrite(fe, "R %0d %08x %0d %0d %08x %0d\n", dut.down_sel_tuser[1:0], dut.down_sel_tdata, FMASK ? fm_d : det_d,
            fcap_log, lo_log, ant_log);
    if (dut.down_sel_tuser[1:0] == 2'd0) begin
      nfr <= nfr + 1;
      if (FMASK && dut.g_gate.u_gate.mask_r != fm_d) fm_bad <= fm_bad + 1;     // the force really reached the gate
      if (FMASK) fm_seen = fm_seen | (16'd1 << fm_d);
    end
    if (dut.down_sel_tuser[1:0] == 2'd2) begin
      fm_mask <= hmask(nfr);
      if (nfr == 6000) begin rel <= 1'b1; lo <= 32'h1A2B3C4D; ant <= 8'd3; lo_cur <= 32'h1A2B3C4D; ant_cur <= 8'd3; end
      if (nfr == 9000) fcap <= 9'd13;
      if (nfr == 14000) fcap <= 9'd349;
    end
  end
  if (det_mask != last_det) begin $fwrite(fm, "%0d %0d\n", sent, det_mask); last_det <= det_mask; end
  if (m_valid && m_ready) begin $fwrite(fo, "%08x %0d\n", m_data, m_last); nout <= nout + 1; end
  if (!dut.down_sel_tready) srdy_bad <= srdy_bad + 1;
  if (last_hold && (!m_valid || {m_last, m_data} != last_out)) unstable <= unstable + 1;
  last_hold <= m_valid && !m_ready; last_out <= {m_last, m_data};
end

// ---- end: input done, pipeline and gate drained
integer idle = 0;
always @(posedge clk) begin
  if (sent >= NS && !m_valid && dut.g_gate.u_gate.cp == dut.g_gate.u_gate.rp && !dut.down_sel_tvalid) idle <= idle + 1;
  else idle <= 0;
  if (idle == 2000 || cyc > 3000000) begin
    $display("CORE4 CONFIG CAD %0d BL %0d GL %0d RR %0d RSEED %0d BP %0d FMASK %0d NS %0d cycles %0d fmask_bad %0d fmask_values %0d",
             CAD, BL, GL, RR, RSEED, BP, FMASK, NS, cyc, fm_bad, popc16(fm_seen));
    $display("CORE4 SUMMARY sent %0d ds_records %0d frames %0d out %0d up_stall %0d frame_err %0d gate_flags %02x hold %0d srdy_bad %0d unstable %0d frame_count %0d timeout %0d",
             sent, nds, nfr, nout, up_stall, frame_err, gflags, gate_hold, srdy_bad, unstable, fcount, cyc > 3000000);
    $fclose(fe); $fclose(fo); $fclose(fm); $finish;
  end
end
endmodule
