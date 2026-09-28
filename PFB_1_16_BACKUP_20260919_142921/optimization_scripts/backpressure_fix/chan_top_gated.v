// 1:16 channelizer + INPUT-SIDE backpressure conversion.
//
// MEASURED BASIS (not assumed):
//   The commutator (pfb_2x / circ_buffer) corrupts data whenever its OUTPUT
//   is backpressured with short stalls.  Measured on the 1:16 core:
//       bp0  tready always high      -> out/in 1.989, tones GOLDEN
//       bp4  128 high / 64 low       -> out/in 1.962, tones GOLDEN
//       bp1  20 high / 10 low        -> out/in 1.003, tones WRONG
//       bp2  8 high / 8 low          -> out/in 1.538, tones WRONG
//       bp3  random ~50%             -> out/in 1.036, tones WRONG
//   Increasing circ_buffer's FIFO slack (8 -> 48) did NOT help, so the fault
//   is in the elastic state machines, not in buffer sizing.
//   The 2048-pt FFT masks it only because of its deep internal buffering --
//   it too fails at bp2, so this is a latent PRISTINE THESEUS defect.
//
// STRATEGY:
//   Never let the core see output backpressure at all -- hold its
//   m_axis_tready HIGH permanently (the bp0 condition, which is proven
//   correct).  Absorb the output in a FIFO, and apply the backpressure to
//   the INPUT instead by withholding s_axis_tvalid.  Input-side stalls are
//   demonstrably safe: s_axis_tready is exercised in every passing run.
//
//   Overflow safety: when 'hold' asserts, the core keeps emitting whatever is
//   already in flight.  FIFO depth must exceed that residue.  Depth 2048 with
//   HIGH_THRESH 1024 leaves 1024 records of headroom against a pipeline that
//   carries only a few hundred.  An overflow would be a design error, so it is
//   flagged loudly in simulation rather than silently dropping (which is the
//   very failure mode being fixed).

`timescale 1ns/1ps

module chan_top_2x_2048M_16iw_16ow_32tps
(
    input clk,
    input sync_reset,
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
    output m_axis_tvalid,
    output [31:0] m_axis_tdata,
    output [23:0] m_axis_tuser,
    output m_axis_tlast,
    input m_axis_tready
);

localparam ADDR_WIDTH  = 11;          // depth 2048
localparam DEPTH       = (1 << ADDR_WIDTH);
localparam HIGH_THRESH = 1024;
localparam LOW_THRESH  = 256;
localparam W = 32 + 24 + 1;

// ---------------- input gating ----------------
reg hold;
wire core_s_tready;
wire core_s_tvalid = s_axis_tvalid & ~hold;
assign s_axis_tready = core_s_tready & ~hold;

// ---------------- core: output NEVER backpressured ----------------
wire core_tvalid, core_tlast;
wire [31:0] core_tdata;
wire [23:0] core_tuser;

chan_core_inner u_core (
    .clk(clk), .sync_reset(sync_reset),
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
    .m_axis_tvalid(core_tvalid), .m_axis_tdata(core_tdata),
    .m_axis_tuser(core_tuser), .m_axis_tlast(core_tlast),
    .m_axis_tready(1'b1)                    // <== the whole point
);

// ---------------- output FIFO ----------------
reg [W-1:0] mem [DEPTH-1:0];
reg [ADDR_WIDTH:0] wr_ptr, rd_ptr;
wire [ADDR_WIDTH:0] count = wr_ptr - rd_ptr;
wire empty = (count == 0);
wire full  = (count == DEPTH);
wire pop   = m_axis_tvalid & m_axis_tready;

assign m_axis_tvalid = ~empty;
assign {m_axis_tlast, m_axis_tuser, m_axis_tdata} = mem[rd_ptr[ADDR_WIDTH-1:0]];

always @(posedge clk) begin
    if (sync_reset) begin
        wr_ptr <= 0;
        rd_ptr <= 0;
        hold   <= 1'b0;
    end else begin
        if (core_tvalid) begin
            mem[wr_ptr[ADDR_WIDTH-1:0]] <= {core_tlast, core_tuser, core_tdata};
            wr_ptr <= wr_ptr + 1'b1;
            // synthesis translate_off
            if (full) $display("[%0t] chan_top_gated ERROR: output FIFO OVERFLOW", $time);
            // synthesis translate_on
        end
        if (pop) rd_ptr <= rd_ptr + 1'b1;

        if (count >= HIGH_THRESH)     hold <= 1'b1;
        else if (count <= LOW_THRESH) hold <= 1'b0;
    end
end

endmodule
