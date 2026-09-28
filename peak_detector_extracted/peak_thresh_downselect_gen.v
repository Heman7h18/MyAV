
//     Licensed to the Apache Software Foundation (ASF) under one
// or more contributor license agreements.  See the NOTICE file
// distributed with this work for additional information
// regarding copyright ownership.  The ASF licenses this file
// to you under the Apache License, Version 2.0 (the
// "License"); you may not use this file except in compliance
// with the License.  You may obtain a copy of the License at
//
//   http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing,
// software distributed under the License is distributed on an
// "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
// KIND, either express or implied.  See the License for the
// specific language governing permissions and limitations
// under the License.

//***************************************************************************--
//
// File : peak_thresh_downselect_gen.v
// Description : Per-channel magnitude-squared peak/threshold detector that
// AUTO-GENERATES the channel select bitmask consumed by downselect_2048's
// existing "s_axis_select_*" FIFO port -- i.e. this replaces the
// software-driven bitmask writer with a hardware one, while reusing
// downselect_2048 completely unmodified.
//
// This module is a PASSIVE TAP: wire it in parallel with downselect_2048's
// s_axis_t* data input (same source, e.g. the exp_shifter output), and feed
// downselect_2048's s_axis_tready back into this module's s_axis_tready
// input so it knows which beats were actually consumed. Connect this
// module's m_axis_select_* directly to downselect_2048's s_axis_select_*.
//
// Algorithm: for every channel, compute magnitude-squared (I^2 + Q^2) of
// the current frame's sample and compare to a programmable threshold. At
// end-of-block (eob_tag), the per-channel "above threshold" bits collected
// during that frame are latched and streamed out as the new select mask --
// ceil(fft_size/32) 32-bit words, exactly matching the load protocol
// downselect_2048 already implements. Because the mask can only be known
// once a full frame has been observed, frame N's threshold decision gates
// frame N+1's data (one frame of latency) -- this is the standard
// trade-off in energy/peak-detection squelch designs and avoids needing a
// second full-frame sample buffer.
//
// For fft_size <= 32 (covers a 1:16 channelizer) exactly ONE word is
// streamed per frame, so the reload finishes in a single cycle and never
// backpressures the upstream pipeline (see downselect_2048's load_done
// logic: load_done is asserted the same cycle tlast arrives).
//***************************************************************************--

module peak_thresh_downselect_gen
#(parameter MAX_CHANNELS = 2048)  // matches downselect_2048's own select_reg width
(
    input clk,
    input sync_reset,

    // Passive tap of the SAME bus feeding downselect_2048.s_axis_t*
    input                 s_axis_tvalid,
    input  [31:0]         s_axis_tdata,   // {I[15:0], Q[15:0]}
    input  [23:0]         s_axis_tuser,   // [10:0] = channel index
    input                 s_axis_tlast,
    input                 eob_tag,        // same eob_tag wired into downselect_2048
    input                 s_axis_tready,  // downselect_2048's REAL s_axis_tready (beat qualifier only)

    input  [11:0]         fft_size,
    input  [31:0]         mag_sq_threshold,  // compare against I^2 + Q^2

    // Drive directly into downselect_2048.s_axis_select_*
    output                m_axis_select_tvalid,
    output [31:0]         m_axis_select_tdata,
    output                m_axis_select_tlast,
    input                 m_axis_select_tready
);

localparam ADDR_BITS = 6; // 0..63 words -> up to 2048 channels

reg [MAX_CHANNELS-1:0] capture_mask, next_capture_mask;
reg [MAX_CHANNELS-1:0] frame_mask,   next_frame_mask;

wire signed [15:0] i_val, q_val;
wire [31:0] mag_sq;
wire        above_thresh;
wire [10:0] chan;
wire        take;
reg         eob_d1;

