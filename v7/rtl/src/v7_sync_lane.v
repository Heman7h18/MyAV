`timescale 1ns / 1ps
// v7_sync_lane.v -- v7 (2026-12-23): v6.1 v6_sync_lane with FLUSH = 512 zeros instead of 128 after the release: the PFB holds
// 32 taps x 16 phases = 512 input samples (128 at M = 4), so 512 zeros (64 frames of 8 samples) push all old content out.
// They take 1024 clocks into the core (1 sample / 2 clocks); the hold FIFO (2048) fills by at most 478 samples meanwhile
// at 100 MS/s. Nothing else changed.
// v6.1 (2026-12-12): + output core_flush (the core feed is sending the 128 flush zeros) for the raw packer tap.
// Nothing else changed.
// v6 block 6 -- v6_sync_lane: one lane's sync gate (time gate, resampler input hold, hold FIFO, 128-zero flush,
// core reset / settle guard). Design: v6/rtl/sync/DESIGN.md revision 4 (section numbers below refer to it).
//
//   wrapper beats (data + CHDR has_time / eob / vita_time)
//     -> 4-deep input FIFO (registered in_ready)
//     -> time gate: decided at start of packet only (2): closed after arm / halt / EOB; opens on the first packet with
//        has_time and time >= t_start (x[0]); while open every beat passes, EOB closes it for the rest of the run,
//        time continuity checked per packet (time_err)
//     -> resampler input (rs_*): held on the arm clock + 2 (its registered clear), and with load = 1 until taps_done
//     <- resampler output (ro_*): discarded in IDLE and during the clear window; else -> hold FIFO (2048 x 32, BRAM)
//     -> core input (core_*): only in RUN, after the release AND settled: sync_release pulse, 128 zeros, the FIFO
//
// States: IDLE 0, ARMED 1, RUN 2. Same-clock priority: wrapper reset (wr_soft / ce_rst) > halt > arm > release.
// arm is accepted only in IDLE after QUIET clocks with the core output idle (the gate's committed packets survive the
// core soft reset, v6_chan_pkt_gate.v:188, so an undrained lane would let old-run packets out after the new start);
// any other arm sets arm_refused. After an EOB the gate never reopens until the next arm (`ended`). The arm pulses the core's soft reset (registered once: the
// core's sync_reset pin is asynchronous, v6_chan_top.v:215) and the resampler's clear.
// The core never sees a sample while in_reset (registered pin net, raw wrapper soft reset, raw ce_rst, and a
// 1-clock-delayed copy of each) or before SETTLE clocks have passed without it (blocks 2 / 3 obligations).
//
// cnt is the controller's 64-bit counter (one register for every lane); every latch takes it as it is on the latching
// edge.

module v7_sync_lane #(
    parameter FLUSH       = 512,    // v7: zeros fed to the core after a release (= PFB length at M = 16)
    parameter SETTLE_LOG2 = 10,     // settle = 2^10 = 1024 clocks after the last reset clock
    parameter QUIET_LOG2  = 10      // arm only after 2^10 clocks in IDLE with the core output idle (drained)
)(
    input             clk,
    input             ce_rst,         // hard reset (ce_rst): every register, incl. the sticky flags
    input             wr_soft,        // the wrapper's soft reset (host register): resets the core; ARMED / RUN -> IDLE + rst_seen
    input      [63:0] cnt,

    // host / controller
    input             arm,
    input             halt,
    input             taps_done,
    input             release_in,     // from v6_sync_ctrl (ignored unless ARMED)
    input      [63:0] t_start,        // latched at arm
    input             load,           // latched at arm
    input      [15:0] n_tick,         // latched at arm: radio ticks per lane input sample (DDC decimation N)
    input      [31:0] lo_half_in,     // latched at arm, held stable to the core
    input       [7:0] ant_in,

    // wrapper input (tuser fields held for the whole packet)
    input             in_valid,
    input      [31:0] in_data,
    input             in_last,
    input             in_has_time,
    input             in_eob,
    input      [63:0] in_time,
    input             in_sof_clr,     // wrapper clear_tx_seqnum: the next beat starts a packet; input FIFO flushed
    output            in_ready,

    // resampler
    output            rs_clear,
    output            rs_valid,
    output     [31:0] rs_data,
    input             rs_ready,
    input             ro_valid,
    input      [31:0] ro_data,
    output            ro_ready,

    // core
    output reg        core_rst = 1'b0, // -> v6_chan_top.sync_reset (registered)
    output            core_valid,
    output     [31:0] core_data,
    input             core_ready,
    input             gate_hold,
    input             core_out_valid, // v6_chan_top m_axis_tvalid: an arm is accepted only after QUIET clocks without it
    output reg        core_release = 1'b0,
    output reg [31:0] core_lo = 32'd0,
    output reg  [7:0] core_ant = 8'd0,
    output            core_flush,     // v6.1: the current core_data is a flush zero (raw packer skips it)

    // to the controller
    output            arm_ok,         // this clock's arm was accepted (the controller latches the lane's mask)
    output            st_armed,
    output            st_ready,
    output            st_fill,

    // proof readback (cleared at an accepted arm unless noted)
    output reg  [1:0] state = 2'd0,
    output reg        gate_open = 1'b0,
    output reg [63:0] t_first = 64'd0,
    output reg [63:0] t_rel = 64'd0,
    output reg [63:0] t_go = 64'd0,
    output reg [63:0] vita_first = 64'd0,
    output reg        vita_ok = 1'b0,
    output reg [11:0] lvl_max = 12'd0,
    output reg [15:0] stale_pkts = 16'd0,
    output reg [15:0] notime_pkts = 16'd0,
    output reg        late = 1'b0,
    output reg        early_data = 1'b0,
    output reg        rst_seen = 1'b0,
    output reg        arm_refused = 1'b0,
    output reg        eob_seen = 1'b0,
    output reg        time_err = 1'b0,
    output reg        fifo_full_seen = 1'b0,
    // live status for the wrapper (block 7)
    output            ld_pending,     // an accepted arm with load = 1 is waiting for taps_done
    output            arm_quiet       // an arm would be accepted now if the lane is IDLE (1024 quiet clocks)
);

localparam IDLE = 2'd0, ARMED = 2'd1, RUN = 2'd2;

// ---------------------------------------------------------------- control decode (priorities)
// in_sof_clr outside IDLE breaks the run like a wrapper reset (the deframer's two sides reset at different times,
// axi_wrapper.v:66,81: leftover beats of the old packet can follow it; host obligation H4: clear only while IDLE)
wire sclr_brk = in_sof_clr & (state != IDLE);
wire wr_any  = ce_rst | wr_soft | sclr_brk;
wire halt_a  = halt & ~wr_any;
reg  [QUIET_LOG2:0] qcnt = 0;
wire quiet   = qcnt[QUIET_LOG2];
wire arm_a   = arm & ~wr_any & ~halt & (state == IDLE) & quiet;   // accepted arm
wire rel_a   = release_in & ~wr_any & ~halt & (state == ARMED);

// ---------------------------------------------------------------- core reset / settle
reg        wr_soft_d = 1'b0, ce_rst_d = 1'b0, core_rst_d = 1'b0;
wire       in_reset = core_rst | core_rst_d | wr_soft | wr_soft_d | ce_rst | ce_rst_d;
reg [SETTLE_LOG2:0] scnt = 0;
wire       settled  = scnt[SETTLE_LOG2] & ~in_reset;
always @(posedge clk) begin
    core_rst   <= arm_a | wr_soft | ce_rst;
    if (state != IDLE || core_out_valid || ce_rst) qcnt <= 0;
    else if (!qcnt[QUIET_LOG2])                    qcnt <= qcnt + 1'b1;
    core_rst_d <= core_rst; wr_soft_d <= wr_soft; ce_rst_d <= ce_rst;
    if (in_reset)                scnt <= 0;
    else if (!scnt[SETTLE_LOG2]) scnt <= scnt + 1'b1;
end

// ---------------------------------------------------------------- input FIFO (4 x 99, registered in_ready)
reg  [98:0] imem [0:3];
reg   [2:0] iw = 3'd0, ir = 3'd0;
reg         in_ready_r = 1'b0;
assign      in_ready = in_ready_r;
wire        i_push = in_valid & in_ready_r;
wire        i_ne   = (iw != ir);
wire [98:0] h      = imem[ir[1:0]];
wire [31:0] h_data = h[31:0];
wire [63:0] h_time = h[95:32];
wire        h_eob  = h[96];
wire        h_ht   = h[97];
wire        h_last = h[98];
wire        i_pop;
wire  [2:0] icnt_n = (in_sof_clr | ce_rst) ? 3'd0 : (iw - ir) + {2'd0, i_push} - {2'd0, i_pop};
always @(posedge clk) begin
    in_ready_r <= ~ce_rst & (icnt_n != 3'd4);
    if (in_sof_clr | ce_rst) begin
        iw <= 3'd0; ir <= 3'd0;
    end else begin
        if (i_push) begin imem[iw[1:0]] <= {in_last, in_has_time, in_eob, in_time, in_data}; iw <= iw + 3'd1; end
        if (i_pop) ir <= ir + 3'd1;
    end
end

// ---------------------------------------------------------------- time gate
reg         sof = 1'b1;          // the head beat starts a packet
reg         pkt_pass = 1'b0;     // the current packet (decided at its sof) passes
reg         ended = 1'b0;        // EOB seen: the gate stays closed until the next arm
reg         ldp = 1'b0;          // load pending (arm with load = 1, until taps_done)
reg   [1:0] h3 = 2'd0;           // input hold: the arm clock and the 2 after it
reg  [63:0] t_start_l = 64'd0, t_exp = 64'd0;
reg  [15:0] n_tick_l = 16'd0;
wire        hold3  = arm_a | (h3 != 2'd0);
wire        active = (state != IDLE) & ~arm_a & ~halt_a & ~wr_any;
wire        ge     = h_ht & (h_time >= t_start_l);
wire        dec    = gate_open | (~ended & ge);                 // decision for a packet starting at the head
wire        h_pass = active & (sof ? dec : pkt_pass);
assign rs_valid = i_ne & h_pass & ~hold3 & ~ldp;
assign rs_data  = h_data;
// discard beats freely; a passing beat waits for the resampler and the holds; nothing moves during hold3
assign i_pop    = i_ne & ~hold3 & (h_pass ? (rs_ready & ~ldp) : 1'b1);

always @(posedge clk) begin
    h3 <= arm_a ? 2'd2 : (h3 != 2'd0) ? h3 - 2'd1 : 2'd0;
    if (ce_rst | in_sof_clr) sof <= 1'b1;
    else if (i_pop)          sof <= h_last;
    if (ce_rst) begin
        gate_open <= 1'b0; pkt_pass <= 1'b0; ended <= 1'b0; ldp <= 1'b0;
        vita_first <= 64'd0; vita_ok <= 1'b0; stale_pkts <= 16'd0; notime_pkts <= 16'd0;
        eob_seen <= 1'b0; time_err <= 1'b0; early_data <= 1'b0;
        t_start_l <= {64{1'b1}}; n_tick_l <= 16'd0; t_exp <= 64'd0;   // all ones: nothing passes before an arm
    end else if (arm_a) begin
        gate_open <= 1'b0; pkt_pass <= 1'b0; ended <= 1'b0; ldp <= load;
        vita_first <= 64'd0; vita_ok <= 1'b0; stale_pkts <= 16'd0; notime_pkts <= 16'd0;
        eob_seen <= 1'b0; time_err <= 1'b0; early_data <= 1'b0;
        t_start_l <= t_start; n_tick_l <= n_tick;
    end else if (halt_a | wr_any) begin
        gate_open <= 1'b0; pkt_pass <= 1'b0; ldp <= 1'b0;
    end else begin
        if (taps_done) ldp <= 1'b0;
        if (i_ne & h_pass & ldp & ~hold3) early_data <= 1'b1;
        if (i_pop) begin
            if (sof) begin
                pkt_pass <= h_pass;
                if (active & ~h_pass & ~ended) begin
                    if (!h_ht)                     begin if (notime_pkts != 16'hFFFF) notime_pkts <= notime_pkts + 16'd1; end
                    else                           begin if (stale_pkts  != 16'hFFFF) stale_pkts  <= stale_pkts  + 16'd1; end
                end
                if (h_pass) begin
                    if (!gate_open) begin
                        gate_open <= 1'b1; vita_first <= h_time; vita_ok <= h_ht;
                    end else if (!h_ht || h_time != t_exp) begin
                        time_err <= 1'b1;
                    end
                    t_exp <= h_time + {48'd0, n_tick_l};
                end
            end else if (h_pass) begin
                t_exp <= t_exp + {48'd0, n_tick_l};
            end
            if (h_pass & h_last & h_eob) begin gate_open <= 1'b0; ended <= 1'b1; eob_seen <= 1'b1; end
        end
    end
end

// ---------------------------------------------------------------- resampler output -> hold FIFO
assign rs_clear = arm_a;
reg   [1:0] cw = 2'd0;            // clear window: the arm clock and the 2 after it
wire        cwin = arm_a | (cw != 2'd0);
reg  [31:0] hmem [0:2047];
reg  [11:0] wp = 12'd0, rp = 12'd0, lvl = 12'd0;
reg  [31:0] hd = 32'd0;
reg         hv = 1'b0;
wire        keep   = (state == ARMED || state == RUN) & ~cwin & ~halt_a & ~wr_any;
wire        h_full = (lvl == 12'd2048);
assign ro_ready = keep ? ~h_full : 1'b1;
wire        h_wr   = ro_valid & keep & ~h_full;
wire        h_pop;
wire        h_rd   = (wp != rp) & (~hv | h_pop);
always @(posedge clk) begin
    cw <= arm_a ? 2'd2 : (cw != 2'd0) ? cw - 2'd1 : 2'd0;
    if (h_wr) hmem[wp[10:0]] <= ro_data;
    if (h_rd) hd <= hmem[rp[10:0]];
end
always @(posedge clk) begin
    if (ce_rst | arm_a | halt_a | wr_any) begin
        wp <= 12'd0; rp <= 12'd0; lvl <= 12'd0; hv <= 1'b0;
    end else begin
        if (h_wr) wp <= wp + 12'd1;
        if (h_rd) rp <= rp + 12'd1;
        hv  <= h_rd | (hv & ~h_pop);
        lvl <= lvl + {11'd0, h_wr} - {11'd0, h_pop};
    end
end

// ---------------------------------------------------------------- core feed (RUN): release -> settled -> 128 zeros -> FIFO
reg         go = 1'b0;
reg   [9:0] zcnt = 10'd0;
wire        feed_ok = go & settled & ~gate_hold & (state == RUN) & ~halt_a & ~wr_any;
assign core_valid = feed_ok & ((zcnt != 10'd0) | hv);
assign core_data  = (zcnt != 10'd0) ? 32'd0 : hd;
assign core_flush = (zcnt != 10'd0);
wire        c_xfer = core_valid & core_ready;
assign h_pop = c_xfer & (zcnt == 10'd0);

assign st_armed = (state == ARMED);
assign st_ready = (state == ARMED) & (lvl != 12'd0) & settled;
assign st_fill  = (state == ARMED) & (lvl[11:10] != 2'b00);    // lvl >= 1024
assign arm_ok   = arm_a;
assign ld_pending = ldp;
assign arm_quiet  = quiet;

// FIFO max level since the arm (every clock, halt / reset clocks included)
always @(posedge clk) begin
    if (ce_rst | arm_a)    lvl_max <= 12'd0;
    else if (lvl > lvl_max) lvl_max <= lvl;
end

reg first_w = 1'b0;
// arm_refused: any arm that was not accepted (outside IDLE, not quiet, or lost to a reset / halt on the same clock)
always @(posedge clk) begin
    if (ce_rst)     arm_refused <= 1'b0;
    else if (arm_a) arm_refused <= 1'b0;
    else if (arm)   arm_refused <= 1'b1;
end
always @(posedge clk) begin
    core_release <= 1'b0;
    if (ce_rst) begin
        state <= IDLE; go <= 1'b0; zcnt <= 10'd0; first_w <= 1'b0;
        t_first <= 64'd0; t_rel <= 64'd0; t_go <= 64'd0;
        late <= 1'b0; rst_seen <= 1'b0; fifo_full_seen <= 1'b0;
        core_lo <= 32'd0; core_ant <= 8'd0;
    end else if (wr_soft | sclr_brk) begin
        if (state != IDLE) rst_seen <= 1'b1;
        state <= IDLE; go <= 1'b0; zcnt <= 10'd0;
    end else if (halt_a) begin
        state <= IDLE; go <= 1'b0; zcnt <= 10'd0;
    end else if (arm_a) begin
        state <= ARMED; go <= 1'b0; zcnt <= 10'd0; first_w <= 1'b0;
        t_first <= 64'd0; t_rel <= 64'd0; t_go <= 64'd0;
        late <= 1'b0; rst_seen <= 1'b0; fifo_full_seen <= 1'b0;
        core_lo <= lo_half_in; core_ant <= ant_in;
    end else begin
        if (h_wr && !first_w) begin first_w <= 1'b1; t_first <= cnt; end
        if (ro_valid && keep && h_full) fifo_full_seen <= 1'b1;
        if (rel_a) begin state <= RUN; t_rel <= cnt; late <= ~st_ready; end
        if (state == RUN && !go && settled) begin
            go <= 1'b1; zcnt <= FLUSH; t_go <= cnt; core_release <= 1'b1;
        end else if (c_xfer && zcnt != 10'd0) zcnt <= zcnt - 10'd1;
    end
end

endmodule
