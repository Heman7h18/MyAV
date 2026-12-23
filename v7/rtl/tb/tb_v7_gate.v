`timescale 1ns / 1ps
// v7 (2026-12-23): the v6.1 gate bench at 16 channels (frames of 16 records, 16-bit masks, cap 344). Schedules move
// with it: general mask changes on the ch12 offer, section E2 mask / fcap on ch13 (the v7 gate needs them 2 clocks before the
// ch0), releases on ch15; dropped / repeated records at ch0->ch2, ch14->ch0, ch6 twice, ch15->ch1. v6 text below.
// v6.1 (2026-12-12): + plusarg HOLD (1: no record is offered while backlog_hold is high -- as the lane's feed does,
// v6_sync_lane feed_ok). The 5-word v6.1 header makes fcap 1 at >= 0.5 record / clock an overload without the hold.
// v6 block 4 -- unit testbench for v6_chan_pkt_gate (M = 4).
// The input is a stream of records like downselect's output (ch 0,1,2,3 repeating); every record carries its own
// ground truth: data = {true frame [13:0], ch [1:0], pattern [15:0]}. Everything the testbench does is keyed to the
// TRUE FRAME index, never to clock time: mask / fcap changes, sync_release pulses with new lo / ant, dropped or repeated
// records (channel-order errors), soft resets, one hard reset. So the expected packet stream depends only on the
// schedule and must be the same at every input rhythm and every output back-pressure pattern.
// Logs (for model/gate_model.py):
//   EV  : one line per record the gate accepts, "R <ch> <data> <mask> <fcap> <lo> <ant>" = the record and the values
//         the testbench has set / released at that moment; "S" = soft reset, "H" = hard reset (after the output drained)
//   OUT : one line per output beat "<data> <last>"
// Plusargs: EV OUT NF (true frames, default 24000) CAD (clocks per record, default 2) BL/GL (bursts: records / idle
//           clocks) RR (percent of offer slots used, random) RSEED BP (output ready: 0 always, 1 periodic 400/2000 +
//           random, 2 1500-of-3000 stall, 3 random 50 %) OVL (1: overload of the header queue -- fcap 1, 4 channels at
//           1 record/clk; 2: overload of the payload buffer -- fcap 349, 4 channels, with BP 2) SKIPBC (1: sections B and C
//           replaced by a steady mask, so the whole schedule is sustainable at 1 record/clk) HR (1: the hard reset is
//           asserted at once, with the output busy -- whole-packet loss allowed there, OUT gets an "H" marker)
// Section E (frames 24000-26999) pins WHEN the gate samples: mask / fcap / release change on the ch3 offer of the frame
// before (must apply to a packet opening at the next ch0) and on the ch0 offer itself (must NOT apply to that ch0);
// lo_in / ant_in also change on every ch1 offer WITHOUT a release pulse (the gate must ignore them).
module tb_v7_gate;
reg clk = 0;
always #2.3335 clk = ~clk;                       // 214.286 MHz
reg rst = 1, hard_rst = 1;
reg        o_valid = 0; reg [3:0] o_ch = 0; reg [31:0] o_data = 0;          // the record on the wires
reg  [3:0] ch = 0; reg [31:0] tf = 0;                                        // the next record to offer
reg [15:0] mask = 16'd0; reg [8:0] fcap = 9'd344;
reg        rel = 0; reg [31:0] lo_in = 32'd0; reg [7:0] ant_in = 8'd0;
reg [31:0] lo_cur = 32'd0; reg [7:0] ant_cur = 8'd0;                        // what the TB has released
wire s_ready, m_valid, m_last; reg m_ready = 1; wire [31:0] m_data, fc; wire [7:0] seq, fl; wire [15:0] mo; wire bh;

v7_chan_pkt_gate dut (.clk(clk), .rst(rst), .hard_rst(hard_rst), .s_valid(o_valid), .s_data(o_data), .s_ch(o_ch),
  .s_ready(s_ready), .mask_in(mask), .fcap(fcap), .sync_release(rel), .lo_in(lo_in), .ant_in(ant_in),
  .m_valid(m_valid), .m_data(m_data), .m_last(m_last), .m_ready(m_ready),
  .frame_count(fc), .seq(seq), .flags_sticky(fl), .mask_open(mo), .backlog_hold(bh));

// plusarg-set variables have NO declaration initialiser: a declaration initialiser runs at time 0 in no fixed order
// against the initial block and could overwrite the plusarg (it did, in the first gate run)
integer fo, fe, cyc = 0, CAD, BL, GL, RR, RSEED, BP, NF, OVL, SKIPBC, HR, HOLD;
integer n64 = 0, stuck = 0;   // v6.1 review #1 monitors
integer gap = 0, inb = 0, cad_cnt = 0, nrec = 0, nout = 0, bh_cnt = 0, occ_max = 0, hq_max = 0, srdy_bad = 0, unstable = 0;
integer n0 = 0, nsoft = 0, nhard = 0, nrel = 0, nerr = 0;
reg [31:0] lfsr;
reg  [8:0] fcaps [0:15]; reg [15:0] masks [0:15];
reg [8*256-1:0] evf, outf;
reg  done = 0, dupd = 0;
reg  [2:0] rs = 0;              // 0 run, 1 soft reset next edge, 4 soft reset held, 2 wait for drain, 3 hard reset clock
reg  [3:0] rcnt = 0;
reg [32:0] last_out; reg last_hold = 0; reg hr_seen = 1'b1;
initial begin
  fcaps[0] = 0;    fcaps[1] = 1;    fcaps[2] = 2;    fcaps[3] = 3;    fcaps[4] = 5;    fcaps[5] = 20;   fcaps[6] = 21;
  fcaps[7] = 22;   fcaps[8] = 43;   fcaps[9] = 44;   fcaps[10] = 172; fcaps[11] = 173; fcaps[12] = 343; fcaps[13] = 344;
  fcaps[14] = 345; fcaps[15] = 511;
  masks[0] = 16'h0001; masks[1] = 16'h8000; masks[2] = 16'hFFFF; masks[3] = 16'h5555; masks[4] = 16'h7FFF; masks[5] = 16'h0003;
  masks[6] = 16'h8001; masks[7] = 16'h1111; masks[8] = 16'hFFFE; masks[9] = 16'h1248; masks[10] = 16'h0700; masks[11] = 16'h003F;
  masks[12] = 16'h1FFF; masks[13] = 16'h03FF; masks[14] = 16'hE3F8; masks[15] = 16'h0000;
  CAD = 2; BL = 0; GL = 0; RR = 0; RSEED = 1; BP = 0; NF = 27000; OVL = 0; SKIPBC = 0; HR = 0; HOLD = 0; lfsr = 32'h1ACE;
  if (!$value$plusargs("EV=%s", evf)) evf = "gate_ev.txt";
  if (!$value$plusargs("OUT=%s", outf)) outf = "gate_out.txt";
  if ($value$plusargs("NF=%d", NF)) ;  if ($value$plusargs("CAD=%d", CAD)) ; if ($value$plusargs("BL=%d", BL)) ;
  if ($value$plusargs("GL=%d", GL)) ;  if ($value$plusargs("RR=%d", RR)) ;   if ($value$plusargs("RSEED=%d", RSEED)) ;
  if ($value$plusargs("BP=%d", BP)) ;  if ($value$plusargs("OVL=%d", OVL)) ; if ($value$plusargs("SKIPBC=%d", SKIPBC)) ;
  if ($value$plusargs("HR=%d", HR)) ;  if ($value$plusargs("HOLD=%d", HOLD)) ;
  lfsr = lfsr ^ (RSEED * 32'h9E3779B9);
  fo = $fopen(outf, "w"); fe = $fopen(evf, "w");
end

// ---------------------------------------------------------------- schedule (true frame f; applied while offering ch2 of f-1)
function [15:0] hmask; input [31:0] f; reg [31:0] h; begin h = f * 32'd2654435761; hmask = h[25:10] & (h[9] ? 16'hFFFF : {h[31:26], h[9:0]}); end endfunction
task sched; input [31:0] f; begin
  if (OVL == 1) begin
    if (f == 50) begin mask <= 16'hFFFF; fcap <= 9'd1; end
  end else if (OVL == 2) begin
    if (f == 50) begin mask <= 16'hFFFF; fcap <= 9'd344; end
  end else if (OVL == 3) begin                            // v6.1 review #1: 1-record ch0 packets every frame + output
    if (f == 50) begin mask <= 16'h0001; fcap <= 9'd1; end   // stalls -> header queue full while a W0 waits in ob
  end else if (SKIPBC && f >= 6000 && f < 18000) begin   // B + C replaced: steady (sustainable at 1 record / clock)
    if (f == 6000) begin mask <= 16'h0102; fcap <= 9'd344; end
  end else if (f < 6000) begin                            // A: masks 1..15 then 0, 375 frames each, fcap 349
    if (f % 375 == 10) mask <= masks[(f / 375) % 16];
  end else if (f < 12000) begin                           // B: every fcap value with masks 0001, 1010, 1111
    if ((f - 6000) % 125 == 0) begin
      fcap <= fcaps[((f - 6000) / 125) % 16];
      mask <= ((f - 6000) / 2000 == 0) ? 16'h0001 : ((f - 6000) / 2000 == 1) ? 16'hA5A5 : 16'hFFFF;
    end
  end else if (f < 18000) begin                           // C: pseudo-random mask every 37 frames (mid-packet changes)
    if (f % 37 == 0) mask <= hmask(f);
    if (f % 900 == 0) fcap <= fcaps[(f / 900) % 16];
  end else if (f < 24000) begin                          // D: steady stretches
    if (f == 18000) begin mask <= 16'h0660; fcap <= 9'd40; end
    if (f == 20000) begin mask <= 16'hFFFF; fcap <= 9'd344; end
    if (f == 22000) begin mask <= 16'h9009; fcap <= 9'd7; end
  end else begin                                          // E1: one packet per frame, order errors with nothing stored
    if (f == 24000) begin mask <= 16'h8000; fcap <= 9'd1; end
    if (f == 25000) fcap <= 9'd344;
  end
end endtask
// E2 (25000-25999): changes on the ch3 offer of frame f-1; E3 (26000-26999): changes on the ch0 offer of frame f
task do_rel; input [31:0] f; begin
  rel <= 1'b1; nrel <= nrel + 1;
  lo_in <= 32'h0D4B82D7 + f * 977; ant_in <= f[7:0] ^ 8'h5A;
  lo_cur <= 32'h0D4B82D7 + f * 977; ant_cur <= f[7:0] ^ 8'h5A;
end endtask
task schedE3; input [31:0] f; begin
  if (OVL == 0 && f >= 25000 && f < 26000) begin
    if (f % 13 == 5) do_rel(f);
  end
end endtask
task schedE2m; input [31:0] f; begin                     // v7: mask / fcap 2 clocks before the ch0 (3 records; 2 when ch15 is dropped)
  if (OVL == 0 && f >= 25000 && f < 26000 && f % 7 == 0) begin mask <= hmask(f); fcap <= fcaps[6 + (f / 7) % 10]; end
end endtask
task schedE0; input [31:0] f; begin
  if (OVL == 0 && f >= 26000 && f < 27000) begin
    if (f % 7 == 3) begin mask <= hmask(f); fcap <= fcaps[6 + (f / 7) % 10]; end
    if (f % 11 == 4) do_rel(f);
  end
end endtask
function is_rel;  input [31:0] f; is_rel  = (f == 5) || (f % 1013 == 17); endfunction       // many land mid-packet
function e_drop1; input [31:0] f; e_drop1 = OVL != 1 && (f % 2111 == 300 || f == 18500 || (f >= 24000 && f < 25000 && f % 50 == 7)); endfunction // ch0 then ch2
function e_rep2;  input [31:0] f; e_rep2  = OVL != 1 && (f % 3001 == 1200 || f == 21500); endfunction // ch2 twice
function e_drop0; input [31:0] f; e_drop0 = OVL != 1 && (f % 4999 == 2500); endfunction           // ch3 then ch1
function e_drop3; input [31:0] f; e_drop3 = OVL != 1 && (f % 2777 == 1500 || (f >= 24000 && f < 26000 && f % 50 == 23) || (OVL == 3 && f % 13 == 5)); endfunction // ch2 then ch0 (short frame)
// soft reset after the record (f, c); hard reset after (12500, 3) once the output has drained
function softpt; input [31:0] f; input [3:0] c;
  softpt = !OVL && ((f == 4100 && c == 15) || (f == 9001 && c == 7) || (f == 15500 && c == 1) || (f == 23001 && c == 0) ||
                    (f == 24500 && c == 1) || (f == 25500 && c == 15));
endfunction
function hardpt; input [31:0] f; input [3:0] c; hardpt = !OVL && f == 12500 && c == 15; endfunction

// ---------------------------------------------------------------- record stream
always @(posedge clk) begin
  cyc <= cyc + 1;
  lfsr <= {lfsr[30:0], lfsr[31] ^ lfsr[21] ^ lfsr[1] ^ lfsr[0]};
  rel <= 1'b0;
  o_valid <= 1'b0;
  case (BP)
    0: m_ready <= 1'b1;
    1: m_ready <= ((cyc % 2000) >= 400) && (lfsr[7:4] != 4'd0);
    2: m_ready <= ((cyc % 3000) >= 1500);
    default: m_ready <= lfsr[9];
  endcase
  if (cyc == 10) hard_rst <= 1'b0;
  if (cyc == 20) rst <= 1'b0;
  // resets: the record offered at edge c is accepted at edge c+1, so the reset is asserted from edge c+1 on
  case (rs)
    3'd1: begin rst <= 1'b1; rs <= 3'd4; rcnt <= 0; n0 <= 0; $fwrite(fe, "S\n"); ch <= 4'd0; tf <= tf + 1; dupd <= 1'b0; end
    3'd4: begin rcnt <= rcnt + 1; if (rcnt == 2) begin rst <= 1'b0; rs <= 3'd0; end end
    3'd2: begin
            rcnt <= (rcnt == 4'd15) ? rcnt : rcnt + 1;
            if (rcnt >= 3 && (HR || (dut.cp == dut.rp && !dut.cm && !dut.ra_v && !m_valid && dut.hs == 4'd0))) begin
              hard_rst <= 1'b1; rst <= 1'b1; rs <= 3'd3; $fwrite(fe, "H\n"); nhard <= nhard + 1; n0 <= 0;
              lo_cur <= 32'd0; ant_cur <= 8'd0; ch <= 4'd0; tf <= tf + 1; dupd <= 1'b0;
            end
          end
    3'd3: begin hard_rst <= 1'b0; rst <= 1'b0; rs <= 3'd0; end
    default: ;
  endcase
  if (cyc > 30 && rs == 3'd0 && !rst && !done && !(HOLD && bh)) begin
    if (gap > 0) gap <= gap - 1;
    else if (cad_cnt + 1 < CAD) cad_cnt <= cad_cnt + 1;
    else if (RR != 0 && (lfsr[15:8] % 100) >= RR) cad_cnt <= 0;
    else begin
      cad_cnt <= 0;
      o_valid <= 1'b1; o_ch <= ch; o_data <= {tf[11:0], ch, tf[15:0] * 16'd31 + {12'd0, ch} * 16'd7};
      nrec <= nrec + 1;
      if (ch == 4'd0) n0 <= n0 + 1;
      $fwrite(fe, "R %0d %08x %0d %0d %08x %0d\n", ch, {tf[11:0], ch, tf[15:0] * 16'd31 + {12'd0, ch} * 16'd7},
              mask, fcap, lo_cur, ant_cur);
      if (ch == 4'd12) begin
        sched(tf + 1);
        if (is_rel(tf + 1)) do_rel(tf);
      end
      if (ch == 4'd13) schedE2m(tf + 1);
      if (ch == 4'd15) schedE3(tf + 1);
      if (ch == 4'd0) schedE0(tf);
      if (ch == 4'd1) begin lo_in <= 32'hDEAD0000 ^ tf; ant_in <= tf[7:0] ^ 8'hC3; end   // no pulse: must be ignored
      if (BL > 0) begin
        if (inb + 1 >= BL) begin inb <= 0; gap <= GL; end else inb <= inb + 1;
      end
      // the next record (scheduled channel-order errors)
      if (ch == 4'd0 && e_drop1(tf))              begin ch <= 4'd2; nerr <= nerr + 1; end
      else if (ch == 4'd14 && e_drop3(tf)) begin ch <= 4'd0; tf <= tf + 1; nerr <= nerr + 1; end
      else if (ch == 4'd6 && e_rep2(tf) && !dupd) begin dupd <= 1'b1; nerr <= nerr + 1; end
      else if (ch == 4'd15 && e_drop0(tf + 1))    begin ch <= 4'd1; tf <= tf + 1; nerr <= nerr + 1; end
      else begin dupd <= 1'b0; ch <= ch + 4'd1; if (ch == 4'd15) tf <= tf + 1; end
      // resets after this record (it is accepted at the next edge, while rst is still 0)
      if (softpt(tf, ch) && !dupd) begin rs <= 3'd1; nsoft <= nsoft + 1; end
      if (hardpt(tf, ch)) begin rs <= 3'd2; rcnt <= 0; end
      if (ch == 4'd15 && tf + 1 >= NF) done <= 1'b1;
    end
  end
end

// ---------------------------------------------------------------- output log + contract monitors
always @(posedge clk) begin
  // a beat taken on an edge where hard_rst is high is lost downstream (the FIFO / framer after the core share the
  // reset, v6_chan_top header); the "H" marker and the beats come from this one block, so their order is the edge order
  if (hard_rst && !hr_seen) $fwrite(fo, "H\n");
  hr_seen <= hard_rst;
  if (m_valid && m_ready && !hard_rst) begin $fwrite(fo, "%08x %0d\n", m_data, m_last); nout <= nout + 1; end
  if (!s_ready) srdy_bad <= srdy_bad + 1;
  if (last_hold && (!m_valid || {m_last, m_data} != last_out)) unstable <= unstable + 1;   // AXI: held until taken
  last_hold <= m_valid && !m_ready; last_out <= {m_last, m_data};
  if (bh) bh_cnt <= bh_cnt + 1;
  if (((dut.wp - dut.rp) & 11'h7FF) > occ_max) occ_max <= (dut.wp - dut.rp) & 11'h7FF;
  if (dut.hq_cnt > hq_max) hq_max <= dut.hq_cnt;
  if (dut.hs == 4'd4 && dut.dcw == 7'd64) n64 <= n64 + 1;              // v6.1: the reader at W4 with 64 codes past its slot
  if (dut.hq_cnt != 7'd0 && !(m_valid && m_ready)) stuck <= stuck + 1; else stuck <= 0;
end

// ---------------------------------------------------------------- end: drain, summary
integer idle = 0;
always @(posedge clk) begin
  if (done && !m_valid && dut.cp == dut.rp && !dut.cm && !dut.ra_v) idle <= idle + 1; else idle <= 0;
  if (idle == 300 || cyc > 60000000 || stuck == 200000) begin
    $display("GATE V61 dcw64_clocks %0d stuck %0d", n64, stuck >= 200000);
    $display("GATE CONFIG CAD %0d BL %0d GL %0d RR %0d RSEED %0d BP %0d NF %0d OVL %0d SKIPBC %0d HR %0d HOLD %0d cycles %0d",
             CAD, BL, GL, RR, RSEED, BP, NF, OVL, SKIPBC, HR, HOLD, cyc);
    $display("GATE SUMMARY rec %0d out %0d flags %02x srdy_bad %0d unstable %0d backlog_cycles %0d occ_max %0d hq_max %0d soft %0d hard %0d rel %0d err %0d open_at_end %0d frame_count %0d ch0_since_reset %0d timeout %0d",
             nrec, nout, fl, srdy_bad, unstable, bh_cnt, occ_max, hq_max, nsoft, nhard, nrel, nerr, dut.pkt_open, fc, n0, cyc > 60000000);
    $fclose(fo); $fclose(fe); $finish;
  end
end
endmodule