reg  streaming, next_streaming;
reg  [ADDR_BITS-1:0] word_cnt, next_word_cnt;
wire [ADDR_BITS-1:0] nwords_m1; // (ceil(fft_size/32) - 1)
reg  boot_pending, next_boot_pending; // forces one initial mask push so
                                       // downselect_2048's load_done can
                                       // assert at least once -- otherwise
                                       // s_axis_tready never rises and no
                                       // data (and thus no measurement)
                                       // can ever flow: a deadlock.

assign take = s_axis_tvalid & s_axis_tready;

// magnitude-squared + threshold compare (combinational on the tapped bus)
assign i_val = s_axis_tdata[31:16];
assign q_val = s_axis_tdata[15:0];
assign mag_sq = (i_val * i_val) + (q_val * q_val); // fits in 31 bits (2 * 15b^2)
assign above_thresh = (mag_sq > mag_sq_threshold);
assign chan = s_axis_tuser[10:0];

assign nwords_m1 = (fft_size <= 12'd1) ? 6'd0 : ((fft_size - 12'd1) >> 5);

// output stream: combinational mapping of registered (streaming, word_cnt, frame_mask)
// -- word_cnt only advances on an accepted beat, so tdata/tlast are stable
// while tvalid is high, satisfying AXI-stream stability requirements.
assign m_axis_select_tvalid = streaming;
assign m_axis_select_tdata  = frame_mask[word_cnt*32 +: 32];
assign m_axis_select_tlast  = (word_cnt == nwords_m1);

// per-channel bit capture
always @*
begin
    next_capture_mask = capture_mask;
    if (take == 1'b1 && chan < fft_size[10:0]) begin
        next_capture_mask[chan] = above_thresh;
    end
end

// end-of-frame snapshot + word streaming FSM
always @*
begin
    next_frame_mask = frame_mask;
    next_streaming  = streaming;
    next_word_cnt   = word_cnt;
    next_boot_pending = boot_pending;

    if (boot_pending == 1'b1 && streaming == 1'b0) begin
        // one-time bootstrap push (see boot_pending declaration comment).
        // capture_mask resets to all-1s (pass everything) so real data can
        // start flowing immediately; the first real threshold-based mask
        // follows one frame later, same as any subsequent update.
        next_frame_mask   = capture_mask;
        next_streaming    = 1'b1;
        next_word_cnt     = 6'd0;
        next_boot_pending = 1'b0;
    end else if (eob_d1 == 1'b1 && streaming == 1'b0) begin
        // full frame just captured (capture_mask already updated -- see
        // eob_d1 pipeline note below) -- snapshot & start streaming
        next_frame_mask = capture_mask;
        next_streaming  = 1'b1;
        next_word_cnt   = 6'd0;
    end else if (streaming == 1'b1 && m_axis_select_tvalid == 1'b1 && m_axis_select_tready == 1'b1) begin
        if (word_cnt == nwords_m1) begin
            next_streaming = 1'b0;
        end else begin
            next_word_cnt = word_cnt + 1'b1;
        end
    end
end

always @(posedge clk, posedge sync_reset)
begin
    if (sync_reset == 1'b1) begin
        // boot default = pass everything, so data flows immediately and
        // load_done can assert; real threshold-based gating takes over
        // starting one frame later (see boot_pending above).
        capture_mask <= {MAX_CHANNELS{1'b1}};
        frame_mask   <= {MAX_CHANNELS{1'b1}};
        streaming    <= 1'b0;
        word_cnt     <= {ADDR_BITS{1'b0}};
        eob_d1       <= 1'b0;
        boot_pending <= 1'b1;
    end else begin
        capture_mask <= next_capture_mask;
        frame_mask   <= next_frame_mask;
        streaming    <= next_streaming;
        word_cnt     <= next_word_cnt;
        boot_pending <= next_boot_pending;
        // eob_tag is only meaningful on a taken beat; delay by 1 cycle so
        // next_capture_mask (nonblocking, committed above) has already
        // landed this frame's LAST channel bit before we snapshot it into
        // frame_mask on the following cycle.
        eob_d1       <= take & eob_tag;
    end
end

endmodule
