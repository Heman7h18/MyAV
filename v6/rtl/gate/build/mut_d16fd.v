`timescale 1ns / 1ps
// v6_chan_activity_det.v -- v6 block 4: per-channel activity detector, any M (v6: M = 4).
//
// The v5 detector theseus chan_activity_det.v (v4.4, md5 ba4d70ad) with the channel count made a parameter.
// Nothing else changed: power, quantisation-noise term, integrator, windowed-minimum floor, two-pass evaluation,
// leakage / image guards, debounce, hang, warm-up -- same arithmetic, same pipeline, same cycle timing.
// At M = 16 this module is cycle-for-cycle identical to the v5 one (gate: scripts/run_gate4.sh, check DET16).
// v6 block 6 addition: SKIP_FRAMES (default 0 = the v5 behaviour, cycle for cycle): the integrator ignores the first
// SKIP_FRAMES frames after reset and seeds P from frame SKIP_FRAMES; warm-up still counts every frame from reset.
// Every changed v5 line (all of them only replace the hard-wired 16 / 15 / 4-bit channel numbers):
//   arrays [0:15], 16-bit act/pvalid/tickp/mask (:48-57, :35)   -> [0:M-1], M bits
//   channel registers c0..c4 [3:0] (:64), s_user[3:0] (:92)     -> CW = log2(M) bits, s_user[CW-1:0]
//   occupancy [4:0] (:36), occ_acc (:162)                       -> OW = log2(M+1) bits (M = 4: 3 bits, 0..4)
//   frame_done c4 == 15 (:111)                                  -> c4 == M-1
//   ek [4:0], ek < 16, ek <= 16 = done (:131, :133-134, :225, :229) -> CW+1 bits, ek < M
//   m0 = (16 - k) & 15 (:136)                                   -> (M - k) mod M  (mirror image channel: M = 4 pairs 1 / 3)
//   pass registers a1k ... e2k [3:0] (:145-161)                 -> CW bits
//   tickp 16'hFFFF / 16'd1 << k0 (:217)                         -> {M{1'b1}} / 1 << k0, M bits
//   reset loops j < 16, n < 16 (:116, :197, :212)               -> < M
// The detector taps the FFT output (fft4 at M = 4: BLK_EXP 0..3, clamped at 7 as before). The on / keep thresholds
// are ratios to each channel's own noise floor; tick, hang and warm-up are unchanged. Two terms are absolute power,
// FLOOR_MIN (1.0) and the BFP quantisation term qnoise (1/6 at e = 0): the FFT's noise gain is M, so for the same input
// noise an idle bin sits 6 dB lower at M = 4 than at M = 16 and these terms matter 6 dB sooner (only for input noise
// of about 1 LSB rms or less). A channel that always holds some carrier takes that carrier as its floor (v5 too).
// M must be a power of two >= 2 (m0 and LASTC use truncation); CW and OW are derived, never override them.
//
// --- v5 header (unchanged text) ---
// chan_activity_det -- per-channel activity detector for the 1:16 PFB channelizer.
// v4.4 (2026-09-25), FROZEN_DESIGN_v4.md section B. Local work, never published.
//
// Pure observer of the xfft output stream (never drives tready).
// Power domain: absolute FFT power p = (I*I + Q*Q) << (2*BLK_EXP), BLK_EXP clamped <= 7,
// plus the expected BFP quantisation-error power (2^e)^2 / 6, so idle bins cannot
// collapse toward 0 when a strong signal raises the frame exponent.
// P, floors and E are 62-bit unsigned fixed point, 46 integer . 16 fraction.
//
// Noise floor  : windowed minimum of P per channel over the last 1..2 half-windows
//                (win_half ticks each, TICK = 2^18 ce_clk = 1.2233 ms).
// Threshold    : thr_t = 8.8 linear power ratio (host), clamped to >= T_MIN (6 dB).
//                on  : P > Floor * T      keep : P > Floor * T / 2  (3 dB below on)
// Evaluation   : two passes per trigger. Pass 1: E_k = max(P_k - Floor_k, 0) for all k and
//                Emax of THIS pass. Pass 2: decisions with that Emax.
// Guards       : block turn-on only. leak E_k > Emax >> G_LEAK; image E_k > E_mirror >> I_IMG.
module v6_chan_activity_det #(
    parameter M           = 4,      // channels (v6 4, v5 16)
    parameter A_SHIFT     = 6,      // integrator alpha = 2^-6 (64 samples per channel)
    parameter G_LEAK      = 9,      // leakage guard, 27 dB
    parameter I_IMG       = 4,      // image guard, 12 dB
    parameter HANG_TICKS  = 286,    // 350 ms
    parameter DEBOUNCE    = 2,      // consecutive "on" evaluations to turn on
    parameter FLOOR_MIN   = 1,      // integer power units: floor never below this
    parameter WARM_FRAMES = 256,    // frames after reset before any decision / floor update
    parameter SKIP_FRAMES = 0,      // v6 block 6: frames after reset NOT integrated (P seeds from frame SKIP_FRAMES);
                                    // the lane's restart flush drains old PFB content into frames 0..63 (M = 4)
    parameter T_MIN       = 1019,   // 6.0 dB in 8.8
    parameter CW          = $clog2(M),       // derived: channel number bits (do not override)
    parameter OW          = $clog2(M + 1)    // derived: occupancy bits (do not override)
)(
    input             clk,
    input             rst,          // ce_rst | soft reset (synchronous, active high)
    input             tick,         // 1-cycle pulse every 2^18 ce_clk
    input             s_valid,      // observed transfer: fft tvalid & tready
    input      [31:0] s_data,       // {I[15:0], Q[15:0]}
    input      [23:0] s_user,       // [CW-1:0] channel, [20:16] BLK_EXP
    input      [15:0] thr_t,        // threshold, 8.8 linear power ratio
    input      [11:0] win_half,     // half-window length in ticks (>= 1)
    output reg [M-1:0] mask,        // committed active channels
    output reg [OW-1:0] occupancy,  // channels above "on" (before guards)
    output reg        mask_update   // 1-cycle pulse when mask / occupancy are committed
);

localparam W  = 62;
localparam [CW-1:0] LASTC = M - 1;
localparam [CW:0]   MK    = M;
localparam [W-1:0] ONES = {W{1'b1}};
localparam [W-1:0] FMIN = FLOOR_MIN << 16;
localparam [8:0]   HANG9 = HANG_TICKS;
localparam [8:0]   WARM9 = WARM_FRAMES;
localparam [8:0]   SKIP9 = SKIP_FRAMES;
localparam [15:0]  TMIN16 = T_MIN;

// ------------------------------------------------------------------ state
reg [W-1:0] P     [0:M-1];
reg [W-1:0] minc  [0:M-1];     // min of P in the current half-window
reg [W-1:0] minp  [0:M-1];     // min of P in the previous half-window
reg [W-1:0] Ereg  [0:M-1];     // pass-1 excess power
reg [W-1:0] Freg  [0:M-1];     // pass-1 floor
reg  [8:0]  hang  [0:M-1];
reg  [1:0]  deb   [0:M-1];
reg [M-1:0] act;
reg [M-1:0] pvalid;
reg [M-1:0] tickp;
reg  [8:0]  warm_cnt;
wire        warm_done = (warm_cnt >= WARM9);
reg  [8:0]  skip_cnt;           // v6 block 6: frames ignored by the integrator since reset (stops at SKIP_FRAMES)
wire        skipping = (skip_cnt != SKIP9);

// ------------------------------------------------------------------ ingest pipeline
reg               v0, v1, v2, v3, v4;
reg signed [15:0] i0, q0;
reg  [CW-1:0]     c0, c1, c2, c3, c4;
reg  [2:0]        e0, e1, e2, e3;
reg signed [31:0] ii1, qq1;
reg  [31:0]       p2;
reg  [45:0]       pabs3;
reg  [W-1:0]      x4, pold4;
reg               first4;

wire [4:0] exp_in = s_user[20:16];

function [27:0] qnoise;       // round(2^(16+2e) / 6): expected quantisation-error power
    input [2:0] e;
    case (e)
        3'd0: qnoise = 28'd10923;     3'd1: qnoise = 28'd43691;
        3'd2: qnoise = 28'd174763;    3'd3: qnoise = 28'd699051;
        3'd4: qnoise = 28'd2796203;   3'd5: qnoise = 28'd11184811;
        3'd6: qnoise = 28'd44739243;  default: qnoise = 28'd178956971;
    endcase
endfunction

always @(posedge clk) begin
    if (rst) begin
        v0 <= 1'b0; v1 <= 1'b0; v2 <= 1'b0; v3 <= 1'b0; v4 <= 1'b0;
    end else begin
        v0 <= s_valid; v1 <= v0; v2 <= v1; v3 <= v2; v4 <= v3;
    end
    i0 <= s_data[31:16];
    q0 <= s_data[15:0];
    c0 <= s_user[CW-1:0];
    e0 <= (exp_in > 5'd7) ? 3'd7 : exp_in[2:0];
    ii1 <= i0 * i0;
    qq1 <= q0 * q0;
    c1 <= c0; e1 <= e0;
    p2 <= ii1[31:0] + qq1[31:0];                  // both >= 0, each <= 2^30
    c2 <= c1; e2 <= e1;
    pabs3 <= {14'd0, p2} << {e2, 1'b0};           // <= 2^45
    c3 <= c2; e3 <= e2;
    x4     <= {pabs3, 16'd0} + {34'd0, qnoise(e3)};
    pold4  <= P[c3];
    first4 <= ~pvalid[c3];
    c4 <= c3;
end

wire signed [W+1:0] diff5  = $signed({2'b00, x4}) - $signed({2'b00, pold4});
wire signed [W+1:0] step5  = diff5 >>> A_SHIFT;
wire        [W+1:0] pnew5s = $signed({2'b00, pold4}) + step5;
wire        [W-1:0] pnew5  = first4 ? x4 : pnew5s[W-1:0];
wire                frame_done = v4 & (c4 == LASTC - 1);

integer n;
always @(posedge clk) begin
    if (rst) begin
        for (n = 0; n < M; n = n + 1) P[n] <= {W{1'b0}};
        pvalid   <= {M{1'b0}};
        warm_cnt <= 9'd0;
        skip_cnt <= 9'd0;
    end else begin
        if (v4 && !skipping) begin
            P[c4]      <= pnew5;
            pvalid[c4] <= 1'b1;
        end
        if (frame_done && !warm_done) warm_cnt <= warm_cnt + 9'd1;
        if (frame_done && skipping)   skip_cnt <= skip_cnt + 9'd1;
    end
end

// ------------------------------------------------------------------ evaluator control
localparam ST_IDLE = 3'd0, ST_P1 = 3'd1, ST_D1 = 3'd2, ST_P2 = 3'd3, ST_D2 = 3'd4;
reg  [2:0] st;
reg  [CW:0] ek;                // issue index within a pass, M = done
reg  [3:0] dcnt;               // drain counter
wire       iss1 = (st == ST_P1) & (ek < MK);
wire       iss2 = (st == ST_P2) & (ek < MK);
wire [CW-1:0] k0 = ek[CW-1:0];
wire [CW:0]   m0w = MK - {1'b0, k0};
wire [CW-1:0] m0 = m0w[CW-1:0];                      // (M - k) mod M

// window roll (deferred while a pass is running)
reg [11:0] wcnt;
reg        roll_pend;
wire [11:0] win_eff = (win_half == 12'd0) ? 12'd1 : win_half;
reg  [15:0] t_eff;                       // registered, clamped threshold

// ---- pass 1 pipeline: A read -> B min -> C clamp -> D excess -> E write
reg          a1v; reg [CW-1:0] a1k; reg [W-1:0] a1p, a1c, a1q;
reg          b1v; reg [CW-1:0] b1k; reg [W-1:0] b1p, b1f;
reg          c1v; reg [CW-1:0] c1k; reg [W-1:0] c1p, c1f;
reg          d1v; reg [CW-1:0] d1k; reg [W-1:0] d1e, d1f;
reg [W-1:0]  emax_acc, emax;

// ---- pass 2 pipeline: A read -> B mult1 -> C mult2 -> D mult3 + guards -> E compare -> F decide
reg          a2v; reg [CW-1:0] a2k; reg [W-1:0] a2p, a2f, a2e, a2em, a2mc;
reg          a2act, a2tk; reg [8:0] a2hang; reg [1:0] a2deb;
reg          b2v; reg [CW-1:0] b2k; reg [W-1:0] b2p, b2e, b2em, b2mc; reg [77:0] b2prod;
reg          b2act, b2tk; reg [8:0] b2hang; reg [1:0] b2deb;
reg          c2v; reg [CW-1:0] c2k; reg [W-1:0] c2p, c2mc; reg [77:0] c2prod; reg c2leak, c2img;
reg          c2act, c2tk; reg [8:0] c2hang; reg [1:0] c2deb;
reg          d2v; reg [CW-1:0] d2k; reg [W-1:0] d2p, d2mc; reg [77:0] d2prod; reg d2leak, d2img;
reg          d2act, d2tk; reg [8:0] d2hang; reg [1:0] d2deb;
reg          e2v; reg [CW-1:0] e2k; reg [W-1:0] e2p, e2mc; reg e2on, e2keep, e2leak, e2img;
reg          e2act, e2tk; reg [8:0] e2hang; reg [1:0] e2deb;
reg  [OW-1:0] occ_acc;

// pass-2 decision (combinational on stage E)
reg          act_n; reg [8:0] hang_n; reg [1:0] deb_n;
always @* begin
    act_n = e2act; hang_n = e2hang; deb_n = e2deb;
    if (!e2act) begin
        if (e2on & e2leak & e2img) begin
            if ({1'b0, e2deb} + 3'd1 >= DEBOUNCE) begin
                act_n = 1'b1; hang_n = HANG9; deb_n = 2'd0;
            end else begin
                deb_n = e2deb + 2'd1;
            end
        end else begin
            deb_n = 2'd0;
        end
    end else begin
        if (e2keep) begin
            hang_n = HANG9;
        end else if (e2tk) begin
            if (e2hang <= 9'd1) begin act_n = 1'b0; hang_n = 9'd0; end
            else hang_n = e2hang - 9'd1;
        end
    end
end

integer j;
always @(posedge clk) begin
    if (rst) begin
        st <= ST_IDLE; ek <= {(CW+1){1'b0}}; dcnt <= 4'd0;
        wcnt <= 12'd0; roll_pend <= 1'b0;
        a1v <= 1'b0; b1v <= 1'b0; c1v <= 1'b0; d1v <= 1'b0;
        a2v <= 1'b0; b2v <= 1'b0; c2v <= 1'b0; d2v <= 1'b0; e2v <= 1'b0;
        emax_acc <= {W{1'b0}}; emax <= {W{1'b0}}; occ_acc <= {OW{1'b0}}; t_eff <= 16'd2033;
        act <= {M{1'b0}}; tickp <= {M{1'b0}};
        for (j = 0; j < M; j = j + 1) begin
            minc[j] <= ONES; minp[j] <= ONES; hang[j] <= 9'd0; deb[j] <= 2'd0;
            Ereg[j] <= {W{1'b0}}; Freg[j] <= ONES;
        end
        mask <= {M{1'b0}}; occupancy <= {OW{1'b0}}; mask_update <= 1'b0;
    end else begin
        mask_update <= 1'b0;
        t_eff <= (thr_t < TMIN16) ? TMIN16 : thr_t;

        // ---- window roll: count ticks, apply only when idle
        if (tick) begin
            if (wcnt >= win_eff - 12'd1) begin wcnt <= 12'd0; roll_pend <= 1'b1; end
            else wcnt <= wcnt + 12'd1;
        end
        if (roll_pend && st == ST_IDLE) begin
            for (j = 0; j < M; j = j + 1) begin minp[j] <= minc[j]; minc[j] <= ONES; end
            roll_pend <= 1'b0;
        end

        // ---- tick pending, consumed per channel at pass-2 issue
        if (tick) tickp <= iss2 ? ({M{1'b1}} & ~({{(M-1){1'b0}}, 1'b1} << k0)) : {M{1'b1}};
        else if (iss2) tickp[k0] <= 1'b0;

        // ---- sequencer
        case (st)
            ST_IDLE: if (frame_done && warm_done && !roll_pend) begin
                         st <= ST_P1; ek <= {(CW+1){1'b0}}; emax_acc <= {W{1'b0}};
                     end
            ST_P1:   if (ek < MK) ek <= ek + 1'b1;
                     else begin st <= ST_D1; dcnt <= 4'd0; end
            ST_D1:   if (dcnt == 4'd5) begin st <= ST_P2; ek <= {(CW+1){1'b0}}; occ_acc <= {OW{1'b0}}; end
                     else dcnt <= dcnt + 4'd1;
            ST_P2:   if (ek < MK) ek <= ek + 1'b1;
                     else begin st <= ST_D2; dcnt <= 4'd0; end
            ST_D2:   if (dcnt == 4'd7) begin
                         st <= ST_IDLE;
                         mask <= act; occupancy <= occ_acc; mask_update <= 1'b1;
                     end else dcnt <= dcnt + 4'd1;
            default: st <= ST_IDLE;
        endcase

        // ---- pass 1
        a1v <= iss1; a1k <= k0; a1p <= P[k0]; a1c <= minc[k0]; a1q <= minp[k0];
        b1v <= a1v; b1k <= a1k; b1p <= a1p; b1f <= (a1c < a1q) ? a1c : a1q;
        c1v <= b1v; c1k <= b1k; c1p <= b1p; c1f <= (b1f > FMIN) ? b1f : FMIN;
        d1v <= c1v; d1k <= c1k; d1f <= c1f; d1e <= (c1p > c1f) ? (c1p - c1f) : {W{1'b0}};
        if (d1v) begin
            Ereg[d1k] <= d1e; Freg[d1k] <= d1f;
            emax_acc  <= (d1e > emax_acc) ? d1e : emax_acc;
        end
        if (st == ST_D1 && dcnt == 4'd5) emax <= emax_acc;

        // ---- pass 2
        a2v <= iss2; a2k <= k0; a2p <= P[k0]; a2f <= Freg[k0]; a2e <= Ereg[k0];
        a2em <= Ereg[m0]; a2mc <= minc[k0];
        a2act <= act[k0]; a2hang <= hang[k0]; a2deb <= deb[k0]; a2tk <= tickp[k0] | tick;

        b2v <= a2v; b2k <= a2k; b2p <= a2p; b2e <= a2e; b2em <= a2em; b2mc <= a2mc;
        b2prod <= a2f * t_eff;                                   // 62 x 16 -> 78
        b2act <= a2act; b2hang <= a2hang; b2deb <= a2deb; b2tk <= a2tk;

        c2v <= b2v; c2k <= b2k; c2p <= b2p; c2mc <= b2mc; c2prod <= b2prod;
        c2leak <= (b2e > (emax >> G_LEAK));
        c2img  <= (b2e > (b2em >> I_IMG));
        c2act <= b2act; c2hang <= b2hang; c2deb <= b2deb; c2tk <= b2tk;

        d2v <= c2v; d2k <= c2k; d2p <= c2p; d2mc <= c2mc; d2prod <= c2prod;
        d2leak <= c2leak; d2img <= c2img;
        d2act <= c2act; d2hang <= c2hang; d2deb <= c2deb; d2tk <= c2tk;

        e2v <= d2v; e2k <= d2k; e2p <= d2p; e2mc <= d2mc;
        e2on   <= ({8'd0, d2p, 8'd0} > d2prod);          // P*256 > F*T  (P > F*T)
        e2keep <= ({7'd0, d2p, 9'd0} > d2prod);          // P*512 > F*T  (P > F*T/2)
        e2leak <= d2leak; e2img <= d2img;
        e2act <= d2act; e2hang <= d2hang; e2deb <= d2deb; e2tk <= d2tk;

        if (e2v) begin
            act[e2k]  <= act_n;
            hang[e2k] <= hang_n;
            deb[e2k]  <= deb_n;
            if (e2p < e2mc) minc[e2k] <= e2p;                     // windowed-minimum update
            occ_acc   <= occ_acc + e2on;
        end
    end
end

endmodule
