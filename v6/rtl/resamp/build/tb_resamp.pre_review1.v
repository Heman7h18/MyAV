`timescale 1ns / 1ps
// v6 block 5 -- testbench for v6_resampler. Two instances (lane A, lane B) get the SAME samples, each at its own
// input rhythm and output back-pressure; both outputs are logged. Taps are written through the tap port after
// reset (host order: rst, taps, clear, stream). Optional: a clear in mid-stream at input sample CLRAT (both lanes,
// each when it has taken that many samples; the stream then restarts from sample CLRAT), and a tap write while
// lane A is running (TWRUN = 1: row 0 tap 0 overwritten after 1000 samples -- output must change, nothing hangs).
// Plusargs: STIM (hex I[31:16] Q[15:0], one per line) NS TAPS (257 x 32 hex 18-bit lines) STEP (decimal)
//   OUTA OUTB  CADA CADB (clocks per offer) BLA/GLA BLB/GLB (bursts) RRA RRB (random offer %) BPA BPB (0 ready,
//   1 random 70 %, 2 600-of-1000 stall, 3 random 30 %) RSEED CLRAT (-1: none) TWRUN
//   STEP2 (>= 0: the step input changes to STEP2 after lane A took NS/3 samples, WITHOUT a clear: the resampler must
//   keep the step latched at the last clear, so the output still equals the model with STEP)
// Prints "RESAMP CONFIG ..." and "RESAMP SUMMARY ..." (the gate checks both).
module tb_resamp;
reg clk = 0;
always #2.3335 clk = ~clk;
reg rst = 1;
integer NS, STEP, STEP2, CADA, CADB, BLA, GLA, BLB, GLB, RRA, RRB, BPA, BPB, RSEED, CLRAT, TWRUN;
reg [8*256-1:0] stimf, tapf, outa, outb;
reg [31:0] mem [0:262143];
reg [17:0] taps [0:8223];
reg        tw_we = 0; reg [13:0] tw_addr = 0; reg [17:0] tw_data = 0;
reg        clr = 0; reg [31:0] step_r;          // set in the initial block only: no declaration initialiser
integer fa, fb, cyc = 0, k, loaded = 0;
initial begin
  NS = 20000; STEP = 0; CADA = 2; CADB = 3; BLA = 0; GLA = 0; BLB = 0; GLB = 0; RRA = 0; RRB = 0; BPA = 0; BPB = 0;
  RSEED = 1; CLRAT = -1; TWRUN = 0; STEP2 = -1;
  if (!$value$plusargs("STIM=%s", stimf)) stimf = "stim.hex";
  if (!$value$plusargs("TAPS=%s", tapf)) tapf = "taps.hex";
  if (!$value$plusargs("OUTA=%s", outa)) outa = "outa.txt";
  if (!$value$plusargs("OUTB=%s", outb)) outb = "outb.txt";
  if ($value$plusargs("NS=%d", NS)) ; if ($value$plusargs("STEP=%d", STEP)) ;
  if ($value$plusargs("CADA=%d", CADA)) ; if ($value$plusargs("CADB=%d", CADB)) ;
  if ($value$plusargs("BLA=%d", BLA)) ; if ($value$plusargs("GLA=%d", GLA)) ;
  if ($value$plusargs("BLB=%d", BLB)) ; if ($value$plusargs("GLB=%d", GLB)) ;
  if ($value$plusargs("RRA=%d", RRA)) ; if ($value$plusargs("RRB=%d", RRB)) ;
  if ($value$plusargs("BPA=%d", BPA)) ; if ($value$plusargs("BPB=%d", BPB)) ;
  if ($value$plusargs("RSEED=%d", RSEED)) ; if ($value$plusargs("CLRAT=%d", CLRAT)) ;
  if ($value$plusargs("TWRUN=%d", TWRUN)) ; if ($value$plusargs("STEP2=%d", STEP2)) ;
  $readmemh(stimf, mem, 0, NS - 1);
  $readmemh(tapf, taps);
  step_r = STEP;
  fa = $fopen(outa, "w"); fb = $fopen(outb, "w");
end

// ---------------------------------------------------------------- the two lanes
wire        ra, rb, va, vb, sa, sb;
wire [31:0] da, db;
reg         iva = 0, ivb = 0; reg [31:0] ida = 0, idb = 0; reg ora = 1, orb = 1;
reg         twa = 0;                                       // the run-time tap write goes to lane A only
v6_resampler A (.clk(clk), .rst(rst), .clear(clr), .step(step_r), .tw_we(tw_we | twa), .tw_addr(tw_addr),
  .tw_data(tw_data), .s_valid(iva), .s_data(ida), .s_ready(ra), .m_valid(va), .m_data(da), .m_ready(ora), .sat(sa));
v6_resampler B (.clk(clk), .rst(rst), .clear(clr), .step(step_r), .tw_we(tw_we), .tw_addr(tw_addr),
  .tw_data(tw_data), .s_valid(ivb), .s_data(idb), .s_ready(rb), .m_valid(vb), .m_data(db), .m_ready(orb), .sat(sb));

// ---------------------------------------------------------------- reset, tap load, clear
// phase 0: rst for 10 clocks; 1: write all 8224 taps; 2: clear; 3: stream
reg [1:0] ph = 0; integer ti = 0;
always @(posedge clk) begin
  cyc <= cyc + 1;
  tw_we <= 1'b0; clr <= 1'b0;
  case (ph)
    2'd0: if (cyc == 10) begin rst <= 1'b0; ph <= 2'd1; end
    2'd1: if (ti < 8224) begin tw_we <= 1'b1; tw_addr <= ti; tw_data <= taps[ti]; ti <= ti + 1; end
          else ph <= 2'd2;
    2'd2: begin clr <= 1'b1; ph <= 2'd3; loaded <= 1; end
    default: ;
  endcase
end

// ---------------------------------------------------------------- input drivers (each lane its own rhythm)
integer na = 0, nb = 0, ca = 0, cb = 0, ga = 0, gb = 0, ba = 0, bbk = 0, stall_a = 0, stall_b = 0;
reg [31:0] la = 32'h1234567, lb = 32'h7654321;
reg  clr_a_done = 0, clr_b_done = 0, clr_pend = 0;
integer base_a = 0, base_b = 0;
always @(posedge clk) begin
  la <= {la[30:0], la[31] ^ la[21] ^ la[1] ^ la[0]} ^ RSEED;
  lb <= {lb[30:0], lb[31] ^ lb[21] ^ lb[1] ^ lb[0]} ^ (RSEED * 3);
  case (BPA) 0: ora <= 1; 1: ora <= (la[15:8] % 100) < 70; 2: ora <= (cyc % 1000) >= 600; default: ora <= (la[15:8] % 100) < 30; endcase
  case (BPB) 0: orb <= 1; 1: orb <= (lb[15:8] % 100) < 70; 2: orb <= (cyc % 1000) >= 600; default: orb <= (lb[15:8] % 100) < 30; endcase
end
// lane A
always @(posedge clk) begin
  if (iva && ra) na <= na + 1;
  if (iva && !ra) stall_a <= stall_a + 1;
  if (ph != 2'd3 || clr || (CLRAT >= 0 && !clr_a_done && na + (iva && ra) >= CLRAT)) iva <= (iva && !ra) ? iva : 1'b0;
  else if (iva && !ra) ;
  else if (na + (iva && ra) >= NS) iva <= 1'b0;
  else begin
    iva <= 1'b0;
    if (ga > 0) ga <= ga - 1;
    else if (ca + 1 < CADA) ca <= ca + 1;
    else if (RRA != 0 && (la[23:16] % 100) >= RRA) ca <= 0;
    else begin
      ca <= 0; iva <= 1'b1; ida <= mem[na + (iva && ra)];
      if (BLA > 0) begin if (ba + 1 >= BLA) begin ba <= 0; ga <= GLA; end else ba <= ba + 1; end
    end
  end
end
// lane B
always @(posedge clk) begin
  if (ivb && rb) nb <= nb + 1;
  if (ivb && !rb) stall_b <= stall_b + 1;
  if (ph != 2'd3 || clr || (CLRAT >= 0 && !clr_b_done && nb + (ivb && rb) >= CLRAT)) ivb <= (ivb && !rb) ? ivb : 1'b0;
  else if (ivb && !rb) ;
  else if (nb + (ivb && rb) >= NS) ivb <= 1'b0;
  else begin
    ivb <= 1'b0;
    if (gb > 0) gb <= gb - 1;
    else if (cb + 1 < CADB) cb <= cb + 1;
    else if (RRB != 0 && (lb[23:16] % 100) >= RRB) cb <= 0;
    else begin
      cb <= 0; ivb <= 1'b1; idb <= mem[nb + (ivb && rb)];
      if (BLB > 0) begin if (bbk + 1 >= BLB) begin bbk <= 0; gb <= GLB; end else bbk <= bbk + 1; end
    end
  end
end
// mid-stream clear: once BOTH lanes have taken CLRAT samples and their offers are withdrawn, one clear pulse
// (lanes share the clear wire, like a DF group). The logs get an "R" marker.
reg clr2 = 0;
always @(posedge clk) begin
  clr2 <= 1'b0;
  if (CLRAT >= 0 && !clr_a_done && na >= CLRAT && nb >= CLRAT && !iva && !ivb && !clr_pend) begin
    clr_pend <= 1'b1;
  end else if (clr_pend) begin
    // wait until both FIFOs are drained of the pre-clear stream, so every pre-clear output is logged
    if (!va && !vb && A.credit == 0 && B.credit == 0) begin
      clr2 <= 1'b1; clr_pend <= 1'b0; clr_a_done <= 1'b1; clr_b_done <= 1'b1;
      $fwrite(fa, "R\n"); $fwrite(fb, "R\n");
    end
  end
end
always @(*) if (clr2) force clr = 1'b1; else release clr;

always @(posedge clk) if (STEP2 >= 0 && na >= NS / 3) step_r <= STEP2;

// run-time tap write on lane A (TWRUN): row 0 tap 0 := tap + 1000 after lane A took 1000 samples
reg tw_done = 0;
always @(posedge clk) begin
  twa <= 1'b0;
  if (TWRUN && !tw_done && na >= 1000) begin
    twa <= 1'b1; tw_done <= 1'b1;
  end
end
always @(*) if (twa) begin force tw_addr = 14'd0; force tw_data = taps[0] + 18'd1000; end
            else begin release tw_addr; release tw_data; end

// ---------------------------------------------------------------- logs + monitors
integer oa = 0, ob = 0, unst_a = 0, unst_b = 0, pa = 0, pb = 0, last_ta = 0, maxgap_a = 0;
reg [31:0] hda, hdb; reg hva = 0, hvb = 0;
always @(posedge clk) begin
  if (va && ora) begin $fwrite(fa, "%08x\n", da); oa <= oa + 1; end
  if (vb && orb) begin $fwrite(fb, "%08x\n", db); ob <= ob + 1; end
  if (hva && (!va || da != hda)) unst_a <= unst_a + 1;
  if (hvb && (!vb || db != hdb)) unst_b <= unst_b + 1;
  hva <= va && !ora; hda <= da; hvb <= vb && !orb; hdb <= db;
end

// ---------------------------------------------------------------- end
integer idle = 0;
always @(posedge clk) begin
  if (ph == 2'd3 && na >= NS && nb >= NS && !va && !vb && A.credit == 0 && B.credit == 0) idle <= idle + 1; else idle <= 0;
  if (idle == 100 || cyc > 4000000) begin
    $display("RESAMP CONFIG NS %0d STEP %0d STEP2 %0d CADA %0d CADB %0d BLA %0d GLA %0d BLB %0d GLB %0d RRA %0d RRB %0d BPA %0d BPB %0d RSEED %0d CLRAT %0d TWRUN %0d cycles %0d",
             NS, STEP, STEP2, CADA, CADB, BLA, GLA, BLB, GLB, RRA, RRB, BPA, BPB, RSEED, CLRAT, TWRUN, cyc);
    $display("RESAMP SUMMARY in_a %0d in_b %0d out_a %0d out_b %0d stall_a %0d stall_b %0d sat_a %0d sat_b %0d unstable %0d timeout %0d",
             na, nb, oa, ob, stall_a, stall_b, sa, sb, unst_a + unst_b, cyc > 4000000);
    $fclose(fa); $fclose(fb); $finish;
  end
end
endmodule
