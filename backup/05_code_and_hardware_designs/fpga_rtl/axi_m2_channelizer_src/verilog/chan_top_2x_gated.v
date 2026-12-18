// =====================================================================
// chan_top_2x_gated -- 1:16 PFB channelizer + INPUT-SIDE backpressure
//                      conversion, with a BRAM-inferred output FIFO.
//
// WHY (measured, 2026-09-17):
//   The commutator (pfb_2x / circ_buffer) DROPS SAMPLES whenever its output
//   is backpressured with short stalls.  Sweep on the real Phase-0 stimulus:
//       tready always high     -> out/in 1.989  GOLDEN
//       128 high / 64 low      -> out/in 1.962  GOLDEN
//       20  high / 10 low      -> out/in 1.003  WRONG (-62.5 kHz)
//       8   high / 8  low      -> out/in 1.538  WRONG (+40.283 kHz)
//       random ~50%            -> out/in 1.036  WRONG (-62.5 kHz)
//   Raising circ_buffer's FIFO slack 8->48 did NOT help, so the fault is in
//   the elastic state machines, not in capacity.  The 2048-pt FFT only masks
//   it (it fails at 8/8 too).
//
// STRATEGY:
//   Hold the core's m_axis_tready HIGH permanently -- the one condition
//   proven correct -- absorb its output here, and convert the backpressure
//   to the INPUT by withholding s_axis_tvalid.  Input-side stalls are safe:
//   s_axis_tready is exercised in every passing run.
//
//   Consequence to accept deliberately: upstream is a radio, which cannot be
//   stalled, so a sustained shortfall becomes an explicit UHD overflow ('O')
//   instead of silent corruption.  That is the better failure mode -- visible
//   and loggable rather than plausible-but-wrong spectra.
// =====================================================================

