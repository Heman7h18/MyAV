`timescale 1ns / 1ps
// v6 block 5 -- testbench for v6_resampler. Two instances (lane A, lane B) get the SAME samples, each at its own
// input rhythm and output back-pressure; both outputs are logged. Taps are written through the tap port (host order:
// rst, clear, taps, stream; writes are accepted only between a clear and the first input sample). Optional: a clear in
// mid-stream at input sample CLRAT after both lanes drained; or CLRHOT = 1: the clear is issued while both lanes are
// streaming (input and output handshakes on the clear clocks); each log then gets "R <old-stream samples>" and the
// checker splits there. TWRUN = 1: a tap write on lane A after 1000 samples (must be IGNORED, tw_err set).
// SRC = 1 (lane A): sample n becomes available at clock n mod 364 + 779 * floor(n / 364) after the start (bursts of
// 364 at 1 / clock, average 1 per 2.14 clocks = 100 MS/s); the queue of available-but-untaken samples must stay bounded.
// NOLOAD = 1: no clear and no tap load after rst -- the lanes run on the bitstream INIT (identity, step 0 after rst).
// TWBAD = 1: one extra write to row 300 at the end of the load (must be rejected: tw_err, not counted).
// TWB = 1: after the load, a tap write on EVERY clock from the stream start for 40 clocks (addresses / data in
// TWLOG); each lane accepts exactly those before its first input sample (tw_cnt says how many; the model applies
// that many). The first tap write of every load is issued on the clock of the clear pulse (it lands on the clock the
// clear acts and must count in the new load).
// Plusargs: STIM (hex I[31:16] Q[15:0], one per line) NS TAPS (257 x 32 hex 25-bit lines) STEP (decimal)
//   OUTA OUTB  CADA CADB (clocks per offer) BLA/GLA BLB/GLB (bursts) RRA RRB (random offer %) BPA BPB (0 ready,
//   1 random 70 %, 2 600-of-1000 stall, 3 random 30 %) RSEED CLRAT (-1: none) TWRUN
//   STEP2 (>= 0: the step input changes to STEP2 after lane A took NS/3 samples, WITHOUT a clear: the resampler must
//   keep the step latched at the last clear, so the output still equals the model with STEP)
// Prints "RESAMP CONFIG ..." and "RESAMP SUMMARY ..." (the gate checks both).
module tb_resamp;
reg clk = 0;
always #2.3335 clk = ~clk;
reg rst = 1;
integer NS, STEP, STEP2, CLRHOT, SRC, NOLOAD, TWBAD, TWB, CADA, CADB, BLA, GLA, BLB, GLB, RRA, RRB, BPA, BPB, RSEED, CLRAT, TWRUN;
reg [8*256-1:0] stimf, tapf, outa, outb, twlogf;
integer ftw;
reg [31:0] mem [0:262143];
reg [24:0] taps [0:8223];
reg        tw_we = 0; reg [13:0] tw_addr = 0; reg [24:0] tw_data = 0;
reg        clr = 0; reg [31:0] step_r;          // set in the initial block only: no declaration initialiser
integer fa, fb, cyc = 0, k, loaded = 0;
initial begin
  NS = 20000; STEP = 0; CADA = 2; CADB = 3; BLA = 0; GLA = 0; BLB = 0; GLB = 0; RRA = 0; RRB = 0; BPA = 0; BPB = 0;
  RSEED = 1; CLRAT = -1; TWRUN = 0; STEP2 = -1; CLRHOT = 0; SRC = 0; NOLOAD = 0; TWBAD = 0; TWB = 0;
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
  if ($value$plusargs("CLRHOT=%d", CLRHOT)) ; if ($value$plusargs("SRC=%d", SRC)) ;
  if ($value$plusargs("NOLOAD=%d", NOLOAD)) ; if ($value$plusargs("TWBAD=%d", TWBAD)) ; if ($value$plusargs("TWB=%d", TWB)) ;
  if (!$value$plusargs("TWLOG=%s", twlogf)) twlogf = "twlog.txt";
  ftw = $fopen(twlogf, "w");
  $readmemh(stimf, mem, 0, NS - 1);
  $readmemh(tapf, taps);
  step_r = STEP;
  fa = $fopen(outa, "w"); fb = $fopen(outb, "w");
end

// ---------------------------------------------------------------- the two lanes
wire        ra, rb, va, vb, sa, sb, ea, eb;
wire [15:0] sca, scb; wire [13:0] tca, tcb; wire [31:0] tsa, tsb;
wire [31:0] da, db;
reg         iva = 0, ivb = 0; reg [31:0] ida = 0, idb = 0; reg ora = 1, orb = 1;
reg         twa = 0;                                       // the run-time tap write goes to lane A only
// clear and the tap port reach the lanes through wires (no force / release: a released reg keeps the forced value
// until its next assignment, which made a "1-clock" clear 2 clocks wide -- found by the hot-clear check)
reg         clr2 = 0, clr3 = 0, clr3_d = 0, hot_done = 0;
wire        clr_w   = clr | clr2 | clr3;
wire [13:0] tw_addr_a = twa ? 14'd16 : tw_addr;
wire [24:0] tw_data_a = twa ? 25'd0 : tw_data;
v6_resampler A (.clk(clk), .rst(rst), .clear(clr_w), .step(step_r), .tw_we(tw_we | twa), .tw_addr(tw_addr_a),
  .tw_data(tw_data_a), .s_valid(iva), .s_data(ida), .s_ready(ra), .m_valid(va), .m_data(da), .m_ready(ora), .sat(sa),
  .sat_cnt(sca), .tw_err(ea), .tw_cnt(tca), .tw_sum(tsa));
v6_resampler B (.clk(clk), .rst(rst), .clear(clr_w), .step(step_r), .tw_we(tw_we), .tw_addr(tw_addr),
  .tw_data(tw_data), .s_valid(ivb), .s_data(idb), .s_ready(rb), .m_valid(vb), .m_data(db), .m_ready(orb), .sat(sb),
  .sat_cnt(scb), .tw_err(eb), .tw_cnt(tcb), .tw_sum(tsb));

// ---------------------------------------------------------------- reset, clear, tap load
// phase 0: rst for 10 clocks; 1/2: clear, and on the SAME clock the first of the 8224 tap writes; 3: stream
reg [1:0] ph = 0; integer ti = 0, t0 = 0, twk = 0;
always @(posedge clk) begin
  cyc <= cyc + 1;
  tw_we <= 1'b0; clr <= 1'b0;
  case (ph)
    2'd0: if (cyc == 10) begin rst <= 1'b0; end
          else if (cyc == 14) begin
            if (NOLOAD) begin ph <= 2'd3; loaded <= 1; t0 <= cyc + 1; end
            else begin clr <= 1'b1; tw_we <= 1'b1; tw_addr <= 0; tw_data <= taps[0]; ti <= 1; ph <= 2'd2; end
          end
    2'd2: if (ti < 8224) begin tw_we <= 1'b1; tw_addr <= ti; tw_data <= taps[ti]; ti <= ti + 1; end
          else if (ti == 8224 && TWBAD) begin tw_we <= 1'b1; tw_addr <= 14'd9600; tw_data <= 25'h1234567; ti <= ti + 1; end
          else if (ti < 8230) ti <= ti + 1;           // let the last registered write land
          else begin ph <= 2'd3; loaded <= 1; t0 <= cyc + 1; end
    default:
      if (TWB && twk < 40) begin                      // writes streaming across the first input sample
        tw_we <= 1'b1; tw_addr <= (twk * 977) % 8224; tw_data <= 25'h0123456 + twk * 25'h00F1E3;
        $fwrite(ftw, "W %0d %0d\n", (twk * 977) % 8224, (25'h0123456 + twk * 25'h00F1E3) & 25'h1FFFFFF);
        twk <= twk + 1;
      end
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
  case (BPA) 0: ora <= 1; 1: ora <= (la[15:8] % 100) < 70; 2: ora <= (cyc % 1000) >= 600; 4: ora <= cyc[0]; default: ora <= (la[15:8] % 100) < 30; endcase
  if (CLRHOT && !hot_done && ph == 2'd3 && na >= CLRAT && ((A.fwp - A.frp) & 6'h3F) >= 3) ora <= 1'b1;   // forced around the clear
  if (clr3 || clr3_d) ora <= 1'b1;
  case (BPB) 0: orb <= 1; 1: orb <= (lb[15:8] % 100) < 70; 2: orb <= (cyc % 1000) >= 600; default: orb <= (lb[15:8] % 100) < 30; endcase
end
function integer avail; input integer t; avail = (t / 779) * 364 + ((t % 779) < 364 ? (t % 779) + 1 : 364); endfunction
integer qmax = 0;
always @(posedge clk) if (SRC && ph == 2'd3 && na < NS && avail(cyc - t0) - na > qmax) qmax <= avail(cyc - t0) - na;
// lane A
always @(posedge clk) begin
  if (iva && ra) na <= na + 1;
  if (iva && !ra) stall_a <= stall_a + 1;
  if (ph != 2'd3 || (clr_w && !CLRHOT) || (!CLRHOT && CLRAT >= 0 && !clr_a_done && na + (iva && ra) >= CLRAT)) iva <= (iva && !ra) ? iva : 1'b0;
  else if (iva && !ra) ;
  else if (na + (iva && ra) >= NS) iva <= 1'b0;
  else if (SRC) begin
    // timed source: offer sample na (or na + 1) as soon as it has "arrived"
    iva <= avail(cyc - t0) > na + (iva && ra);
    ida <= mem[na + (iva && ra)];
  end else begin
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
  if (ph != 2'd3 || (clr_w && !CLRHOT) || (!CLRHOT && CLRAT >= 0 && !clr_b_done && nb + (ivb && rb) >= CLRAT)) ivb <= (ivb && !rb) ? ivb : 1'b0;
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
always @(posedge clk) begin
  clr2 <= 1'b0;
  if (!CLRHOT && CLRAT >= 0 && !clr_a_done && na >= CLRAT && nb >= CLRAT && !iva && !ivb && !clr_pend) begin
    clr_pend <= 1'b1;
  end else if (clr_pend) begin
    // wait until both FIFOs are drained of the pre-clear stream, so every pre-clear output is logged
    if (!va && !vb && A.credit == 0 && B.credit == 0) begin
      clr2 <= 1'b1; clr_pend <= 1'b0; clr_a_done <= 1'b1; clr_b_done <= 1'b1;
      $fwrite(fa, "R\n"); $fwrite(fb, "R\n");
    end
  end
end
// CLRHOT: one clear pulse while both lanes stream, when lane A has taken CLRAT samples; the logs get "R <n>" (n = the
// lane's samples taken on or before the clear clock = the old stream) from the output-logging block, so the marker
// sits exactly between the words taken on or before the clear's edge and those after it
always @(posedge clk) begin
  clr3 <= 1'b0; clr3_d <= clr3;
  // trigger only with at least 3 words queued in lane A, whose ready is then forced high around the clear: a word
  // must be on offer on the clock the clear acts (m_valid has to be low then)
  if (CLRHOT && !hot_done && ph == 2'd3 && na >= CLRAT && ((A.fwp - A.frp) & 6'h3F) >= 3) begin clr3 <= 1'b1; hot_done <= 1'b1; end
end


always @(posedge clk) if (STEP2 >= 0 && na >= NS / 3) step_r <= STEP2;

// run-time tap write on lane A (TWRUN): row 0 tap 16 := 0 after lane A took 1000 samples -- must be IGNORED
reg tw_done = 0;
always @(posedge clk) begin
  twa <= 1'b0;
  if (TWRUN && !tw_done && na >= 1000) begin
    twa <= 1'b1; tw_done <= 1'b1;
  end
end


// ---------------------------------------------------------------- logs + monitors
integer na_at = 0, nb_at = 0, wd_a = 0, wd_b = 0; reg clr_d = 0;
always @(posedge clk) if (clr3) begin na_at <= na + (iva && ra); nb_at <= nb + (ivb && rb); end   // taken on or before the clear's edge
integer oa = 0, ob = 0, unst_a = 0, unst_b = 0, pa = 0, pb = 0, last_ta = 0, maxgap_a = 0;
reg [31:0] hda, hdb; reg hva = 0, hvb = 0;
always @(posedge clk) begin
  if (clr3_d) begin $fwrite(fa, "R %0d\n", na_at); $fwrite(fb, "R %0d\n", nb_at); end
  if (va && ora) begin $fwrite(fa, "%08x\n", da); oa <= oa + 1; end
  if (vb && orb) begin $fwrite(fb, "%08x\n", db); ob <= ob + 1; end
  // AXI: an offered word stays until taken -- except that a clear (a stream reset) withdraws it (DESIGN.md 4)
  if (hva && (!va || da != hda)) begin if (clr_d) wd_a <= wd_a + 1; else unst_a <= unst_a + 1; end
  if (hvb && (!vb || db != hdb)) begin if (clr_d) wd_b <= wd_b + 1; else unst_b <= unst_b + 1; end
  clr_d <= clr_w;
  hva <= va && !ora; hda <= da; hvb <= vb && !orb; hdb <= db;
end

// ---------------------------------------------------------------- end
integer idle = 0;
always @(posedge clk) begin
  if (ph == 2'd3 && na >= NS && nb >= NS && !va && !vb && A.credit == 0 && B.credit == 0) idle <= idle + 1; else idle <= 0;
  if (idle == 100 || cyc > 4000000) begin
    $display("RESAMP CONFIG NS %0d STEP %0d STEP2 %0d CLRHOT %0d SRC %0d CADA %0d CADB %0d BLA %0d GLA %0d BLB %0d GLB %0d RRA %0d RRB %0d BPA %0d BPB %0d RSEED %0d CLRAT %0d TWRUN %0d cycles %0d",
             NS, $unsigned(STEP), STEP2, CLRHOT, SRC, CADA, CADB, BLA, GLA, BLB, GLB, RRA, RRB, BPA, BPB, RSEED, CLRAT, TWRUN, cyc);
    $display("RESAMP SUMMARY in_a %0d in_b %0d out_a %0d out_b %0d stall_a %0d stall_b %0d sat_a %0d sat_b %0d satcnt_a %0d satcnt_b %0d twerr_a %0d twerr_b %0d twcnt_a %0d twsum_a %0d twcnt_b %0d twsum_b %0d qmax %0d withdrawn_at_clear %0d unstable %0d timeout %0d",
             na, nb, oa, ob, stall_a, stall_b, sa, sb, sca, scb, ea, eb, tca, tsa, tcb, tsb, qmax, wd_a + wd_b, unst_a + unst_b, cyc > 4000000);
    $fclose(fa); $fclose(fb); $fclose(ftw); $finish;
  end
end
endmodule
