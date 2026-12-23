`timescale 1ns/1ps
// v7 (2026-12-23): the v6.1 lane bench on v7_sync_group (1:16 lanes; masks 16 bit; fcap 64 so that packets come early; X guard
// on all 16 detector channels, the DET line prints channels 0..3). v6.1 text below.
// v6.1 (2026-12-12): + script op 23 "O l v" = lane l's mode_raw request (1 raw, 0 channelizer); summary line
// SYNC MODE per lane (active path, switches, drained channelizer packets, raw discards). Otherwise the block 6 bench.
// v6 block 6 testbench: v6_sync_group (4 x v6_lane = sync lane + real resampler + real v6_chan_top, + v6_sync_ctrl), driven by a
// command script (model/gen_sync.py writes it; DESIGN.md rev 4 section 5).
//
// Script lines (integers; times are radio ticks, 64 bit):
//   Q l ht eob time n sidx   queue a packet for lane l's source: n samples stim[sidx ..], has_time ht, eob, vita_time
//   A l gmask load tstart ntick lo ant   arm pulse (with its registers)      H l   halt pulse      D l  taps_done pulse
//   S l   wrapper soft reset pulse   F l   in_sof_clr pulse   L l   load the taps file into lane l (8224 clocks, blocks)
//   N l c  set lane l's source cadence to 1 sample per c clocks (c >= 1)
//   P l v  set lane l's output back-pressure pattern (0 none, 1 600-of-1000 stall, 2 random 50 %)
//   W n   advance n clocks (pulses set before it last exactly its first clock; several pulses may share a clock)
//   E l   wait until lane l's source queue is empty and idle     Z l n  wait until lane l has fed n samples to its core
//   U l s wait until lane l's state == s                          V l w  halt lane w on the clock lane l is released
//   K k tmo   set the controller's K and TMO                      X     end (drain 4000 clocks, print the summary)
//   Y l w  halt lane w on the clock lane l's all_r first rises    R n   hard reset (ce_rst) for n clocks
//   J l w d  halt lane w on the d-th clock after the one lane l's all_r first rises on (d >= 1)
//   T l w gmask load tstart ntick lo ant   arm lane w (these registers) on the clock lane l's st_fill first rises
//   Q ... cut   cut = 1: the packet's last beat carries no in_last (a deframer cut by in_sof_clr)
//   P l 3  hold lane l's output ready low
//   G l n  hold lane l's in_sof_clr high for n clocks (the wrapper stretches clear_tx_seqnum; F = 1 clock)
// Plusargs: SCRIPT STIM TAPS STEP OUT (prefix for log files), RSEED.
// Logs per lane l: <OUT>_c<l>.txt core input beats "r data" (r = run number = sync_release count of the lane),
// <OUT>_o<l>.txt core output beats "r data last user", events in sim.log.
// Checks on every clock (counted, printed in the summary): core input offered while the core is in reset or within
// 1024 clocks after it (v_rst / v_settle), resampler input offered on an arm clock + 2 (v_hold), a sample offered with
// in_valid that the source changed before acceptance (unstable), release pulses per lane (rel_cnt).

module tb_sync;
parameter GATING = 1;
parameter TICK_LOG2 = 10;
parameter HANG_TICKS = 286;   // v6.1 AoA bench (2026-12-13): -generic_top HANG_TICKS=8 lets a channel close in a short run
localparam NL = 4;

reg clk = 0; always #2.333 clk = ~clk;
reg ce_rst = 1'b1;
integer seed, cyc, have_taps;

// ---------------------------------------------------------------- stimulus + taps
reg [31:0] stim [0:262143];
reg [24:0] taps [0:8223];
reg [31:0] step_r;
reg [8*256-1:0] f_script, f_stim, f_taps, f_out, nm;

// ---------------------------------------------------------------- per-lane controls
reg  [NL-1:0] arm = 0, halt = 0, tdone = 0, wsoft = 0, sclr = 0, load = 0;
reg  [NL-1:0] mode_r = 0;          // v6.1
wire [NL-1:0] mact, rdseen; wire [NL*16-1:0] f_sw, f_gd, f_rd;
reg  [63:0]   t_start [0:NL-1];
reg  [15:0]   n_tick  [0:NL-1];
reg  [31:0]   lo_half [0:NL-1];
reg   [7:0]   antr    [0:NL-1];
reg  [NL*4-1:0] gmask = 16'h8421;
reg   [3:0]   k_r = 4'd8;
reg  [19:0]   tmo_r = 20'd65536;
reg  [NL-1:0] tw_we = 0;
reg  [13:0]   tw_addr = 0;
reg  [24:0]   tw_data = 0;
reg  [NL-1:0] halt_on_rel = 0;  // V command: lane w halts on the clock lane l is released
integer       vrl [0:NL-1];

wire [63:0]   cnt;
wire [NL-1:0] mask_err, member_missing;
wire [NL-1:0] arm_ok = u_grp.arm_ok, armed = u_grp.st_armed, ready = u_grp.st_ready, fill = u_grp.st_fill,
              rel = u_grp.release_out;          // internal to the group (hierarchical)

// ---------------------------------------------------------------- per-lane sources
reg  [NL-1:0] in_valid = 0, in_last = 0, in_ht = 0, in_eob = 0;
reg  [31:0]   in_data [0:NL-1];
reg  [63:0]   in_time [0:NL-1];
wire [NL-1:0] in_ready;
integer       cad [0:NL-1], bp [0:NL-1];
// packet queues
reg  [63:0]   q_time [0:NL-1][0:255];
integer       q_n [0:NL-1][0:255], q_s [0:NL-1][0:255];
reg           q_ht [0:NL-1][0:255], q_eob [0:NL-1][0:255], q_cut [0:NL-1][0:255];
integer       qh [0:NL-1], qt [0:NL-1];       // head / tail
integer       cur_k [0:NL-1], cur_q [0:NL-1], wait_c [0:NL-1];
reg           busy [0:NL-1];

wire [NL-1:0] m_valid, m_last, m_ready;
wire [31:0]   m_data [0:NL-1];
wire [23:0]   m_user [0:NL-1];
reg  [NL-1:0] ord = {NL{1'b1}};

// readbacks
wire [1:0]  st [0:NL-1];
wire [63:0] t_first [0:NL-1], t_rel [0:NL-1], t_go [0:NL-1], vita_first [0:NL-1];
wire [11:0] lvl_max [0:NL-1];
wire [15:0] stale [0:NL-1], notime [0:NL-1], sat_cnt [0:NL-1];
wire [13:0] tw_cnt [0:NL-1];
wire [31:0] tw_sum [0:NL-1], fcount [0:NL-1];
wire [7:0]  gflags [0:NL-1], gseq [0:NL-1];
wire [15:0] dmask [0:NL-1], gopen [0:NL-1];
wire [4:0]  docc [0:NL-1];
wire [NL-1:0] gate_open, vita_ok, late, early, rst_seen, arm_ref, eob_seen, time_err, ffull, sat, tw_err, up_stall, frame_err;

wire [NL-1:0] p_cv, p_cr, p_rel, p_srst, p_rsv, p_gh, p_set, p_crst, p_cfg;
wire [11:0]   p_lvl [0:NL-1];
wire [16*62-1:0] dP [0:NL-1], dMc [0:NL-1], dMp [0:NL-1];   // detector P / floor minima (GATING 1; 0 at GATING 0)
wire [NL-1:0] p_all = u_grp.ctrl.all_r;
reg  [NL-1:0] halt_on_all = 0;  // Y command: lane w halts on the clock lane l's all_r first rises
reg  [NL-1:0] jh_on = 0, jhalt = 0;   // J command
integer       jl [0:NL-1], jd [0:NL-1], jc [0:NL-1];
reg  [NL-1:0] afl_on = 0;             // T command: arm lane w on the clock lane afl[w]'s st_fill first rises
integer       afl [0:NL-1];
wire [NL-1:0] arm_w;
reg  [NL-1:0] sclr_h = 0;            // G command: in_sof_clr held
integer       sclr_n [0:NL-1];
integer       xdet [0:NL-1], xio [0:NL-1];   // X guards: detector state, core input / output beats
integer       val [0:NL-1];
wire [31:0]   p_cd [0:NL-1];
// flat per-lane buses of v6_sync_group (lane l owns [W*l +: W])
wire [NL*64-1:0] f_tstart, f_tfirst, f_trel, f_tgo, f_vita, f_intime;
wire [NL*32-1:0] f_lo, f_indata, f_mdata, f_twsum, f_fcount;
wire [NL*24-1:0] f_muser;
wire [NL*16-1:0] f_ntick, f_stale, f_notime, f_satcnt;
wire [NL*14-1:0] f_twcnt;
wire [NL*12-1:0] f_lvlmax;
wire [NL*8-1:0]  f_ant, f_gseq, f_gflags;
wire [NL*16-1:0] f_dmask, f_gopen;
wire [NL*5-1:0]  f_docc;
wire [NL*2-1:0]  f_st;
wire [NL-1:0]    halt_w;
genvar g;
generate for (g = 0; g < NL; g = g + 1) begin : L
    assign f_tstart[64*g +: 64] = t_start[g]; assign f_ntick[16*g +: 16] = n_tick[g];
    assign f_lo[32*g +: 32] = lo_half[g];      assign f_ant[8*g +: 8] = antr[g];
    assign f_indata[32*g +: 32] = in_data[g];  assign f_intime[64*g +: 64] = in_time[g];
    assign halt_w[g] = halt[g] | (halt_on_rel[g] & rel[vrl[g]]) | (halt_on_all[g] & p_all[val[g]]) | jhalt[g];
    assign arm_w[g]  = arm[g] | (afl_on[g] & fill[afl[g]]);
    assign m_data[g] = f_mdata[32*g +: 32];    assign m_user[g] = f_muser[24*g +: 24];
    assign st[g] = f_st[2*g +: 2];             assign t_first[g] = f_tfirst[64*g +: 64];
    assign t_rel[g] = f_trel[64*g +: 64];      assign t_go[g] = f_tgo[64*g +: 64];
    assign vita_first[g] = f_vita[64*g +: 64]; assign lvl_max[g] = f_lvlmax[12*g +: 12];
    assign stale[g] = f_stale[16*g +: 16];     assign notime[g] = f_notime[16*g +: 16];
    assign sat_cnt[g] = f_satcnt[16*g +: 16];  assign tw_cnt[g] = f_twcnt[14*g +: 14];
    assign tw_sum[g] = f_twsum[32*g +: 32];    assign fcount[g] = f_fcount[32*g +: 32];
    assign gflags[g] = f_gflags[8*g +: 8];     assign gseq[g] = f_gseq[8*g +: 8];
    assign dmask[g] = f_dmask[16*g +: 16];     assign gopen[g] = f_gopen[16*g +: 16];
    assign docc[g] = f_docc[5*g +: 5];
    assign m_ready[g] = ord[g];
    assign p_cv[g] = u_grp.L[g].lane.core_valid;  assign p_cr[g] = u_grp.L[g].lane.core_ready;
    assign p_cd[g] = u_grp.L[g].lane.core_data;   assign p_rel[g] = u_grp.L[g].lane.core_release;
    assign p_srst[g] = u_grp.L[g].lane.u_core.sync_reset | u_grp.L[g].lane.u_core.hard_reset;
    assign p_rsv[g] = u_grp.L[g].lane.u_sync.rs_valid; assign p_gh[g] = u_grp.L[g].lane.gate_hold;
    assign p_set[g] = u_grp.L[g].lane.u_sync.settled;  assign p_crst[g] = u_grp.L[g].lane.u_sync.core_rst;
    assign p_cfg[g] = (u_grp.L[g].lane.u_core.u_pfb.tap_ctrl.state == 0);    // PFB tap controller in S_CONFIG
    assign p_lvl[g] = u_grp.L[g].lane.u_sync.lvl;
    if (GATING) begin : DD
        genvar n;
        for (n = 0; n < 16; n = n + 1) begin : DN
            assign dP[g][62*n +: 62]  = u_grp.L[g].lane.u_core.g_gate.u_det.P[n];
            assign dMc[g][62*n +: 62] = u_grp.L[g].lane.u_core.g_gate.u_det.minc[n];
            assign dMp[g][62*n +: 62] = u_grp.L[g].lane.u_core.g_gate.u_det.minp[n];
        end
    end else begin : DZ
        assign dP[g] = 0; assign dMc[g] = 0; assign dMp[g] = 0;
    end
end endgenerate

v7_sync_group #(.NL(NL), .GATING(GATING), .TICK_LOG2(TICK_LOG2), .HANG_TICKS(HANG_TICKS)) u_grp (
    .clk(clk), .ce_rst(ce_rst), .k_in(k_r), .tmo_in(tmo_r), .gmask(gmask), .cnt(cnt),
    .mask_err(mask_err), .member_missing(member_missing),
    .wr_soft(wsoft), .arm(arm_w), .halt(halt_w), .taps_done(tdone), .load(load), .t_start(f_tstart), .n_tick(f_ntick),
    .lo_half(f_lo), .ant(f_ant),
    .step({NL{step_r}}), .tw_we(tw_we), .tw_addr(tw_addr), .tw_data(tw_data),
    .thr_t({NL{16'd2033}}), .fcap({NL{9'd64}}), .win_half({NL{12'd818}}),
    .in_valid(in_valid), .in_last(in_last), .in_has_time(in_ht), .in_eob(in_eob), .in_sof_clr(sclr | sclr_h),
    .in_data(f_indata), .in_time(f_intime), .in_ready(in_ready),
    .m_axis_tvalid(m_valid), .m_axis_tlast(m_last), .m_axis_tdata(f_mdata), .m_axis_tuser(f_muser),
    .m_axis_tready(m_ready),
    .state(f_st), .gate_open(gate_open), .vita_ok(vita_ok), .t_first(f_tfirst), .t_rel(f_trel), .t_go(f_tgo),
    .vita_first(f_vita), .lvl_max(f_lvlmax), .stale_pkts(f_stale), .notime_pkts(f_notime),
    .late(late), .early_data(early), .rst_seen(rst_seen), .arm_refused(arm_ref), .eob_seen(eob_seen),
    .time_err(time_err), .fifo_full_seen(ffull),
    .rs_sat(sat), .rs_tw_err(tw_err), .rs_sat_cnt(f_satcnt), .rs_tw_cnt(f_twcnt), .rs_tw_sum(f_twsum),
    .up_stall(up_stall), .frame_err(frame_err), .det_mask(f_dmask), .gate_mask_open(f_gopen),
    .det_occupancy(f_docc), .gate_seq(f_gseq), .gate_flags(f_gflags), .frame_count(f_fcount),
    .mode_raw(mode_r), .mode_act(mact), .raw_discard_seen(rdseen), .sw_cnt(f_sw), .g_drained(f_gd), .raw_discards(f_rd));

// ---------------------------------------------------------------- sources: one packet at a time, cadence cad[l]
// A beat is offered and held until accepted; after an accepted beat the next one is offered cad[l] - 1 clocks later.
integer l, k;
reg acc;
always @(posedge clk) begin
    for (l = 0; l < NL; l = l + 1) begin
        acc = in_valid[l] & in_ready[l];
        if (acc) begin
            cur_k[l] = cur_k[l] + 1; wait_c[l] = cad[l] - 1;
            if (cur_k[l] == q_n[l][cur_q[l]]) begin busy[l] = 1'b0; qh[l] = qh[l] + 1; end
        end
        if (!(in_valid[l] && !acc)) begin                        // nothing pending: offer the next beat or idle
            in_valid[l] <= 1'b0;
            if (!busy[l] && qh[l] != qt[l]) begin busy[l] = 1'b1; cur_q[l] = qh[l] % 256; cur_k[l] = 0; end
            if (busy[l]) begin
                if (wait_c[l] > 0) wait_c[l] = wait_c[l] - 1;
                else begin
                    in_valid[l] <= 1'b1;
                    in_data[l]  <= stim[q_s[l][cur_q[l]] + cur_k[l]];
                    in_last[l]  <= (cur_k[l] + 1 == q_n[l][cur_q[l]]) & ~q_cut[l][cur_q[l]];
                    in_ht[l]    <= q_ht[l][cur_q[l]];
                    in_eob[l]   <= q_eob[l][cur_q[l]];
                    in_time[l]  <= q_time[l][cur_q[l]];
                end
            end
        end
    end
end

// ---------------------------------------------------------------- output back-pressure
always @(posedge clk) for (l = 0; l < NL; l = l + 1)
    case (bp[l])
        1: ord[l] <= ((cyc % 1000) >= 600);
        2: ord[l] <= $random(seed) & 1;
        3: ord[l] <= 1'b0;
        default: ord[l] <= 1'b1;
    endcase

// ---------------------------------------------------------------- monitors
integer fc [0:NL-1], fo [0:NL-1];
integer run [0:NL-1], fed [0:NL-1], rel_cnt [0:NL-1];
integer v_rst [0:NL-1], v_settle [0:NL-1], v_hold [0:NL-1], unstable [0:NL-1], ghold [0:NL-1];
reg [63:0] t_all [0:NL-1]; reg [NL-1:0] all_seen = 0;
// t_rdy: first clock st_ready is high after the last accepted arm; t_set: first clock the lane is settled after the
// arm's core reset (settled seen low first)
reg [63:0] t_rdy [0:NL-1], t_set [0:NL-1]; reg [NL-1:0] rdy_seen = 0, set_low = 0, set_seen = 0;
integer crst [0:NL-1]; reg [NL-1:0] crst_d = 0;   // core reset pulses (rising edges of the lane's core_rst)
integer v_cfg [0:NL-1], lvl_rel [0:NL-1];         // core input offered during the PFB tap config; hold level at release
integer lvmax [0:NL-1];                           // the testbench's own hold-FIFO max level since the last arm
integer since_rst [0:NL-1], since_arm [0:NL-1];
reg [NL-1:0] prv_v = 0; reg [31:0] prv_d [0:NL-1];
reg [63:0] tb_cnt;
reg [63:0] tb_rel [0:NL-1];
always @(posedge clk) begin
    cyc <= cyc + 1;
    tb_cnt <= ce_rst ? 64'd0 : tb_cnt + 64'd1;
    for (l = 0; l < NL; l = l + 1) begin
        // core reset / settle: the core input must be quiet while the core sees reset and 1024 clocks after
        if (p_srst[l]) since_rst[l] = 0; else since_rst[l] = since_rst[l] + 1;
        if (p_cv[l]) begin
            if (since_rst[l] < 2) v_rst[l] = v_rst[l] + 1;
            else if (since_rst[l] <= 1024) v_settle[l] = v_settle[l] + 1;
        end
        if (arm_ok[l]) since_arm[l] = 0; else since_arm[l] = since_arm[l] + 1;
        if (p_rsv[l] && since_arm[l] <= 2) v_hold[l] = v_hold[l] + 1;
        if (p_rel[l]) begin run[l] = run[l] + 1; $fwrite(fc[l], "G %0d\n", run[l]); end
        if (p_cv[l] && p_cr[l]) begin
            $fwrite(fc[l], "%0d %08x\n", run[l], p_cd[l]); fed[l] = fed[l] + 1;
        end
        if (m_valid[l] && m_ready[l]) $fwrite(fo[l], "%0d %08x %0d %06x\n", run[l], m_data[l], m_last[l], m_user[l]);
        if (rel[l]) begin rel_cnt[l] = rel_cnt[l] + 1; tb_rel[l] = tb_cnt; end
        if (arm_ok[l]) begin all_seen[l] = 1'b0; rdy_seen[l] = 1'b0; set_low[l] = 1'b0; set_seen[l] = 1'b0; t_rdy[l] = 0; t_set[l] = 0; end
        else begin
            if (ready[l] && !rdy_seen[l]) begin rdy_seen[l] = 1'b1; t_rdy[l] = tb_cnt; end
            if (!p_set[l]) set_low[l] = 1'b1;
            else if (set_low[l] && !set_seen[l]) begin set_seen[l] = 1'b1; t_set[l] = tb_cnt; end
        end
        if (p_all[l] && !all_seen[l]) begin all_seen[l] = 1'b1; t_all[l] = tb_cnt; end
        if (p_gh[l]) ghold[l] = ghold[l] + 1;
        if (p_crst[l] && !crst_d[l]) crst[l] = crst[l] + 1;
        if (p_cv[l] && p_cfg[l]) v_cfg[l] = v_cfg[l] + 1;
        if (rel[l]) lvl_rel[l] = p_lvl[l];
        // X guards (after the lane's first core reset): detector state, core input and output beats
        if (crst[l] > 0 && !p_srst[l] && since_rst[l] > 64 && (^dP[l] === 1'bx)) begin
            if (xdet[l] == 0) $display("XDET lane %0d t %0d P %h", l, tb_cnt, dP[l]);
            xdet[l] = xdet[l] + 1;
        end
        if ((p_cv[l] && (^p_cd[l] === 1'bx)) || (m_valid[l] && (^{m_data[l], m_last[l]} === 1'bx))) begin
            if (xio[l] == 0) $display("XIO lane %0d t %0d", l, tb_cnt);
            xio[l] = xio[l] + 1;
        end
        if (arm_ok[l] || ce_rst) lvmax[l] = 0; else if (p_lvl[l] > lvmax[l]) lvmax[l] = p_lvl[l];
        crst_d[l] = p_crst[l];
        if (prv_v[l] && !(in_valid[l] && in_data[l] == prv_d[l])) unstable[l] = unstable[l] + 1;   // withdrawn / changed
        prv_v[l] = in_valid[l] & ~in_ready[l]; prv_d[l] = in_data[l];
    end
end

// ---------------------------------------------------------------- command script
integer fs, op, a1, a2, a3, a7, a8, a9, rc, i;
reg [63:0] a4, a5, a6;
task tick; begin @(negedge clk); arm = 0; halt = 0; tdone = 0; wsoft = 0; sclr = 0; end endtask
task advance; input integer n; integer m; begin for (m = 0; m < n; m = m + 1) tick; end endtask
integer to;
initial begin
    if (!$value$plusargs("SCRIPT=%s", f_script)) begin $display("need SCRIPT"); $finish; end
    if (!$value$plusargs("STIM=%s", f_stim))     begin $display("need STIM"); $finish; end
    have_taps = $value$plusargs("TAPS=%s", f_taps);
    if (!$value$plusargs("OUT=%s", f_out)) f_out = "log";
    if (!$value$plusargs("STEP=%d", step_r)) step_r = 32'd0;
    if (!$value$plusargs("RSEED=%d", seed)) seed = 1;
    $readmemh(f_stim, stim);
    if (have_taps) $readmemh(f_taps, taps);
    $display("SYNC TAPS %h %h %h STIM %h", taps[0], taps[16], taps[8223], stim[0]);
    cyc = 0;
    for (l = 0; l < NL; l = l + 1) begin
        t_start[l] = 0; n_tick[l] = 1; lo_half[l] = 0; antr[l] = 0; vrl[l] = 0;
        in_data[l] = 0; in_time[l] = 0; cad[l] = 1; bp[l] = 0; qh[l] = 0; qt[l] = 0; cur_k[l] = 0; cur_q[l] = 0;
        wait_c[l] = 0; busy[l] = 0; run[l] = 0; fed[l] = 0; rel_cnt[l] = 0; v_rst[l] = 0; v_settle[l] = 0; v_hold[l] = 0;
        unstable[l] = 0; ghold[l] = 0; t_all[l] = 0; t_rdy[l] = 0; t_set[l] = 0; crst[l] = 0; v_cfg[l] = 0; lvl_rel[l] = 0; lvmax[l] = 0; xdet[l] = 0; xio[l] = 0; sclr_n[l] = 0; val[l] = 0; since_rst[l] = 0; since_arm[l] = 99; tb_rel[l] = 0; prv_d[l] = 0;
        $sformat(nm, "%0s_c%0d.txt", f_out, l); fc[l] = $fopen(nm, "w");
        $sformat(nm, "%0s_o%0d.txt", f_out, l); fo[l] = $fopen(nm, "w");
    end
    $display("SYNC CONFIG GATING %0d STEP %0d RSEED %0d", GATING, step_r, seed);
    repeat (20) @(negedge clk); ce_rst = 1'b0;
    fs = $fopen(f_script, "r");
    while (!$feof(fs)) begin
        rc = $fscanf(fs, "%d", op);
        if (rc != 1) begin rc = $fgetc(fs); end
        else case (op)
          1: begin rc = $fscanf(fs, "%d %d %d %d %d %d %d\n", a1, a2, a3, a4, a7, a8, a9);       // Q
               if (qt[a1] - qh[a1] >= 255) begin $display("BAD OP queue overflow lane %0d", a1); $finish; end
               q_ht[a1][qt[a1] % 256] = a2; q_eob[a1][qt[a1] % 256] = a3; q_time[a1][qt[a1] % 256] = a4;
               q_n[a1][qt[a1] % 256] = a7; q_s[a1][qt[a1] % 256] = a8; q_cut[a1][qt[a1] % 256] = a9;
               qt[a1] = qt[a1] + 1; end
          2: begin rc = $fscanf(fs, "%d %d %d %d %d %d %d\n", a1, a2, a3, a4, a5, a6, a7);       // A
               gmask[4*a1 +: 4] = a2; load[a1] = a3; t_start[a1] = a4; n_tick[a1] = a5; lo_half[a1] = a6; antr[a1] = a7;
               arm[a1] = 1'b1;
               $display("EV %0d A %0d gmask %0d load %0d tstart %0d", tb_cnt, a1, a2, a3, a4); end
          3: begin rc = $fscanf(fs, "%d\n", a1); halt[a1] = 1'b1; $display("EV %0d H %0d", tb_cnt, a1); end
          4: begin rc = $fscanf(fs, "%d\n", a1); tdone[a1] = 1'b1; end
          5: begin rc = $fscanf(fs, "%d\n", a1); wsoft[a1] = 1'b1; $display("EV %0d S %0d", tb_cnt, a1); end
          6: begin rc = $fscanf(fs, "%d\n", a1); sclr[a1] = 1'b1; end
         22: begin rc = $fscanf(fs, "%d %d\n", a1, a2); sclr_n[a1] = a2; sclr_h[a1] = 1'b1; end      // G
         23: begin rc = $fscanf(fs, "%d %d\n", a1, a2); mode_r[a1] = a2; $display("EV %0d O %0d %0d", tb_cnt, a1, a2); end   // O (v6.1)
          7: begin rc = $fscanf(fs, "%d\n", a1);                                                // L: 8224 writes
               for (i = 0; i < 8224; i = i + 1) begin
                   tw_we = (1 << a1); tw_addr = i; tw_data = taps[i]; tick;
               end
               tw_we = 0; end
          19: begin rc = $fscanf(fs, "%d\n", a1);                                               // M: 8224 writes, lanes in mask a1 at once
               for (i = 0; i < 8224; i = i + 1) begin
                   tw_we = a1; tw_addr = i; tw_data = taps[i]; tick;
               end
               tw_we = 0; end
          8: begin rc = $fscanf(fs, "%d %d\n", a1, a2); cad[a1] = a2; end                       // N
          9: begin rc = $fscanf(fs, "%d %d\n", a1, a2); bp[a1] = a2; end                        // P
         10: begin rc = $fscanf(fs, "%d\n", a1); advance(a1); end                              // W
         11: begin rc = $fscanf(fs, "%d\n", a1); to = 0;                                       // E
               while ((qh[a1] != qt[a1] || busy[a1] || in_valid[a1]) && to < 50000000) begin tick; to = to + 1; end
               if (to >= 50000000) $display("TIMEOUT E %0d", a1); end
         12: begin rc = $fscanf(fs, "%d %d\n", a1, a2); to = 0;                                // Z
               while (fed[a1] < a2 && to < 50000000) begin tick; to = to + 1; end
               if (to >= 50000000) $display("TIMEOUT Z %0d %0d", a1, a2); end
         13: begin rc = $fscanf(fs, "%d %d\n", a1, a2); to = 0;                                // U
               while (st[a1] != a2 && to < 50000000) begin tick; to = to + 1; end
               if (to >= 50000000) $display("TIMEOUT U %0d %0d", a1, a2); end
         14: begin rc = $fscanf(fs, "%d %d\n", a1, a2); vrl[a2] = a1; halt_on_rel[a2] = 1'b1; end   // V
         15: begin rc = $fscanf(fs, "%d %d\n", a1, a2); k_r = a1; tmo_r = a2; end               // K
         17: begin rc = $fscanf(fs, "%d %d\n", a1, a2); val[a2] = a1; halt_on_all[a2] = 1'b1; end  // Y
         20: begin rc = $fscanf(fs, "%d %d %d\n", a1, a2, a3); jl[a2] = a1; jd[a2] = a3; jc[a2] = 0; jh_on[a2] = 1'b1; end   // J
         21: begin rc = $fscanf(fs, "%d %d %d %d %d %d %d %d\n", a8, a1, a2, a3, a4, a5, a6, a7);    // T
               gmask[4*a1 +: 4] = a2; load[a1] = a3; t_start[a1] = a4; n_tick[a1] = a5; lo_half[a1] = a6; antr[a1] = a7;
               afl[a1] = a8; afl_on[a1] = 1'b1; end
         18: begin rc = $fscanf(fs, "%d\n", a1); ce_rst = 1'b1; advance(a1); ce_rst = 1'b0;       // R: hard reset
               $display("EV %0d R %0d", tb_cnt, a1); end
         16: begin rc = $fscanf(fs, "\n"); advance(4000);                                       // X
               for (l = 0; l < NL; l = l + 1)
                 $display("SYNC DET %0d P0 %0d P1 %0d P2 %0d P3 %0d mc0 %0d mc1 %0d mc2 %0d mc3 %0d mp0 %0d mp1 %0d mp2 %0d mp3 %0d",
                   l, dP[l][61:0], dP[l][123:62], dP[l][185:124], dP[l][247:186], dMc[l][61:0], dMc[l][123:62],
                   dMc[l][185:124], dMc[l][247:186], dMp[l][61:0], dMp[l][123:62], dMp[l][185:124], dMp[l][247:186]);
               for (l = 0; l < NL; l = l + 1)
                 $display("SYNC LANE %0d state %0d open %0d t_first %0d t_rel %0d tb_rel %0d t_go %0d vita_first %0d vita_ok %0d lvl_max %0d stale %0d notime %0d late %0d early %0d rst_seen %0d arm_ref %0d eob %0d time_err %0d ffull %0d mask_err %0d member_missing %0d rel_cnt %0d t_all %0d t_rdy %0d t_set %0d crst %0d v_cfg %0d lvl_rel %0d ghold %0d fed %0d runs %0d v_rst %0d v_settle %0d v_hold %0d unstable %0d sat %0d sat_cnt %0d tw_err %0d tw_cnt %0d tw_sum %0d up_stall %0d frame_err %0d gflags %0d lvmax %0d xdet %0d xio %0d",
                   l, st[l], gate_open[l], t_first[l], t_rel[l], tb_rel[l], t_go[l], vita_first[l], vita_ok[l], lvl_max[l],
                   stale[l], notime[l], late[l], early[l], rst_seen[l], arm_ref[l], eob_seen[l], time_err[l], ffull[l],
                   mask_err[l], member_missing[l], rel_cnt[l], t_all[l], t_rdy[l], t_set[l], crst[l], v_cfg[l], lvl_rel[l], ghold[l], fed[l], run[l], v_rst[l], v_settle[l], v_hold[l],
                   unstable[l], sat[l], sat_cnt[l], tw_err[l], tw_cnt[l], tw_sum[l], up_stall[l], frame_err[l], gflags[l], lvmax[l], xdet[l], xio[l]);
               for (l = 0; l < NL; l = l + 1)
                 $display("SYNC MODE %0d act %0d req %0d sw %0d g_drained %0d raw_disc %0d raw_disc_seen %0d", l, mact[l], mode_r[l],
                   f_sw[16*l +: 16], f_gd[16*l +: 16], f_rd[16*l +: 16], rdseen[l]);
               $display("SYNC END cycles %0d", cyc);
               for (l = 0; l < NL; l = l + 1) begin $fclose(fc[l]); $fclose(fo[l]); end
               $finish; end
          default: begin $display("BAD OP %0d", op); $finish; end
        endcase
    end
    $display("SCRIPT ended without X"); $finish;
end

// per-lane release halt (V): one shot
always @(posedge clk) for (l = 0; l < NL; l = l + 1) begin
    if (halt_on_rel[l] && rel[vrl[l]]) halt_on_rel[l] <= 1'b0;
    if (halt_on_all[l] && p_all[val[l]]) halt_on_all[l] <= 1'b0;
    if (afl_on[l] && fill[afl[l]]) begin afl_on[l] <= 1'b0; $display("EV %0d T %0d (arm on lane %0d fill)", tb_cnt, l, afl[l]); end
end
integer jj;
always @(posedge clk) for (jj = 0; jj < NL; jj = jj + 1)
    if (sclr_h[jj]) begin sclr_n[jj] = sclr_n[jj] - 1; if (sclr_n[jj] <= 0) sclr_h[jj] <= 1'b0; end
// J: halt lane w during clock a + d, a = the first clock lane jl[w]'s all_r is high (counted from the J command on)
always @(posedge clk) for (jj = 0; jj < NL; jj = jj + 1) begin
    jhalt[jj] <= 1'b0;
    if (jh_on[jj] && (jc[jj] > 0 || p_all[jl[jj]])) begin
        jc[jj] = jc[jj] + 1;
        if (jc[jj] == jd[jj]) begin jhalt[jj] <= 1'b1; jh_on[jj] = 1'b0; $display("EV %0d J halt %0d", tb_cnt + 1, jj); end
    end
end

endmodule
