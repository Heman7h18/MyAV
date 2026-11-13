`timescale 1ns / 1ps
// v6 block 6 -- v6_lane: one lane's data path below the wrapper: v6_sync_lane (time gate, hold FIFO, flush, reset
// guard) + v6_resampler + v6_chan_top. The wrapper (block 7) feeds in_* from axi_wrapper's m_axis_data_* (tuser =
// {CHDR header, vita_time}), drives the host registers, and takes the core's m_axis_* to its output framer.
// The resampler's rst is ce_rst only (a soft reset would set its step to 0); the core's sync_reset comes from the
// sync lane (arm pulse OR the wrapper soft reset, registered); hard_reset = ce_rst.

module v6_lane #(
    parameter GATING      = 1,
    parameter TICK_LOG2   = 18,
    parameter HANG_TICKS  = 286,
    parameter WARM_FRAMES = 256,
    parameter SETTLE_LOG2 = 10
)(
    input             clk,
    input             ce_rst,
    input             wr_soft,
    input      [63:0] cnt,
    // sync lane controls
    input             arm, halt, taps_done, release_in, load,
    input      [63:0] t_start,
    input      [15:0] n_tick,
    input      [31:0] lo_half,
    input       [7:0] ant,
    output            arm_ok, st_armed, st_ready, st_fill,
    // resampler
    input      [31:0] step,
    input             tw_we,
    input      [13:0] tw_addr,
    input      [24:0] tw_data,
    // core controls
    input      [15:0] thr_t,
    input       [8:0] fcap,
    input      [11:0] win_half,
    // input stream
    input             in_valid,
    input      [31:0] in_data,
    input             in_last, in_has_time, in_eob,
    input      [63:0] in_time,
    input             in_sof_clr,
    output            in_ready,
    // output stream
    output            m_axis_tvalid,
    output     [31:0] m_axis_tdata,
    output     [23:0] m_axis_tuser,
    output            m_axis_tlast,
    input             m_axis_tready,
    // readback: sync lane
    output      [1:0] state,
    output            gate_open,
    output     [63:0] t_first, t_rel, t_go, vita_first,
    output            vita_ok,
    output     [11:0] lvl_max,
    output     [15:0] stale_pkts, notime_pkts,
    output            late, early_data, rst_seen, arm_refused, eob_seen, time_err, fifo_full_seen,
    // readback: resampler
    output            rs_sat,
    output     [15:0] rs_sat_cnt,
    output            rs_tw_err,
    output     [13:0] rs_tw_cnt,
    output     [31:0] rs_tw_sum,
    // readback: core
    output            up_stall, frame_err,
    output      [3:0] det_mask, gate_mask_open,
    output      [2:0] det_occupancy,
    output      [7:0] gate_seq, gate_flags,
    output     [31:0] frame_count,
    // for the wrapper (block 7): live lane status, core constants
    output            ld_pending, arm_quiet,
    output     [31:0] core_fft_max, core_num_taps, core_pfb_msb
);

wire        rs_clear, rs_valid, rs_ready, ro_valid, ro_ready;
wire [31:0] rs_data, ro_data;
wire        core_rst, core_valid, core_ready, gate_hold, core_release;
wire [31:0] core_data, core_lo;
wire  [7:0] core_ant;

v6_sync_lane #(.SETTLE_LOG2(SETTLE_LOG2)) u_sync (
    .clk(clk), .ce_rst(ce_rst), .wr_soft(wr_soft), .cnt(cnt),
    .arm(arm), .halt(halt), .taps_done(taps_done), .release_in(release_in), .t_start(t_start), .load(load),
    .n_tick(n_tick), .lo_half_in(lo_half), .ant_in(ant),
    .in_valid(in_valid), .in_data(in_data), .in_last(in_last), .in_has_time(in_has_time), .in_eob(in_eob),
    .in_time(in_time), .in_sof_clr(in_sof_clr), .in_ready(in_ready),
    .rs_clear(rs_clear), .rs_valid(rs_valid), .rs_data(rs_data), .rs_ready(rs_ready),
    .ro_valid(ro_valid), .ro_data(ro_data), .ro_ready(ro_ready),
    .core_rst(core_rst), .core_valid(core_valid), .core_data(core_data), .core_ready(core_ready),
    .gate_hold(gate_hold), .core_out_valid(m_axis_tvalid), .core_release(core_release), .core_lo(core_lo), .core_ant(core_ant),
    .arm_ok(arm_ok), .st_armed(st_armed), .st_ready(st_ready), .st_fill(st_fill),
    .state(state), .gate_open(gate_open), .t_first(t_first), .t_rel(t_rel), .t_go(t_go), .vita_first(vita_first),
    .vita_ok(vita_ok), .lvl_max(lvl_max), .stale_pkts(stale_pkts), .notime_pkts(notime_pkts), .late(late),
    .early_data(early_data), .rst_seen(rst_seen), .arm_refused(arm_refused), .eob_seen(eob_seen),
    .time_err(time_err), .fifo_full_seen(fifo_full_seen), .ld_pending(ld_pending), .arm_quiet(arm_quiet));

v6_resampler u_rs (
    .clk(clk), .rst(ce_rst), .clear(rs_clear), .step(step),
    .tw_we(tw_we), .tw_addr(tw_addr), .tw_data(tw_data),
    .s_valid(rs_valid), .s_data(rs_data), .s_ready(rs_ready),
    .m_valid(ro_valid), .m_data(ro_data), .m_ready(ro_ready),
    .sat(rs_sat), .sat_cnt(rs_sat_cnt), .tw_err(rs_tw_err), .tw_cnt(rs_tw_cnt), .tw_sum(rs_tw_sum));

// The restart flush (128 zero samples, v6_sync_lane) drains the old PFB content into the core's first 64 frames
// (2 input samples per frame at M = 4). The detector's integrator skips them and its warm-up is counted after them,
// so the detector behaves exactly as the v5 one on a stream that starts at frame 64 (P seeded from the first frame
// with a new sample, WARM_FRAMES frames to the first decision). WARM_FRAMES + FLUSH_FRAMES must stay <= 511.
// The detector (and its tick counter) start on the release, not on the arm: lanes of a DF group are armed at
// different times but released on one edge (block 6 experiment build/dfx: arms 2,000 / 777 clocks apart gave
// different packets with identical input, because channel closes fell on different ticks).
localparam FLUSH_FRAMES = 64;
v6_chan_top #(.GATING(GATING), .TICK_LOG2(TICK_LOG2), .HANG_TICKS(HANG_TICKS),
              .WARM_FRAMES(WARM_FRAMES + FLUSH_FRAMES), .SKIP_FRAMES(FLUSH_FRAMES),
              .DET_START_AT_RELEASE(1)) u_core (
    .clk(clk), .sync_reset(core_rst), .hard_reset(ce_rst),
    .s_axis_tvalid(core_valid), .s_axis_tdata(core_data), .s_axis_tready(core_ready),
    .eob_tag(),
    .FFT_MAX(core_fft_max), .NUM_TAPS(core_num_taps), .PFB_MSB(core_pfb_msb), .FIL_K(), .FIL_OFFSET(),
    .up_stall(up_stall), .frame_err(frame_err),
    .thr_t(thr_t), .fcap(fcap), .win_half(win_half),
    .sync_release(core_release), .lo_half(core_lo), .ant(core_ant),
    .det_mask(det_mask), .det_occupancy(det_occupancy), .gate_mask_open(gate_mask_open), .gate_seq(gate_seq),
    .gate_flags(gate_flags), .frame_count(frame_count), .gate_hold(gate_hold),
    .m_axis_tvalid(m_axis_tvalid), .m_axis_tdata(m_axis_tdata), .m_axis_tuser(m_axis_tuser),
    .m_axis_tlast(m_axis_tlast), .m_axis_tready(m_axis_tready));

endmodule
