`timescale 1ns / 1ps
// v7_sync_group.v -- v7: v6.1 v6_sync_group with v7_lane (mask 16 bit, occupancy 5 bit per lane). Benches + OOC only.
// v6.1 (2026-12-12): + per-lane mode_raw in / switch status out (v6.1 v6_lane). Otherwise the v6 block 6 wiring.
// v6 block 6 -- v6_sync_group: NL lanes (v6_lane) + the group controller (v6_sync_ctrl), wired once: the REFERENCE
// wiring. The block 6 bench verifies it and the OOC run times it (the release loop lane state -> armed -> trig /
// release_out -> the lane's rel_a -> state is register to register only inside it). In the image each lane sits in
// its own noc_block (block 7, one crossbar port per lane) and the controller at the top level (block 8): block 8
// must connect the same nets (cnt, arm_ok, st_armed / st_ready / st_fill, release, gmask) the same way.
// Per-lane buses are flat: lane l owns bits [W*l +: W]. tw_addr / tw_data are shared (broadcast write with several
// tw_we bits, block 5 obligation O3). cnt is the controller's 64-bit counter, given to every lane.

module v7_sync_group #(
    parameter NL          = 4,
    parameter GATING      = 1,
    parameter TICK_LOG2   = 18,
    parameter HANG_TICKS  = 286,
    parameter WARM_FRAMES = 256,
    parameter SETTLE_LOG2 = 10
)(
    input                 clk,
    input                 ce_rst,
    // controller
    input          [3:0]  k_in,
    input         [19:0]  tmo_in,
    input   [NL*4-1:0]    gmask,
    output        [63:0]  cnt,
    output    [NL-1:0]    mask_err, member_missing,
    // sync lane controls
    input     [NL-1:0]    wr_soft, arm, halt, taps_done, load,
    input   [NL*64-1:0]   t_start,
    input   [NL*16-1:0]   n_tick,
    input   [NL*32-1:0]   lo_half,
    input    [NL*8-1:0]   ant,
    // resampler
    input   [NL*32-1:0]   step,
    input     [NL-1:0]    tw_we,
    input         [13:0]  tw_addr,
    input         [24:0]  tw_data,
    // core controls
    input   [NL*16-1:0]   thr_t,
    input    [NL*9-1:0]   fcap,
    input   [NL*12-1:0]   win_half,
    // input streams
    input     [NL-1:0]    in_valid, in_last, in_has_time, in_eob, in_sof_clr,
    input   [NL*32-1:0]   in_data,
    input   [NL*64-1:0]   in_time,
    output    [NL-1:0]    in_ready,
    // output streams
    output    [NL-1:0]    m_axis_tvalid, m_axis_tlast,
    output  [NL*32-1:0]   m_axis_tdata,
    output  [NL*24-1:0]   m_axis_tuser,
    input     [NL-1:0]    m_axis_tready,
    // readback: sync lane
    output   [NL*2-1:0]   state,
    output    [NL-1:0]    gate_open, vita_ok,
    output  [NL*64-1:0]   t_first, t_rel, t_go, vita_first,
    output  [NL*12-1:0]   lvl_max,
    output  [NL*16-1:0]   stale_pkts, notime_pkts,
    output    [NL-1:0]    late, early_data, rst_seen, arm_refused, eob_seen, time_err, fifo_full_seen,
    // readback: resampler
    output    [NL-1:0]    rs_sat, rs_tw_err,
    output  [NL*16-1:0]   rs_sat_cnt,
    output  [NL*14-1:0]   rs_tw_cnt,
    output  [NL*32-1:0]   rs_tw_sum,
    // readback: core
    output    [NL-1:0]    up_stall, frame_err,
    output  [NL*16-1:0]   det_mask, gate_mask_open,
    output   [NL*5-1:0]   det_occupancy,
    output   [NL*8-1:0]   gate_seq, gate_flags,
    output  [NL*32-1:0]   frame_count,
    // v6.1 switch
    input     [NL-1:0]    mode_raw,
    output    [NL-1:0]    mode_act, raw_discard_seen,
    output  [NL*16-1:0]   sw_cnt, g_drained, raw_discards
);

// controller <-> lane wiring stays inside (arm -> arm_ok and the status terms are combinational; the release loop
// lane state -> st_armed -> trig -> release_out -> rel_a -> state is register to register only here)
wire [NL-1:0] arm_ok, st_armed, st_ready, st_fill, release_out;
genvar g;
generate for (g = 0; g < NL; g = g + 1) begin : L
    v7_lane #(.GATING(GATING), .TICK_LOG2(TICK_LOG2), .HANG_TICKS(HANG_TICKS), .WARM_FRAMES(WARM_FRAMES),
              .SETTLE_LOG2(SETTLE_LOG2)) lane (
        .clk(clk), .ce_rst(ce_rst), .wr_soft(wr_soft[g]), .cnt(cnt),
        .arm(arm[g]), .halt(halt[g]), .taps_done(taps_done[g]), .release_in(release_out[g]), .load(load[g]),
        .t_start(t_start[64*g +: 64]), .n_tick(n_tick[16*g +: 16]), .lo_half(lo_half[32*g +: 32]),
        .ant(ant[8*g +: 8]),
        .arm_ok(arm_ok[g]), .st_armed(st_armed[g]), .st_ready(st_ready[g]), .st_fill(st_fill[g]),
        .step(step[32*g +: 32]), .tw_we(tw_we[g]), .tw_addr(tw_addr), .tw_data(tw_data),
        .thr_t(thr_t[16*g +: 16]), .fcap(fcap[9*g +: 9]), .win_half(win_half[12*g +: 12]),
        .in_valid(in_valid[g]), .in_data(in_data[32*g +: 32]), .in_last(in_last[g]), .in_has_time(in_has_time[g]),
        .in_eob(in_eob[g]), .in_time(in_time[64*g +: 64]), .in_sof_clr(in_sof_clr[g]), .in_ready(in_ready[g]),
        .m_axis_tvalid(m_axis_tvalid[g]), .m_axis_tdata(m_axis_tdata[32*g +: 32]),
        .m_axis_tuser(m_axis_tuser[24*g +: 24]), .m_axis_tlast(m_axis_tlast[g]), .m_axis_tready(m_axis_tready[g]),
        .state(state[2*g +: 2]), .gate_open(gate_open[g]), .t_first(t_first[64*g +: 64]), .t_rel(t_rel[64*g +: 64]),
        .t_go(t_go[64*g +: 64]), .vita_first(vita_first[64*g +: 64]), .vita_ok(vita_ok[g]),
        .lvl_max(lvl_max[12*g +: 12]), .stale_pkts(stale_pkts[16*g +: 16]), .notime_pkts(notime_pkts[16*g +: 16]),
        .late(late[g]), .early_data(early_data[g]), .rst_seen(rst_seen[g]), .arm_refused(arm_refused[g]),
        .eob_seen(eob_seen[g]), .time_err(time_err[g]), .fifo_full_seen(fifo_full_seen[g]),
        .rs_sat(rs_sat[g]), .rs_sat_cnt(rs_sat_cnt[16*g +: 16]), .rs_tw_err(rs_tw_err[g]),
        .rs_tw_cnt(rs_tw_cnt[14*g +: 14]), .rs_tw_sum(rs_tw_sum[32*g +: 32]),
        .up_stall(up_stall[g]), .frame_err(frame_err[g]), .det_mask(det_mask[16*g +: 16]),
        .gate_mask_open(gate_mask_open[16*g +: 16]), .det_occupancy(det_occupancy[5*g +: 5]),
        .gate_seq(gate_seq[8*g +: 8]), .gate_flags(gate_flags[8*g +: 8]), .frame_count(frame_count[32*g +: 32]),
        .mode_raw(mode_raw[g]), .mode_act(mode_act[g]), .sw_cnt(sw_cnt[16*g +: 16]), .g_drained(g_drained[16*g +: 16]),
        .raw_discards(raw_discards[16*g +: 16]), .raw_discard_seen(raw_discard_seen[g]));
end endgenerate

v6_sync_ctrl #(.NL(NL)) ctrl (
    .clk(clk), .ce_rst(ce_rst), .k_in(k_in), .tmo_in(tmo_in), .gmask(gmask), .arm_ok(arm_ok), .armed(st_armed),
    .ready(st_ready), .fill(st_fill), .release_out(release_out), .mask_err(mask_err),
    .member_missing(member_missing), .cnt(cnt));

endmodule
