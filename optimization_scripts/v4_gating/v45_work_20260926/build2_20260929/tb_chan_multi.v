// tb_chan_multi -- four v4.5 channelizer cores side by side (2026-09-29). Local only.
//
// u_g0..u_g3 : chan_top_2x_gated GATING=1, INST_ID 0..3 (as in the image), each with its own
//              stimulus file (STIM0..STIM3), its own input driver and its own output back-pressure
//              (+BP0..+BP3, same patterns as tb_v4_core: 0 none, 1 20/30, 2 8/16, 3 random, 4 128/192).
// u_r0       : GATING=0 LOCKSTEP reference for instance 0 -- fed exactly the samples u_g0 accepted,
//              on the same cycles (the project's accepted method, CONSTRAINTS E4 / C21).
// No resets after power-on (resets are covered by the lockstep suite of 2026-09-28).
// Detector timing is the sim-shortened set used by every earlier full-core run
// (TICK_LOG2 9, HANG_TICKS 4, WARM_FRAMES 256); thr_t 2033, fcap 22, win_half 16.
// The back-pressure LFSR is shared, so two instances with the same BP mode see the SAME pattern:
// with the same stimulus they must then produce bit-identical records and packets.
// Logs in +DIR: ds<k>.txt ("<data> <ch> 0" per downselect record of u_g<k>), ref0_ds.txt (u_r0),
//               out<k>.txt ("<data> <last>" per gated output word), ev.txt (per-instance summary).
`timescale 1ns/1ps
module tb_chan_multi #(
    parameter STIM0 = "stim0.hex", parameter STIM1 = "stim1.hex",
    parameter STIM2 = "stim2.hex", parameter STIM3 = "stim3.hex",
    parameter NSAMP = 15200
)();
reg clk = 1'b0;
always #2.5 clk = ~clk;

reg [31:0] st0 [0:NSAMP-1]; reg [31:0] st1 [0:NSAMP-1]; reg [31:0] st2 [0:NSAMP-1]; reg [31:0] st3 [0:NSAMP-1];
initial begin $readmemh(STIM0, st0); $readmemh(STIM1, st1); $readmemh(STIM2, st2); $readmemh(STIM3, st3); end

integer BP [0:3];
string dir = ".";
integer fd [0:3]; integer fo [0:3]; integer fr, fe, k;
initial begin
    if (!$value$plusargs("BP0=%d", BP[0])) BP[0] = 0;
    if (!$value$plusargs("BP1=%d", BP[1])) BP[1] = 0;
    if (!$value$plusargs("BP2=%d", BP[2])) BP[2] = 0;
    if (!$value$plusargs("BP3=%d", BP[3])) BP[3] = 0;
    if (!$value$plusargs("DIR=%s", dir)) dir = ".";
    fd[0] = $fopen({dir, "/ds0.txt"}, "w"); fd[1] = $fopen({dir, "/ds1.txt"}, "w");
    fd[2] = $fopen({dir, "/ds2.txt"}, "w"); fd[3] = $fopen({dir, "/ds3.txt"}, "w");
    fo[0] = $fopen({dir, "/out0.txt"}, "w"); fo[1] = $fopen({dir, "/out1.txt"}, "w");
    fo[2] = $fopen({dir, "/out2.txt"}, "w"); fo[3] = $fopen({dir, "/out3.txt"}, "w");
    fr = $fopen({dir, "/ref0_ds.txt"}, "w"); fe = $fopen({dir, "/ev.txt"}, "w");
end

reg [31:0] cyc = 0;
always @(posedge clk) cyc <= cyc + 1;
wire sync_reset = (cyc < 32'd20);
wire go = (cyc >= 32'd40);

// shared back-pressure sources (one pattern per mode, identical for every instance using it)
reg [15:0] bp_cnt1 = 0, bp_cnt4 = 0, bp_cnt2 = 0; reg [15:0] lfsr = 16'hACE1;
always @(posedge clk) begin
    lfsr <= {lfsr[14:0], lfsr[15] ^ lfsr[13] ^ lfsr[12] ^ lfsr[10]};
    bp_cnt1 <= (bp_cnt1 == 16'd29) ? 16'd0 : bp_cnt1 + 1'b1;
    bp_cnt4 <= (bp_cnt4 == 16'd191) ? 16'd0 : bp_cnt4 + 1'b1;
    bp_cnt2 <= bp_cnt2 + 1'b1;
end
function mready(input integer mode);
    case (mode)
      1: mready = (bp_cnt1 < 16'd20);
      2: mready = ~bp_cnt2[3];
      3: mready = lfsr[0];
      4: mready = (bp_cnt4 < 16'd128);
      default: mready = 1'b1;
    endcase
endfunction

// ------------------------------------------------------------------ one gated instance
`define INST(K, ST) \
reg  [31:0] i``K = 0; \
wire        v``K = go & (i``K < NSAMP); \
wire [31:0] d``K = ST[(i``K < NSAMP) ? i``K : 0]; \
wire        r``K; \
always @(posedge clk) if (v``K && r``K) i``K <= i``K + 1; \
reg         mr``K = 1'b1; \
always @(posedge clk) mr``K <= mready(BP[K]); \
wire [31:0] md``K; wire [23:0] mu``K; wire mv``K, ml``K, ovf``K; \
wire [15:0] dm``K, mo``K; wire [4:0] oc``K; wire [7:0] sq``K, fl``K; wire [31:0] fc``K; \
wire [31:0] c``K``a, c``K``b, c``K``c, c``K``d, c``K``e; \
chan_top_2x_gated #(.GATING(1), .INST_ID(K), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256)) u_g``K ( \
    .clk(clk), .sync_reset(sync_reset), .soft_reset(1'b0), \
    .thr_t(16'd2033), .fcap(5'd22), .win_half(12'd16), .epoch(8'd0), \
    .det_mask(dm``K), .det_occupancy(oc``K), .gate_mask_open(mo``K), .gate_seq(sq``K), \
    .gate_flags(fl``K), .frame_count(fc``K), \
    .s_axis_tvalid(v``K), .s_axis_tdata(d``K), .s_axis_tready(r``K), \
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(), \
    .s_axis_select_tvalid(1'b0), .s_axis_select_tdata(32'd0), .s_axis_select_tlast(1'b0), .s_axis_select_tready(), \
    .fft_size(12'd128), .avg_len(9'd128), .payload_length(16'd255), .eob_tag(), \
    .FFT_MAX(c``K``a), .NUM_TAPS(c``K``b), .PFB_MSB(c``K``c), .FIL_K(c``K``d), .FIL_OFFSET(c``K``e), \
    .overflow_sticky(ovf``K), \
    .m_axis_tvalid(mv``K), .m_axis_tdata(md``K), .m_axis_tuser(mu``K), .m_axis_tlast(ml``K), .m_axis_tready(mr``K)); \