`timescale 1ns/1ps

module chan_top_2x_gated #(
    parameter ADDR_WIDTH  = 9,      // depth 512 -> one RAMB36 (512x72 mode)
    parameter HIGH_THRESH = 256,    // assert input hold
    parameter LOW_THRESH  = 64,     // release input hold
    parameter GATING      = 1,      // v4.4: 1 = activity-gated packets, 0 = v3 count_cycle
    parameter INST_ID     = 0,
    parameter TICK_LOG2   = 18,
    parameter HANG_TICKS  = 286,
    parameter WARM_FRAMES = 256)
(
    input clk,
    input sync_reset,               // ce_rst: resets core AND this output FIFO
    input soft_reset,               // v4.4 SR 139 pulse: resets the CORE only (not this FIFO)
    input  [15:0] thr_t,
    input   [4:0] fcap,
    input  [11:0] win_half,
    input   [7:0] epoch,
    output [15:0] det_mask,
    output  [4:0] det_occupancy,
    output [15:0] gate_mask_open,
    output  [7:0] gate_seq,
    output  [7:0] gate_flags,
    output [31:0] frame_count,
    input s_axis_tvalid,
    input [31:0] s_axis_tdata,
    output s_axis_tready,
    input s_axis_reload_tvalid,
    input [31:0] s_axis_reload_tdata,
    input s_axis_reload_tlast,
    output s_axis_reload_tready,
    input s_axis_select_tvalid,
    input [31:0] s_axis_select_tdata,
    input s_axis_select_tlast,
    output s_axis_select_tready,
    input [11:0] fft_size,
    input [8:0] avg_len,
    input [15:0] payload_length,
    output eob_tag,
    output [31:0] FFT_MAX,
    output [31:0] NUM_TAPS,
    output [31:0] PFB_MSB,
    output [31:0] FIL_K,
    output [31:0] FIL_OFFSET,
    output overflow_sticky,          // NEW: latched, host-readable
    output m_axis_tvalid,
    output [31:0] m_axis_tdata,
    output [23:0] m_axis_tuser,
    output m_axis_tlast,
    input m_axis_tready
);

localparam DEPTH = (1 << ADDR_WIDTH);
localparam W     = 32 + 24 + 1;

// ---------------- core reset ----------------
// v4.4: the soft reset reaches the core only. This FIFO (and the framer beyond it) only
// ever hold complete packets, so they are never reset by it and always drain whole.
// Registered so the core's async-reset input sees a clean, glitch-free level.
reg core_rst = 1'b1;
always @(posedge clk) core_rst <= sync_reset | soft_reset;

// Input is blocked (valid AND ready, so the two sides always agree on a transfer) for the
// core reset plus 40 cycles: the core's internal reset_int lasts ~32 cycles after core_rst,
// and samples it accepts during that time are discarded, not processed.
reg [5:0] rst_str = 6'd40;
always @(posedge clk)
    if (core_rst)             rst_str <= 6'd40;
    else if (rst_str != 6'd0) rst_str <= rst_str - 6'd1;
wire in_block = core_rst | sync_reset | (rst_str != 6'd0);

// ---------------- input gating ----------------
reg  hold;
wire gate_hold;          // v4.5: the gate's own backlog is high (always 0 when GATING=0)
wire core_s_tready;
wire core_s_tvalid = s_axis_tvalid & ~hold & ~in_block;
assign s_axis_tready = core_s_tready & ~hold & ~in_block;

// ---------------- core: downselect / circ_buffer output NEVER backpressured ----------------
wire core_tvalid, core_tlast;
// registered 'room': count lags by one cycle, so at most one word beyond DEPTH-4 is written
reg  room;
wire core_tready = (GATING != 0) ? room : 1'b1;
wire [31:0] core_tdata;
wire [23:0] core_tuser;

chan_top_2x_2048M_16iw_16ow_32tps #(
    .GATING(GATING), .INST_ID(INST_ID), .TICK_LOG2(TICK_LOG2),
    .HANG_TICKS(HANG_TICKS), .WARM_FRAMES(WARM_FRAMES))
u_core (
    .clk(clk), .sync_reset(core_rst), .hard_reset(sync_reset),
    .s_axis_tvalid(core_s_tvalid), .s_axis_tdata(s_axis_tdata),
    .s_axis_tready(core_s_tready),
    .s_axis_reload_tvalid(s_axis_reload_tvalid),
    .s_axis_reload_tdata(s_axis_reload_tdata),
    .s_axis_reload_tlast(s_axis_reload_tlast),
    .s_axis_reload_tready(s_axis_reload_tready),
    .s_axis_select_tvalid(s_axis_select_tvalid),
    .s_axis_select_tdata(s_axis_select_tdata),
    .s_axis_select_tlast(s_axis_select_tlast),
    .s_axis_select_tready(s_axis_select_tready),
    .fft_size(fft_size), .avg_len(avg_len),
    .payload_length(payload_length), .eob_tag(eob_tag),
    .FFT_MAX(FFT_MAX), .NUM_TAPS(NUM_TAPS), .PFB_MSB(PFB_MSB),
    .FIL_K(FIL_K), .FIL_OFFSET(FIL_OFFSET),
    .thr_t(thr_t), .fcap(fcap), .win_half(win_half), .epoch(epoch),
    .det_mask(det_mask), .det_occupancy(det_occupancy),
    .gate_mask_open(gate_mask_open), .gate_seq(gate_seq), .gate_flags(gate_flags),
    .frame_count(frame_count),
    .gate_hold(gate_hold),
    .m_axis_tvalid(core_tvalid), .m_axis_tdata(core_tdata),
    .m_axis_tuser(core_tuser), .m_axis_tlast(core_tlast),
    // GATING=0: tied high, the whole point (count_cycle is wired straight to downselect).
    // GATING=1: this ready reaches ONLY chan_pkt_gate's reader, never downselect/circ_buffer.
    // It must follow FIFO space: the gate releases whole committed packets (up to 339
    // words) back to back, so a tied-high ready would overflow this FIFO on a downstream
    // stall (256 + 339 > 512). The gate's own 1024-word buffer absorbs the backlog.
    .m_axis_tready(core_tready)
);

// ---------------- output FIFO: SYNCHRONOUS read => BRAM ----------------
// A combinational read (mem[rd_ptr] in an assign) cannot map to block RAM;
// Vivado would build ~3000 LUTRAMs plus a deep async mux per instance, which
// is unaffordable at 4 instances and hostile to a +0.099 ns bus_clk margin.
(* ram_style = "block" *) reg [W-1:0] mem [0:DEPTH-1];

reg  [ADDR_WIDTH:0] wr_ptr, rd_ptr;
reg  [W-1:0] dout_r;
reg          dout_v;
reg          ovf;

wire [ADDR_WIDTH:0] count   = wr_ptr - rd_ptr;   // words resident in the RAM
wire ram_ne = (wr_ptr != rd_ptr);
wire full   = (count == DEPTH);

wire pop    = dout_v & m_axis_tready;
wire wr_en  = core_tvalid & core_tready & ~full;
// load the output register when the RAM has data and the reg is free/draining
wire rd_en  = ram_ne & (~dout_v | pop);

assign m_axis_tvalid = dout_v;
assign {m_axis_tlast, m_axis_tuser, m_axis_tdata} = dout_r;
assign overflow_sticky = ovf;

always @(posedge clk) begin
    if (sync_reset) begin
        wr_ptr <= 0;
        rd_ptr <= 0;
        dout_v <= 1'b0;
        hold   <= 1'b0;
        ovf    <= 1'b0;
        room   <= 1'b0;
    end else begin
        room <= (count <= DEPTH - 4);
        // write, with an explicit guard so wr_ptr can never lap rd_ptr.
        // Without this the pointer wraps and silently corrupts the FIFO --
        // the exact failure mode this module exists to remove.
        if (wr_en) begin
            mem[wr_ptr[ADDR_WIDTH-1:0]] <= {core_tlast, core_tuser, core_tdata};
            wr_ptr <= wr_ptr + 1'b1;
        end else if (core_tvalid && core_tready && full) begin
            ovf <= 1'b1;                       // sticky until reset
            // synthesis translate_off
            $display("[%0t] chan_top_2x_gated ERROR: output FIFO OVERFLOW", $time);
            // synthesis translate_on
        end

        // synchronous RAM read into the output register
        if (rd_en) begin
            dout_r <= mem[rd_ptr[ADDR_WIDTH-1:0]];
            rd_ptr <= rd_ptr + 1'b1;
            dout_v <= 1'b1;
        end else if (pop) begin
            dout_v <= 1'b0;
        end

        // hysteretic input hold: this FIFO filling, or (v4.5) the gate's own packet
        // buffer / header queue filling. Both become safe INPUT-side back-pressure.
        if (count >= HIGH_THRESH || gate_hold)       hold <= 1'b1;
        else if (count <= LOW_THRESH && !gate_hold)  hold <= 1'b0;
    end
end

// ---------------- sim-only occupancy instrumentation ----------------
// Sizing HIGH_THRESH by guesswork is how the last four "fixes" failed.
// This reports the true peak so the threshold is set from data.
// synthesis translate_off
integer peak_occ = 0;
always @(posedge clk) if (!sync_reset && count > peak_occ) peak_occ = count;
// The testbench prints this at $finish via a hierarchical reference, e.g.
//   $display("peak FIFO occupancy = %0d", u_dut.peak_occ);
// so HIGH_THRESH is set from the measured residue, not from a guess.
// synthesis translate_on

endmodule
