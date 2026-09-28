// tb_v4_core -- full-core v4.5 integration testbench (v4.5: skid removed, zero-stall gate). Local only.
//
// LOCKSTEP (adopted 2026-09-28, HemP): two copies of chan_top_2x_gated, and u_ref receives
// EXACTLY the samples u_gd accepted, on the same cycles, with the same resets:
//   u_ref : GATING=0 (v3 count_cycle path), output always ready  -> reference records
//   u_gd  : GATING=1 (detector + gate), output back-pressured by BP_MODE
// Identical input cadence => C20/C21 (core output depends on input timing / input holds)
// cannot cause a difference; any mismatch is the gate. lock_miss counts samples u_ref refused.
// (Pre-lockstep version: tb_v4_core.v.bak_pre_lockstep_20260928.)
// Resets happen at fixed INPUT SAMPLE indices of u_gd, applied to both:
//   RST1, RST2 : soft reset (SR 139 pulse)       HRST : ce_rst (sync_reset, 16 cycles)
// Logs (clocked monitors, a line only on a real handshake):
//   OUTF : gated output words        "<data> <last>", plus "H" at a ce_rst of u_gd
//   DSGF : u_gd downselect records   "<data> <ch> <epoch>"   (what the gate saw)
//   DSRF : u_ref downselect records  "<data> <ch> <epoch>"
//   EVF  : events + final summary
// Assertions (counted, reported in the summary): downselect almost_full in either DUT,
// output-FIFO overflow, gate buffer overflow flag, peak FIFO / gate buffer occupancy.
`timescale 1ns/1ps
module tb_v4_core #(
    parameter STIM    = "v4_core_stim.hex",
    parameter NSAMP   = 28000,
    parameter RST1    = 6400,
    parameter HRST    = 13600,
    parameter RST2    = 16800,
    parameter FC1_LO  = 13200,
    parameter FC1_HI  = 14400
)();
// runtime: +BP=<0..4>  +DIR=<output directory>  (one snapshot serves every run)

reg clk = 1'b0;
always #2.5 clk = ~clk;

reg [31:0] stim [0:NSAMP-1];
initial $readmemh(STIM, stim);

integer fo, fg, fr, fe;
integer BP_MODE = 0;
integer THR = 1;            // +THR=N: offer a new input sample at most once every N cycles
integer GO  = 40;           // +GO=N : first cycle input may be offered (after power-on reset)
string  dir = ".";
initial begin
    if (!$value$plusargs("BP=%d", BP_MODE)) BP_MODE = 0;
    if (!$value$plusargs("THR=%d", THR)) THR = 1;
    if (!$value$plusargs("GO=%d", GO)) GO = 40;
    if (!$value$plusargs("DIR=%s", dir)) dir = ".";
    fo = $fopen({dir, "/gd_out.txt"}, "w"); fg = $fopen({dir, "/gd_ds.txt"}, "w");
    fr = $fopen({dir, "/ref_ds.txt"}, "w"); fe = $fopen({dir, "/ev.txt"}, "w");
end

reg [31:0] cyc = 0;
always @(posedge clk) cyc <= cyc + 1;
wire thr_tick = (THR <= 1) || ((cyc % THR) == 0);
wire go = (cyc >= GO);

// ------------------------------------------------------------------ one input driver per DUT
// idx = next sample to offer. A reset fires in the cycle idx reaches its index (valid is
// held low that cycle), so sample idx is the first sample of the new epoch.
`define DRIVER(P) \
reg  [31:0] P``_idx = 0; \
reg         P``_r1 = 0, P``_r2 = 0, P``_h = 0; \
reg         P``_soft = 0; \
reg  [4:0]  P``_hcnt = 0; \
reg  [7:0]  P``_epoch = 0; \
reg         P``_cred = 0; \
wire        P``_sync_reset = (cyc < 32'd20) | (P``_hcnt != 5'd0); \
wire        P``_fire_s = go & ((P``_idx == RST1 && !P``_r1) || (P``_idx == RST2 && !P``_r2)); \
wire        P``_fire_h = go & (P``_idx == HRST && !P``_h); \
wire        P``_tvalid = go & (P``_idx < NSAMP) & ~P``_fire_s & ~P``_fire_h & ~P``_soft & (P``_hcnt == 0) & (P``_cred | thr_tick); \
wire [31:0] P``_tdata  = stim[(P``_idx < NSAMP) ? P``_idx : 0]; \
wire        P``_tready; \
always @(posedge clk) begin \
    P``_soft <= 1'b0; \
    if (P``_tvalid && P``_tready) P``_cred <= 1'b0; else if (thr_tick) P``_cred <= 1'b1; \
    if (P``_hcnt != 0) P``_hcnt <= P``_hcnt - 5'd1; \
    if (P``_fire_s) begin \
        P``_soft <= 1'b1; P``_epoch <= P``_epoch + 8'd1; \
        if (P``_idx == RST1) P``_r1 <= 1'b1; else P``_r2 <= 1'b1; \
    end else if (P``_fire_h) begin \
        P``_hcnt <= 5'd16; P``_epoch <= P``_epoch + 8'd1; P``_h <= 1'b1; \
    end else if (P``_tvalid && P``_tready) P``_idx <= P``_idx + 1; \
end