always @(posedge clk) begin \
    if (u_g``K.u_core.down_sel_tvalid && u_g``K.u_core.down_sel_tready) \
        $fwrite(fd[K], "%h %0d 0\n", u_g``K.u_core.down_sel_tdata, u_g``K.u_core.down_sel_tuser[3:0]); \
    if (mv``K && mr``K) $fwrite(fo[K], "%h %0d\n", md``K, ml``K); \
end \
integer af``K = 0, pk``K = 0, rf``K = 0, ow``K = 0, hc``K = 0, gb``K = 0; reg [7:0] fe``K = 0; reg ov``K = 0; \
wire [10:0] gbuf``K = u_g``K.u_core.g_gate.u_gate.wp - u_g``K.u_core.g_gate.u_gate.rp; \
always @(posedge clk) if (!sync_reset) begin \
    if (u_g``K.u_core.u_downselect.almost_full === 1'b1) af``K = af``K + 1; \
    if (u_g``K.count > pk``K) pk``K = u_g``K.count; \
    if (gbuf``K > gb``K) gb``K = gbuf``K; \
    if (u_g``K.u_core.down_sel_tvalid && !u_g``K.u_core.down_sel_tready) rf``K = rf``K + 1; \
    if (mv``K && mr``K) ow``K = ow``K + 1; \
    if (u_g``K.hold) hc``K = hc``K + 1; \
    if (fl``K !== 8'hxx) fe``K <= fe``K | fl``K; \
    if (ovf``K === 1'b1) ov``K <= 1'b1; \
end

`INST(0, st0)
`INST(1, st1)
`INST(2, st2)
`INST(3, st3)

// ------------------------------------------------------------------ lockstep reference for instance 0
wire        rv = v0 & r0;              // exactly the samples u_g0 accepted, same cycles
wire        rr;
integer     lock_miss = 0;
always @(posedge clk) if (rv && !rr) lock_miss = lock_miss + 1;
wire [31:0] rmd; wire [23:0] rmu; wire rmv, rml, rovf; wire [15:0] rx0, rx1; wire [4:0] rx2; wire [7:0] rx3, rx4; wire [31:0] rx5;
wire [31:0] q0, q1, q2, q3, q4;
chan_top_2x_gated #(.GATING(0), .INST_ID(0), .TICK_LOG2(9), .HANG_TICKS(4), .WARM_FRAMES(256)) u_r0 (
    .clk(clk), .sync_reset(sync_reset), .soft_reset(1'b0),
    .thr_t(16'd2033), .fcap(5'd22), .win_half(12'd16), .epoch(8'd0),
    .det_mask(rx0), .det_occupancy(rx2), .gate_mask_open(rx1), .gate_seq(rx3), .gate_flags(rx4), .frame_count(rx5),
    .s_axis_tvalid(rv), .s_axis_tdata(d0), .s_axis_tready(rr),
    .s_axis_reload_tvalid(1'b0), .s_axis_reload_tdata(32'd0), .s_axis_reload_tlast(1'b0), .s_axis_reload_tready(),
    .s_axis_select_tvalid(1'b0), .s_axis_select_tdata(32'd0), .s_axis_select_tlast(1'b0), .s_axis_select_tready(),
    .fft_size(12'd128), .avg_len(9'd128), .payload_length(16'd255), .eob_tag(),
    .FFT_MAX(q0), .NUM_TAPS(q1), .PFB_MSB(q2), .FIL_K(q3), .FIL_OFFSET(q4),
    .overflow_sticky(rovf),
    .m_axis_tvalid(rmv), .m_axis_tdata(rmd), .m_axis_tuser(rmu), .m_axis_tlast(rml), .m_axis_tready(1'b1));
integer raf = 0;
always @(posedge clk) begin
    if (u_r0.u_core.down_sel_tvalid && u_r0.u_core.down_sel_tready)
        $fwrite(fr, "%h %0d 0\n", u_r0.u_core.down_sel_tdata, u_r0.u_core.down_sel_tuser[3:0]);
    if (!sync_reset && u_r0.u_core.u_downselect.almost_full === 1'b1) raf = raf + 1;
end

// ------------------------------------------------------------------ mask changes (report only)
reg [15:0] m0d = 0, m1d = 0, m2d = 0, m3d = 0;
always @(posedge clk) begin
    m0d <= dm0; m1d <= dm1; m2d <= dm2; m3d <= dm3;
    if (dm0 !== m0d) $fwrite(fe, "M 0 %0d %0d %h\n", cyc, i0, dm0);
    if (dm1 !== m1d) $fwrite(fe, "M 1 %0d %0d %h\n", cyc, i1, dm1);
    if (dm2 !== m2d) $fwrite(fe, "M 2 %0d %0d %h\n", cyc, i2, dm2);
    if (dm3 !== m3d) $fwrite(fe, "M 3 %0d %0d %h\n", cyc, i3, dm3);
end

// ------------------------------------------------------------------ end: all inputs consumed, all gates drained
`define BUSY(K) (mv``K || u_g``K.u_core.down_sel_tvalid || i``K < NSAMP || \
     u_g``K.u_core.g_gate.u_gate.cp != u_g``K.u_core.g_gate.u_gate.rp || u_g``K.u_core.g_gate.u_gate.hq_cnt != 0 || \
     u_g``K.u_core.g_gate.u_gate.ra_v || u_g``K.u_core.g_gate.u_gate.cm || u_g``K.count != 0)
`define SUMM(K) $fwrite(fe, "I %0d bp=%0d idx=%0d af=%0d fifo_peak=%0d gbuf_peak=%0d ds_refused=%0d out_words=%0d hold_cyc=%0d ovf=%0d flags=%h consts=%0d,%0d,%0d\n", \
     K, BP[K], i``K, af``K, pk``K, gb``K, rf``K, ow``K, hc``K, ov``K, fe``K, c``K``a, c``K``b, c``K``c)
integer quiet = 0;
always @(posedge clk) begin
    if (`BUSY(0) || `BUSY(1) || `BUSY(2) || `BUSY(3)) quiet = 0; else quiet = quiet + 1;
    if (quiet == 8000) begin
        `SUMM(0); `SUMM(1); `SUMM(2); `SUMM(3);
        $fwrite(fe, "S cyc=%0d lock_miss=%0d ref_af=%0d ref_flags=%h ref_ovf=%0d\n", cyc, lock_miss, raf, rx4, rovf);
        $display("TB_CHAN_MULTI DONE cyc=%0d out=%0d,%0d,%0d,%0d", cyc, ow0, ow1, ow2, ow3);
        for (k = 0; k < 4; k = k + 1) begin $fclose(fd[k]); $fclose(fo[k]); end
        $fclose(fr); $fclose(fe); $finish;
    end
end
initial begin #20000000; $display("TB_CHAN_MULTI TIMEOUT"); $fwrite(fe, "T timeout\n"); $fclose(fe); $finish; end
integer still = 0; reg [31:0] isum_d = 0; wire [31:0] isum = i0 + i1 + i2 + i3;
always @(posedge clk) begin
    isum_d <= isum;
    if (isum != isum_d || isum >= 4 * NSAMP || sync_reset) still = 0; else still = still + 1;
    if (still == 50000) begin
        $display("TB_CHAN_MULTI DEADLOCK idx %0d %0d %0d %0d", i0, i1, i2, i3);
        $fwrite(fe, "T deadlock %0d %0d %0d %0d\n", i0, i1, i2, i3); $fclose(fe); $finish;
    end
end
endmodule
