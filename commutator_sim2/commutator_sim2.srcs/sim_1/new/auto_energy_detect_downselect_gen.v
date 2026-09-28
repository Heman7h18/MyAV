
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
// File : auto_energy_detect_downselect_gen.v
// Description : Autonomous (self-tuning) per-channel energy/activity
// detector that generates the channel select bitmask consumed by
// downselect_2048's existing "s_axis_select_*" FIFO port. This is the
// "production upgrade" of peak_thresh_downselect_gen.v: instead of a fixed
// absolute magnitude-squared threshold, each channel tracks its OWN noise
// floor over time (a self-censored exponential moving average -- the
// classic CFAR/"cell-averaging" idea, applied in the time domain per
// channel rather than across frequency cells) and flags activity relative
// to that floor. This means:
//   - no manual per-deployment threshold tuning
//   - automatically adapts to gain drift, temperature, front-end changes,
//     and differing broadband noise levels between channels
//   - a strong signal in one channel never affects another channel's
//     detection threshold (unlike a single global/shared threshold)
//
// SELF-CENSORING: the noise-floor estimate for a channel is only updated
// using samples that were NOT flagged active, so a real, persistent signal
// does not drag its own channel's noise floor upward and mask itself over
// time (a well-known CFAR pitfall). During a short WARMUP period after
// reset, this censoring is disabled so the estimator can bootstrap from a
// cold (zero) start -- equivalent to the "calibration window" used in
// standard energy-detector designs (e.g. Lipski et al.).
//
// Interface, boot sequence, and mask-streaming protocol are identical to
// peak_thresh_downselect_gen.v -- see that file's header for the wiring
// pattern (passive tap in parallel with downselect_2048's data input,
// output driven straight into downselect_2048.s_axis_select_*) and for the
// one-frame decision latency this class of design implies.
//
// New controls (replace the fixed mag_sq_threshold):
//   sensitivity_shift : detection margin above the tracked noise floor.
//                        threshold = noise_floor + (noise_floor << sensitivity_shift)
//                        e.g. shift=0 -> 2x floor (+3dB), shift=2 -> 5x floor (+7dB)
//   noise_alpha_shift  : EMA time-constant of the noise floor tracker.
//                        noise_floor += (mag_sq - noise_floor) >>> noise_alpha_shift
//                        larger shift = slower/steadier floor tracking.
//   warmup_frames      : number of frames after reset during which floor
//                        updates are unconditional (censoring disabled) to
//                        bootstrap from the cold (zero) initial estimate.
//***************************************************************************--

module auto_energy_detect_downselect_gen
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
    input  [3:0]          sensitivity_shift,   // detection margin above noise floor
    input  [3:0]          noise_alpha_shift,   // noise-floor EMA time constant
    input  [15:0]         warmup_frames,       // cold-start calibration window (frames)

    // Drive directly into downselect_2048.s_axis_select_*
    output                m_axis_select_tvalid,
    output [31:0]         m_axis_select_tdata,
    output                m_axis_select_tlast,
    input                 m_axis_select_tready,

    // Observability (handy for bring-up/debug): combinational read-out of
    // whichever channel is currently flowing through the tap. For
    // arbitrary-address debug access in simulation, just reference
    // <instance>.noise_floor_mem[N] hierarchically from a testbench.
    output [31:0]         dbg_noise_floor_rd
);

localparam ADDR_BITS = 6; // 0..63 words -> up to 2048 channels

reg [MAX_CHANNELS-1:0] capture_mask, next_capture_mask;
reg [MAX_CHANNELS-1:0] frame_mask,   next_frame_mask;

// per-channel noise-floor memory (infers distributed/block RAM depending
// on MAX_CHANNELS and target tool; combinational read keeps the design
// simple and matches this frame-rate-limited, 1-sample-per-channel-per-
// frame use case -- see file header).
reg [31:0] noise_floor_mem [0:MAX_CHANNELS-1];

wire signed [15:0] i_val, q_val;
wire [31:0] mag_sq;
wire [10:0] chan;
wire        take;
reg         eob_d1;

reg  [15:0] warmup_cnt, next_warmup_cnt;
wire        warming_up;

wire [31:0] old_nf;
wire [31:0] threshold;
wire        above_thresh;
wire signed [32:0] nf_delta;
wire signed [32:0] nf_delta_shifted;
wire [31:0] new_nf;
reg  [31:0] new_nf_r;
reg         above_thresh_r;
reg  [10:0] chan_r;
reg         take_r;

