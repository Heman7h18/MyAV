`timescale 1ns/1ps
// v6 block 6 testbench: 4 x v6_lane (sync lane + real resampler + real v6_chan_top) + v6_sync_ctrl, driven by a
// command script (model/gen_sync.py writes it; DESIGN.md rev 3 section 5).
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
// Plusargs: SCRIPT STIM TAPS STEP OUT (prefix for log files), RSEED.
// Logs per lane l: <OUT>_c<l>.txt core input beats "r data" (r = run number = sync_release count of the lane),
// <OUT>_o<l>.txt core output beats "r data last user", events in sim.log.
// Checks on every clock (counted, printed in the summary): core input offered while the core is in reset or within
// 1024 clocks after it (v_rst / v_settle), resampler input offered on an arm clock + 2 (v_hold), a sample offered with
// in_valid that the source changed before acceptance (unstable), release pulses per lane (rel_cnt).

module tb_sync;
parameter GATING = 1;
parameter TICK_LOG2 = 10;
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
wire [NL-1:0] arm_ok, armed, ready, fill, rel, mask_err, member_missing;

// ---------------------------------------------------------------- per-lane sources
reg  [NL-1:0] in_valid = 0, in_last = 0, in_ht = 0, in_eob = 0;
reg  [31:0]   in_data [0:NL-1];
reg  [63:0]   in_time [0:NL-1];
wire [NL-1:0] in_ready;
integer       cad [0:NL-1], bp [0:NL-1];
// packet queues
reg  [63:0]   q_time [0:NL-1][0:255];
integer       q_n [0:NL-1][0:255], q_s [0:NL-1][0:255];
reg           q_ht [0:NL-1][0:255], q_eob [0:NL-1][0:255];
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
wire [3:0]  dmask [0:NL-1], gopen [0:NL-1];
wire [2:0]  docc [0:NL-1];
wire [NL-1:0] gate_open, vita_ok, late, early, rst_seen, arm_ref, eob_seen, time_err, ffull, sat, tw_err, up_stall, frame_err;

wire [NL-1:0] p_cv, p_cr, p_rel, p_srst, p_rsv, p_gh, p_set, p_crst, p_cfg;
wire [11:0]   p_lvl [0:NL-1];
wire [NL-1:0] p_all = ctrl.all_r;
reg  [NL-1:0] halt_on_all = 0;  // Y command: lane w halts on the clock lane l's all_r first rises
integer       val [0:NL-1];
wire [31:0]   p_cd [0:NL-1];
genvar g;
generate for (g = 0; g < NL; g = g + 1) begin : L
    v6_lane #(.GATING(GATING), .TICK_LOG2(TICK_LOG2)) lane (
        .clk(clk), .ce_rst(ce_rst), .wr_soft(wsoft[g]), .cnt(cnt),
        .arm(arm[g]), .halt(halt[g] | (halt_on_rel[g] & rel[vrl[g]]) | (halt_on_all[g] & p_all[val[g]])), .taps_done(tdone[g]), .release_in(rel[g]),
        .load(load[g]), .t_start(t_start[g]), .n_tick(n_tick[g]), .lo_half(lo_half[g]), .ant(antr[g]),
        .arm_ok(arm_ok[g]), .st_armed(armed[g]), .st_ready(ready[g]), .st_fill(fill[g]),
        .step(step_r), .tw_we(tw_we[g]), .tw_addr(tw_addr), .tw_data(tw_data),
        .thr_t(16'd2033), .fcap(9'd349), .win_half(12'd818),
        .in_valid(in_valid[g]), .in_data(in_data[g]), .in_last(in_last[g]), .in_has_time(in_ht[g]),
        .in_eob(in_eob[g]), .in_time(in_time[g]), .in_sof_clr(sclr[g]), .in_ready(in_ready[g]),
        .m_axis_tvalid(m_valid[g]), .m_axis_tdata(m_data[g]), .m_axis_tuser(m_user[g]), .m_axis_tlast(m_last[g]),
        .m_axis_tready(m_ready[g]),
        .state(st[g]), .gate_open(gate_open[g]), .t_first(t_first[g]), .t_rel(t_rel[g]), .t_go(t_go[g]),
        .vita_first(vita_first[g]), .vita_ok(vita_ok[g]), .lvl_max(lvl_max[g]), .stale_pkts(stale[g]),
        .notime_pkts(notime[g]), .late(late[g]), .early_data(early[g]), .rst_seen(rst_seen[g]),
        .arm_refused(arm_ref[g]), .eob_seen(eob_seen[g]), .time_err(time_err[g]), .fifo_full_seen(ffull[g]),
        .rs_sat(sat[g]), .rs_sat_cnt(sat_cnt[g]), .rs_tw_err(tw_err[g]), .rs_tw_cnt(tw_cnt[g]), .rs_tw_sum(tw_sum[g]),
        .up_stall(up_stall[g]), .frame_err(frame_err[g]), .det_mask(dmask[g]), .gate_mask_open(gopen[g]),
        .det_occupancy(docc[g]), .gate_seq(gseq[g]), .gate_flags(gflags[g]), .frame_count(fcount[g]));
    assign m_ready[g] = ord[g];
    assign p_cv[g] = lane.core_valid;  assign p_cr[g] = lane.core_ready; assign p_cd[g] = lane.core_data;
    assign p_rel[g] = lane.core_release; assign p_srst[g] = lane.u_core.sync_reset | lane.u_core.hard_reset;
    assign p_rsv[g] = lane.u_sync.rs_valid; assign p_gh[g] = lane.gate_hold;
    assign p_set[g] = lane.u_sync.settled; assign p_crst[g] = lane.u_sync.core_rst;
    assign p_cfg[g] = (lane.u_core.u_pfb.tap_ctrl.state == 0);    // PFB tap controller in S_CONFIG
    assign p_lvl[g] = lane.u_sync.lvl;
end endgenerate

v6_sync_ctrl #(.NL(NL)) ctrl (
    .clk(clk), .ce_rst(ce_rst), .k_in(k_r), .tmo_in(tmo_r), .gmask(gmask), .arm_ok(arm_ok), .armed(armed),
    .ready(ready), .fill(fill), .release_out(rel), .mask_err(mask_err), .member_missing(member_missing), .cnt(cnt));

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
                    in_last[l]  <= (cur_k[l] + 1 == q_n[l][cur_q[l]]);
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
        crst_d[l] = p_crst[l];
        if (prv_v[l] && !(in_valid[l] && in_data[l] == prv_d[l])) unstable[l] = unstable[l] + 1;   // withdrawn / changed
        prv_v[l] = in_valid[l] & ~in_ready[l]; prv_d[l] = in_data[l];
    end
end

// ---------------------------------------------------------------- command script
integer fs, op, a1, a2, a3, a7, a8, rc, i;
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
        unstable[l] = 0; ghold[l] = 0; t_all[l] = 0; t_rdy[l] = 0; t_set[l] = 0; crst[l] = 0; v_cfg[l] = 0; lvl_rel[l] = 0; val[l] = 0; since_rst[l] = 0; since_arm[l] = 99; tb_rel[l] = 0; prv_d[l] = 0;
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
          1: begin rc = $fscanf(fs, "%d %d %d %d %d %d\n", a1, a2, a3, a4, a7, a8);           // Q
               q_ht[a1][qt[a1] % 256] = a2; q_eob[a1][qt[a1] % 256] = a3; q_time[a1][qt[a1] % 256] = a4;
               q_n[a1][qt[a1] % 256] = a7; q_s[a1][qt[a1] % 256] = a8; qt[a1] = qt[a1] + 1; end
          2: begin rc = $fscanf(fs, "%d %d %d %d %d %d %d\n", a1, a2, a3, a4, a5, a6, a7);       // A
               gmask[4*a1 +: 4] = a2; load[a1] = a3; t_start[a1] = a4; n_tick[a1] = a5; lo_half[a1] = a6; antr[a1] = a7;
               arm[a1] = 1'b1;
               $display("EV %0d A %0d gmask %0d load %0d tstart %0d", tb_cnt, a1, a2, a3, a4); end
          3: begin rc = $fscanf(fs, "%d\n", a1); halt[a1] = 1'b1; $display("EV %0d H %0d", tb_cnt, a1); end
          4: begin rc = $fscanf(fs, "%d\n", a1); tdone[a1] = 1'b1; end
          5: begin rc = $fscanf(fs, "%d\n", a1); wsoft[a1] = 1'b1; $display("EV %0d S %0d", tb_cnt, a1); end
          6: begin rc = $fscanf(fs, "%d\n", a1); sclr[a1] = 1'b1; end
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
         18: begin rc = $fscanf(fs, "%d\n", a1); ce_rst = 1'b1; advance(a1); ce_rst = 1'b0;       // R: hard reset
               $display("EV %0d R %0d", tb_cnt, a1); end
         16: begin rc = $fscanf(fs, "\n"); advance(4000);                                       // X
               for (l = 0; l < NL; l = l + 1)
                 $display("SYNC LANE %0d state %0d open %0d t_first %0d t_rel %0d tb_rel %0d t_go %0d vita_first %0d vita_ok %0d lvl_max %0d stale %0d notime %0d late %0d early %0d rst_seen %0d arm_ref %0d eob %0d time_err %0d ffull %0d mask_err %0d member_missing %0d rel_cnt %0d t_all %0d t_rdy %0d t_set %0d crst %0d v_cfg %0d lvl_rel %0d ghold %0d fed %0d runs %0d v_rst %0d v_settle %0d v_hold %0d unstable %0d sat %0d sat_cnt %0d tw_err %0d tw_cnt %0d tw_sum %0d up_stall %0d frame_err %0d gflags %0d",
                   l, st[l], gate_open[l], t_first[l], t_rel[l], tb_rel[l], t_go[l], vita_first[l], vita_ok[l], lvl_max[l],
                   stale[l], notime[l], late[l], early[l], rst_seen[l], arm_ref[l], eob_seen[l], time_err[l], ffull[l],
                   mask_err[l], member_missing[l], rel_cnt[l], t_all[l], t_rdy[l], t_set[l], crst[l], v_cfg[l], lvl_rel[l], ghold[l], fed[l], run[l], v_rst[l], v_settle[l], v_hold[l],
                   unstable[l], sat[l], sat_cnt[l], tw_err[l], tw_cnt[l], tw_sum[l], up_stall[l], frame_err[l], gflags[l]);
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
end

endmodule