// (lockstep: the reference driver is replaced below, after DRIVER(g))
`DRIVER(g)
// LOCKSTEP REFERENCE (v4.5 test, 2026-09-28): u_ref receives EXACTLY the samples u_gd accepted,
// on the same cycles, with the same resets. Both cores then see an identical input cadence, so
// C20 (cadence-dependent core output) cannot cause a difference: any mismatch is the gate.
wire        r_sync_reset = g_sync_reset;
wire        r_soft       = g_soft;
wire  [7:0] r_epoch      = g_epoch;
wire        r_tvalid     = g_tvalid & g_tready;
wire [31:0] r_tdata      = g_tdata;
wire        r_tready;
wire [31:0] r_idx        = g_idx;
integer lock_miss = 0;   // reference refused a sample the gated DUT took (must stay 0)
always @(posedge clk) if (r_tvalid && !r_tready) lock_miss = lock_miss + 1;

// ------------------------------------------------------------------ back-pressure (u_gd only)
reg        g_mready = 1'b1;
reg [15:0] bp_cnt = 0;
reg [15:0] lfsr = 16'hACE1;
always @(posedge clk) begin
    lfsr   <= {lfsr[14:0], lfsr[15] ^ lfsr[13] ^ lfsr[12] ^ lfsr[10]};
    bp_cnt <= bp_cnt + 1'b1;
    case (BP_MODE)
      1: begin if (bp_cnt == 16'd29) bp_cnt <= 16'd0; g_mready <= (bp_cnt < 16'd20); end
      2: g_mready <= ~bp_cnt[3];
      3: g_mready <= lfsr[0];
      4: begin if (bp_cnt == 16'd191) bp_cnt <= 16'd0; g_mready <= (bp_cnt < 16'd128); end
      default: g_mready <= 1'b1;
    endcase
end

wire [4:0] g_fcap = (g_idx >= FC1_LO && g_idx < FC1_HI) ? 5'd1 : 5'd22;

// ------------------------------------------------------------------ DUTs
wire [31:0] r_mdata, g_mdata; wire [23:0] r_muser, g_muser;
wire r_mvalid, r_mlast, g_mvalid, g_mlast, r_ovf, g_ovf;
wire [15:0] g_dmask, g_mopen; wire [4:0] g_occ; wire [7:0] g_seq, g_flags; wire [31:0] g_fc;
wire [31:0] c0, c1, c2, c3, c4, c5, c6, c7, c8, c9;
wire [15:0] rx0, rx1; wire [4:0] rx2; wire [7:0] rx3, rx4; wire [31:0] rx5;

chan_top_2x_gated #(.GATING(0), .INST_ID(0), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256))
u_ref (
    .clk(clk), .sync_reset(r_sync_reset), .soft_reset(r_soft),
    .thr_t(16'd2033), .fcap(5'd22), .win_half(12'd16), .epoch(r_epoch),
    .det_mask(rx0), .det_occupancy(rx2), .gate_mask_open(rx1), .gate_seq(rx3),
    .gate_flags(rx4), .frame_count(rx5),
    .s_axis_tvalid(r_tvalid), .s_axis_tdata(r_tdata), .s_axis_tready(r_tready),
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0),
    .s_axis_reload_tready(),
    .s_axis_select_tvalid(1'b0), .s_axis_select_tdata(32'd0), .s_axis_select_tlast(1'b0),
    .s_axis_select_tready(),
    .fft_size(12'd128), .avg_len(9'd128), .payload_length(16'd255), .eob_tag(),
    .FFT_MAX(c0), .NUM_TAPS(c1), .PFB_MSB(c2), .FIL_K(c3), .FIL_OFFSET(c4),
    .overflow_sticky(r_ovf),
    .m_axis_tvalid(r_mvalid), .m_axis_tdata(r_mdata), .m_axis_tuser(r_muser),
    .m_axis_tlast(r_mlast), .m_axis_tready(1'b1)
);

// NOTE fft_size 128 / avg_len 128 / payload 255 = what UHD's XML writes at init: all must
// be ignored by the v4 core (hardwired 1:16, avg_len tied 0, payload hardwired 352).
chan_top_2x_gated #(.GATING(1), .INST_ID(1), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256))
u_gd (
    .clk(clk), .sync_reset(g_sync_reset), .soft_reset(g_soft),
    .thr_t(16'd2033), .fcap(g_fcap), .win_half(12'd16), .epoch(g_epoch),
    .det_mask(g_dmask), .det_occupancy(g_occ), .gate_mask_open(g_mopen), .gate_seq(g_seq),
    .gate_flags(g_flags), .frame_count(g_fc),
    .s_axis_tvalid(g_tvalid), .s_axis_tdata(g_tdata), .s_axis_tready(g_tready),
    .s_axis_reload_tvalid(1'b1), .s_axis_reload_tdata(32'hDEADBEEF), .s_axis_reload_tlast(1'b1),
    .s_axis_reload_tready(),
    .s_axis_select_tvalid(1'b1), .s_axis_select_tdata(32'h00000001), .s_axis_select_tlast(1'b1),
    .s_axis_select_tready(),
    .fft_size(12'd128), .avg_len(9'd128), .payload_length(16'd255), .eob_tag(),
    .FFT_MAX(c5), .NUM_TAPS(c6), .PFB_MSB(c7), .FIL_K(c8), .FIL_OFFSET(c9),
    .overflow_sticky(g_ovf),
    .m_axis_tvalid(g_mvalid), .m_axis_tdata(g_mdata), .m_axis_tuser(g_muser),
    .m_axis_tlast(g_mlast), .m_axis_tready(g_mready)
);
// u_gd's tap-reload and mask-select inputs are driven with garbage on purpose: the tie-offs
// must make them inert (a mask of 0x0001 would otherwise pass only ch0 through downselect).

// ------------------------------------------------------------------ monitors
// epoch of a downselect record = number of core resets (rising reset_int) seen so far
reg  r_ri_d = 1'b1, g_ri_d = 1'b1;
integer r_ep = 0, g_ep = 0;
always @(posedge clk) begin
    r_ri_d <= u_ref.u_core.reset_int;
    g_ri_d <= u_gd.u_core.reset_int;
    if (u_ref.u_core.reset_int === 1'b1 && r_ri_d === 1'b0) r_ep = r_ep + 1;
    if (u_gd.u_core.reset_int  === 1'b1 && g_ri_d === 1'b0) g_ep = g_ep + 1;
    if (u_ref.u_core.down_sel_tvalid && u_ref.u_core.down_sel_tready)
        $fwrite(fr, "%h %0d %0d\n", u_ref.u_core.down_sel_tdata, u_ref.u_core.down_sel_tuser[3:0], r_ep);
    if (u_gd.u_core.down_sel_tvalid && u_gd.u_core.down_sel_tready)
        $fwrite(fg, "%h %0d %0d\n", u_gd.u_core.down_sel_tdata, u_gd.u_core.down_sel_tuser[3:0], g_ep);
    if (g_mvalid && g_mready) $fwrite(fo, "%h %0d\n", g_mdata, g_mlast);
end
reg g_sr_d = 1'b1;
always @(posedge clk) begin
    g_sr_d <= g_sync_reset;
    if (g_sync_reset && !g_sr_d) begin
        $fwrite(fo, "H\n");
        $fwrite(fe, "H %0d %0d open=%0d rd_busy=%0d fifo=%0d\n", cyc, g_idx,
                u_gd.u_core.g_gate.u_gate.pkt_open, g_mvalid, u_gd.count);
    end
    if (g_soft) $fwrite(fe, "R %0d %0d open=%0d\n", cyc, g_idx, u_gd.u_core.g_gate.u_gate.pkt_open);
end

// ------------------------------------------------------------------ assertions / statistics
integer af_r = 0, af_g = 0, fifo_pk = 0, gbuf_pk = 0, hold_cyc = 0, in_stall = 0, in_stall_max = 0;
// v4.5: the skid is gone; the gate is fed by downselect directly and must never refuse.
integer gate_stall = 0, gate_stall_max = 0, out_words = 0, bp_cyc = 0, ds_refused = 0;
integer hq_pk = 0, ghold_cyc = 0;
wire [10:0] gbuf = u_gd.u_core.g_gate.u_gate.wp - u_gd.u_core.g_gate.u_gate.rp;
always @(posedge clk) if (!g_sync_reset && !r_sync_reset) begin
    if (u_ref.u_core.u_downselect.almost_full === 1'b1) af_r = af_r + 1;
    if (u_gd.u_core.u_downselect.almost_full === 1'b1) af_g = af_g + 1;
    if (u_gd.count > fifo_pk) fifo_pk = u_gd.count;
    if (gbuf > gbuf_pk) gbuf_pk = gbuf;
    if (u_gd.u_core.g_gate.u_gate.hq_cnt > hq_pk) hq_pk = u_gd.u_core.g_gate.u_gate.hq_cnt;
    if (u_gd.gate_hold === 1'b1) ghold_cyc = ghold_cyc + 1;
    if (u_gd.hold) hold_cyc = hold_cyc + 1;
    if (g_mvalid && !g_mready) bp_cyc = bp_cyc + 1;
    if (g_mvalid && g_mready) out_words = out_words + 1;
    if (u_gd.u_core.down_sel_tvalid && !u_gd.u_core.down_sel_tready) begin
        ds_refused = ds_refused + 1;
        gate_stall = gate_stall + 1; if (gate_stall > gate_stall_max) gate_stall_max = gate_stall;
    end else gate_stall = 0;
end

// v4.5: sticky flags are cleared by the mid-run ce_rst (HRST), so accumulate them here over
// the WHOLE run (power-up, RST1, the fcap=1 window, HRST, RST2) instead of sampling at the end.
reg [7:0] g_fl_ever = 8'd0, r_fl_ever = 8'd0; reg g_ovf_ever = 1'b0;
always @(posedge clk) begin
    if (g_flags !== 8'hxx) g_fl_ever <= g_fl_ever | g_flags;
    if (rx4 !== 8'hxx)     r_fl_ever <= r_fl_ever | rx4;
    if (g_ovf === 1'b1)    g_ovf_ever <= 1'b1;
end
// v4.5 negative control: +FSTALL=<cycle> forces circ_buffer's output ready low for 8 cycles in
// u_gd. The up_stall flag (gate_flags[4]) MUST catch it and the checker MUST then fail.
integer FSTALL = 0;
initial if (!$value$plusargs("FSTALL=%d", FSTALL)) FSTALL = 0;
always @(posedge clk) begin
    if (FSTALL != 0 && cyc == FSTALL)     force u_gd.u_core.circ_tready = 1'b0;
    if (FSTALL != 0 && cyc == FSTALL + 8) release u_gd.u_core.circ_tready;
end

// mask changes (for the report), in gd input-sample time
reg [15:0] dm_d = 16'd0;
always @(posedge clk) begin
    dm_d <= g_dmask;
    if (g_dmask !== dm_d) $fwrite(fe, "M %0d %0d %h\n", cyc, g_idx, g_dmask);
end

// ------------------------------------------------------------------ end
integer quiet = 0;
always @(posedge clk) begin
    // v4.5: also wait until the gate holds nothing committed (no packet left inside)
    if (g_mvalid || u_gd.u_core.down_sel_tvalid || r_idx < NSAMP || g_idx < NSAMP ||
        u_gd.u_core.g_gate.u_gate.cp != u_gd.u_core.g_gate.u_gate.rp ||
        u_gd.u_core.g_gate.u_gate.hq_cnt != 0 || u_gd.u_core.g_gate.u_gate.ra_v ||
        u_gd.u_core.g_gate.u_gate.cm || u_gd.count != 0) quiet = 0;
    else quiet = quiet + 1;
    if (quiet == 8000) begin
        $fwrite(fe, "S thr=%0d bp=%0d cyc=%0d r_idx=%0d g_idx=%0d af_ref=%0d af_gd=%0d fifo_peak=%0d gbuf_peak=%0d hold_cyc=%0d bp_cyc=%0d gate_stall_max=%0d ds_refused=%0d hq_peak=%0d ghold_cyc=%0d out_words=%0d lock_miss=%0d r_ovf=%0d g_ovf=%0d g_flags=%h r_flags=%h consts=%0d,%0d,%0d\n",
                THR, BP_MODE, cyc, r_idx, g_idx, af_r, af_g, fifo_pk, gbuf_pk, hold_cyc, bp_cyc,
                gate_stall_max, ds_refused, hq_pk, ghold_cyc, out_words, lock_miss, r_ovf, g_ovf_ever, g_fl_ever, r_fl_ever, c5, c6, c7);
        $display("TB_V4_CORE DONE bp=%0d cyc=%0d af_gd=%0d fifo_peak=%0d gbuf_peak=%0d out_words=%0d g_flags=%h",
                 BP_MODE, cyc, af_g, fifo_pk, gbuf_pk, out_words, g_flags);
        $fclose(fo); $fclose(fg); $fclose(fr); $fclose(fe);
        $finish;
    end
end
initial begin #20000000; $display("TB_V4_CORE TIMEOUT"); $fwrite(fe, "T\n"); $fclose(fe); $finish; end
// v4.5 liveness watchdog: the gated DUT's input must keep advancing (a deadlock fails fast)
integer g_still = 0; reg [31:0] g_idx_d = 0;
always @(posedge clk) begin
    g_idx_d <= g_idx;
    if (g_idx != g_idx_d || g_idx >= NSAMP || g_sync_reset) g_still = 0; else g_still = g_still + 1;
    if (g_still == 50000) begin
        $display("TB_V4_CORE DEADLOCK: gated input stuck at sample %0d (hold=%0d gate_hold=%0d)", g_idx, u_gd.hold, u_gd.gate_hold);
        $fwrite(fe, "T deadlock %0d\n", g_idx); $fclose(fo); $fclose(fg); $fclose(fr); $fclose(fe); $finish;
    end
end

endmodule