reg  streaming, next_streaming;
reg  [ADDR_BITS-1:0] word_cnt, next_word_cnt;
wire [ADDR_BITS-1:0] nwords_m1; // (ceil(fft_size/32) - 1)
reg  boot_pending, next_boot_pending;

assign take = s_axis_tvalid & s_axis_tready;

assign i_val = s_axis_tdata[31:16];
assign q_val = s_axis_tdata[15:0];
assign mag_sq = (i_val * i_val) + (q_val * q_val); // fits in 31 bits (2 * 15b^2)
assign chan = s_axis_tuser[10:0];

assign warming_up = (warmup_cnt != 16'd0);

// combinational read of this beat's channel noise floor
assign old_nf = noise_floor_mem[chan];
assign threshold = old_nf + (old_nf << sensitivity_shift);
assign above_thresh = (mag_sq > threshold);

// self-censored (or unconditional, during warmup) EMA update
assign nf_delta = $signed({1'b0, mag_sq}) - $signed({1'b0, old_nf});
assign nf_delta_shifted = nf_delta >>> noise_alpha_shift;
assign new_nf = old_nf + nf_delta_shifted[31:0];

assign dbg_noise_floor_rd = old_nf;

assign nwords_m1 = (fft_size <= 12'd1) ? 6'd0 : ((fft_size - 12'd1) >> 5);

assign m_axis_select_tvalid = streaming;
assign m_axis_select_tdata  = frame_mask[word_cnt*32 +: 32];
assign m_axis_select_tlast  = (word_cnt == nwords_m1);

// per-channel mask-bit capture
always @*
begin
    next_capture_mask = capture_mask;
    if (take == 1'b1 && chan < fft_size[10:0]) begin
        next_capture_mask[chan] = above_thresh;
    end
end

// end-of-frame snapshot + word streaming FSM (identical to
// peak_thresh_downselect_gen.v -- see that file for design notes)
always @*
begin
    next_frame_mask = frame_mask;
    next_streaming  = streaming;
    next_word_cnt   = word_cnt;
    next_boot_pending = boot_pending;

    if (boot_pending == 1'b1 && streaming == 1'b0) begin
        next_frame_mask   = capture_mask;
        next_streaming    = 1'b1;
        next_word_cnt     = 6'd0;
        next_boot_pending = 1'b0;
    end else if (eob_d1 == 1'b1 && streaming == 1'b0) begin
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

// warmup frame counter: decrements once per frame (on eob) until zero
always @*
begin
    next_warmup_cnt = warmup_cnt;
    if (take == 1'b1 && eob_tag == 1'b1 && warmup_cnt != 16'd0) begin
        next_warmup_cnt = warmup_cnt - 16'd1;
    end
end

always @(posedge clk, posedge sync_reset)
begin
    if (sync_reset == 1'b1) begin
        capture_mask <= {MAX_CHANNELS{1'b1}}; // boot default: pass everything (see peak_thresh_downselect_gen.v)
        frame_mask   <= {MAX_CHANNELS{1'b1}};
        streaming    <= 1'b0;
        word_cnt     <= {ADDR_BITS{1'b0}};
        eob_d1       <= 1'b0;
        boot_pending <= 1'b1;
        warmup_cnt   <= warmup_frames;
        take_r       <= 1'b0;
        above_thresh_r <= 1'b0;
        chan_r       <= 11'd0;
        new_nf_r     <= 32'd0;
    end else begin
        capture_mask <= next_capture_mask;
        frame_mask   <= next_frame_mask;
        streaming    <= next_streaming;
        word_cnt     <= next_word_cnt;
        boot_pending <= next_boot_pending;
        eob_d1       <= take & eob_tag;
        warmup_cnt   <= next_warmup_cnt;

        // register the write-back operands for the noise floor memory
        take_r         <= take;
        above_thresh_r <= above_thresh;
        chan_r         <= chan;
        new_nf_r       <= new_nf;
    end
end

// noise-floor memory write-back (1 cycle after read/compare, avoiding a
// read-during-write hazard on the same cycle)
integer k;
always @(posedge clk)
begin
    if (sync_reset == 1'b1) begin
        for (k = 0; k < MAX_CHANNELS; k = k + 1) begin
            noise_floor_mem[k] <= 32'd0;
        end
    end else if (take_r == 1'b1 && (warming_up == 1'b1 || above_thresh_r == 1'b0)) begin
        // update on every warmup sample, or on non-active samples once past warmup
        noise_floor_mem[chan_r] <= new_nf_r;
    end
end

endmodule
