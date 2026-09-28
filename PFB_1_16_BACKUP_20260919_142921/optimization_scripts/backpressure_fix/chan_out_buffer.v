// Elastic output buffer with HYSTERESIS for the M/2 channelizer.
//
// WHY THIS EXISTS (measured, not assumed):
//   The commutator (pfb_2x / circ_buffer) loses data when m_axis_tready
//   toggles rapidly.  Measured on the 1:16 core, identical 2/3 average duty:
//       toggle every  30 clocks (bp1)  -> out/in 1.003, tones WRONG
//       toggle every 192 clocks (bp4)  -> out/in 1.980, tones GOLDEN
//   So the hazard is the TOGGLE RATE seen by the core, not the average rate.
//
//   This buffer converts ANY downstream tready pattern into slow, bursty
//   backpressure upstream:  it asserts backpressure only when occupancy
//   reaches HIGH_THRESH and releases it only when occupancy falls to
//   LOW_THRESH.  The core therefore cannot see a tready transition more
//   often than it takes to move (HIGH_THRESH - LOW_THRESH) records --
//   by construction, far slower than the regime proven safe above.
//
//   Headroom: backpressure asserts at HIGH_THRESH, leaving
//   (2**ADDR_WIDTH - HIGH_THRESH) slots for data already in flight in the
//   core's output pipeline (~30 beats), so the FIFO itself cannot overflow.

`timescale 1ns/1ps

module chan_out_buffer #(
    parameter DATA_WIDTH  = 32,
    parameter TUSER_WIDTH = 24,
    parameter ADDR_WIDTH  = 9,     // depth 512
    parameter HIGH_THRESH = 384,   // assert backpressure upstream
    parameter LOW_THRESH  = 128)   // release backpressure upstream
(
    input clk,
    input sync_reset,

    input  s_axis_tvalid,
    input  [DATA_WIDTH-1:0]  s_axis_tdata,
    input  [TUSER_WIDTH-1:0] s_axis_tuser,
    input  s_axis_tlast,
    output s_axis_tready,

    output m_axis_tvalid,
    output [DATA_WIDTH-1:0]  m_axis_tdata,
    output [TUSER_WIDTH-1:0] m_axis_tuser,
    output m_axis_tlast,
    input  m_axis_tready
);

localparam DEPTH = (1 << ADDR_WIDTH);
localparam W = DATA_WIDTH + TUSER_WIDTH + 1;

reg [W-1:0] mem [DEPTH-1:0];
reg [ADDR_WIDTH:0] wr_ptr, rd_ptr;
reg stall;                                  // sticky, hysteretic

wire [ADDR_WIDTH:0] count = wr_ptr - rd_ptr;
wire full  = (count == DEPTH);
wire empty = (count == 0);

wire push = s_axis_tvalid & s_axis_tready;
wire pop  = m_axis_tvalid & m_axis_tready;

// Upstream sees backpressure only across the hysteresis band.
assign s_axis_tready = ~stall & ~full;

assign m_axis_tvalid = ~empty;
assign {m_axis_tlast, m_axis_tuser, m_axis_tdata} = mem[rd_ptr[ADDR_WIDTH-1:0]];

always @(posedge clk) begin
    if (sync_reset) begin
        wr_ptr <= 0;
        rd_ptr <= 0;
        stall  <= 1'b0;
    end else begin
        if (push) begin
            mem[wr_ptr[ADDR_WIDTH-1:0]] <= {s_axis_tlast, s_axis_tuser, s_axis_tdata};
            wr_ptr <= wr_ptr + 1'b1;
        end
        if (pop) rd_ptr <= rd_ptr + 1'b1;

        // hysteresis: set high, clear low -- never chatters
        if (count >= HIGH_THRESH)     stall <= 1'b1;
        else if (count <= LOW_THRESH) stall <= 1'b0;
    end
end

endmodule
